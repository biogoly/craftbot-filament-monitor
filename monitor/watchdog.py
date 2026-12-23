"""CraftBot 2 #1. Single USB link, pause only. No automatic resume."""
import collections
import json
import math
import os
import re
import select
import signal
import sys
import time
from pathlib import Path
import cbio
import sensorctl

START_TEMP = 165.0
COOL_TEMP = 150.0
MIN_QUIET = 15.0
MIN_E = 6.0
PRESENT_FILTER = .20
MOTION_FILTER = .020
MAX_POLL_GAP = .12


class Level:
    def __init__(self, delay):
        self.delay = delay
        self.value = self.candidate = None
        self.since = 0

    def update(self, now, raw, gap):
        if gap or raw != self.candidate:
            self.since, self.candidate = now, raw
        if self.value != raw and now-self.since >= self.delay:
            initial = self.value is None
            self.value = raw
            return not initial
        return False


class Policy:
    def __init__(self, log=cbio.log):
        self.log = log
        self.presence, self.motion = Level(PRESENT_FILTER), Level(MOTION_FILTER)
        self.last_read = self.temp_at = self.last_edge = self.last_feed = -1e6
        self.last_trip = -1e6
        self.sensor_edge = -1e6
        self.temp = None
        self.hot = False
        self.armed = False
        self.locked = False
        self.events = collections.deque(maxlen=64)
        self.intervals = collections.deque(maxlen=24)
        self.prev_position = None
        self.advances = collections.deque()
        self.count = self.pause_count = self.gaps = 0
        self.session = "standby"
        self.jam_reported = False

    def disarm(self, why):
        self.jam_reported = False
        if self.session != why or self.armed:
            self.log("DISARM", why)
        self.armed = False
        self.session = why
        self.prev_position = None
        self.last_edge = self.last_feed = -1e6
        self.advances.clear()
        self.intervals.clear()
        self.events.clear()

    def temperature(self, now, value):
        self.temp = value
        self.temp_at = now
        if value < COOL_TEMP:
            self.hot = False
            self.disarm("cold")
        elif value >= START_TEMP and not self.hot:
            self.hot = True
            self.disarm("hot-waiting-for-feed")

    def position(self, now, xyz_e):
        old, self.prev_position = self.prev_position, (now, xyz_e)
        if not old or not self.hot or now-old[0] > 9:
            return
        x, y, z, e = xyz_e
        a,b,c,d = old[1]
        delta = e-d
        if delta < 0:
            # A retraction or an absolute E reset cannot prove forward feed.
            self.advances.clear()
            return
        if not (.03 <= delta <= 12*(now-old[0]) and math.hypot(x-a,y-b) >= .4):
            return
        self.last_feed = now
        if old[0] >= self.last_edge and self.armed:
            self.advances.append((now, delta))

    def quiet_limit(self):
        if len(self.intervals) < 5:
            return MIN_QUIET
        # Extend only. The largest recent inter-edge gap gives slow feed more time.
        return min(90., max(MIN_QUIET, 2.5*max(self.intervals)))

    def sample(self, now, loaded, moving, mode="auto"):
        gap = now-self.last_read > MAX_POLL_GAP
        if gap and self.last_read >= 0:
            self.gaps += 1
            self.disarm("sample-gap")
        self.last_read = now
        changed = self.presence.update(now, loaded, gap)
        edge = self.motion.update(now, moving, gap)
        if edge:
            self.sensor_edge = now
        if changed:
            self.log("SWITCH", "loaded" if loaded else "empty")
        if self.locked:
            return
        if now-self.temp_at > 18:
            if self.hot:
                self.hot = False
                self.disarm("no-fresh-temperature")
            return
        if not self.hot:
            return
        if changed and not loaded:
            if self.armed and now-self.last_feed <= 15:
                return self.trip(now, "runout", mode)
            self.disarm("empty")
        if not loaded or self.presence.value is not True or now-self.last_trip < 12:
            return
        if edge:
            self.count += 1
            self.jam_reported = False
            gap_s = now-self.last_edge
            if gap_s <= 90:
                self.intervals.append(gap_s)
            self.last_edge = now
            self.events.append(now)
            self.advances.clear()
        while self.events and now-self.events[0] > 60:
            self.events.popleft()
        if not self.armed:
            if (len(self.events) >= 3 and self.events[-1]-self.events[0] >= 2.0 and
                    now-self.last_edge <= 12 and now-self.last_feed <= 8 and
                    self.last_feed >= self.events[0]):
                self.armed = True
                self.session = "tracking"
                self.log("ARMED",mode, "sustained motion, hot nozzle and XY/E advance")
            return
        if now-self.last_feed > 20 and now-self.last_edge > 20:
            self.disarm("feed-stopped")
            return
        while self.advances and now-self.advances[0][0] > 90:
            self.advances.popleft()
        if (not self.jam_reported and now-self.last_edge >= self.quiet_limit() and len(self.advances) >= 2 and
                now-self.last_feed <= 3.5 and sum(d for _,d in self.advances) >= MIN_E):
            self.log("Quiet %.1fs with %.2f mm observed E advance" %
                     (now-self.last_edge, sum(d for _,d in self.advances)))
            if mode != "auto":
                self.jam_reported = True
                self.log("LOG ONLY","jam")
                return
            return self.trip(now, "jam", mode)

    def trip(self, now, cause, mode):
        self.disarm("wait-for-new-feed")
        self.last_trip = now
        if mode == "observe" or (cause=="jam" and mode!="auto"):
            self.log("LOG ONLY",cause)
            return
        self.pause_count += 1
        self.log("Requesting one pause for", cause)
        return cause


