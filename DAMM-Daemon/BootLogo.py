#!/usr/bin/env python3
# Boot logo - the custom logo Acer's firmware shows at power-on.
#
# The firmware reads \EFI\OEM\AcerLogo.gif (or .jpg) from the EFI system partition. Acer's Windows service
# (AcerHardwareService.exe) does nothing more than copy the picked image there; restoring deletes it. No EC, ACPI or
# WMI call is involved, so this works the same on Linux. The logo shows only while boot_animation_sound is on.

import glob
import os
import pwd
import subprocess
import tempfile
from typing import List, Optional, Tuple

ESP_TYPE = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
NAMES = ("AcerLogo.gif", "AcerLogo.jpg")
HIDDEN_DIR = "/var/lib/damx/bootlogo"  # keeps the custom logo while it is switched off
MAX_BYTES = 35_000_000  # NitroSense's limit
KEEP_FREE = 16 * 1024 * 1024  # room for kernel and bootloader updates
WRONG_FORMAT = "Only JPEG or GIF images under 35 MB with less than 32-bit color are supported"


def image_info(data: bytes) -> Optional[Tuple[str, int, int]]:
    """(kind, width, height) for an image NitroSense would accept, else None."""
    if len(data) > MAX_BYTES:
        return None
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        return "gif", int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
    if data[:3] != b"\xff\xd8\xff":
        return None
    i = 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        marker = data[i + 1]
        length = int.from_bytes(data[i + 2:i + 4], "big")
        # SOF0-SOF15 (except DHT, JPG, DAC): precision, height, width, components
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if i + 10 > len(data) or data[i + 9] > 3:  # 4 components (CMYK) is 32-bit color
                return None
            return "jpg", int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
        i += 2 + length
    return None


def panel_size() -> Optional[Tuple[int, int]]:
    """The internal panel's resolution from DRM, if a connected eDP is found."""
    for status in sorted(glob.glob("/sys/class/drm/card*-eDP-*/status")):
        connector = os.path.dirname(status)
        try:
            if open(status).read().strip() != "connected":
                continue
            mode = open(os.path.join(connector, "modes")).readline().strip()
            width, height = mode.split("x")
            return int(width), int("".join(c for c in height if c.isdigit()))
        except (OSError, ValueError):
            continue
    return None


