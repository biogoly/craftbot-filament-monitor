# What we verified

[Project home](../README.md) · [Operating guide](operation.md) · [Offline tests](../tests/)

## Why keep the USB stick?

Using the same sliced 20 mm Benchy hull on the same CraftBot 2, the operator saw a rough bow during serial streaming and a much smoother surface when the printer read the USB stick directly. We kept local playback and used the Pi only for monitoring. The comparison did not isolate the cause of the serial print defect.

## Supervised hardware checks

The station used one single-extruder CraftBot 2 with pr3Dator 1.1.12701, a Raspberry Pi 3 Model B Rev 1.2, a BIGTREETECH SFS V2.1 and the printed R2 sleeve.

- **Hand feed.** The switch read HIGH when loaded and LOW when empty. The motion signal changed repeatedly as filament moved. The red light came on when empty.
- **Cold motion.** During local USB playback, `G197` failed to produce a confirmed pause. `G199` parked the head and offered Play. A later trial sent `G199` once after the loose strand cleared the sensor. Reloading left the head parked. The operator tapped Play and the same job finished normally.
- **Telemetry.** During a separate cold sweep, temperature and position queries returned changing XY coordinates with Z at 20 mm and E at zero.
- **Pi restart.** With systemd lingering enabled, the monitor became active about 19 seconds after boot, before interactive login.
- **Printer power cycle.** With the Pi on and cable attached, switching the cool, idle printer off removed the USB device. The same monitor process waited and identified it again after power returned. Temperature appeared 2.6 seconds after USB detection and a complete status with loaded filament at 7.6 seconds. This was a single supervised check.

## One heated USB print with regular PLA

For this run, a temporary diagnostic adapter logged positions and could hold the encoder input at its last value. The normal policy made the decisions. The switch remained live. The adapter was removed after the trial.

| Observed Z | Event | Outcome |
| --- | --- | --- |
| 0.18 mm | First layer | Tracking began about 15 seconds after the first recorded layer height. |
| 4.38 mm | Real runout | A cut tail cleared the sensor. The printer parked, stayed put during reloading and resumed from the touchscreen. |
| 5.38 mm | Simulated jam | The policy saw 16.1 seconds of silence and 8.73 mm of forward E. An independent counter saw 12 real motion changes while the signal was held. The head parked and resumed cleanly. |
| 5.98 mm | Manual pause | The operator paused at the touchscreen. Tracking disarmed without an extra pause and returned after Play. |
| 7.38 mm | Actual spool tangle | With simulation off and filament present, 15.2 seconds without motion and 7.59 mm of forward E triggered a pause. The operator cleared the loop and reported clean printing after Play. |
| 19.98 mm | Last observed print layer | Z rose for clearance, XY homed and the monitor disarmed. The operator confirmed idle and both heater targets off. |

The printer acknowledged exactly **three automatic pauses** on this run. There were no recorded sampling gaps over 120 ms. The operator handled every restart. The E values are changes in reported position. They cannot tell us how much material reached the nozzle. A pause cannot repair missed extrusion.

**Do not create a real jam to reproduce these results.** The tangle was observed during the trial. The software simulation required no physical obstruction.

## Reproducing the software checks

Use Python 3.11 or newer. Run from the repository root.

```bash
cd monitor
python3 -B -m unittest discover -s ../tests -v
```

The suite replays sensor signals, movements, pauses and serial replies. It also checks that the installer refuses mismatched devices and existing installations, and that every command in the optional [cold file](../examples/CB2PAUSE.gcode) follows the intended sequence. No physical devices are opened by the tests.

The published `cbio.py`, `watchdog.py`, `sensorctl.py` and `cb2-watchdog.service` match the four runtime files used in the physical trial. The [new first-install helper](../monitor/install.py) and [terminal version of the cold test](../monitor/cold_test.py) have only been tested offline. The field setup used separate commissioning tools.

These checks cover one machine, one firmware version and PLA. They do not establish detection reliability over long jobs, behavior with TPU, support for several printers on one Pi or compatibility with other CraftBot models. The third-party Benchy model and heated toolpath are outside this repository.
