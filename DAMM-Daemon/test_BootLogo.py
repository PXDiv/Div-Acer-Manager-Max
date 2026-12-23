#!/usr/bin/env python3
# Tests for BootLogo.py against fake EFI system partitions (temp folders). No root needed: python3 test_BootLogo.py
import os
import tempfile
import unittest
from unittest import mock

import BootLogo

GIF = b"GIF89a" + (100).to_bytes(2, "little") + (50).to_bytes(2, "little") + b"rest"


def jpeg(components, width=640, height=360):
    # SOI, an APP0 segment, then SOF0: precision, height, width, components
    return (b"\xff\xd8\xff\xe0\x00\x04\x00\x00\xff\xc0\x00\x11\x08"
            + height.to_bytes(2, "big") + width.to_bytes(2, "big") + bytes([components]))


class EspDevicesTest(unittest.TestCase):
    def test_only_internal_fat_esps(self):
        esp = BootLogo.ESP_TYPE
        out = "\n".join([
            "/dev/nvme0n1   0 0 ",  # whole disk: no partition type, no filesystem
            f"/dev/nvme0n1p1 {esp} 0 0 vfat",
            f"/dev/nvme0n1p2 {esp} 0 0 ",  # reserved partition with the ESP type
            "/dev/nvme0n1p3 ebd0a0a2-b9e5-4433-87c0-68b6b72699c7 0 0 ntfs",
            f"/dev/sda1 {esp} 1 1 vfat",  # USB stick
        ]) + "\n"
        with mock.patch.object(BootLogo.subprocess, "run", return_value=mock.Mock(stdout=out)):
            self.assertEqual(BootLogo.esp_devices(), ["/dev/nvme0n1p1"])


class BootLogoTest(unittest.TestCase):
    def setUp(self):
        self.esps = [tempfile.mkdtemp(), tempfile.mkdtemp()]
        patches = [
            mock.patch.object(BootLogo, "esp_devices", return_value=["/dev/a", "/dev/b"]),
            mock.patch.object(BootLogo, "mount_point", side_effect=lambda dev: self.esps[dev == "/dev/b"]),
            mock.patch.object(BootLogo, "panel_size", return_value=(1920, 1200)),
            mock.patch.object(BootLogo, "HIDDEN_DIR", os.path.join(tempfile.mkdtemp(), "bootlogo")),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def files(self, esp):
        oem = os.path.join(esp, "EFI", "OEM")
        return sorted(os.listdir(oem)) if os.path.isdir(oem) else []

    def set(self, data, name="logo.gif"):
        with mock.patch.object(BootLogo, "read_as_user", return_value=data):
            BootLogo.set_logo(f"/home/u/{name}", 1000)

    def test_image_info(self):
        self.assertEqual(BootLogo.image_info(GIF), ("gif", 100, 50))
        self.assertEqual(BootLogo.image_info(jpeg(3)), ("jpg", 640, 360))
        self.assertIsNone(BootLogo.image_info(jpeg(4)), "CMYK is 32-bit")
        self.assertIsNone(BootLogo.image_info(b"\x89PNG...."))
        self.assertIsNone(BootLogo.image_info(b"\xff\xd8\xff"), "no frame header")

    def test_apply_replace_restore(self):
        self.set(GIF)
        for esp in self.esps:
            self.assertEqual(self.files(esp), ["AcerLogo.gif"])
        self.set(jpeg(3), "logo.jpeg")
        for esp in self.esps:
            self.assertEqual(self.files(esp), ["AcerLogo.jpg"])
        self.assertEqual(BootLogo.current_logo(), "jpg")
        BootLogo.restore_logo()
        for esp in self.esps:
            self.assertEqual(self.files(esp), [])
        self.assertEqual(BootLogo.current_logo(), "")

    def test_refusals(self):
        with self.assertRaisesRegex(ValueError, "Only JPEG or GIF"):
            self.set(GIF, "logo.png")
        with self.assertRaisesRegex(ValueError, "limit is 768x480"):
            self.set(jpeg(3, width=800))
        self.assertEqual(self.files(self.esps[0]), [])

    def test_low_space_keeps_old_logo(self):
        self.set(GIF)
        full = mock.Mock(f_bavail=1, f_frsize=4096)
        with mock.patch.object(BootLogo.os, "statvfs", return_value=full):
            with self.assertRaisesRegex(ValueError, "not enough free space"):
                self.set(jpeg(3), "logo.jpg")
        self.assertEqual(self.files(self.esps[0]), ["AcerLogo.gif"])

    def test_hide_and_show(self):
        with self.assertRaisesRegex(ValueError, "Choose an image first"):
            BootLogo.show_logo()
        self.set(GIF)
        BootLogo.hide_logo()
        BootLogo.hide_logo()  # already hidden: must not lose the image
        self.assertEqual((BootLogo.current_logo(), BootLogo.hidden_logo()), ("", "gif"))
        BootLogo.show_logo()
        self.assertEqual((BootLogo.current_logo(), BootLogo.hidden_logo()), ("gif", ""))
        for esp in self.esps:
            with open(os.path.join(esp, "EFI", "OEM", "AcerLogo.gif"), "rb") as f:
                self.assertEqual(f.read(), GIF)

    def test_new_or_default_logo_forgets_the_hidden_one(self):
        for action in (lambda: self.set(jpeg(3), "logo.jpg"), BootLogo.restore_logo):
            self.set(GIF)
            BootLogo.hide_logo()
            action()
            self.assertEqual(BootLogo.hidden_logo(), "")

    def test_no_esp(self):
        with mock.patch.object(BootLogo, "esp_devices", return_value=[]):
            with self.assertRaisesRegex(ValueError, "No EFI system partition"):
                BootLogo.restore_logo()


if __name__ == "__main__":
    unittest.main()
