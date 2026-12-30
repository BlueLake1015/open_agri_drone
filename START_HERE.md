# Quiver PT3 workspace

**[Battery board routing study](verification/ROUTING.md)** · Compare the Inset and Linked KiCad projects, 647 openings, two thicknesses and 200 contact cases. Both retain the unresolved pack interface.

**[Installed component review](verification/INSTALLED.md)** · Inspect plug and wire models, the cap and LiDAR conflict, both battery scans, PCB ground coverage and restart results. Manufacture and operation remain on hold.

**[Combined F9P trial](verification/COMBINED.md)** · Inspect five revised prints and two populated board trials together. The board and pack still interfere. All screened straight cable paths cross solid material. Manufacture and operation remain on hold.

**[Design trials and engineering handover](verification/DIGITAL_BATCH.md)** · Compare 13 ribs, joint opening, thermal response, wiring faults and the revised J53 signal routing. The latest battery trial still has one board-to-pack conflict. Manufacturing and operation remain on hold.

**[Quadratic battery mount study](verification/QUADRATIC.md)** · Compare 384
static cases and rebuild the experimental ribbed mount. Its predicted
movement is lower than the thicker trial. The board and pack still
interfere. Manufacturing and operation remain on hold.

**[Frame and battery bay study](verification/STRUCTURAL.md)** · Compare four
designs, rebuild the editable bare board and inspect 49 mounting poses.
The thicker prints remain experimental. The populated board still
intersects the pack. Manufacturing and operation remain on hold.

**[Battery connector board trial](verification/BATTERY_EDGE.md)** · The separate 3320
outline clears the board substrate in CAD. Both guides and twelve connector
columns still overlap the pack model. Manufacturing and operation remain on hold.

**[Battery bay trial](verification/BATTERY_BAY.md)** · The separate editable mount and
cover clear both printed-part overlaps in the full scan. The battery board
still interferes with the pack. A local check found a contact at J9 P2
missing from the standard scan. Manufacturing and operation remain on hold.

**[Offline studies and local CAD](verification/OFFLINE.md)** · The Studies tab covers
110 editable cylinders, the alternative 2131 spacer, plate and power
models, and eight disarmed simulator configurations. Use the updated
desktop for profile ZIP exports. Its reference assembly retains three battery conflicts.

**[Design handover](verification/HANDOVER.md)** · The independent margin study retains all
three battery conflicts. The disarmed simulator returned all 280 archived
names after selected groups loaded. The desk includes named drafts,
24 additional dimension sheets and the P26–P73 review records.
Manufacturing and operation remain on hold.

**[Offline engineering desk](verification/DESK.md)** · Open the generated `index.html`
to configure profiles and review the 3D assembly, 31 nominal sheets, 108
partial mass cases, purchasing, service records and application questions.
The clearance snapshot still has three battery conflicts. The two arm and
two guide gaps are below 0.05 mm. The enclosure contacts the cover.

**[Clearance study](verification/CLEARANCE.md) · HOLD for manufacture and operation.**
The separate trial has three remaining overlapping pairs, all involving
the battery. Its mass scenario covers 65 of 81 instances. The native PCB
comparison passed ERC and DRC with no warnings. The original boards and
fastener list remain active. See the study for assumptions and repeat commands.

