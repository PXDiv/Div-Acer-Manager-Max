#!/usr/bin/env python3
# Keeps every platform profile handler on the profile of the Acer one.
#
# The mode key and linuwu_sense's AC/battery handling change the profile of the acer-wmi handler only. With a second
# handler (amd-pmf on recent AMD laptops) the kernel then reports "custom" in /sys/firmware/acpi/platform_profile, and
# neither the GUI nor power-profiles-daemon can tell which profile is active. Writing the Acer profile there applies
# it to all handlers.

import glob
import logging
import os
import select
import time
from threading import Thread
from typing import Optional

log = logging.getLogger("DAMXDaemon")

PROFILE_PATH = "/sys/firmware/acpi/platform_profile"
HANDLERS = "/sys/class/platform-profile/*"  # since Linux 6.14; before that there is only one handler
RECHECK = 10  # seconds; AC/battery changes made by the driver send no notification


def acer_profile() -> Optional[str]:
    for handler in glob.glob(HANDLERS):
        try:
            with open(os.path.join(handler, "name")) as f:
                if f.read().strip() != "acer-wmi":
                    continue
            with open(os.path.join(handler, "profile")) as f:
                return f.read().strip()
        except OSError:
            continue
    return None


def sync(manager, current: str) -> None:
    if current != "custom":
        return
    profile = acer_profile()
    if profile and profile != "custom" and manager.set_thermal_profile(profile):
        log.info(f"Thermal profile is now {profile}")


def watch(manager) -> None:
    while True:
        try:
            with open(PROFILE_PATH) as f:
                poller = select.poll()
                poller.register(f, select.POLLPRI | select.POLLERR)
                while True:
                    f.seek(0)
                    sync(manager, f.read().strip())
                    poller.poll(RECHECK * 1000)
        except OSError as e:
            # The driver is being reloaded
            log.debug(f"Cannot watch {PROFILE_PATH}: {e}")
        time.sleep(RECHECK)


def start(manager) -> None:
    if "thermal_profile" in manager.available_features:
        Thread(target=watch, args=(manager,), daemon=True).start()
