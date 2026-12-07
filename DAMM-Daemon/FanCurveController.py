#!/usr/bin/env python3
# DAMX Fan Curve Controller - Drives the CPU/GPU fans from user defined temperature curves

import os
import glob
import math
import time
import logging
import threading
import subprocess
import configparser
from threading import Timer
from typing import Dict, List, Optional, Tuple

# Get logger from main daemon
log = logging.getLogger("DAMXDaemon")

CONFIG_SECTION = "FanCurve"
CHECK_INTERVAL = 1           # seconds between two curve evaluations
HYSTERESIS = 3               # degrees the temperature must drop before slowing a fan down
TEMP_SMOOTHING_SECONDS = 4   # short temperature spikes are averaged out over about this time
RAMP_UP_PER_SECOND = 4       # the fan speed changes gradually instead of jumping
RAMP_DOWN_PER_SECOND = 2
RAMP_UP_HOT_PER_SECOND = 10  # from SAFETY_TEMP on the fans still ramp, but much faster
LEAVE_AUTO_SECONDS = 5       # a fan leaves Auto only if the curve keeps asking for it, not on a short spike
RETURN_AUTO_SECONDS = 30     # and it stays at the lowest speed for a while before going back to Auto
GPU_TEMP_CACHE_SECONDS = 5   # nvidia-smi is expensive, do not run it on every cycle
MIN_POINTS = 2
MAX_POINTS = 8
MIN_TEMP = 20
MAX_TEMP = 100
SAFETY_TEMP = 90             # at this temperature a curve must ask for at least SAFETY_MIN_PERCENT
SAFETY_MIN_PERCENT = 70
PAUSED_PROFILES = ("quiet", "low-power")  # the driver forces automatic fans in these profiles

# A percentage of 0 means "Auto" for that fan, the same convention as manual mode
DEFAULT_CPU_CURVE = [[50, 0], [60, 35], [70, 50], [80, 70], [90, 100]]
DEFAULT_GPU_CURVE = [[50, 0], [60, 35], [70, 50], [80, 70], [87, 100]]


def interpolate(points: List[List[int]], temp: float) -> int:
    """Fan percentage for a temperature, linear between the two neighbouring points (Auto has no speed to
    start from, so it is kept until the next point)"""
    if temp <= points[0][0]:
        return points[0][1]
    if temp >= points[-1][0]:
        return points[-1][1]

    for (t1, p1), (t2, p2) in zip(points, points[1:]):
        if t1 <= temp <= t2:
            if p1 == 0 and temp < t2:
                return 0
            return round(p1 + (p2 - p1) * (temp - t1) / (t2 - t1))

    return points[-1][1]


def validate_curve(points, label: str) -> Optional[str]:
    """Return None if the curve is valid, otherwise a short error message"""
    if not isinstance(points, list) or not (MIN_POINTS <= len(points) <= MAX_POINTS):
        return f"{label} curve must have between {MIN_POINTS} and {MAX_POINTS} points"

    for point in points:
        if (not isinstance(point, list) or len(point) != 2 or
                any(isinstance(v, bool) or not isinstance(v, int) for v in point)):
            return f"{label} curve points must be [temperature, percent] integer pairs"
        if not (MIN_TEMP <= point[0] <= MAX_TEMP):
            return f"{label} curve temperatures must be between {MIN_TEMP} and {MAX_TEMP} °C"
        if not (0 <= point[1] <= 100):
            return f"{label} curve percentages must be between 0 and 100"

    for previous, current in zip(points, points[1:]):
        if current[0] <= previous[0]:
            return f"{label} curve: temperatures must increase from point to point"
        if current[1] < previous[1]:
            return f"{label} curve: fan speed must not decrease as the temperature rises"

    if interpolate(points, SAFETY_TEMP) < SAFETY_MIN_PERCENT:
        return f"{label} curve: at {SAFETY_TEMP} °C the fan must be at least {SAFETY_MIN_PERCENT}%"

    return None


def smooth_temperature(state: Dict, temp: float, elapsed: float) -> float:
    """Exponential average, so a one-second spike does not move the fans (not when already very hot)"""
    previous = state.get("temp")
    if previous is None or temp >= SAFETY_TEMP:
        state["temp"] = temp
    else:
        weight = 1 - math.exp(-elapsed / TEMP_SMOOTHING_SECONDS)
        state["temp"] = previous + (temp - previous) * weight
    return state["temp"]


