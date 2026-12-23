# Cold runout trial

Check that withdrawing a loose strand pauses a file playing from the CraftBot’s USB stick. This optional trial uses the [one-shot terminal program](../monitor/cold_test.py) because the normal monitor waits for a hot print with extrusion.

> [!WARNING]
> **[CB2PAUSE.gcode](CB2PAUSE.gcode) moves the machine.** Use it only on the matching single-extruder CraftBot 2 with pr3Dator 1.1.12701. Review the file first. It sets both heaters to zero, homes XY and Z, raises clearance to Z20 and makes 50 sweeps across X85–165 and Y75–124 mm at 20 mm/s. It then homes XY and releases the motors. Expect about 3½ minutes of sweeping plus homing and any pause. There are no extrusion or pause commands in the file.

## Prepare

If you already installed the monitor, stop the service **before** checking GPIO. With the printer cool and idle, run `systemctl --user stop cb2-watchdog.service`. A service that starts automatically will claim the pins again if you reboot the Pi, so repeat this check after any restart.

1. Complete the [GPIO checks](../docs/wiring.md) first. Thread a loose strand through the sensor only. Keep it free of the extruder and accessible from outside the moving area. A disconnected switch can read HIGH due to the pull-up.
2. Copy the existing `CB2PAUSE.gcode` file unchanged to the printer’s USB stick. Leave the file stopped. Confirm the plate is installed and empty, the axes are clear and you can watch the machine and stop it locally.
3. Confirm the touchscreen shows idle, both heater targets are off and the nozzle and bed are below 40 °C. Connect only the intended CraftBot by USB cable to the Pi. Keep OctoPrint and other serial clients disconnected. Leave the monitor service stopped.
4. In an interactive terminal on the Pi, as your regular user, run these commands from the repository root.

```bash
cd monitor
python3 cold_test.py --idle
```

The program requires `fuser` from `psmisc`. It checks USB identity and reads firmware, temperature and position with `M115`, `M105` and `M114`. It cannot tell which file is on the stick or prove the machine is idle. If a check fails, leave the file stopped.

## Run once

1. Wait for **READY** after two seconds of loaded readings. With hands clear, start **CB2PAUSE.gcode** from the touchscreen. Stay clear of the bed, belts and carriage throughout.
2. Once the head is sweeping, type **A** and press **Enter** within five minutes of READY. Wait for **ARMED**. Within 90 seconds, while it is still sweeping, withdraw the loose strand completely. If the file ends first, leave the strand in place.
3. Look for the red light, a parked head and Play on the touchscreen. Verify the pause holds for at least 15 seconds. **ACK** only means the firmware replied `ok P:1`. **HOLD** means the program has disarmed. If the machine behaves unexpectedly, stop it locally. If the pause is unconfirmed, do not trigger it again.
4. Once parked, rethread the sensor. Check that the light goes out and the head stays parked. With hands clear, tap **Play** once on the printer. Watch for the same sweeps to resume and the printer to finish normally.
5. Once the screen is back to idle, type **Q** and press **Enter**. Verify the port and GPIO were released. If you stopped a running service, restore it with `systemctl --user start cb2-watchdog.service`. Otherwise return to [setup](../docs/setup.md) from the repository root using `cd ..`.

**Exiting the terminal does not stop the USB job.** The test sends at most one `G199` after 200 ms of stable empty samples. It never retries or resumes. Arming expires automatically and HOLD closes after ten minutes. This checks runout only. It does not test jams or enable protection for future prints.

The original supervised trial used this USB file and a temporary remote controller. The operator verified parking, manual restart and a normal finish on one CraftBot 2. This terminal version reuses the trigger logic with added startup checks. Its [offline tests](../tests/test_cold_test.py) replay sensor and serial responses and check every command in the motion file. The repackaged program still needs an on-machine trial.
