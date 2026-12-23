"""Linux GPIO and serial I/O for the single CraftBot 2 station."""
import os
import re
import select
import shutil
import struct
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

PORT = "/dev/ttyACM0"
PINS = (27, 17)  # presence, motion
SETTLE = 0.20
START = time.monotonic()


def log(*args):
    print("%7.2fs" % (time.monotonic() - START), *args, flush=True)


def inputs():
    import fcntl
    model = Path("/proc/device-tree/model").read_bytes().rstrip(b"\0").decode()
    log(model)
    if not model.startswith("Raspberry Pi 3 Model B "):
        raise RuntimeError("Unexpected board for this test.")
    if shutil.which("pinctrl"):
        pin = subprocess.check_output(["pinctrl", "get", "27,17"], text=True)
        log(pin.strip())
        if len(pin.splitlines()) != 2 or any("ip" not in line.split() and "input" not in line.split() for line in pin.splitlines()):
            raise RuntimeError("Expected two GPIO inputs.")
    # Linux gpio.h, v2 API. Two inputs with pull-ups, sampled without edge events.
    with open("/dev/gpiochip0", "rb", buffering=0) as chip:
        info = bytearray(68)
        fcntl.ioctl(chip, 0x8044B401, info)
        _, label, lines = struct.unpack("=32s32sI", info)
        if b"bcm2835" not in label or lines <= max(PINS):
            raise RuntimeError("Unexpected GPIO chip.")
        for pin in PINS:
            line = bytearray(256)
            struct.pack_into("=I", line, 64, pin)
            fcntl.ioctl(chip, 0xC100B405, line)
            if struct.unpack_from("=Q", line, 72)[0] & (1 | 8):
                raise RuntimeError("GPIO%d busy or configured as output." % pin)
        req = bytearray(592)
        struct.pack_into("=2I", req, 0, *PINS)
        struct.pack_into("=32s", req, 256, b"cb2-watchdog")
        struct.pack_into("=Q", req, 288, 4 | 256)
        struct.pack_into("=I", req, 560, 2)
        fcntl.ioctl(chip, 0xC250B407, req)
        return struct.unpack_from("=i", req, 588)[0]


def sample(fd):
    import fcntl
    levels = bytearray(struct.pack("=QQ", 0, 3))
    fcntl.ioctl(fd, 0xC010B40E, levels)
    bits = struct.unpack_from("=Q", levels)[0]
    return bool(bits & 1), bool(bits & 2)


@contextmanager
def printer(expected=None):
    import fcntl
    import termios as t
    import tty
    devices = list(Path("/dev").glob("ttyACM*")) + list(Path("/dev").glob("ttyUSB*"))
    if devices != [Path(PORT)]:
        raise RuntimeError("Expected just ttyACM0. Found %s." % [p.name for p in devices])
    if expected and identity() != expected:
        raise RuntimeError("USB device identity changed. No commands sent.")
    if shutil.which("fuser"):
        check = subprocess.run(["fuser", PORT], capture_output=True)
        if check.returncode != 1 or check.stdout.strip():
            raise RuntimeError("Serial port may already be in use. Leave OctoPrint disconnected.")
    fd = os.open(PORT, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.ioctl(fd, t.TIOCEXCL)
        tty.setraw(fd, t.TCSANOW)
        attrs = t.tcgetattr(fd)
        attrs[2] = t.CS8 | t.CREAD | t.CLOCAL
        attrs[4] = attrs[5] = t.B115200
        t.tcsetattr(fd, t.TCSANOW, attrs)
        log("Exclusive", PORT, "115200. checking firmware.")
        time.sleep(2.5)
        t.tcflush(fd, t.TCIFLUSH)
        yield fd
    finally:
        os.close(fd)
        log("Serial port closed.")


def identity():
    usb = Path("/sys/class/tty/ttyACM0/device").resolve()
    for path in [usb, *usb.parents]:
        if (path / "idVendor").exists():
            def attr(name):
                return (path/name).read_text().strip() if (path/name).exists() else ""
            return [attr(name) for name in ["idVendor", "idProduct", "manufacturer", "product", "serial"]]
    raise RuntimeError("Missing USB identity")


def exchange(fd, command, timeout):
    if command not in (b"M115\n", b"M105\n", b"M114\n", b"M1104\n", b"G199\n"):
        raise ValueError("Command blocked")
    if os.write(fd, command) != len(command):
        raise RuntimeError("Incomplete serial write. No retry.")
    log("TX", command.decode().strip())
    end = time.monotonic() + timeout
    remaining = b""
    while time.monotonic() < end:
        if not select.select([fd], [], [], max(0, end-time.monotonic()))[0]:
            break
        block = os.read(fd, 1024)
        if not block:
            raise RuntimeError("Serial link lost. No retry.")
        remaining += block
        if len(remaining) > 4096:
            raise RuntimeError("Unexpected serial data.")
        while b"\n" in remaining or b"\r" in remaining:
            raw, remaining = re.split(b"[\r\n]", remaining, maxsplit=1)
            line = raw.decode("ascii", "replace").strip()
            if line:
                log("RX", repr(line))
                if line.startswith(("ok", "Error", "Resend")):
                    return line
    return ""


def identify(response):
    fields = set(response.split())
    return response.startswith("ok ") and {
        "FIRMWARE_NAME:pr3Dator", "FIRMWARE_VERSION:1.1.12701",
        "MACHINE_TYPE:CraftBot", "EXTRUDER_COUNT:1"
    } <= fields