def read_as_user(path: str, uid: int) -> bytes:
    """Reads the file with the caller's permissions: the daemon is root and its socket is open to every user."""
    try:
        user = pwd.getpwuid(uid)
    except KeyError:
        raise ValueError("Unknown user")
    result = subprocess.run(
        ["setpriv", f"--reuid={uid}", f"--regid={user.pw_gid}", "--init-groups", "--", "head", "-c", str(MAX_BYTES + 1), "--", path],
        capture_output=True, timeout=30)
    if result.returncode != 0:
        raise ValueError(f"Cannot read {path}: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def esp_devices() -> List[str]:
    """Internal EFI system partitions, found by partition type: Acer's Windows service looks for the volume labelled
    "ESP", which only Acer's factory image has (clean Windows installs label it "EFI"). Partitions that carry the ESP
    type without a FAT filesystem (seen on a Microsoft reserved partition) are skipped: the firmware cannot read them."""
    out = subprocess.run(["lsblk", "-nrpo", "PATH,PARTTYPE,RM,HOTPLUG,FSTYPE"], capture_output=True, text=True, timeout=10).stdout
    return [f[0] for f in (line.split(" ") for line in out.splitlines())
            if len(f) == 5 and f[4] == "vfat" and f[1].lower() == ESP_TYPE and f[2] == "0" and f[3] == "0"]


def mount_point(dev: str) -> str:
    return subprocess.run(["findmnt", "-nfro", "TARGET", "-S", dev], capture_output=True, text=True, timeout=10).stdout.strip()


def each_esp(action) -> List[str]:
    """Runs action(dir) on every internal ESP, mounting unmounted ones for the moment. Returns the errors."""
    devices = esp_devices()
    if not devices:
        return ["No EFI system partition found"]
    errors = []
    for dev in devices:
        target = mount_point(dev)
        temp = None
        if not target:
            temp = tempfile.mkdtemp(prefix="damx-esp-")
            if subprocess.run(["mount", "-t", "vfat", dev, temp], capture_output=True, timeout=30).returncode != 0:
                os.rmdir(temp)
                errors.append(f"Cannot mount {dev}")
                continue
            target = temp
        try:
            action(target)
        except (OSError, ValueError) as e:
            errors.append(f"{dev}: {e}")
        finally:
            if temp:
                subprocess.run(["umount", temp], capture_output=True, timeout=30)
                os.rmdir(temp)
    return errors


def write_logo(esp: str, kind: Optional[str], data: bytes) -> None:
    """Puts the logo on one ESP (kind None removes it). A failed copy keeps the old logo."""
    oem = os.path.join(esp, "EFI", "OEM")
    if kind is None:
        for name in NAMES:
            if os.path.exists(os.path.join(oem, name)):
                os.remove(os.path.join(oem, name))
        return
    stat = os.statvfs(esp)
    if stat.f_bavail * stat.f_frsize - len(data) < KEEP_FREE:
        raise ValueError("not enough free space")
    os.makedirs(oem, exist_ok=True)
    new = os.path.join(oem, "AcerLogo.new")
    try:
        with open(new, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        if os.path.exists(new):
            os.remove(new)
        raise
    for name in NAMES:
        if os.path.exists(os.path.join(oem, name)):
            os.remove(os.path.join(oem, name))
    os.rename(new, os.path.join(oem, f"AcerLogo.{kind}"))


def set_logo(path: str, uid: int) -> None:
    """Sets the image at path (read with uid's permissions) as the boot logo. Raises ValueError with the reason."""
    data = read_as_user(path, uid)
    info = image_info(data)
    if not path.lower().endswith((".gif", ".jpg", ".jpeg")) or info is None:
        raise ValueError(WRONG_FORMAT)
    kind, width, height = info
    panel = panel_size()
    # NitroSense refuses images over 40 % of the display resolution
    if panel and (width > panel[0] * 0.4 or height > panel[1] * 0.4):
        raise ValueError(f"The image is {width}x{height}; the limit is {int(panel[0] * 0.4)}x{int(panel[1] * 0.4)}")
    write_all(kind, data)
    forget_hidden()


def write_all(kind: Optional[str], data: bytes) -> None:
    errors = each_esp(lambda esp: write_logo(esp, kind, data))
    if errors:
        raise ValueError("; ".join(errors))


def restore_logo() -> None:
    write_all(None, b"")
    forget_hidden()


def hidden_logo() -> str:
    """'gif' or 'jpg' when a custom logo is switched off, else ''."""
    for name in NAMES:
        if os.path.exists(os.path.join(HIDDEN_DIR, name)):
            return name[-3:]
    return ""


def forget_hidden() -> None:
    for name in NAMES:
        if os.path.exists(os.path.join(HIDDEN_DIR, name)):
            os.remove(os.path.join(HIDDEN_DIR, name))


def hide_logo() -> None:
    """Switches back to Acer's logo but keeps the custom one for show_logo()."""
    found = {}

    def read(esp):
        for name in NAMES:
            path = os.path.join(esp, "EFI", "OEM", name)
            if not found and os.path.exists(path):
                with open(path, "rb") as f:
                    found[name] = f.read()

    each_esp(read)
    if not found:
        return
    name, data = found.popitem()
    os.makedirs(HIDDEN_DIR, exist_ok=True)
    forget_hidden()
    new = os.path.join(HIDDEN_DIR, "AcerLogo.new")
    with open(new, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.rename(new, os.path.join(HIDDEN_DIR, name))
    write_all(None, b"")


def show_logo() -> None:
    """Puts the logo that hide_logo() kept back on."""
    if current_logo():
        return
    kind = hidden_logo()
    if not kind:
        raise ValueError("Choose an image first")
    with open(os.path.join(HIDDEN_DIR, f"AcerLogo.{kind}"), "rb") as f:
        data = f.read()
    write_all(kind, data)
    forget_hidden()


def current_logo() -> str:
    """'gif' or 'jpg' when a custom logo is set on any ESP, else ''."""
    found = []

    def look(esp):
        for name in NAMES:
            if os.path.exists(os.path.join(esp, "EFI", "OEM", name)):
                found.append(name[-3:])

    each_esp(look)
    return found[0] if found else ""
