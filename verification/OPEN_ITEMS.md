# PT3 design review queue

This queue applies to the [fit-review candidate](../profiles/fit-review/profile.yaml).
The [verification record](README.md) contains the evidence and scope of each check.

## Before releasing drawings or fabrication data

| Item | Evidence | What would close it |
| --- | --- | --- |
| Battery fit | [Static scan](fit-review/pairs.csv), especially 3410 against 2312, 2313 and 3320 | Identify the installed pack and connector revision, check the bounding surfaces against supplier drawings and confirm the mating stack. Repeat the scan on reviewed geometry. |
| Mount stack and joints | Lower-plate seats, tube joints, enclosure hinges and controller carrier | Resolve the 0.19 mm nominal carrier gap and obtain fits, fastener dimensions, preload assumptions and tolerances. Classify each residual intersection. |
| Main board | [Five projected spacing errors](courtyards.json), [nine library warnings](findings.csv) | Compare the package limits and component placement with the land patterns and assembly process. Recheck all outlines without exclusions. |
| Wiring | [Harness flags](harness.csv) | Resolve repeated pin labels and missing tables against a controlled wiring source. Check both ends, conductor grades, lengths and continuity. |
| Purchased components | [Schematic comparison](components.csv) | Resolve footprint aliases and procurement codes and confirm the exact MPNs and package drawings. |
| Manufacturing package | Historical board production folders | Generate a new revision with traceable plots, drills, placement files, drawings and inspection records after the preceding reviews. |

## Other digital work

- **Mass and mechanics.** Provide masses and centers for the 53 omitted CAD instances and unmodeled items. Resolve nested purchased assemblies and obtain process-specific data for printed parts. Add joint behavior, actual load cases and boundary conditions before assembly-level structural, thermal, modal and fatigue analysis.
- **Design editing.** Extend native sketches to remaining vendor-neutral mounts, covers and joints. The current controls expose only selected stock, plate, bore, placement and BOM choices. An integrated 3D configurator remains open.
- **Electronics.** Collect supplier models and operating limits for board-level power, thermal, fault, signal-integrity and circuit studies. The bench SPICE lesson covers passive teaching boards only.
- **Firmware.** Identify the precise custom patch set, compiler, build options and environment for the archived development image. Compare an independent build and establish repeatable embedded regression tests.

## Physical work

The digital reviews do not establish physical clearance, electrical behavior,
durability, flight performance, agricultural suitability or compliance. These
remain separate hardware validation and field assessment activities.
