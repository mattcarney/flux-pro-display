#!/usr/bin/env python3
"""Drive the Antec Flux Pro case temperature display on Linux.

Shows CPU and GPU temperature on the case's built-in display. No third-party
Python packages: talks to libusb-1.0 and (optionally) NVIDIA's NVML directly
via ctypes.

Protocol (USB 2022:0522, interface 0, interrupt OUT endpoint 0x03):
  12-byte packet
    55 AA 01 01 06  C1 C2 C3  G1 G2 G3  SUM
  C*/G* = tens digit, units digit, tenths digit of the temperature.
  EE EE EE means "no reading" for that channel.
  SUM   = sum of the preceding 11 bytes, mod 256.
  The display only shows values while it receives a steady stream of packets.
"""

import argparse
import ctypes
import ctypes.util
import glob
import os
import signal
import sys
import time

__version__ = "0.2.1"

VID, PID = 0x2022, 0x0522
INTERFACE = 0
ENDPOINT = 0x03
HEADER = bytes([0x55, 0xAA, 0x01, 0x01, 0x06])
NO_VALUE = (0xEE, 0xEE, 0xEE)

# Tried in order for --cpu auto / --gpu auto: (hwmon chip name, sensor label)
CPU_CANDIDATES = [
    ("k10temp", "Tctl"),        # AMD Ryzen / Threadripper / EPYC
    ("zenpower", "Tdie"),       # AMD, zenpower driver
    ("coretemp", "Package id 0"),  # Intel
]
GPU_HWMON_CANDIDATES = [
    ("amdgpu", "edge"),         # AMD Radeon
    ("xe", "pkg"),              # Intel Arc (xe driver)
    ("i915", "pkg"),            # Intel Arc (i915 driver)
]

RETRY_SECONDS = 30  # how often to retry finding a sensor that is missing


