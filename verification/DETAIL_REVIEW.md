# PT3 mount hardware, sketches and firmware review

22 December 2026 · [Open items](OPEN_ITEMS.md) · **Fabrication remains on hold**

## Main board mount

The [2311 inventory](detail-review/hardware.csv) identifies all 34 bodies
by STEP labels and assembly coordinates. Only body 33 is the printed
adapter. The other bodies are 16 inserts, 12 screws and five vibration
spacers. These visualization bodies do not add procurement quantities.

The [16 bore axes](detail-review/stacks.csv) match eleven upper inserts
and five lower inserts. Seven upper positions have modeled screws.
All five lower positions have a screw and a spacer. Their axes match the
five upper plate holes within 0.000001 mm in the model. The screw and
insert Z extents intersect over 2.4 mm at each lower location. Actual
thread engagement and preload remain unknown.

[Comparing each lower screw with each beam](detail-review/beams.csv)
reproduced both [assembly scan regions](seating-review/regions.csv).
Indices are zero-based. The measured axis distances use only the segment
from the head extremity to the underside of the spacer.

| Screw solid | Beam | Axis to beam | Head diameter | Solid overlap |
| --- | --- | ---: | ---: | ---: |
| 26 | 1211, long beam | 3.147136 mm | 6.9 mm | 0.270486 mm³ |
| 27 | 1212, second instance | 3.147136 mm | 6.9 mm | 0.270486 mm³ |

Both regions lie in the flange band below the spacer, between Z 17.4555
and 18 mm. The independent check exports just the two intersections as
`flange-contacts.step` and verifies the solids on reimport. The 13 open
pairs in the [seating profile](SEATING.md) remain unchanged.

[Step 6](../docs/Manufacturing/Manufacturing-Guide.md#step-6-install-the-main-pcb-mount)
lists flanged button heads, then describes flat heads. The model labels
match the FAST-014 screw code 97654A674. The insert names refer to
ruthex parts and their modeled envelopes are about 4 mm high. The
[BOM](../bom/fasteners.yaml) calls for FAST-024, McMaster 94180A331,
described as 3.8 mm. Confirm the parts and geometry before changing the stack.

## Assembly fasteners

The [step register](detail-review/fastener-steps.csv) maps 65 declarations
in 22 parts lists to [36 BOM lines](detail-review/fastener-totals.csv).
All 35 lines with explicit quantities sum to the BOM count. The separate
prose check counts explicit phrases such as “4x Screw 12” in assembly
instructions. It ignores illustrations, unnumbered uses and routing notes.
A partial count cannot establish a shortage.

- **FAST-015, Step 12.** The list and BOM specify four M2×5 screws. The
  Ethernet switch and flight controller instructions each call for four.
  Confirm which parts and quantities apply at both locations.
- **FAST-036, Step 20.** The BOM lists one seal strip. The guide names an
  8 mm diameter but gives no quantity in the parts list. Verify the length
  and purchase unit.
- **FAST-014.** The 23 listed screws split across Steps 6, 12 and 16 as
  5, 14 and 4. The 12 embedded in 2311 correspond by count to the five
  lower positions and the seven main board positions in Step 12.

## Editable geometry

The [offline editor](../profiles/frame/README.md) handles nine sketches.
It can add or remove circular holes, move paired endpoints and adjust arc
points on the perimeter and cutouts. CAD regeneration and validation run
locally in Python. The [bottom spacer](../profiles/spacers/sketches/2131.json)
uses its flat end as the editable section. The reference STEP supplies the
molded wiring passage. The builder compares the protected section before
transplanting the passage and checks volume and openings after STEP export.

At 30 mm depth the regenerated 2131 model has 61 faces. Area and volume
agree with the original within 0.001 mm² and 0.001 mm³. In the separate
[spacer trial](../profiles/spacers/profile.yaml), the 28 mm model produced a
closed mesh of 24,426 triangles. All four PCB substrates matched their
KiCad exports. The [three spacer patterns](detail-review/spacers.csv) aligned
within 0.000037 mm. These numerical checks do not establish physical clearance.

## Firmware documentation

The [original audit](seating-review/parameters.json) reports 14 differences.
The [source comparison](detail-review/parameter-context.json) accounts for
all 14 at the archived revision. It assumes the standard quad frame.
Ten differences have a documentation or source explanation. **Four remain
open.** No parameters or firmware images changed.

| Entries | Count | Evidence in the pinned source |
| --- | ---: | --- |
| ATC_RAT_YAW_FLTE and ATC_RAT_YAW_P | 2 | The JSON parser retained helicopter ranges for 22 archived rate parameters. All 22 values fall within [multicopter ranges](https://github.com/ArduPilot/ardupilot/blob/20622a390035d439268cb40583b8fb62c033ed50/libraries/AC_AttitudeControl/AC_AttitudeControl_Multi.cpp#L12-L285). See [controller selection](https://github.com/ArduPilot/ardupilot/blob/20622a390035d439268cb40583b8fb62c033ed50/ArduCopter/system.cpp#L441-L454). |
| ATC acceleration examples, ATC_RATE_Y_MAX and two MOT_SPIN entries | 6 | Within numeric ranges but different from labeled examples. |
| SERIAL3_BAUD and SERIAL5_BAUD | 2 | Both follow the [general serial mapping](https://github.com/ArduPilot/ardupilot/blob/20622a390035d439268cb40583b8fb62c033ed50/libraries/AP_SerialManager/AP_SerialManager.cpp#L737-L770). Port and peer support remain untested. |
| MOT_BAT_VOLT_MAX and MOT_BAT_VOLT_MIN | 2 | Both exceed the [documented ranges](https://github.com/ArduPilot/ardupilot/blob/20622a390035d439268cb40583b8fb62c033ed50/libraries/AP_Motors/AP_MotorsMulticopter.cpp#L63-L81). |
| MOT_PWM_TYPE | 1 | The archived value is absent from both the documentation and [source enum](https://github.com/ArduPilot/ardupilot/blob/20622a390035d439268cb40583b8fb62c033ed50/libraries/AP_Motors/AP_Motors_Class.h#L360-L373). |
| OA_OPTIONS | 1 | The [enum](https://github.com/ArduPilot/ardupilot/blob/20622a390035d439268cb40583b8fb62c033ed50/libraries/AC_Avoidance/AP_OAPathPlanner.h#L77-L82) declares the selected bit. Its intended effect on this target remains unconfirmed. |

## Repeat the checks

Use the [workspace environment](../START_HERE.md) and a fresh output path
for each audit. The first three commands return 1 for the recorded findings.
The firmware comparison needs the [verified checkout and parser environment](SEATING.md#repeat-the-checks).
Its `source_context` field contains the additional evidence.

```sh
python -m quiver.mount_hardware --output build/mount-hardware
python -m quiver.fastener_review --output build/fasteners
python -m quiver.parameter_review --context --python build/param-env/bin/python --output build/parameters-with-context.json
python -m quiver.variant editor spacers
python -m quiver.variant build spacers --parts --board-fit --cli kicad-cli
```
