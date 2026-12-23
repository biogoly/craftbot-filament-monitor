"""Local monitor status and mode on the Pi. No serial I/O."""
import argparse
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODES = ("auto", "runout", "observe")
MODEFILE = ROOT/"mode"
STATUS = ROOT/"status.json"


def heartbeat_path():
    """Keep frequent updates in the Pi's volatile per-user runtime directory."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and Path(runtime) == Path("/run/user") / str(os.getuid()):
        directory = Path(runtime)
        if directory.is_dir() and directory.stat().st_uid == os.getuid():
            target = directory / "cb2-watchdog-status.json"
            if STATUS.is_symlink() and STATUS.readlink() == target:
                return target
            if not STATUS.exists() and not STATUS.is_symlink():
                STATUS.symlink_to(target)
                return target
    return STATUS


def mode():
    if not MODEFILE.exists():
        return "auto"
    value = MODEFILE.read_text().strip()
    return value if value in MODES else "observe"


def store(path, text):
    tmp = path.with_suffix(".new-%d" % os.getpid())
    tmp.write_text(text+"\n")
    tmp.replace(path)


def status():
    print("Mode:",mode())
    if not STATUS.exists():
        print("Waiting for first heartbeat. Protection unconfirmed.")
        return
    data = json.loads(STATUS.read_text())
    age = time.time()-data.pop("stamp")
    if STATUS.is_symlink():
        print("Heartbeat in runtime storage")
    if age < 0 or age > 18:
        print("Stale status. Check systemctl --user status cb2-watchdog. Last report follows.")
    print("Last report %.1f s ago" % age, json.dumps(data, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status",)+MODES, nargs="?", default="status")
    action = parser.parse_args().action
    if action=="status":
        status()
    else:
        store(MODEFILE, action)
        print("Mode saved:", action, "- allow 2 seconds for the monitor to apply.")