def log(msg):
    print(msg, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------
# Packet encoding
# --------------------------------------------------------------------------

def encode_temp(t):
    if t is None:
        return NO_VALUE
    t = max(0.0, min(99.9, t))
    tenths_total = int(round(t * 10))
    return (tenths_total // 100, (tenths_total // 10) % 10, tenths_total % 10)


def build_packet(cpu, gpu):
    body = HEADER + bytes(encode_temp(cpu)) + bytes(encode_temp(gpu))
    return body + bytes([sum(body) & 0xFF])


# --------------------------------------------------------------------------
# Temperature sources
# --------------------------------------------------------------------------

def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def iter_hwmon_temps():
    """Yield (chip, label, input_path) for every labelled hwmon temperature."""
    for hw in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        chip = _read(os.path.join(hw, "name"))
        for lab in sorted(glob.glob(os.path.join(hw, "temp*_label"))):
            label = _read(lab)
            if chip and label:
                yield chip, label, lab[: -len("_label")] + "_input"


def _norm(label):
    # "Package id 0" and "package_id_0" both match (spaces are awkward in config files)
    return label.strip().lower().replace(" ", "_")


def find_hwmon(chip, label):
    for c, l, path in iter_hwmon_temps():
        if c == chip and _norm(l) == _norm(label):
            return path
    return None


class Sensor:
    """A temperature source that re-tries discovery when it is not available
    yet (drivers can load after the service starts)."""

    name = "?"

    def __init__(self):
        self._next_try = 0.0
        self._ready = False

    def _setup(self):  # -> bool
        raise NotImplementedError

    def _read(self):  # -> float | None
        raise NotImplementedError

    def read(self):
        if not self._ready:
            now = time.monotonic()
            if now < self._next_try:
                return None
            self._next_try = now + RETRY_SECONDS
            self._ready = self._setup()
            if self._ready:
                log(f"using sensor: {self.name}")
            else:
                return None
        value = self._read()
        if value is None:
            self._ready = False
        return value


class HwmonSensor(Sensor):
    def __init__(self, candidates):
        super().__init__()
        self.candidates = candidates
        self.path = None

    def _setup(self):
        for chip, label in self.candidates:
            path = find_hwmon(chip, label)
            if path:
                self.path, self.name = path, f"{chip}/{label}"
                return True
        return False

    def _read(self):
        v = _read(self.path)
        try:
            return int(v) / 1000.0
        except (TypeError, ValueError):
            return None


class NvmlSensor(Sensor):
    NVML_TEMPERATURE_GPU = 0

    def __init__(self, index=0):
        super().__init__()
        self.index = index
        self.lib = None
        self.dev = None
        self.name = f"nvidia:{index}"

    def _setup(self):
        try:
            if self.lib is None:
                lib = ctypes.CDLL("libnvidia-ml.so.1")
                lib.nvmlDeviceGetHandleByIndex_v2.argtypes = [ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)]
                lib.nvmlDeviceGetTemperature.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
                if lib.nvmlInit_v2() != 0:
                    return False
                self.lib = lib
            h = ctypes.c_void_p()
            if self.lib.nvmlDeviceGetHandleByIndex_v2(self.index, ctypes.byref(h)) != 0:
                return False
            self.dev = h
            return True
        except OSError:
            return False

    def _read(self):
        t = ctypes.c_uint()
        if self.lib.nvmlDeviceGetTemperature(self.dev, self.NVML_TEMPERATURE_GPU, ctypes.byref(t)) != 0:
            return None
        return float(t.value)


class FirstAvailable(Sensor):
    """Picks the first of several sensors that works (for 'auto')."""

    def __init__(self, sensors):
        super().__init__()
        self.sensors = sensors
        self.active = None

    def _setup(self):
        for s in self.sensors:
            if s._setup():
                self.active, self.name = s, s.name
                return True
        return False

    def _read(self):
        return self.active._read()


def parse_hwmon_spec(spec):
    chip, sep, label = spec.partition(":")
    if not sep or not label:
        raise SystemExit(f"sensor must be CHIP:LABEL, got {spec!r} (see --list-sensors)")
    return [(chip, label)]


def make_cpu_sensor(spec):
    if spec == "none":
        return None
    if spec == "auto":
        return HwmonSensor(CPU_CANDIDATES)
    return HwmonSensor(parse_hwmon_spec(spec))


def make_gpu_sensor(spec):
    if spec == "none":
        return None
    if spec == "auto":
        return FirstAvailable([NvmlSensor(0), HwmonSensor(GPU_HWMON_CANDIDATES)])
    if spec == "nvidia" or spec.startswith("nvidia:"):
        return NvmlSensor(int(spec.split(":", 1)[1]) if ":" in spec else 0)
    return HwmonSensor(parse_hwmon_spec(spec))


def list_sensors():
    print("hwmon temperature sensors (use as CHIP:LABEL):")
    for chip, label, path in iter_hwmon_temps():
        v = _read(path)
        val = f"{int(v) / 1000:.1f} °C" if v and v.lstrip("-").isdigit() else "n/a"
        print(f"  {chip + ':' + label:<28} {val}")
    n = NvmlSensor(0)
    if n._setup():
        count = ctypes.c_uint()
        n.lib.nvmlDeviceGetCount_v2(ctypes.byref(count))
        for i in range(count.value):
            s = NvmlSensor(i)
            s.lib = n.lib
            if s._setup():
                print(f"  {'nvidia:' + str(i):<28} {s._read():.1f} °C")
    else:
        print("  (no NVIDIA GPU / NVML not available)")
    print("\nauto picks CPU from:", ", ".join(f"{c}:{l}" for c, l in CPU_CANDIDATES))
    print("auto picks GPU from: nvidia:0,", ", ".join(f"{c}:{l}" for c, l in GPU_HWMON_CANDIDATES))


# --------------------------------------------------------------------------
# USB via libusb-1.0
# --------------------------------------------------------------------------

class Display:
    def __init__(self):
        name = ctypes.util.find_library("usb-1.0") or "libusb-1.0.so.0"
        self.lib = lib = ctypes.CDLL(name)
        lib.libusb_init.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
        lib.libusb_open_device_with_vid_pid.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint16]
        lib.libusb_open_device_with_vid_pid.restype = ctypes.c_void_p
        lib.libusb_set_auto_detach_kernel_driver.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.libusb_claim_interface.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.libusb_release_interface.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.libusb_close.argtypes = [ctypes.c_void_p]
        lib.libusb_interrupt_transfer.argtypes = [
            ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_char_p, ctypes.c_int,
            ctypes.POINTER(ctypes.c_int), ctypes.c_uint]
        lib.libusb_error_name.restype = ctypes.c_char_p
        self.ctx = ctypes.c_void_p()
        if lib.libusb_init(ctypes.byref(self.ctx)) != 0:
            raise RuntimeError("libusb_init failed")
        self.handle = None

    def err(self, rc):
        return self.lib.libusb_error_name(rc).decode()

    def open(self):
        h = self.lib.libusb_open_device_with_vid_pid(self.ctx, VID, PID)
        if not h:
            return False
        self.lib.libusb_set_auto_detach_kernel_driver(h, 1)
        rc = self.lib.libusb_claim_interface(h, INTERFACE)
        if rc != 0:
            log(f"claim_interface failed: {self.err(rc)} (is another instance running?)")
            self.lib.libusb_close(h)
            return False
        self.handle = h
        log("display connected")
        return True

    def close(self):
        if self.handle:
            self.lib.libusb_release_interface(self.handle, INTERFACE)
            self.lib.libusb_close(self.handle)
            self.handle = None

    def send(self, packet):
        if not self.handle and not self.open():
            return False
        sent = ctypes.c_int()
        rc = self.lib.libusb_interrupt_transfer(
            self.handle, ENDPOINT, packet, len(packet), ctypes.byref(sent), 1000)
        if rc != 0:
            log(f"write failed: {self.err(rc)}; will reconnect")
            self.close()
            return False
        return True


# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(
        prog="flux-pro-display", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cpu", default="auto",
                    help="auto | none | CHIP:LABEL, e.g. k10temp:Tctl (default auto)")
    ap.add_argument("--gpu", default="auto",
                    help="auto | none | nvidia[:N] | CHIP:LABEL, e.g. amdgpu:edge (default auto)")
    ap.add_argument("--interval", type=float, default=1.0, help="seconds between updates (default 1)")
    ap.add_argument("--list-sensors", action="store_true", help="show available sensors and exit")
    ap.add_argument("--test", nargs=2, type=float, metavar=("CPU", "GPU"),
                    help="show fixed values for 5 seconds (e.g. --test 12.3 45.6), then exit")
    ap.add_argument("-v", "--verbose", action="store_true", help="print each reading")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = ap.parse_args()

    if args.list_sensors:
        list_sensors()
        return 0

    disp = Display()

    if args.test:
        # The display ignores a lone packet; it needs a steady stream.
        pkt = build_packet(*args.test)
        ok = True
        for _ in range(10):
            ok = disp.send(pkt) and ok
            time.sleep(0.5)
        log(("sent " if ok else "FAILED ") + pkt.hex(" ") + " for 5s")
        return 0 if ok else 1

    cpu_sensor = make_cpu_sensor(args.cpu)
    gpu_sensor = make_gpu_sensor(args.gpu)

    running = True

    def stop(*_):
        nonlocal running
        running = False
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    warned = False
    while running:
        cpu = cpu_sensor.read() if cpu_sensor else None
        gpu = gpu_sensor.read() if gpu_sensor else None
        ok = disp.send(build_packet(cpu, gpu))
        if args.verbose:
            log(f"cpu={cpu} gpu={gpu} {'ok' if ok else 'no device'}")
        if not ok and not warned:
            log("display not available (unplugged or no permission); retrying")
            warned = True
        elif ok:
            warned = False
        # sleep in small steps so SIGTERM is handled promptly
        end = time.monotonic() + args.interval
        while running and time.monotonic() < end:
            time.sleep(max(0.0, min(0.2, end - time.monotonic())))

    disp.send(build_packet(None, None))  # blank the display on exit
    disp.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