The active project in `open_agri_drone` is the Quiver PT3 Dev-Kit. The branch
`pt3/workspace` starts at [Arrow commit 0369b57](https://github.com/Arrow-air/project-quiver/tree/0369b5709471519e26dd1567eeefb281d13db6d1).
This is a development snapshot. The [verification report](verification/README.md)
records the board corrections, seven remaining footprint warnings, five projected courtyard conflicts and mechanical review
results. The main, battery and carrier board archives predate local artwork changes.

## Earlier interface study

See the [digital interface comparison](verification/INTERFACES.md) and
[hardware and agricultural validation plan](verification/VALIDATION.md).
The separate profile contains trial geometry. All PCB exports remain on hold.

## Mount and firmware review

Read the [hardware findings](verification/DETAIL_REVIEW.md) before relying
on the Step 6 or Step 12 materials lists. Four firmware questions remain
after comparing the source metadata. For a new [ten-part sketch editor](profiles/frame/README.md),
use an unused profile name and open the HTML file printed by the last command.

```sh
python -m quiver.variant create workbench
python -m quiver.variant sketch workbench all
python -m quiver.variant editor workbench
```

## Seating and wiring review

Read the [seating results](verification/SEATING.md). The optional profile
aligns nominal planes at the hinges, hubs and radar, leaving 13 overlapping
pairs and 34 regions. The wiring review adds conductor range checks. Run
the following with the project environment active for a rotatable model,
mass worksheet and printed-part estimate. The command returns 1 for open
contacts. Open `assembly.html` in the printed directory.

```sh
python -m quiver.variant build seating-review --interference --jobs 4 --viewer --print-budget --joints
```

## Previous combined review

Read the [digital results](verification/DIGITAL_REVIEW.md) and
[remaining work](verification/OPEN_ITEMS.md). The combined profile clears
one of the earlier 23 overlap pairs under an assumed lead length. The 22
remaining pairs and 47 contact regions are visible in the review reports.
Use the [3D viewer and mass worksheet](profiles/README.md#combined-review-and-offline-3d-editor)
to inspect the selected assembly. The geometry trials preserve the source models.
The spacing copy and enclosure example remain separate.

## Open the project

Open [Quiver-PT3.code-workspace](Quiver-PT3.code-workspace) from this directory.
The virtual environment was recreated here with Python 3.12. The editor's
**Quiver: quick file checks and labs** task checks the source inventory, board
report reader, firmware packages, parts data and offline lessons. The default
test task also loads two full CAD assemblies and can take several minutes.

For a new checkout, create an environment from the repository root.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -e './src[dev]' -c src/constraints.txt
```

With the environment installed, run the following from the root.

```sh
. .venv/bin/activate
python -m pip check
python -m quiver.bom validate
python -m quiver.bom render --check
python -m pytest -q src/tests labs
```

KiCad checks run separately and require KiCad 9. See [the results and
commands](verification/README.md#board-checks). Passing Python tests alone
does not establish electrical correctness or flight readiness.

## Customize your own design

Edit [the custom profile](profiles/custom/profile.yaml) and run
`python -m quiver.variant build custom` for the selected BOM, source
inventory and changes. Use `python -m quiver.variant fork custom all` for
editable copies of the active mechanical models, KiCad projects and harness
sections. The [profile guide](profiles/README.md) describes the configuration
fields and the separate geometry, board and assembly checks.

## Check PCB fit

The reference 3331 model conflicts with the active KiCad layout and its
mounting plates. Run the [V1.4 candidate](profiles/interface-v14/profile.yaml)
with KiCad 9 to review a placement correction separately.

```sh
python -m quiver.variant build interface-v14 --parts --boards --board-fit
```

Open `review.md` under the printed output directory. The [board fit
record](verification/README.md#board-fit) gives the reference comparison
and limits of the checks.

The combined board review currently exits 1. Check the [sourcing review](verification/sourcing.csv)
for main-board R8 and the [drill report](verification/battery-drills.csv)
before ordering the battery board. Five component courtyard
conflicts and 21 harness IDs requiring review are documented in the report.
The [device comparison](verification/endpoints.csv) checks the selected
F9P, HM30 and CubeNode ETH ports. The inherited J7/J9 diagrams disagree with
the corrected board labels. Both cables remain on hold.
The [spacer trial](profiles/README.md#attachment-spacers) tests a
separate correction to the bottom plate placement.
The [separate main-board trial](verification/README.md#main-board-spacing-trial)
clears all five projected conflicts with no change to the drill pattern.
Its seven surface-mount placements need populated CAD review.
Run `python -m quiver.drill_history` to compare battery J9 and J10 against the
two archived drill files. See the [finish review](verification/README.md#battery-drill-history).

## Review the placed assembly

Use `python -m quiver.variant build fit-review --parts --interference` for the
repaired geometry. For partial mass and inertia run
`python -m quiver.variant build mass-study --mass`. See [plate analysis and
review packaging](profiles/README.md#additional-engineering-studies).
The [offline report](profiles/README.md#assembly-interference-and-partial-mass)
lists overlaps and incomplete CAD checks. Select an interface to inspect
each region's volume, solid indices and bounds. See the [location review](verification/README.md#locating-all-23-overlaps). Expect exit code 1 on this
profile. The mass report covers a subset of the placed parts.

To compare the seven converter lead contacts at the main PCB mount, run
`python -m quiver.variant build devkit --mount-fit` (expected exit 1), then
`python -m quiver.variant build lead-fit --mount-fit`. The [trial](profiles/README.md#converter-lead-trial)
uses an assumed length for digital comparison only.

To inspect the battery contacts or edit a side spacer, run the following.

```sh
python -m quiver.variant build battery-fit --battery-fit
python -m quiver.variant editor spacers
python -m quiver.variant build spacers --parts --board-fit
```

The first command reports the three unresolved battery overlaps and
returns 1. The last command requires KiCad 9. These profiles are separate
experiments. Neither changes the reference placement.

## Edit frame geometry

Run `python -m quiver.variant editor frame` and open the resulting HTML.
The [frame guide](profiles/frame/README.md) explains how to keep edits and
generate checked models, beam views and an assembly. Run
`python -m quiver.firmware_source` to verify the cached upstream sources.
The [firmware rebuild](verification/firmware-build/README.md) compares a
clean compilation to both archived files. It needs a Linux x86-64 host
and takes a few minutes. The command performs no flashing.

## Mechanical review

Run `python -m quiver.part_review` or use **Quiver: export and check review
geometry** in the workspace. The [mechanical guide](src/manufacturing/README.md)
covers the four nominal DXF profiles, the tube stock allocation and the
[print geometry](src/printing/README.md). Check the cap repair separately
before adopting it. The generated files are in `build/part-review/`.

## Standalone electronics lessons

Use the [bench course](labs/electronics/README.md) to study a fixed resistor
ladder and an adjustable position sensor. The boards require only a meter
for measurement. Check their editable sources and export both sets of
fabrication files locally with the following command.

```sh
python -m labs.electronics.check_design --cli build/kicad-toolchain/cli --export
```

With a system KiCad 9 installation omit the `--cli` option. Results appear in
`build/bench-electronics/`. This is a separate exercise from the Quiver
[board audit](verification/README.md#board-checks).

## Source map

| Area | Start here | Scope |
| --- | --- | --- |
| Mechanical | [Model guide](src/quiver/README.md) | Python CAD and STEP references, assembly structure and placement tests |
| Electronics | [Board index](src/pcb/README.md) | Four active KiCad projects. The flight-controller PCB carries a purchased controller. |
| Parts data | [BOM guide](bom/README.md) | YAML source and generated parts lists |
| Firmware | [Artifact inventory](verification/firmware.json) | Identity, source rebuild and comparison of both packages |
| Learning | [Offline labs](labs/README.md) | Synthetic position estimation and telemetry checks, separate from the aircraft model |
| Historical evidence | [Flight archive](flight-test/README.md) | Arrow's earlier reports, distinct from local checks |

## Local migration record

The original Git remote remains `origin`. Arrow is `upstream`. The previous
`master` branch remains at `f453727`. Its working tree, including changes that
were never committed to `master`, is kept in `legacy/oad-h6/` under its own
[GPL licence](legacy/oad-h6/LICENSE). The former `../archive` directory,
standalone Quiver copy and `../quiver_pt3` symlink were removed on 2026-12-30.

Outside `legacy/`, no hexacopter parameters, old flight simulations, missions
or actuator code were carried over. The two retained standalone Python labs use their
[original licence](labs/LICENSE). The upstream [Quiver licence](LICENSE)
remains at the repository root.
