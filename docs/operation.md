# Using the filament monitor

[Setup](setup.md) · [How detection works](#how-detection-works) · [Troubleshooting](#troubleshooting) · [Field tests](validation.md)

## Start a print

1. Start the Pi and the CraftBot with the data cable connected. Keep OctoPrint and other serial clients disconnected. Wait for the printer to reach idle and allow about 15 seconds for detection.
2. Check the spool, the path through the guide and the sensor light. When in doubt, check the latest report on the Pi.
3. Select your usual file from the **printer’s USB stick**. Watch the first layer. The Pi arms after it sees sustained extrusion. No command in the file needs to start it.

```bash
python3 ~/.local/share/cb2-watchdog/sensorctl.py status
```

While cold and threaded, expect `cold`, `loaded: true` and `armed: false`. During steady printing look for `tracking`, `armed: true`, a rising motion count and the selected mode in the latest report. A stale report, an absent heartbeat or a mode mismatch means protection is unconfirmed. Counters reset on a new connection.

> [!WARNING]
> Stay with the printer. Pause locally if the strand tightens, the drive struggles or the nozzle stops depositing plastic. A pause can leave heaters on. Follow the [CraftBot manual, page 4](https://www.farnell.com/datasheets/2632219.pdf#page=4) for supervision, power and servicing precautions.

## When the head parks

Check the touchscreen and wait for motion to stop. Keep clear of hot components. Inspect the feed path, free any crossed loops and check the strand for grinding. Use the printer’s [heated filament controls](https://help.craftbot.com/how-to-remove-the-filament-from-the-extruder-on-the-craftbot-and-the-craftbot-plus/) to unload or reprime as needed. Do not pull against resistance.

Once filament feeds freely and extrusion is clean, check the part, clear your hands and tap **Play** once on the printer. Reloading alone cannot start the machine. Check the next lines for a gap and watch for tracking to return.

**Manual pauses work too.** For a filament change, park first and wait for a fresh `feed-stopped` report before unloading. This typically takes about 20 seconds after the last feed or motion, plus the status update. An immediate unload can resemble a runout for 15 seconds after feed. A nearly qualified jam can also trigger briefly. A short inspection pause with filament left in place can stay armed.

## Choose a mode

Change modes while idle. Run `python3 ~/.local/share/cb2-watchdog/sensorctl.py` followed by **one** of the choices below. The mode persists through reboots. Allow a few seconds for a new heartbeat and check `status` again.

| Argument | Runout | Suspected jam |
| --- | --- | --- |
| `observe` | Log only | Log only |
| `runout` | Request one pause | Log only |
| `auto` | Request one pause | Request one pause |

All three modes need evidence of feed to start tracking. Even `runout` requires the motion signal to arm. For a first TPU trial, consider `runout` and watch the feed carefully. Slow, stretchy filament can move intermittently. [CraftBot describes that behavior](https://help.craftbot.com/flexible-filament-and-fms-sensor/) for its own FMS. This build uses a different sensor and has only been checked with regular PLA.

## How detection works

The Pi infers activity from measured temperature, changes in position and the two sensor outputs. It cannot read the touchscreen’s job state or measure tension.

| Step | Rule in [watchdog.py](../monitor/watchdog.py) |
| --- | --- |
| Connect | Match the paired USB identity and check firmware with `M115`. Read the nozzle temperature with `M105` about every 9 seconds when cold and 6 seconds when hot. While hot, sample `M114` position about every 3 seconds. |
| Arm | At least 165 °C, loaded filament, three filtered motion changes spanning at least 2 seconds within 60 seconds, and recent forward extruder movement alongside XY travel. |
| Runout | While armed, require a change to empty stable for 200 ms and qualifying feed within the last 15 seconds. |
| Jam | With the switch still loaded, require a quiet encoder and at least two qualifying XY and forward E observations totaling at least 6 mm of E advance since the last change. Feed must still be recent. |
| Pause | Send one [`G199` immediate pause](https://help.craftbot.com/craftbot-g-m-code-cheat-sheet/) when allowed. A pending request expires after 1.5 seconds or if the fault clears. Check for `ok P:1`. Never retry an unconfirmed pause or automatically resume. |
| Rearm | A pause decision consumes the current arm. Wait at least 12 seconds and require fresh evidence of motion and extrusion. |
| Stand down | Below 150 °C, on stale temperature, after a sampling gap over 120 ms, or when neither feed nor an encoder change has been seen for over 20 seconds while tracking. |

The jam timer starts at 15 seconds. After five measured intervals it uses 2.5 times the longest of the last 24 intervals, bounded to 15–90 seconds. The Pi also needs enough forward E movement. Retractions or resets can erase that evidence. **Detection may take longer than 90 seconds or never trigger.** The encoder senses changes in either direction. A slipping tangle or noisy wire can look like movement. A broken switch wire can read loaded. Neither E nor the motion counter measures deposited plastic.

## Troubleshooting

| Report | Meaning and action |
| --- | --- |
| `cold` | Standby below the software threshold. The nozzle can still burn you. |
| `hot-waiting-for-feed` or `wait-for-new-feed` | Waiting for movement and extrusion after heating or a pause. No protection yet. |
| `empty` | Check the switch and filament. The state can persist after reloading until feed resumes. |
| `feed-stopped` | Tracking disarmed during a pause or after feed ended. |
| `sample-gap` or `no-fresh-temperature` | Monitoring lost timely data. Watch the machine and check the Pi load and serial link when idle. |
| `waiting` | The expected printer, port, GPIO access or firmware check is unavailable. Investigate the reported reason while idle. |
| `locked-out` | Communication failed while the device was still present. The monitor avoids reopening a potentially active printer. Finish or stop locally and investigate while idle. |
| `stopped`, missing or stale | Treat monitoring as unavailable. Verify the service and logs. |

```bash
systemctl --user status cb2-watchdog.service --no-pager
journalctl --user -u cb2-watchdog.service -n 40 --no-pager
```

If the USB device disappears, the service waits and checks again about every five seconds. When the same device returns, it rechecks firmware. A supervised power cycle worked with this printer. Follow the manufacturer’s advice to power down and disconnect the printer from the computer between uses.

Never reconnect or restart the service mid-print. Once cool and idle, resolve conflicting clients, wiring or connectivity first. If needed, run `systemctl --user restart cb2-watchdog.service` and verify a fresh status. To release the port for another application, follow [the disable steps](setup.md#disable-or-retire-the-service).