def apply_hysteresis(state: Dict, target: int, temp: float) -> int:
    """Speed up at once, slow down only after the temperature dropped HYSTERESIS degrees"""
    current = state.get("target")

    if current is None or target > current:
        state["target"] = target
        state["trigger_temp"] = temp
    elif target < current and temp <= state["trigger_temp"] - HYSTERESIS:
        state["target"] = target
        state["trigger_temp"] = temp

    return state["target"]


def lowest_speed(points: List[List[int]]) -> int:
    """Lowest fixed speed of a curve, below it the fan goes to Auto"""
    return min((p for _, p in points if p > 0), default=0)


def hold_auto(state: Dict, target: int, elapsed: float, hot: bool, lowest: int) -> float:
    """Do not switch between Auto and a fixed speed until the curve has asked for it for a while"""
    output = state.get("output") or 0

    if (target == 0) == (output == 0) or (hot and target > 0):
        state["wait"] = 0
        return target

    state["wait"] = state.get("wait", 0) + elapsed
    if output == 0:
        return target if state["wait"] > LEAVE_AUTO_SECONDS else 0
    return target if state["wait"] > RETURN_AUTO_SECONDS else min(output, lowest)


def ramp(state: Dict, target: float, elapsed: float, hot: bool, lowest: int) -> int:
    """Move the written speed towards the target a few percent per second (Auto comes after the lowest speed)"""
    output = state.get("output") or 0

    if output == 0:
        # Coming from Auto: the firmware speed is unknown, start low (or at the target if very hot)
        output = target if hot else min(target, lowest)
    elif target > output:
        step = RAMP_UP_HOT_PER_SECOND if hot else RAMP_UP_PER_SECOND
        output = min(target, output + step * elapsed)
    else:
        output = max(target or lowest, output - RAMP_DOWN_PER_SECOND * elapsed)
        if target == 0 and output <= lowest:
            output = 0

    state["output"] = output
    return round(output)


def curve_to_text(points: List[List[int]]) -> str:
    return ",".join(f"{t}:{p}" for t, p in points)


def text_to_curve(text: str) -> List[List[int]]:
    return [[int(t), int(p)] for t, p in (pair.split(":") for pair in text.split(","))]


def _read_temperature(path: Optional[str]) -> Optional[float]:
    """Read a millidegree sysfs temperature, None if unreadable or not plausible"""
    if not path:
        return None
    try:
        with open(path, 'r') as f:
            temp = int(f.read().strip()) / 1000.0
    except Exception:
        return None
    return temp if 0 < temp < 150 else None


def _hwmon_dirs(name: str) -> List[str]:
    dirs = []
    for hwmon_dir in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        try:
            with open(os.path.join(hwmon_dir, "name"), 'r') as f:
                if f.read().strip() == name:
                    dirs.append(hwmon_dir)
        except Exception:
            continue
    return dirs


def _find_labeled_temp(name: str, labels: Tuple[str, ...]) -> Optional[str]:
    for hwmon_dir in _hwmon_dirs(name):
        for label_file in sorted(glob.glob(os.path.join(hwmon_dir, "temp*_label"))):
            try:
                with open(label_file, 'r') as f:
                    label = f.read().strip()
            except Exception:
                continue
            if label in labels or (label.startswith("Package id") and "Package id" in labels):
                input_file = label_file.replace("_label", "_input")
                if os.path.exists(input_file):
                    return input_file
        temp1 = os.path.join(hwmon_dir, "temp1_input")
        if os.path.exists(temp1):
            return temp1
    return None


def find_cpu_temp_path() -> Optional[str]:
    """Same sensor order as the GUI dashboard, so the curve follows the temperature the user sees"""
    for name, labels in (("coretemp", ("Package id",)),
                         ("k10temp", ("Tctl", "Tdie")),
                         ("zenpower", ("Tctl", "Tdie"))):
        path = _find_labeled_temp(name, labels)
        if path:
            return path

    # Last resort: the CPU sensor reported by the Acer EC
    for hwmon_dir in _hwmon_dirs("acer"):
        path = os.path.join(hwmon_dir, "temp1_input")
        if os.path.exists(path):
            return path

    return None