def number(line, key):
    token = re.search(r"(?:^|\s)" + key + r":\s*(-?\d+(?:\.\d+)?)(?=\s|/|$)", line)
    if token is None:
        raise ValueError("Missing " + key + " in " + repr(line))
    return float(token[1])


def parse_position(line):
    return tuple(number(line, axis) for axis in "XYZE")


def parse_temperature(line):
    value = number(line, "T")
    if not (0 <= value <= 350):
        raise ValueError("Invalid hot end reading")
    return value


class Link:
    """Only one command in flight. Never queue a pause behind a lost reply."""
    def __init__(self, fd):
        self.fd = fd
        self.waiting = None
        self.buffer = b""
        self.sent = -1e6

    def request(self, now, cmd):
        if self.waiting or cmd not in ("M105","M114","G199"):
            raise RuntimeError("Invalid serial request")
        data = (cmd+"\n").encode("ascii")
        self.sent = now
        self.waiting = cmd
        if os.write(self.fd,data) != len(data):
            raise RuntimeError("Partial serial write. No retry.")
        if cmd == "G199":
            cbio.log("TX",cmd)

    def poll(self, now):
        if self.waiting and now-self.sent > (10 if self.waiting=="G199" else 5):
            raise RuntimeError("No reply to "+self.waiting+". No repeat or queued pause.")
        if not select.select([self.fd],[],[],0)[0]:
            return None
        part = os.read(self.fd,1024)
        if not part:
            raise OSError("Printer connection closed")
        self.buffer += part
        if len(self.buffer)>4096:
            raise RuntimeError("Overlong serial reply")
        response = None
        while b"\r" in self.buffer or b"\n" in self.buffer:
            line,self.buffer = re.split(rb"[\r\n]",self.buffer,1)
            line = line.decode("ascii","replace").strip()
            if not line:
                continue
            if line.startswith(("Error","Resend")):
                raise RuntimeError("Printer refused command: "+line)
            if line.startswith("ok") and self.waiting:
                response = (self.waiting,line)
                self.waiting = None
        return response


heartbeat_file = sensorctl.STATUS


