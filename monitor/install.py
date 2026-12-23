"""First installation and GPIO checks on the Pi. Never starts the service."""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import cbio
import watchdog

SOURCE = Path(__file__).resolve().parent
PROGRAMS = ("cbio.py", "sensorctl.py", "watchdog.py")
UNIT = "cb2-watchdog.service"
USB = ["04d8", "000a", "CRAFTUNIQUE", "CraftBot"]


@contextmanager
def sensor():
    pin = cbio.inputs()
    try:
        yield pin
    finally:
        os.close(pin)


def check_sensor():
    switch = watchdog.Level(watchdog.PRESENT_FILTER)
    motion = watchdog.Level(watchdog.MOTION_FILTER)
    previous, last, count = None, -1., 0
    with sensor() as pin:
        print("GPIO only. Slide loose filament by hand. Ctrl+C to finish.")
        while True:
            present, level = cbio.sample(pin)
            now = time.monotonic()
            gap = now - last > watchdog.MAX_POLL_GAP
            last = now
            switch.update(now, present, gap)
            if motion.update(now, level, gap):
                count += 1
            pair = switch.value, motion.value
            if None not in pair and pair != previous:
                previous = pair
                print("BCM27", "HIGH loaded" if switch.value else "LOW empty",
                      "| BCM17", "HIGH" if motion.value else "LOW",
                      "| motion changes", count, flush=True)
            time.sleep(.008)


def station_identity():
    device = cbio.identity()
    if len(device) != 5 or device[:4] != USB or not device[4].strip():
        raise RuntimeError("Expected a CraftBot USB device with a serial number.")
    return device


@contextmanager
def checked_printer(expected=None):
    """Caller must confirm idle and heaters off. Actual temperatures cannot prove this."""
    if not shutil.which("fuser"):
        raise RuntimeError("Install psmisc for fuser before checking the serial port.")
    device = station_identity()
    if expected is not None and device != expected:
        raise RuntimeError("Printer identity changed.")
    with cbio.printer(device) as port:
        if not cbio.identify(cbio.exchange(port, b"M115\n", 6)):
            raise RuntimeError("Unsupported firmware or printer.")
        temps = cbio.exchange(port, b"M105\n", 5)
        if not temps.startswith("ok "):
            raise RuntimeError("Missing temperature reply.")
        nozzle = watchdog.parse_temperature(temps)
        bed = watchdog.number(temps, "B")
        if nozzle >= 40 or not 0 <= bed < 40:
            raise RuntimeError("Wait for both nozzle and bed to cool below 40 C.")
        position = cbio.exchange(port, b"M114\n", 5)
        if not position.startswith("ok "):
            raise RuntimeError("Missing position reply.")
        watchdog.parse_position(position)
        yield port


def locations(home):
    return (home / ".local/share/cb2-watchdog", home / ".config/systemd/user" / UNIT)


def require_fresh(home):
    for path in locations(home):
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"Already present, leaving it unchanged: {path}")


def write_installation(home, device):
    """Stage the complete program and local identity before publishing the unit."""
    require_fresh(home)
    dest, unit = locations(home)
    dest.parent.mkdir(parents=True, exist_ok=True)
    unit.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "program"
        stage.mkdir(mode=0o700)
        for name in PROGRAMS:
            shutil.copyfile(SOURCE / name, stage / name)
        (stage / "station.json").write_text(json.dumps({"usb": device}) + "\n")
        (stage / "mode").write_text("observe\n")
        service = (SOURCE / UNIT).read_bytes()
        require_fresh(home)
        stage.rename(dest)
        with unit.open("xb") as stream:
            stream.write(service)


def install(home):
    require_fresh(home)
    if not Path("/usr/bin/python3").is_file():
        raise RuntimeError("The service requires /usr/bin/python3.")
    with sensor() as pin:
        cbio.sample(pin)
        device = station_identity()
        with checked_printer(device):
            print("Printer identity, temperatures and position verified.")
    write_installation(home, device)
    print("Installed in observe mode. Service has not been started.")
    print("Continue with the systemd steps in docs/setup.md.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("check-sensor", help="Read GPIO only until Ctrl+C.")
    setup = actions.add_parser("install", allow_abbrev=False,
                               help="Pair one cold, idle CraftBot and copy files.")
    setup.add_argument("--idle", action="store_true", required=True,
                       help="Confirm idle printer, heaters off, all other serial clients disconnected.")
    args = parser.parse_args()
    if sys.platform != "linux" or os.geteuid() == 0:
        parser.error("Run on the Pi as the normal service user, without sudo.")
    os.umask(0o077)
    if args.action == "check-sensor":
        check_sensor()
    else:
        install(Path.home())


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nStopped.")
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(f"Stopped: {exc}")
