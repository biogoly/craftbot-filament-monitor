"""Interpret only the single-printer watchdog's pause events. No device or network I/O."""
from dataclasses import dataclass
import json
import re

WATCHDOG = "cb2-watchdog.service"
REQUEST = re.compile(r"Requesting one pause for (runout|jam)")
PREFIX = re.compile(r"^\s*\d+\.\d+s\s+")
WAIT_SECONDS = 13  # 1.5 s pending window + 10 s firmware timeout + scheduling margin


@dataclass(frozen=True)
class Alert:
    cause: str
    outcome: str
    timestamp: float


def parse_entry(line):
    """Read only the required fields. Never forward raw journal text."""
    try:
        entry = json.loads(line)
        if not isinstance(entry, dict) or entry.get("_SYSTEMD_USER_UNIT") != WATCHDOG:
            return None
        actor = entry.get("_SYSTEMD_INVOCATION_ID") or entry.get("_PID")
        message = entry["MESSAGE"]
        if not isinstance(actor, str) or not actor or not isinstance(message, str):
            return None
        stamp = int(entry["__REALTIME_TIMESTAMP"]) / 1_000_000
        when = int(entry["__MONOTONIC_TIMESTAMP"]) / 1_000_000
        return actor, PREFIX.sub("", message), stamp, when
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


class Events:
    """One notification per actionable decision, even if acknowledgment fails."""
    def __init__(self):
        self.pending = None
        self.transmitted = False

    def finish(self, outcome):
        _, cause, stamp, _ = self.pending
        self.pending = None
        self.transmitted = False
        return Alert(cause, outcome, stamp)

    def expire(self, now):
        if self.pending and now - self.pending[3] >= WAIT_SECONDS:
            return self.finish("unconfirmed")

    def feed(self, line):
        entry = parse_entry(line)
        if entry is None:
            return
        actor, text, stamp, when = entry
        late = self.expire(when)
        if late:
            yield late
        match = REQUEST.fullmatch(text)
        if match:
            if self.pending:
                if self.pending == (actor, match[1], stamp, when):
                    return
                yield self.finish("unconfirmed")
            self.pending = actor, match[1], stamp, when
            return
        if not self.pending or actor != self.pending[0]:
            return
        if text == "TX G199":
            self.transmitted = True
        elif text == "Pause acknowledged. Resume locally only." and self.transmitted:
            yield self.finish("acknowledged")
        elif not self.transmitted and (text == "Expired or cleared request " + self.pending[1]
                                       or text.startswith("Mode ")):
            yield self.finish("cleared")
        elif text.startswith(("Connection locked out", "Serial port closed.",
                              "Monitor stopped.", "Connected. Pause only.")):
            yield self.finish("unconfirmed")
