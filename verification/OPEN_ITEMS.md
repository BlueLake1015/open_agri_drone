# PT3 design review queue

**[Battery board routing study](ROUTING.md)** · Compare the Inset and Linked KiCad projects, 647 openings, two thicknesses and 200 contact cases. Both retain the unresolved pack interface.

**[Installed component review](INSTALLED.md)** · Inspect plug and wire models, the cap and LiDAR conflict, both battery scans, PCB ground coverage and restart results. Manufacture and operation remain on hold.

**[Combined F9P trial](COMBINED.md)** · Inspect five revised prints and two populated board trials together. The board and pack still interfere. All screened straight cable paths cross solid material. Manufacture and operation remain on hold.

**[Design trials and engineering handover](DIGITAL_BATCH.md)** · Compare 13 ribs, joint opening, thermal response, wiring faults and the revised J53 signal routing. The latest battery trial still has one board-to-pack conflict. Manufacturing and operation remain on hold.

**[Battery connector board trial](BATTERY_EDGE.md)** · The separate 3320
outline clears the board substrate in CAD. Both guides and twelve connector
columns still overlap the pack model. Manufacturing and operation remain on hold.

**[Battery bay trial](BATTERY_BAY.md)** · The separate editable mount and
cover clear both printed-part overlaps in the full scan. The battery board
still interferes with the pack. A local check found a contact at J9 P2
missing from the standard scan. Manufacturing and operation remain on hold.

**[Offline studies and local CAD](OFFLINE.md)** · The Studies tab covers
110 editable cylinders, the alternative 2131 spacer, plate and power
models, and eight disarmed simulator configurations. Use the updated
desktop for profile ZIP exports. Its reference assembly retains three battery conflicts.

**[Design handover](HANDOVER.md)** · The independent margin study retains all
three battery conflicts. The disarmed simulator returned all 280 archived
names after selected groups loaded. The desk includes named drafts,
24 additional dimension sheets and the P26–P73 review records.
Manufacturing and operation remain on hold.

## Current decisions for the combined trial

| Priority | What is still unresolved | Evidence to review |
|---|---|---|
| 1 | Confirm the 3410 case, mating position, both guides and every contact before altering 3320. The independent measurement includes J9 P2. | [18 regions at four mesh settings](installed/battery.csv) |
| 2 | Reconcile Step 20 insert assignments with the Step 21 LiDAR attachment. Confirm the three deeper battery board pockets against the actual insert process. | [Cap stack](installed/cap.csv) and [fixture comparison](installed/pockets.csv) |
| 3 | Verify terminal views, conductor size, insertion, wire lengths, stock and bend limits. Resolve ESC and side harness conflicts. | [Connector cases](installed/plugs.csv), [wire paths](installed/depth-5/paths.csv) and [electrical conflicts](combined/conflicts.csv) |
| 4 | Review the 3320 CAN return path, main board routing, R8 and jumper state, converter limits and real component models. | [Ground sampling](installed/returns.csv), [placement sensitivity](combined/registration.csv) and [strap cases](combined/strap.csv) |
| 5 | Confirm sensor revisions, startup decisions, component qualification, prices and rights. | [Sources](offline/sources.csv), [maintainer questions](handover/firmware.csv) and [restart behavior](installed/restart.json) |
| 6 | Establish the complete mass, actual loads and field criteria. Select the equipment, product, site and operator before application-specific review. | [Partial mass study](installed/distribution.json) and [validation plan](VALIDATION.md) |

## Earlier reference assemblies

The counts below refer to the named historical runs. The combined trial cleared the two print-to-pack conflicts and keeps the PCB-to-pack finding.

This queue covers the [clearance study](CLEARANCE.md), [interface study](INTERFACES.md), [seating review](SEATING.md) and [earlier combined review](DIGITAL_REVIEW.md).
The [verification record](README.md) contains the evidence and scope of each check.

The [offline engineering desk](DESK.md) covers the subsequent P12–P25
review. Its [gap measurements](desk/gaps.csv) show four gaps below
0.05 mm, two alternative head gaps near 0.297 mm and one face contact.
The [supplier register](desk/suppliers.csv) flags the S2L versus S2M1-R2
revision question and MR82 protocol ambiguity. Confirm these before
releasing any harness. The license inventory leaves vendor permissions
and native-library terms for version-specific review.

## Before releasing drawings or fabrication data

