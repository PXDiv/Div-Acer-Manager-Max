#!/usr/bin/env python3
# Restores the thermal profile that was active before the last shutdown.
#
# linuwu_sense already does it when it loads, but only on its own profile handler. On machines with a second one
# (amd-pmf on recent AMD laptops) the kernel then reports the profile as "custom", and power-profiles-daemon
# overwrites it with its own saved profile. That one is less precise: it has no equivalent for "balanced-performance"
# and does not tell "quiet" from "low-power". So put the driver's saved profile back once, after
# power-profiles-daemon has started, and on every handler.

import logging
import os
import struct
from threading import Timer
from typing import Optional

log = logging.getLogger("DAMXDaemon")

STATE_FILE = "/etc/predator_state"  # written by linuwu_sense when it is unloaded
DONE_FILE = "/run/damx-profile-restored"  # in /run, so once per boot
DELAY = 3  # seconds, for power-profiles-daemon to apply its own profile first

# struct power_states: {cpu fan, gpu fan, thermal profile} on battery, then on AC
STATE_FORMAT = "=6i"
PROFILES = {
    0x00: "quiet",
    0x01: "balanced",
    0x04: "balanced-performance",
    0x05: "performance",
    0x06: "low-power",
}


def saved_profile(on_ac: bool) -> Optional[str]:
    """The profile linuwu_sense saved for this power source, else None."""
    try:
        with open(STATE_FILE, "rb") as f:
            values = struct.unpack(STATE_FORMAT, f.read())
    except (OSError, struct.error):
        return None
    return PROFILES.get(values[5 if on_ac else 2])


def restore(manager, on_ac: Optional[bool]) -> None:
    if on_ac is None or os.path.exists(DONE_FILE):
        return
    try:
        open(DONE_FILE, "w").close()
    except OSError as e:
        # Without the marker, a later daemon restart would undo the user's choice
        log.warning(f"Not restoring the thermal profile: {e}")
        return

    profile = saved_profile(on_ac)
    current = manager.get_thermal_profile()
    if profile is None or profile == current:
        return
    if manager.set_thermal_profile(profile):
        log.info(f"Restored thermal profile {profile} (was {current})")


def schedule(manager, is_ac_connected) -> None:
    """Restores the profile shortly after startup, without delaying the daemon."""
    if "thermal_profile" not in manager.available_features:
        return
    timer = Timer(DELAY, lambda: restore(manager, is_ac_connected()))
    timer.daemon = True
    timer.start()
