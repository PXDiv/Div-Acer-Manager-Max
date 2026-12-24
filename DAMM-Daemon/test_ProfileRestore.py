#!/usr/bin/env python3
# Tests for ProfileRestore.py. No root needed: python3 test_ProfileRestore.py
import os
import struct
import tempfile
import unittest
from unittest import mock

import ProfileRestore


class ProfileRestoreTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        self.state = os.path.join(folder, "state")
        for name, path in (("STATE_FILE", self.state), ("DONE_FILE", os.path.join(folder, "done"))):
            p = mock.patch.object(ProfileRestore, name, path)
            p.start()
            self.addCleanup(p.stop)
        self.manager = mock.Mock()

    def save(self, battery, ac):
        with open(self.state, "wb") as f:
            f.write(struct.pack("=6i", 0, 0, battery, 0, 0, ac))

    def restored(self, current, on_ac=True):
        self.manager.reset_mock()
        self.manager.get_thermal_profile.return_value = current
        ProfileRestore.restore(self.manager, on_ac)
        return [c.args[0] for c in self.manager.set_thermal_profile.call_args_list]

    def test_restores_once_per_boot(self):
        self.save(battery=1, ac=0)
        self.assertEqual(self.restored("low-power"), ["quiet"])
        self.assertEqual(self.restored("performance"), [], "second daemon start in the same boot")

    def test_performance_is_not_turbo(self):
        self.save(battery=1, ac=4)
        self.assertEqual(self.restored("performance"), ["balanced-performance"])

    def test_battery_uses_its_own_profile(self):
        self.save(battery=6, ac=5)
        self.assertEqual(self.restored("balanced", on_ac=False), ["low-power"])

    def test_nothing_to_do(self):
        self.save(battery=1, ac=1)
        self.assertEqual(self.restored("balanced"), [])

    def test_missing_short_or_unknown_state(self):
        self.assertIsNone(ProfileRestore.saved_profile(True))
        with open(self.state, "wb") as f:
            f.write(b"\0" * 8)
        self.assertIsNone(ProfileRestore.saved_profile(True))
        self.save(battery=1, ac=99)
        self.assertIsNone(ProfileRestore.saved_profile(True))


if __name__ == "__main__":
    unittest.main()
