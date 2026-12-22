# PT3 design review queue

This queue applies to the [seating review](SEATING.md) and the [earlier combined review](DIGITAL_REVIEW.md).
The [verification record](README.md) contains the evidence and scope of each check.

## Before releasing drawings or fabrication data

| Item | Evidence | What would close it |
| --- | --- | --- |
| Battery fit | [23 regions across three pairs](battery-fit/contacts.csv), covering 3410 against 2312, 2313 and 3320 | Identify the installed pack and connector revision, check the bounding surfaces against supplier drawings and confirm the mating stack. Repeat the scan on reviewed geometry. |
| Battery PCB | [120 drill entries](battery-drills.csv), [archive comparison](drill-history.csv) and [assembly hold](../docs/Manufacturing/PCB-Assembly-Guides/BC-PCB.md) | Confirm J9/J10 connector revision, termination method and finished plated hole tolerances with the supplier and fabricator. |
| Mount stack and joints | [34 remaining regions](seating-review/regions.csv) and [PS2/U4 proximity](fit-review/mount-drills.csv) | Resolve the two [screw flange contacts](detail-review/beams.csv), Step 6 head type and insert mismatch. Confirm actual lead and solder envelopes against the [2311 trial](lead-fit/leads.csv), the [socket transitions](seating-review/arms.csv), cover, aligned faces and 0.19 mm carrier gap. Check tolerances and preload before changing parts. |
| Attachment stack | [Reference](spacers/reference.csv) and [separate trial](spacers/trial.csv) | The [original-depth trial](integrated-review/spacers.csv) aligns all three patterns. Verify tolerance, engagement and preload before adoption. |
| Main board | [Reference conflicts](courtyards.json) and [separate spacing trial](main-spacing.json) | The capacitor warnings depend on library format. Confirm the [four inferred groups](populated/centers.csv), obtain the F5, D6 and J53 models, and review the LED3 trace and connector engagement. Confirm the parts and rerun KiCad and fit checks before adopting the trial. |
| Wiring | [21 flagged harnesses](harness.csv) and [pin comparison](harness-pins.csv) | Resolve the [four gauge mismatches and two unspecified gauges](harness-terminals.csv). Check the [HAR-0003 links](harness-ties.csv) and [wire quantities](harness-stock.csv). Resolve side J1 switched power and J14 power cable documentation. Confirm HM30 J15 and J17 connector views. Confirm main-board J7/J9 cable orientation, J36 Ethernet pairs, J41 signal directions and ESC contacts against the [device review](endpoints.csv). Confirm both ends, conductor grades, lengths and continuity. |
| Purchased components | [Sourcing review](sourcing.csv) | Resolve [main-board R8](resistor-values.csv) (100 kΩ value, 10 kΩ legacy field and part code). Qualify the 89 candidates against circuit requirements. Verify manufacturer codes, case aliases and land patterns before ordering. |
| Fasteners | [22 assembly steps](detail-review/fastener-steps.csv) and [36 BOM items](detail-review/fastener-totals.csv) | Confirm Step 12 FAST-015 quantities for the switches and flight controller and Step 20 FAST-036 strip length and unit. |
| Manufacturing package | [Inspection exports](board-proofs.csv) and blank mechanical worksheets | Define acceptance tolerances and resolve the preceding reviews before releasing plots, drills, machine placement files or drawings. |

## Other digital work

- **Mass and mechanics.** The [grouped budget](seating-review/budget.json) leaves 42 CAD instances without mass. The separate [print scenario](seating-review/printing.json) estimates 13 printed bodies. Obtain centers and distributions for the nine grouped instances as well as mass properties of the remaining and unmodeled items. Resolve nested purchased assemblies and obtain process-specific data for printed parts. Add joint behavior, actual load cases and boundary conditions before assembly-level structural, thermal, modal and fatigue analysis.
- **Design editing.** Extend native sketches to remaining vendor-neutral mounts, covers and joints. The [sketch editor](../profiles/frame/README.md) handles nine parts, with the original molded cable passage retained for 2131. The [3D viewer](../profiles/README.md#combined-review-and-offline-3d-editor) edits mass inputs. Interactive geometric regeneration still requires the CAD tools.
- **Electronics.** Collect supplier models and operating limits for board-level power, thermal, fault, signal-integrity and circuit studies. The bench SPICE lesson covers passive teaching boards only.
- **Firmware.** The [source rebuild](firmware-build/README.md) matches the archived image. The read-only trial removes the linker warning and the native test suite passes. The [source comparison](DETAIL_REVIEW.md#firmware-documentation) explains ten of the 14 differences. Resolve both voltage ranges, the missing PWM enum entry, the avoidance bit and linker adoption separately. Embedded runtime and whole-system simulation remain open.

## Physical work

The digital reviews do not establish physical clearance, electrical behavior,
durability, flight performance, agricultural suitability or compliance. These
remain separate hardware validation and field assessment activities.