| Item | Evidence | What would close it |
| --- | --- | --- |
| Battery fit | [23 remaining regions across three pairs](clearance-study/regions.csv), covering 3410 against 2312, 2313 and 3320 | Identify the installed pack and connector revision, check the bounding surfaces against supplier drawings and confirm the mating stack. Repeat the scan on reviewed geometry. |
| Battery PCB | [120 drill entries](battery-drills.csv), [archive comparison](drill-history.csv) and [assembly hold](../docs/Manufacturing/PCB-Assembly-Guides/BC-PCB.md) | Reconcile the [two guide identifiers](interface-study/guide-ids.json). Confirm J9/J10 connector revision, termination method and finished plated hole tolerances with the supplier and fabricator. |
| Mount stack and joints | [Five housing reliefs](clearance-study/reliefs.csv) and five screw head proxies clear six pairs in the trial. [PS2/U4 proximity](fit-review/mount-drills.csv) remains open. | Validate the alternative head and the two original [flange contacts](detail-review/beams.csv), Step 6 head type and insert mismatch. Confirm actual lead and solder envelopes against the [2311 trial](lead-fit/leads.csv), the [modeled tube ends](interface-study/arms.csv), cover, aligned faces and 0.19 mm carrier gap. Check tolerances and preload before changing parts. |
| Attachment stack | [Reference](spacers/reference.csv) and [separate trial](spacers/trial.csv) | The [original-depth trial](integrated-review/spacers.csv) aligns all three patterns. Verify tolerance, engagement and preload before adoption. |
| Main board | [Reference conflicts](courtyards.json) and [separate spacing trial](main-spacing.json) | The separate [native trial](clearance-study/candidate.json) is clean with the recorded fills and provisional R8 fields. Verify the [seven placement assumptions](interface-study/separation.csv) including the translated F5 package, D6 height and J53 datum. Review LED3 routing and connector engagement. Confirm the parts and rerun KiCad and fit checks before adopting the trial. |
| Wiring | [21 flagged harnesses](harness.csv) and [pin comparison](harness-pins.csv) | The [side leads](clearance-study/harnesses.csv) have no shared direct wire gauge. Reconcile kit quantities and resolve the [four gauge mismatches and two unspecified gauges](harness-terminals.csv). Check the [HAR-0003 links](harness-ties.csv) and [wire quantities](harness-stock.csv). Resolve side J1 switched power and J14 power cable documentation. Confirm HM30 J15 and J17 connector views. Confirm main-board J7/J9 cable orientation, J36 Ethernet pairs, J41 signal directions and ESC contacts against the [device review](endpoints.csv). Confirm both ends, conductor grades, lengths and continuity. |
| Purchased components | [Sourcing review](sourcing.csv) | Resolve [main-board R8](resistor-values.csv) (100 kΩ value, 10 kΩ legacy field and part code). Replace [sample tiers](clearance-study/candidates.csv) with reviewed quotes and qualify the 89 candidates against circuit requirements. Verify manufacturer codes, case aliases and land patterns before ordering. |
| Fasteners | [22 assembly steps](detail-review/fastener-steps.csv) and [36 BOM items](detail-review/fastener-totals.csv) | Confirm [eight Step 12 locations](interface-study/step12.csv) and FAST-015 quantities for the switches and flight controller against kit contents. The Step 20 [groove](clearance-study/seal.json) measures 1,091.72 mm along its centerline. Confirm FAST-036 stock unit and allowances. |
| Manufacturing package | [Inspection exports](board-proofs.csv) and blank mechanical worksheets | Define acceptance tolerances and resolve the preceding reviews before releasing plots, drills, machine placement files or drawings. |

## Other digital work

- **Mass and mechanics.** The [clearance budget](clearance-study/budget.json) leaves 29 CAD instances without mass. The [tensor scenarios](clearance-study/distribution.json) include 13 estimated prints, leaving 16 uncovered. Confirm the nine assumed sleeve, latch and plate masses. Obtain centers and distributions for the nine grouped instances as well as mass properties of the remaining and unmodeled items. Resolve nested purchased assemblies and obtain process-specific data for printed parts. Add joint behavior, actual load cases and boundary conditions before assembly-level structural, thermal, modal and fatigue analysis.
- **Design editing.** Extend native sketches to remaining vendor-neutral mounts, covers and joints. The [sketch editor](../profiles/frame/README.md) handles ten parts, with the original molded cable passage retained for 2131. The [3D viewer](../profiles/README.md#combined-review-and-offline-3d-editor) edits mass inputs. The clearance profile adds subtractive geometry and the surface example adds planar pads for eight printed designs. The contour and bore layout examples extend imported bodies. The desktop ZIP can regenerate an independent model through local CAD tools. Full native body histories remain incomplete.
- **Electronics.** Collect supplier models and operating limits for board-level power, thermal, fault, signal-integrity and circuit studies. The [isolated indicator checks](interface-study/indicators.csv) use fixed drop assumptions. The [RC transient checks](clearance-study/pulls.csv) use isolated pull-ups. Full board behavior remains untested.
- **Firmware.** The [source rebuild](firmware-build/README.md) matches the archived image. The read-only trial removes the linker warning and the native test suite passes. The [source comparison](DETAIL_REVIEW.md#firmware-documentation) explains ten of the 14 differences. Resolve both voltage ranges, the missing PWM enum entry, the avoidance bit and linker adoption separately. The [expanded disarmed run](clearance-study/sitl.json) checks 66 readbacks. The [host probe](clearance-study/branches.json) finds inconsistent PWM classification for the archived value. The [group inventory](handover/groups.json) retrieves the 11 previously unanswered names. Embedded runtime and whole-system simulation remain open.

## Physical work

Use the [hardware and agricultural validation plan](VALIDATION.md) to record evidence.

The digital reviews do not establish physical clearance, electrical behavior,
durability, flight performance, agricultural suitability or compliance. These
remain separate hardware validation and field assessment activities.
