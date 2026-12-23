# Wire and check the filament sensor

This build used a **Raspberry Pi 3 Model B Rev 1.2** and a **BIGTREETECH SFS V2.1**. The sensor connects to the Pi. The printer keeps its own USB stick for printing and connects to the Pi through a separate USB cable.

> [!WARNING]
> Shut down the Pi and disconnect its power. Switch off the cool, idle printer and disconnect the USB cable before touching the header. [Raspberry Pi GPIO uses 3.3 V logic](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#gpio). Applying 5 V to either input can permanently damage the Pi.

## Connect the four leads

The colors below identify **the harness we tested**. Connector bodies, pin order and colors can vary. Verify the power, ground and two signal leads for your exact sensor and cable before connecting them. If you cannot confirm 3.3 V operation and 3.3 V compatible outputs, leave the sensor disconnected. [BIGTREETECH's published files](https://github.com/bigtreetech/smart-filament-detection-module) cover earlier revisions.

![Top view of the Pi with USB ports at right. On the inner row, connect black to pin 9, green to 11, blue to 13 and red to 17. Leave pin 15 empty.](wiring.svg)

With the components facing up, put the USB ports on the right and the header at the top. **Use the inner row**, closest to the processor. Its physical pin numbers run 1, 3, 5, 7, 9 and so on from the left.

| Physical pin | Tested wire | Function | Pi signal |
| --- | --- | --- | --- |
| 9 | Black | Ground | GND |
| 11 | Green | Filament motion | BCM17 |
| 13 | Blue | Filament present | BCM27 |
| 15 | Leave empty | Gap between blue and red | — |
| 17 | Red | Sensor power | 3.3 V |

**Physical pin 17 supplies power. BCM17 is the motion input on physical pin 11.** Check each metal contact against the diagram, including the gap at 15. Leave the outer row clear. If the housings do not fit, use an appropriate adapter. Secure the cable so the spool and moving parts cannot catch it.

## Check both signals before printing

Power up only the Pi. Leave the printer USB cable disconnected. Use a loose piece of filament that can move through the [mounted sensor](../mount/README.md) by hand, clear of the extruder.

From the repository root on the Pi, run this **before starting the monitor service**. It reads the same two inputs with pull-ups as the [monitor](../monitor/cbio.py).

```bash
cd monitor
python3 install.py check-sensor
```

| What to do | What we saw on the tested harness |
| --- | --- |
| Leave the sensor empty | BCM27 LOW, red light on |
| Thread the sensor and hold still | BCM27 HIGH, red light off, motion value steady |
| Slide the filament slowly 30–50 mm | BCM27 stays HIGH, BCM17 changes repeatedly |
| Stop, then withdraw the filament | Motion settles at either level when still. BCM27 returns to LOW once clear. |

The switch may change briefly several times during insertion or removal. Look for the settled state. The motion signal shows activity in either direction and cannot tell you how much filament reached the nozzle.

Press **Ctrl+C** to release the inputs, then run `cd ..` to return to the repository root. A disconnected switch wire can read HIGH because of the pull-up. Confirm **both** loaded and empty states and a changing motion signal before relying on the monitor. If a check fails, shut down and isolate power again before inspecting the wiring.
