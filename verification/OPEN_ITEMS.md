# PT3 design review queue

This queue applies to the [fit-review candidate](../profiles/fit-review/profile.yaml).
The [verification record](README.md) contains the evidence and scope of each check.

## Before releasing drawings or fabrication data

| Item | Evidence | What would close it |
| --- | --- | --- |
| Battery fit | [23 regions across three pairs](battery-fit/contacts.csv), covering 3410 against 2312, 2313 and 3320 | Identify the installed pack and connector revision, check the bounding surfaces against supplier drawings and confirm the mating stack. Repeat the scan on reviewed geometry. |
| Mount stack and joints | The concentric landing gear trial cleared six numerical overlaps. Enclosure hinges and the controller carrier remain open. | Resolve the 0.19 mm nominal carrier gap and obtain fits, fastener dimensions, preload assumptions and tolerances. Classify each residual intersection. |
| Attachment stack | [Reference](spacers/reference.csv) and [separate trial](spacers/trial.csv) | Review the bottom plate correction independently of spacer depth changes. Verify surrounding geometry and fastener engagement before adoption. |
| Main board | [Reference conflicts](courtyards.json) and [separate spacing trial](main-spacing.json) | Check the five remaining trial footprint warnings. Review changed C12 and J53 drills, trace entry, connector engagement and populated geometry. Confirm the parts and rerun KiCad and fit checks before adopting the trial. |
| Wiring | [19 flagged harnesses](harness.csv) and [pin comparison](harness-pins.csv) | Confirm J7/J9 cable orientation, J36 Ethernet pairs, J41 signal directions and ESC contacts against the [device review](endpoints.csv). Confirm both ends, conductor grades, lengths and continuity. |
| Purchased components | [Schematic comparison](components.csv) | Review 106 schematic references without part-number candidates, including seven jumpers. Verify manufacturer codes, case aliases and land patterns before ordering. |
| Manufacturing package | Historical board production folders | Generate a new revision with traceable plots, drills, placement files, drawings and inspection records after the preceding reviews. |

## Other digital work

- **Mass and mechanics.** Provide masses and centers for the 53 omitted CAD instances and unmodeled items. Resolve nested purchased assemblies and obtain process-specific data for printed parts. Add joint behavior, actual load cases and boundary conditions before assembly-level structural, thermal, modal and fatigue analysis.
- **Design editing.** Extend native sketches to remaining vendor-neutral mounts, covers and joints. The current controls expose only selected stock, plate, bore, placement and BOM choices. An integrated 3D configurator remains open.
- **Electronics.** Collect supplier models and operating limits for board-level power, thermal, fault, signal-integrity and circuit studies. The bench SPICE lesson covers passive teaching boards only.
- **Firmware.** The [source rebuild](firmware-build/README.md) matches the archived image. Review the linker warning and establish repeatable embedded regression tests. No runtime validation has been performed.

## Physical work

The digital reviews do not establish physical clearance, electrical behavior,
durability, flight performance, agricultural suitability or compliance. These
remain separate hardware validation and field assessment activities.
