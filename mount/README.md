# Slide-on sensor mount for the CraftBot 2

**Print one [Sleeve.stl](Sleeve.stl).** The teal part in the drawing slides over the original steel arm. The factory filament guide and nut hold it in place. This revision (R2) fit one CraftBot 2 and ran through a supervised PLA print without drilling the steel.

![Front and rear views of the BIGTREETECH SFS V2.1 on the steel arm. Filament travels up from the spool through the stock guide and sensor to the extruder.](Mount-guide.png)

The drawing shows an optional short PTFE link. On the tested printer, the lower fitting had a short stub with an open gap above the stock guide. Check that the filament feeds straight through both openings.

## Check the fit

Use the original arm, guide, nut and frame screw. You will also need three M3 screws for the brass inserts on the back of the BIGTREETECH SFS V2.1.

| Check on your machine | Dimensions used for R2 |
| --- | --- |
| Steel arm | 60 × 20 × 1.7 mm, with 40 mm between hole centers |
| Guide and frame holes | 5 mm at the guide, 3 mm at the frame |
| Stock guide | 9.5 mm outside diameter, 12 mm tall |
| Clearance toward the cabinet | At least 18 mm from the guide center to the cabinet edge |
| Sensor insert spacing | 25 mm across and 12 mm vertically |
| Flat rear face to filament centerline | 16 mm |

If your measurements differ, try either of these optional checks first.

- [Insert-gauge.stl](Insert-gauge.stl) checks all three inserts. Hold the gauge against the back of the sensor with the cable on the right and the vertical pair of holes on the left. Check alignment by eye. The gauge is only 1.6 mm thick, so leave the screws out.
- [Sleeve-fit.stl](Sleeve-fit.stl) checks just the foot. Try the steel arm in the 20.6 × 2.2 mm channel, then check the 10.3 mm guide opening and 17 mm nut opening. Remove this piece before installing the full mount.

## Slice and print

Import in millimeters at 100% scale. The complete part measures **36 × 74.7 × 32 mm** in its supplied print orientation. Keep the broad rear face flat on the bed with the steel slot standing upright.

The reference PLA slice used a 0.4 mm nozzle, 0.20 mm layers, a 0.18 mm first layer, four perimeters, 25% infill and no supports. PrusaSlicer estimated about 12 g and 75 minutes. Use your printer's established PLA temperatures.

## Install

1. With the printer cool, switched off and unplugged, remove the arm and take out the stock guide and nut. Keep the frame screw.
2. Slide the **5 mm hole end** of the steel into the open end of the sleeve. Center the guide opening over that hole. The 3 mm frame hole stays exposed.
3. Refit the guide from above and the nut from below. They clamp directly against the steel. Check for twisting or rocking that would shift the filament path. Tightening the nut harder cannot correct play in the channel.
4. Check how far each M3 screw projects through the **3.2 mm backplate** against the usable depth of the insert. The sample screws measured 9 mm **including the head**. Measure the threaded length separately before buying replacements. The heads must span the 5.4 × 3.6 mm slots.
5. Align the sensor's brass inserts with the slots. Start the three screws by hand, center the lower fitting over the guide and tighten gently. Stop if a screw bottoms out. Leave the recessed black case screw alone.
6. Reattach the arm using the original frame screw. Route the upper tube toward the extruder. Check free spool rotation, filament feed from both edges of the spool, cable slack and clearance along the carriage path before printing.

## Adapt the design

[Sleeve.sculta](Sleeve.sculta) contains the editable mount in millimeters. Adjust the dimensions near the top for a different arm or sensor. [Steel-reference.sculta](Steel-reference.sculta) models the existing metal arm. The [3D assembly reference](Assembly-reference.glb) includes illustrative hardware and tubing for checking placement.
