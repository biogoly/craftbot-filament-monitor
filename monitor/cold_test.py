"""One supervised CB2PAUSE trial. The printer controls start, resume and stop."""
import argparse
import os
import select
import sys
import time

from cbio import SETTLE, exchange, inputs, log, sample


class Gate:
    """The first stable empty reading consumes the arm even if serial fails."""

    def __init__(self):
        self.state = "CHECK"
        self.since = self.last = self.previous = None
        self.deadline = 0

    def step(self, now, present, action=None):
        if action == b"Q" or self.state == "EXIT":
            self.state = "EXIT"
            return "EXIT"
        if self.previous != present or now - self.last > .08:
            self.previous, self.since = present, now
        self.last = now
        stable = now - self.since
        if self.state == "HOLD":
            if now >= self.deadline:
                self.state = "EXIT"
                return "EXIT"
        elif self.state == "CHECK":
            if action or not present:
                raise RuntimeError("Start with filament loaded and wait for READY.")
            if stable >= 2:
                self.state, self.deadline = "READY", now + 300
                return "READY"
        elif now >= self.deadline:
            self.state, self.deadline = "HOLD", now + 600
            return "EXPIRED"
        elif self.state == "READY" and action == b"A":
            if not present or stable < 1:
                return "REFUSED"
            self.state, self.deadline = "ARMED", now + 90
            return "ARMED"
        elif self.state == "ARMED" and not present and stable >= SETTLE:
            self.state, self.deadline = "HOLD", now + 600
            return "TRIP"


def monitor(pin, port):
    gate = Gate()
    heartbeat = 0
    result = 2
    while True:
        action = None
        if select.select([0], [], [], .01)[0]:
            # Read a single complete line from the terminal in canonical mode.
            line = os.read(0, 256)
            if line not in (b"A\n", b"Q\n"):
                log("Control input closed or invalid. Exiting. Stop locally if needed.")
                return 1
            action = line[:1]
        present, _ = sample(pin)
        now = time.monotonic()
        event = gate.step(now, present, action)
        if event == "EXIT":
            return result
        if event == "READY":
            log("READY - start CB2PAUSE.gcode on the printer with hands clear.")
            log("Only once sweeping, type A then Enter. After idle, type Q then Enter.")
        elif event == "REFUSED":
            log("Arm refused. Need one second of continuous loaded state.")
        elif event == "ARMED":
            log("ARMED for 90 s. While sweeping, withdraw the loose test strand.")
        elif event == "EXPIRED":
            log("EXPIRED - disarmed, no pause sent. Finish locally. Q then Enter when idle.")
        elif event == "TRIP":
            log("RUNOUT - BCM27 LOW for %.0f ms. Disarmed." % ((now - gate.since) * 1000))
            try:
                answer = exchange(port, b"G199\n", 10)
            except (OSError, RuntimeError) as exc:
                log("Serial error", str(exc))
                answer = ""
            if answer.split() == ["ok", "P:1"]:
                log("ACK - verify it stays parked with Play available. Resume locally only.")
                result = 0
            else:
                log("UNCONFIRMED - check the printer and stop locally if needed. No retry.")
                result = 3
            log("No more commands. After idle, type Q then Enter.")
        if event or now >= heartbeat:
            log(gate.state, "BCM27=" + ("HIGH" if present else "LOW"))
            heartbeat = now + (5 if gate.state == "ARMED" else 10)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--idle", action="store_true", required=True,
                        help="I confirm the printer is cold and idle with a clear bed and travel.")
    parser.parse_args(argv)
    if sys.platform != "linux" or os.geteuid() == 0:
        raise RuntimeError("Run as the regular Pi user on Linux, without sudo.")
    if not os.isatty(0) or not os.isatty(1):
        raise RuntimeError("Use an interactive terminal with both input and output attached.")

    from install import checked_printer

    pin = inputs()
    try:
        time.sleep(.15)
        if not sample(pin)[0]:
            raise RuntimeError("Thread loose filament through the sensor first.")
        with checked_printer() as port:
            return monitor(pin, port)
    finally:
        os.close(pin)
        log("GPIO released.")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Exception, KeyboardInterrupt) as exc:
        log("STOP", repr(exc), "Exiting does not stop a USB job.")
        sys.exit(1)