def report(state, **fields):
    sensorctl.store(heartbeat_file, json.dumps(dict(stamp=time.time(),state=state,**fields)))


stopping = False


def stop(signum, frame):
    global stopping
    stopping = True


def run_link(fd, pin):
    wire = Link(fd)
    policy = Policy()
    temp_due = pos_due = heartbeat = check_mode = 0
    mode = sensorctl.mode()
    sent_pauses = 0
    pending = None
    while not stopping:
        now = time.monotonic()
        if now >= check_mode:
            current = sensorctl.mode()
            if mode != current:
                mode = current
                pending = None
                policy.disarm("mode-change")
                cbio.log("Mode",mode)
            check_mode = now+1
        answer = wire.poll(now)
        if answer:
            key,line = answer
            if key == "G199":
                if line.split() != ["ok","P:1"]:
                    raise RuntimeError("Unconfirmed G199, no retry: "+line)
                cbio.log("Pause acknowledged. Resume locally only.")
                heartbeat = 0
            if key=="M105":
                policy.temperature(now,parse_temperature(line))
                heartbeat = 0
            if key=="M114":
                policy.position(now,parse_position(line))
        loaded, motion = cbio.sample(pin)
        cause = policy.sample(now,loaded,motion,mode)
        if cause:
            pending = (cause,now)
            heartbeat = 0
        if pending and (now-pending[1] > 1.5 or not policy.hot or
                        (pending[0]=="runout" and loaded) or
                        (pending[0]=="jam" and (not loaded or policy.sensor_edge>pending[1]))):
            cbio.log("Expired or cleared request",pending[0])
            pending = None
        if not wire.waiting:
            if pending:
                wire.request(now,"G199")
                sent_pauses += 1
                pending = None
            elif now >= temp_due:
                wire.request(now,"M105")
                temp_due = now + (6 if policy.hot else 9)
            elif policy.hot and now >= pos_due and now-wire.sent >= .30:
                wire.request(now,"M114")
                pos_due = now+3
        if now >= heartbeat:
            report(policy.session, mode=mode, armed=policy.armed, loaded=policy.presence.value,
                   temp_c=policy.temp, motion_changes=policy.count, pauses=sent_pauses,
                   quiet_limit_s=round(policy.quiet_limit(),1), sample_gaps=policy.gaps)
            heartbeat = now + 5
        time.sleep(.008)


def main():
    global heartbeat_file
    heartbeat_file = sensorctl.heartbeat_path()
    required = json.loads((sensorctl.ROOT/"station.json").read_text())["usb"]
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    last = None
    while not stopping:
        try:
            if not Path(cbio.PORT).exists():
                raise OSError("Waiting for the printer USB cable")
            if cbio.identity() != required:
                raise OSError("Different printer identity. Refusing connection.")
            pin = cbio.inputs()
            try:
                with cbio.printer(required) as fd:
                    if not cbio.identify(cbio.exchange(fd,b"M115\n",6)):
                        raise RuntimeError("Expected firmware not confirmed")
                    last = None
                    cbio.log("Connected. Pause only. Mode",sensorctl.mode())
                    try:
                        run_link(fd,pin)
                    except (OSError,RuntimeError,ValueError) as issue:
                        # Do not re-open a potentially active printer on lost telemetry.
                        cbio.log("Connection locked out",repr(issue))
                        while not stopping and Path(cbio.PORT).exists():
                            report("locked-out",reason=str(issue),armed=False)
                            time.sleep(2)
            finally:
                os.close(pin)
        except (OSError,RuntimeError,ValueError) as issue:
            if last!=str(issue):
                last=str(issue)
                cbio.log("Waiting",repr(issue))
            report("waiting",reason=str(issue),armed=False)
            for _ in range(5):
                if not stopping:
                    time.sleep(1)
    report("stopped",armed=False)
    cbio.log("Monitor stopped. USB and GPIO released.")


if __name__=="__main__":
    main()