class FanCurveController:
    """Applies the saved fan curves every few seconds, independently of the GUI"""

    def __init__(self, manager, config_path: str):
        self.manager = manager
        self.config_path = config_path
        self.lock = threading.Lock()
        self.timer = None
        self.running = False

        self.enabled = False
        self.cpu_curve = [list(p) for p in DEFAULT_CPU_CURVE]
        self.gpu_curve = [list(p) for p in DEFAULT_GPU_CURVE]

        self.paused = None
        self.force_write = True
        self.last_tick = None
        self.fans = {"cpu": {}, "gpu": {}}
        self.status = {"cpu": self._fan_status(None, "none", 0), "gpu": self._fan_status(None, "none", 0)}
        self.cpu_temp_missing = False
        self.gpu_temp_source = None

        # Sensors are discovered once, reading them is then just a file read
        self.cpu_temp_path = find_cpu_temp_path()
        self.acer_gpu_temp_path = self._find_acer_gpu_temp_path()
        self.amd_gpu_temp_path = self._find_amd_dgpu_temp_path()
        self.nvidia_gpu_path = self._find_nvidia_gpu()
        self.nvidia_temp = None
        self.nvidia_temp_time = 0.0

        log.info(f"Fan curve CPU sensor: {self.cpu_temp_path or 'Not found'}")
        log.info(f"Fan curve GPU sensors: EC={self.acer_gpu_temp_path or 'no'}, "
                 f"amdgpu={self.amd_gpu_temp_path or 'no'}, nvidia={self.nvidia_gpu_path or 'no'}")

    @staticmethod
    def _fan_status(temp: Optional[float], source: str, applied: int) -> Dict:
        return {"temp": round(temp, 1) if temp is not None else None, "source": source, "applied": applied}

    # ----- sensors -----

    @staticmethod
    def _find_acer_gpu_temp_path() -> Optional[str]:
        for hwmon_dir in _hwmon_dirs("acer"):
            path = os.path.join(hwmon_dir, "temp2_input")
            if os.path.exists(path):
                return path
        return None

    @staticmethod
    def _find_amd_dgpu_temp_path() -> Optional[str]:
        """Dedicated AMD GPU only (boot_vga == 0), an APU is covered by the CPU sensor"""
        for hwmon_dir in _hwmon_dirs("amdgpu"):
            try:
                with open(os.path.join(hwmon_dir, "device", "boot_vga"), 'r') as f:
                    if f.read().strip() != "0":
                        continue
            except Exception:
                continue
            path = os.path.join(hwmon_dir, "temp1_input")
            if os.path.exists(path):
                return path
        return None

    @staticmethod
    def _find_nvidia_gpu() -> Optional[str]:
        for device in sorted(glob.glob("/sys/bus/pci/devices/*")):
            try:
                with open(os.path.join(device, "vendor"), 'r') as f:
                    vendor = f.read().strip()
                with open(os.path.join(device, "class"), 'r') as f:
                    device_class = f.read().strip()
            except Exception:
                continue
            if vendor == "0x10de" and device_class.startswith("0x03"):
                return device
        return None

    def _read_nvidia_temp(self) -> Optional[float]:
        # nvidia-smi wakes a suspended GPU up, so only ask when it is already running
        try:
            with open(os.path.join(self.nvidia_gpu_path, "power", "runtime_status"), 'r') as f:
                if f.read().strip() != "active":
                    return None
        except Exception:
            pass

        now = time.monotonic()
        if now - self.nvidia_temp_time < GPU_TEMP_CACHE_SECONDS:
            return self.nvidia_temp

        self.nvidia_temp_time = now
        self.nvidia_temp = None
        try:
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=2)
            if result.returncode == 0:
                temp = float(result.stdout.strip().splitlines()[0])
                self.nvidia_temp = temp if 0 < temp < 150 else None
        except Exception:
            self.nvidia_temp = None

        return self.nvidia_temp

    def _read_gpu_temp(self) -> Optional[float]:
        temp = _read_temperature(self.acer_gpu_temp_path)
        if temp is not None:
            return temp

        temp = _read_temperature(self.amd_gpu_temp_path)
        if temp is not None:
            return temp

        if self.nvidia_gpu_path:
            return self._read_nvidia_temp()

        return None

    @staticmethod
    def _read_profile() -> str:
        try:
            with open("/sys/firmware/acpi/platform_profile", 'r') as f:
                return f.read().strip()
        except Exception:
            return ""

    # ----- persistence -----

    def load(self):
        """Load the saved curves; a damaged section falls back to the defaults, disabled"""
        config = configparser.ConfigParser()
        config.read(self.config_path)
        if CONFIG_SECTION not in config:
            return

        section = config[CONFIG_SECTION]
        try:
            cpu_curve = text_to_curve(section.get("Cpu", curve_to_text(DEFAULT_CPU_CURVE)))
            gpu_curve = text_to_curve(section.get("Gpu", curve_to_text(DEFAULT_GPU_CURVE)))
            error = validate_curve(cpu_curve, "CPU") or validate_curve(gpu_curve, "GPU")
            if error:
                raise ValueError(error)
            enabled = section.get("Enabled", "False").strip().lower() == "true"
        except Exception as e:
            log.warning(f"Ignoring saved fan curve, using defaults: {e}")
            return

        with self.lock:
            self.cpu_curve = cpu_curve
            self.gpu_curve = gpu_curve
            self.enabled = enabled

        log.info(f"Loaded fan curve (enabled: {enabled})")

    def save(self):
        try:
            config = configparser.ConfigParser()
            config.read(self.config_path)
            config[CONFIG_SECTION] = {
                "Enabled": str(self.enabled),
                "Cpu": curve_to_text(self.cpu_curve),
                "Gpu": curve_to_text(self.gpu_curve),
            }
            os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
            with open(self.config_path, 'w') as f:
                config.write(f)
        except Exception as e:
            log.error(f"Failed to save fan curve to {self.config_path}: {e}")

    # ----- control loop -----

    def start(self):
        if self.enabled:
            # The driver keeps the last written speed across daemon restarts: continue from it
            self.fans = self._fans_from_current_speed()
        self.running = True
        self._check()
        log.info("Fan curve controller started")

    def stop(self):
        self.running = False
        if self.timer:
            self.timer.cancel()

    def _check(self):
        try:
            self.tick()
        except Exception as e:
            log.error(f"Fan curve update failed: {e}")

        if self.running:
            self.timer = Timer(CHECK_INTERVAL, self._check)
            self.timer.daemon = True
            self.timer.start()

    def tick(self):
        """Evaluate the curves once and write the fan speeds if they changed"""
        if not self.enabled:
            return

        # Read the sensors outside the lock, nvidia-smi can take a moment
        profile = self._read_profile()
        cpu_temp = _read_temperature(self.cpu_temp_path)
        gpu_temp = self._read_gpu_temp()

        with self.lock:
            if not self.enabled or not self.running:
                return

            now = time.monotonic()
            elapsed = CHECK_INTERVAL if self.last_tick is None else min(now - self.last_tick, 10)
            self.last_tick = now

            if profile in PAUSED_PROFILES:
                if self.paused is None:
                    log.info(f"Fan curve paused, the '{profile}' profile keeps the fans on Auto")
                    # The profile may have changed while the last speed was being written
                    self.manager.set_fan_speed(0, 0)
                self.paused = "profile"
                self.force_write = True
                # The firmware drives the fans meanwhile, restart from Auto when resuming
                for fan in self.fans.values():
                    fan["output"] = 0
                    fan["wait"] = 0
                return

            if self.paused:
                log.info("Fan curve resumed")
                self.paused = None

            if cpu_temp is None:
                # Nothing reliable to follow: give both fans back to the firmware
                if not self.cpu_temp_missing:
                    log.warning("CPU temperature unavailable, fans set to Auto until it is back")
                self.cpu_temp_missing = True
                self.fans = {"cpu": {}, "gpu": {}}
                cpu_speed, gpu_speed = 0, 0
                self.status = {"cpu": self._fan_status(None, "none", 0),
                               "gpu": self._fan_status(None, "none", 0)}
            else:
                if self.cpu_temp_missing:
                    log.info("CPU temperature is back, fan curve active again")
                self.cpu_temp_missing = False

                gpu_source = "gpu"
                if gpu_temp is None:
                    gpu_temp, gpu_source = cpu_temp, "cpu"
                if gpu_source != self.gpu_temp_source:
                    log.info(f"GPU fan curve follows the {gpu_source.upper()} temperature")
                    self.gpu_temp_source = gpu_source

                cpu_temp_raw, gpu_temp_raw = cpu_temp, gpu_temp
                cpu_temp = smooth_temperature(self.fans["cpu"], cpu_temp, elapsed)
                gpu_temp = smooth_temperature(self.fans["gpu"], gpu_temp, elapsed)

                cpu_target = apply_hysteresis(self.fans["cpu"], interpolate(self.cpu_curve, cpu_temp), cpu_temp)
                gpu_target = apply_hysteresis(self.fans["gpu"], interpolate(self.gpu_curve, gpu_temp), gpu_temp)

                # Very hot: the fans speed up faster, cooling comes first
                cpu_hot, gpu_hot = cpu_temp_raw >= SAFETY_TEMP, gpu_temp_raw >= SAFETY_TEMP
                cpu_lowest, gpu_lowest = lowest_speed(self.cpu_curve), lowest_speed(self.gpu_curve)
                cpu_target = hold_auto(self.fans["cpu"], cpu_target, elapsed, cpu_hot, cpu_lowest)
                gpu_target = hold_auto(self.fans["gpu"], gpu_target, elapsed, gpu_hot, gpu_lowest)
                cpu_speed = ramp(self.fans["cpu"], cpu_target, elapsed, cpu_hot, cpu_lowest)
                gpu_speed = ramp(self.fans["gpu"], gpu_target, elapsed, gpu_hot, gpu_lowest)
                self.status = {"cpu": self._fan_status(cpu_temp, "cpu", cpu_speed),
                               "gpu": self._fan_status(gpu_temp, gpu_source, gpu_speed)}

            # Compare with the driver, it changes the speed on its own when the charger is (un)plugged
            current = self.manager.get_fan_speed()
            if self.force_write or current != (str(cpu_speed), str(gpu_speed)):
                if self.manager.set_fan_speed(cpu_speed, gpu_speed):
                    self.force_write = False

    # ----- API used by the daemon commands -----

    def get_state(self) -> Dict:
        with self.lock:
            return {
                "enabled": self.enabled,
                "cpu": self.cpu_curve,
                "gpu": self.gpu_curve,
                "defaults": {"cpu": DEFAULT_CPU_CURVE, "gpu": DEFAULT_GPU_CURVE},
                "status": {
                    "paused": self.paused if self.enabled else None,
                    "cpu": dict(self.status["cpu"]),
                    "gpu": dict(self.status["gpu"]),
                },
            }

    def set_curve(self, cpu, gpu, enabled: bool) -> Tuple[bool, Optional[str]]:
        """Validate, save and enable or disable the curves"""
        for points, label in ((cpu, "CPU"), (gpu, "GPU")):
            if points is not None:
                error = validate_curve(points, label)
                if error:
                    return False, error

        if enabled and self._read_profile() == "quiet":
            return False, "Fan curve is not available in the Quiet profile"

        with self.lock:
            was_enabled = self.enabled
            if cpu is not None:
                self.cpu_curve = [list(p) for p in cpu]
            if gpu is not None:
                self.gpu_curve = [list(p) for p in gpu]
            self.enabled = enabled
            if enabled and not was_enabled:
                self.fans = self._fans_from_current_speed()
                self.last_tick = None
            else:
                # Keep the averaged temperature and the current speed, only the new targets change
                for fan in self.fans.values():
                    fan.pop("target", None)
            self.force_write = True
            self.paused = None
            self.save()

        if enabled:
            log.info("Fan curve enabled")
            self.tick()
        elif was_enabled:
            log.info("Fan curve disabled, fans back to Auto")
            if not self.manager.set_fan_speed(0, 0):
                return False, "Failed to apply fan curve"

        return True, None

    def _fans_from_current_speed(self) -> Dict:
        """Start ramping from the speed the fans already have (manual mode), or from Auto"""
        fans = {"cpu": {}, "gpu": {}}
        try:
            for fan, value in zip(("cpu", "gpu"), self.manager.get_fan_speed()):
                fans[fan]["output"] = int(value) if value.strip().isdigit() else 0
        except Exception as e:
            log.warning(f"Could not read the current fan speed: {e}")
        return fans

    def set_fixed_speed(self, cpu: int, gpu: int) -> bool:
        """Another fan mode was chosen: once it is applied, stop following the curve (keeps the points)"""
        with self.lock:
            if not self.manager.set_fan_speed(cpu, gpu):
                return False
            if not self.enabled:
                return True
            self.enabled = False
            self.paused = None
            self.save()
        log.info("Fan curve disabled by a fan speed change")
        return True

    def shutdown(self):
        """Hand the fans back to the firmware when the daemon stops; the curve resumes on next start"""
        self.stop()
        with self.lock:
            if self.enabled and self.paused is None:
                self.manager.set_fan_speed(0, 0)
                log.info("Fan curve stopped, fans back to Auto")
