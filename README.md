# CraftBot 2 filament monitor

This project is a complete filament monitoring system for Craftbot+ and Craftbot2 printers utilizing a BigTreeTech SFS v2.1 filament monitor and a Rasberry Pi. A Raspberry Pi watches the filament and asks the printer to pause if the spool runs out or the filament stops moving during extrusion. An alert notification is sent to the user immediantly. The user can then clear the problem, prime if needed, and manually continue on the CraftBot.

[Build the mount](mount/README.md) · [Wire the sensor](docs/wiring.md) · [Install on the Pi](docs/setup.md) · [Use the monitor](docs/operation.md) · [Email or SMS alerts](docs/alerts.md) · [Test results](docs/validation.md)

<p align="center">
  <a href="photos/IMG_0987.jpeg"><img src="photos/IMG_0987.jpeg" width="32%" alt="Purple filament feeds from the spool through the sensor and follows the clear tube to the CraftBot extruder."></a>
  <a href="photos/IMG_0988.jpeg"><img src="photos/IMG_0988.jpeg" width="32%" alt="Front view of the BIGTREETECH sensor aligned with the factory guide on the printed sleeve."></a>
  <a href="photos/IMG_0989.jpeg"><img src="photos/IMG_0989.jpeg" width="32%" alt="Side view of the sensor connector, cable routing and sleeve on the original steel arm."></a>
</p>

The filament feeds up from the spool through the stock guide and sensor, then follows the clear tube to the extruder. Select a photo for a closer look.

## What you need

| Part | Tested configuration |
| --- | --- |
| Printer | One single-extruder CraftBot 2, pr3Dator **1.1.12701** |
| Computer | Raspberry Pi **3 Model B** Rev 1.2, Raspbian 12, Python 3.11, systemd |
| Sensor | BIGTREETECH Smart Filament Sensor **SFS V2.1**, four-wire harness |
| Mount | [Printable sleeve](mount/Sleeve.stl), three M3 screws, the stock arm, guide and nut |
| Connections | USB stick in the CraftBot, separate USB data cable to the Pi, 3.3 V sensor wiring |

The Pi reads temperature and position over the cable. The CraftBot reads the print file locally. 

## Build and check

![The printed sleeve in teal holds the filament sensor directly above the CraftBot’s original guide. The front and rear views show the filament path and mounting screws.](mount/Mount-guide.png)

The sleeve fits over the factory steel arm without drilling. The short blue tube between guide and sensor is optional. The tested build left a small open gap there.

1. **Measure first.** Compare the [arm and insert dimensions](mount/README.md) or print the [sleeve fit check](mount/Sleeve-fit.stl) and [insert gauge](mount/Insert-gauge.stl). The [editable design](mount/Sleeve.sculta) is included.
2. **Wire with power disconnected.** Follow the [pin diagram and hand-feed test](docs/wiring.md). Verify the two signal wires on your own harness.
3. **Follow the [setup guide](docs/setup.md).** It includes an optional [cold motion test](examples/README.md) and a first installation in observation mode. Enable automatic pauses only after checking the readings.
4. **Print normally from the USB stick.** Use the [operating guide](docs/operation.md) to confirm tracking, change modes or recover from a pause.
5. **Optional — [set up email or SMS alerts](docs/alerts.md).** A separate service on the Pi tells you which printer reported a jam or runout and whether the printer acknowledged the pause. The monitor keeps working if the network goes down.

> [!WARNING]
> Stay at the printer. A jam can stop extrusion before the Pi detects it. Pause locally if filament pulls tight or the feeder struggles. Heaters may remain hot while parked. The Pi never resumes a print.

## Testing and trials

On a supervised PLA print, the monitor paused for **a real runout, a simulated jam and an actual crossed loop on the spool**. A separate manual pause caused no extra pause. Checked startup after a Pi reboot and reconnection after cycling the printer’s power. See the [measurements and limitations](docs/validation.md).

The software checks for the specific board, USB device and firmware above. Multiple printers, other Pi models and TPU still need testing. The new installer and terminal test have been checked offline. The four service files match the ones used in the physical trial.

## Project files

- [Monitor, installer and systemd unit](monitor/) · [Offline tests](tests/)
- [Assembly model](mount/Assembly-reference.glb) · [Mount and print settings](mount/) · [Wiring diagram](docs/wiring.svg)
- [Build photos and contribution notes](photos/) · [Report an issue](https://github.com/biogoly/craftbot-filament-monitor/issues)

This is an independent community project. Please omit serial numbers, station files, credentials and private logs from issues.

## Licenses

© 2026 biogoly. The Python programs, tests, systemd unit and sample G-code use the [MIT License](LICENSE). The mount design, printable models, assembly model, diagrams and written documentation use [Creative Commons Attribution 4.0 International](LICENSE-CC-BY-4.0.txt).

For the [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) material, credit [CraftBot 2 filament monitor by biogoly](https://github.com/biogoly/craftbot-filament-monitor), link the license and indicate any changes. Third-party products, trademarks and linked references belong to their respective owners.
