#!/usr/bin/env python3
# Tests for ProfileSync.py. No root needed: python3 test_ProfileSync.py
import os
import tempfile
import unittest
from unittest import mock

import ProfileSync


class ProfileSyncTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        p = mock.patch.object(ProfileSync, "HANDLERS", os.path.join(self.folder, "*"))
        p.start()
        self.addCleanup(p.stop)
        self.manager = mock.Mock()

    def handler(self, name, profile):
        path = os.path.join(self.folder, name)
        os.makedirs(path)
        for file, value in (("name", name), ("profile", profile)):
            with open(os.path.join(path, file), "w") as f:
                f.write(value + "\n")

    def test_custom_becomes_the_acer_profile(self):
        self.handler("amd-pmf", "balanced")
        self.handler("acer-wmi", "quiet")
        ProfileSync.sync(self.manager, "custom")
        self.manager.set_thermal_profile.assert_called_once_with("quiet")

    def test_agreed_profile_is_left_alone(self):
        self.handler("acer-wmi", "quiet")
        ProfileSync.sync(self.manager, "quiet")
        self.manager.set_thermal_profile.assert_not_called()

    def test_no_acer_handler(self):
        self.handler("amd-pmf", "balanced")
        ProfileSync.sync(self.manager, "custom")
        self.manager.set_thermal_profile.assert_not_called()


if __name__ == "__main__":
    unittest.main()
