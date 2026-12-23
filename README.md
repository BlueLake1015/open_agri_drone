# Quiver PT3 engineering workspace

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

**[Start here](START_HERE.md)** · [Earlier interface results](verification/INTERFACES.md) · [Customize PT3](profiles/README.md) · [Verification report](verification/README.md) · [Bench electronics](labs/electronics/README.md) · [Offline labs](labs/README.md)

This checkout follows Arrow's Quiver PT3 Dev-Kit. The original OAD-H6 work
is archived separately. The [firmware rebuild](verification/firmware-build/README.md)
reproduces the archived image from the pinned ArduPilot sources.

The four source boards have seven footprint warnings. The
[spacing trial](verification/README.md#main-board-spacing-trial) clears
five projected conflicts on a separate main-board copy. All 118 drilled pads
are unchanged. The [populated review](verification/populated/centers.csv) identifies four possible groups and leaves three unresolved. The
[harness review](verification/README.md#harness-checks) flags 21 harness
IDs, including conflicting J7 and J9 power labels. Upstream Gerbers
predate local main, battery and carrier artwork edits.
The [purchasing review](verification/README.md#purchasing-review) identifies
89 part candidates and a value conflict at R8. Battery board fabrication
is on hold pending the [J9/J10 drill review](verification/battery-drills.csv).

The [interface study](verification/INTERFACES.md) has nine overlapping
pairs in 30 regions. It includes a comparison of all seven component
positions in the main board spacing trial, disarmed simulator checks,
and a separate inspection package. [Fabrication and agricultural use](verification/VALIDATION.md)
remain unverified.

The [hardware and parameter review](verification/DETAIL_REVIEW.md)
identifies two screw flange contacts, a Step 12 fastener count conflict
and four unresolved firmware questions. The [sketch editor](profiles/frame/README.md)
now supports ten parts and edits to contours, cutouts and holes.

The [seating review](verification/SEATING.md) found 13 overlapping pairs
after aligning nine nominal face contacts in a separate CAD profile.
The [terminal check](verification/harness-terminals.csv) flags four harnesses
with wire sizes outside the listed connector ranges and two with unspecified sizes.

The earlier [fit review](verification/fit-review/summary.json) found 23 overlaps in 3,240 pairs.
The [region review](verification/README.md#locating-all-23-overlaps)
locates all 54 regions across those pairs. A [converter lead trial](verification/README.md#converter-lead-trial)
clears one pair under an assumed protrusion. The [combined scan](verification/integrated-review/summary.json)
found 22 remaining pairs with original spacer depths. Open the
[offline 3D viewer](profiles/README.md#combined-review-and-offline-3d-editor)
to inspect parts and edit the mass profile. The [spacer profile](profiles/README.md#attachment-spacers)
adds an editable side sketch and checks both mounting faces.
See the [open items](verification/OPEN_ITEMS.md), [engineering studies](profiles/README.md#additional-engineering-studies),
[interactive frame editor](profiles/frame/README.md) and
[mechanical review files](src/manufacturing/README.md).
This snapshot has no physical validation. The specifications below describe Arrow's design.

## Upstream project

![Project Quiver PT3](docs/images/quiver_wide-angle.jpg)

**An open-source, modular quadcopter platform for developers and operators.**

Project Quiver is a 25 kg MTOW drone with 5-8 kg payload capacity, three hot-swappable attachment interfaces, and a distributed electronics architecture. Built for reliability, field serviceability, and customization.

Developed by [Arrow Air](https://arrowair.com) and released under the CERN Open Hardware Licence.

## Key Features

- **Modular payload system** — Three quick-release interfaces (bottom, left, right) for mission equipment
- **Dual GNSS with RTK** — Centimeter-level positioning with backup redundancy
- **Distributed PCB architecture** — Four custom boards that can be individually serviced
- **25-31 min hover endurance** — Tattu 14S 30Ah smart battery with Hobbywing X6 Plus propulsion
- **ArduPilot firmware** — Standard QGroundControl/Mission Planner compatibility
- **Weatherproof design** — Sealed cockpit with rain canopies and drip-proof geometry

## Documentation

📖 **[Full Documentation](https://arrowair.com/quiver/)** — Platform overview, capabilities, and roadmap

The `docs/` folder is hosted on the [Arrow website](https://arrowair.com/quiver/).

| Resource | Description |
|----------|-------------|
| [Assembly Guides](https://arrowair.com/quiver/category/manufacturing/) | Step-by-step build instructions |
| [Engineering Reports](https://arrowair.com/quiver/category/reference--engineering-reports/) | Technical details for each prototype |
| [Meeting Notes](https://github.com/Arrow-air/project-quiver/wiki) | Engineering call notes |

## Repository Structure

```
project-quiver/
├── docs/                    # Documentation (hosted at arrowair.com/quiver)
├── src/
│   ├── quiver/              # CAD assembly — build123d Python package
│   ├── pcb/                 # KiCad PCB designs (4 custom boards)
│   ├── printing/            # Print geometry review notes
│   └── manufacturing/       # DXF workflow and stock allocation
├── flight-test/             # Historical flight test logs
└── task-grant-bounty/       # Bounty and grant task specifications
```

### CAD Assembly

The CAD source is a [build123d](https://github.com/gumyr/build123d) Python package that composes STEP files into the full drone assembly. This enables programmatic CAD generation and version-controlled mechanical design. See [`src/quiver/`](src/quiver/) for details.

## Getting Started

**Want to build one?** Start with the [Assembly Guides](https://arrowair.com/quiver/category/manufacturing/).

**Want to develop attachments?** Check out:
- [Possible Attachment List](task-grant-bounty/equipment/attachment/0001-possible_attachment_list/information-note.md)
- [Priority Attachment Requirements](task-grant-bounty/equipment/attachment/0002-detailed_attachment_requirement_for_bounty/information-note.md)

**Want a dev-kit?** Dev-kit drones are available for loan to developers with promising projects. Join the [Arrow Discord](https://discord.gg/arrow) to learn more.

## Contributing

We welcome contributions across:
- **Attachments** — Design new payloads for the modular interfaces
- **Electronics** — PCB improvements and new sensor integrations  
- **Mechanical** — Structural design and manufacturing optimization
- **Software** — ArduPilot configs, companion computer features, tooling
- **Documentation** — Guides, tutorials, and translations

See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

## Community

- **Discord** — [discord.gg/arrow](https://discord.gg/arrow)
- **DAO Forum** — [dao.arrowair.com](https://dao.arrowair.com)
- **Flight Tracking** — [project-flight-tracking.vercel.app](https://project-flight-tracking.vercel.app/)

## License

[CERN Open Hardware Licence Version 2 - Strongly Reciprocal (CERN-OHL-S)](LICENSE)
