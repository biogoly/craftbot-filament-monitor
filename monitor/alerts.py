"""Optional CraftBot alerts. Reads the systemd journal, never the printer port."""
import argparse
import os
import queue
import select
import subprocess
import sys
import threading
import time

from alert_events import Alert, Events, WATCHDOG, parse_entry
from alert_delivery import Unreachable, configure, load_config, send

JOURNAL = ["journalctl", "--user", "-b", "-u", WATCHDOG, "--no-pager", "-o", "json"]
MAX_AGE = 300


def check_source():
    """Confirm journal access without sending or displaying historical messages."""
    result = subprocess.run(JOURNAL + ["-n", "100"], capture_output=True, timeout=15, check=True)
    entries = sum(parse_entry(line) is not None for line in result.stdout.splitlines())
    if not entries:
        raise RuntimeError("No readable watchdog entries this boot. Check the user and journal.")
    print("Watchdog journal readable. No historical messages sent.")


def follow(stream):
    """Read complete lines without blocking on a missing acknowledgment."""
    events = Events()
    buf = b""
    while True:
        if not select.select([stream], [], [], .5)[0]:
            alert = events.expire(time.monotonic())
            if alert:
                yield alert
            continue
        block = os.read(stream.fileno(), 65536)
        if not block:
            alert = events.expire(float("inf"))
            if alert:
                yield alert
            raise RuntimeError("Journal stream closed.")
        buf += block
        *lines, buf = buf.split(b"\n")
        for line in lines:
            yield from events.feed(line)
        if len(buf) > 1024 * 1024:
            raise RuntimeError("Oversized journal entry.")


def deliver(config, alert):
    """Bound retries to short, recent outages. Avoid repeating accepted messages."""
    delays = (0,) if alert.cause == "test" else (0, 10, 30)
    for delay in delays:
        if delay:
            time.sleep(delay)
        if time.time() - alert.timestamp > MAX_AGE:
            print("Skipped stale alert.", alert.cause)
            return False
        try:
            send(config, alert)
        except Unreachable:
            print("Provider unreachable.", alert.cause)
            continue
        except Exception as error:
            # Provider errors may quote account information. Never log their text.
            print("Delivery failed.", alert.cause, type(error).__name__)
            return False
        print("Provider accepted", alert.cause, alert.outcome)
        return True
    return False


def worker(config, inbox):
    while True:
        alert = inbox.get()
        try:
            if alert is None:
                return
            deliver(config, alert)
        finally:
            inbox.task_done()


def journal_command():
    # With no matching history, -n 0 can lose the first lines of a burst.
    # An explicit start time includes events while journalctl is starting.
    return JOURNAL + ["--follow", "--no-tail", "--since", f"@{time.time():.6f}"]


def listen(config):
    inbox = queue.Queue(maxsize=32)
    sender = threading.Thread(target=worker, args=(config, inbox), daemon=True)
    sender.start()
    with subprocess.Popen(journal_command(), stdout=subprocess.PIPE) as reader:
        try:
            print("Listening for new automatic pauses. No history replay.")
            for alert in follow(reader.stdout):
                print("Fault", alert.cause, alert.outcome)
                try:
                    inbox.put_nowait(alert)
                except queue.Full:
                    print("Delivery queue full. Dropped alert.", alert.cause)
        finally:
            reader.terminate()
            # Give an in-flight alert a bounded chance to finish on journal failure.
            try:
                inbox.put_nowait(None)
            except queue.Full:
                pass
            sender.join(timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "configure", "test", "listen"))
    action = parser.parse_args().action
    if sys.platform != "linux" or os.geteuid() == 0:
        parser.error("Run as the regular user on the Pi, without sudo.")
    if action == "configure":
        configure()
    elif action == "check":
        check_source()
    else:
        config = load_config()
        if action == "test":
            if not deliver(config, Alert("test", "test", time.time())):
                return 1
        else:
            listen(config)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
    except (ValueError, FileNotFoundError, PermissionError) as exc:
        if sys.argv[1:] == ["configure"] and isinstance(exc, ValueError):
            print(str(exc))
        else:
            print("Check your private alert configuration, permissions and journalctl installation.")
        sys.exit(2)
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print("Listener stopped.", type(exc).__name__)
        sys.exit(1)
