# First installation on the Pi

[Project home](../README.md) · [Wiring](wiring.md) · [Operation](operation.md) · [Validation](validation.md)

This procedure pairs **one** CraftBot 2 with **one** Raspberry Pi 3 Model B. It starts with GPIO readings, then verifies the printer while idle. The service starts in `observe` mode and only logs faults until you select a different mode.

> [!IMPORTANT]
> Use a fresh installation. If the monitor is already working, go straight to [operation](operation.md). The installer refuses to overwrite an existing program directory or unit. It does not upgrade the monitor.

## 1. Check the hardware and host

Use a regular account on the Pi with a systemd user session. The tested OS was Raspbian GNU/Linux 12 with Python 3.11. The service uses `/usr/bin/python3` and the Python standard library. No pip packages are necessary.

| Check | Expected |
| --- | --- |
| `cat /proc/device-tree/model` | Raspberry Pi 3 Model B, tested on Rev 1.2 |
| `/usr/bin/python3 --version` | Python 3.11 on the reference system |
| `ls -l /dev/gpiochip0` | Access to BCM GPIO through the Linux GPIO v2 interface |
| `id -nG` | Access to GPIO and to the USB serial port, normally via `gpio` and `dialout` |
| `systemctl --user status` | A working user manager |

Install missing tools if necessary. `psmisc` supplies `fuser` for the port check. Only use administrative privileges for system administration, such as installing packages.

```bash
sudo apt update
sudo apt install git psmisc
git clone https://github.com/biogoly/craftbot-filament-monitor.git
cd craftbot-filament-monitor
```

If device access is missing, check the device owner and group with `ls -l`. On a Pi using the standard groups, `sudo usermod -aG gpio,dialout "$USER"` adds the account to both. Log in again to refresh group membership. An existing user manager may also need a restart. Do this with the printer idle.

## 2. Check the files without hardware

From the repository root, run the tests in the `monitor` directory so Python imports this copy of the monitor. These checks use simulated inputs and temporary files.

```bash
cd monitor
python3 -B -m unittest discover -s ../tests -v
cd ..
```

Stop if the suite fails. See [what was tested](validation.md) for the limits of these checks.

## 3. Install the mount and check the wiring

Follow the [mount guide](../mount/README.md) and [wiring guide](wiring.md) with power disconnected. Then follow the hand-feed test in the wiring guide with only the Pi powered. Check **empty, loaded and moving** before continuing. Press Ctrl+C to release the GPIO lines.

## 4. Check the USB connection

Leave the printer idle and cool with both heater targets off. Disable automatic serial connections in OctoPrint or other software. Only the intended CraftBot should be attached to the Pi as a serial device. Connect its USB data cable and power on the printer. Wait for the idle screen.

```bash
ls -l /dev/ttyACM* /dev/ttyUSB* 2>/dev/null
fuser /dev/ttyACM0
```

Expect only `/dev/ttyACM0` and no process ID from `fuser`. A check run by an ordinary user may miss processes owned by another account. Confirm that other hosts are disconnected yourself. Do not start a print yet.

**Optional supervised test.** Follow the [cold runout trial](../examples/README.md) first if you want to verify the physical pause before a heated print. It moves and homes the printer. Use it only with matching hardware and clear travel. Finish the trial and return to idle before installing. The normal service does not arm during cold motion.

## 5. Pair and install

With the **printer still idle**, heaters off, nozzle and bed below 40 °C and the serial port free, run the following from the repository root as the regular Pi user.

```bash
cd monitor
python3 install.py install --idle
cd ..
```

`--idle` is your confirmation. Temperature and position readings alone cannot establish that a machine is idle. Opening a serial port can interrupt a job.

The [installer](../monitor/install.py) checks the GPIO lines and USB descriptors (`04d8:000a`, `CRAFTUNIQUE`, `CraftBot`, nonempty serial number). It checks pr3Dator 1.1.12701 and one extruder, then reads temperatures and position. It releases the devices before writing the files.

| Location | Contents |
| --- | --- |
| `~/.local/share/cb2-watchdog/` | Three runtime Python files, `mode` and private `station.json` with that printer’s USB identity |
| `~/.config/systemd/user/cb2-watchdog.service` | Per-user service definition |

Do not post `station.json`. Keep the `mode` file in place. The original runtime defaults to `auto` if that file is missing. The installer writes `observe` explicitly. **Wait for the success message** before continuing.

## 6. Start in observation mode

```bash
systemctl --user daemon-reload
systemctl --user enable --now cb2-watchdog.service
systemctl --user status cb2-watchdog.service --no-pager
python3 ~/.local/share/cb2-watchdog/sensorctl.py status
```

The first report can precede the first sample. Allow about 15 seconds, then repeat the status command. With filament loaded, look for a fresh report with `mode` set to `observe`, `state` set to `cold`, a plausible temperature, `loaded: true` and `armed: false`. If status is stale or shows `waiting` or `locked-out`, follow [troubleshooting](operation.md#troubleshooting) before starting a print.

For startup without logging in, check the account’s [linger setting](https://www.freedesktop.org/software/systemd/man/latest/loginctl.html). Record its current value.

```bash
loginctl show-user "$USER" -p Linger
```

If disabled and you want unattended **service startup**, run `sudo loginctl enable-linger "$USER"`. This applies to the account’s other user services too. Confirm `Linger=yes`. Check status again after the next idle reboot.

## 7. Verify tracking and choose a mode

With the normal filament path restored, run a small, familiar PLA print from the stick while watching the machine. In `observe` mode **you must pause manually** if there is a problem. After heating and sustained extrusion, check for `tracking`, `armed: true` and increasing `motion_changes`. Let the job finish normally. If tracking never appears, investigate first.

Once the machine is back at idle, select automatic runout and jam pauses and confirm the new mode in a fresh status report.

```bash
python3 ~/.local/share/cb2-watchdog/sensorctl.py auto
sleep 6
python3 ~/.local/share/cb2-watchdog/sensorctl.py status
```

The choice persists. Use the **installed** `sensorctl.py` path for all changes. Running the helper in the source checkout would affect a different directory. Read [daily use and manual pause recovery](operation.md) before your first protected print.

## Disable or retire the service

Wait for an idle printer before stopping the service. This releases the GPIO and serial port and disables automatic startup.

```bash
systemctl --user disable --now cb2-watchdog.service
systemctl --user is-active cb2-watchdog.service
```

Expect `inactive`. Keep the installed files for later use, or remove just the two locations listed in step 5 and run `systemctl --user daemon-reload`. Only restore `sudo loginctl disable-linger "$USER"` if you enabled lingering for this monitor and no other service needs it. To reinstate an existing installation, disconnect other serial clients and repeat step 6 while idle.
