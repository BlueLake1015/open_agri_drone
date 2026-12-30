# Start here

**Goal:** build a crop-spraying drone from Arrow's Quiver aircraft and a
removable 5 litre spray unit on its belly port.

**Status:** design stage, nothing tested on real parts. Read the
[known issues](verification/README.md) before ordering anything.

## The design

| | Aircraft | Spray unit |
| --- | --- | --- |
| Mechanical | Arrow's frame, plus corrections we can justify | New: tank mount, boom, pump mount, belly-port adapter |
| Electronics | Arrow's four boards | New: fused converter from the main battery, pump driver, flow and tank sensing, independent cutoff |
| Firmware | ArduPilot. Arrow's build already includes the sprayer. | New: settings, spray controller, cutoff, route planning |

Working assumptions, to be replaced by measurements:

- Liquid spraying at 20 litres per hectare with a 3 m swath at 4 m/s
- 20 Ah Tattu 4.0 pack, because the 30 Ah pack leaves only 3.95 kg of payload
- About 6.8 kg for the full spray unit
- About 0.25 hectares per tank

## Plan

Without parts:

1. **Clean up.** Done.
2. **Fix the aircraft version.** Compare every changed file with Arrow's and
   keep only justified corrections. Switch the parts list to the 20 Ah pack.
3. **Design the spray unit.** CAD, circuit, wiring and parts list.
4. **Set up the software.** Retarget `agri/` from the old hexacopter to Quiver.
   Simulate lost radio, low battery, an empty tank and return-to-home.
5. **Produce the build pack.** Shopping list, print and cut files, wiring
   diagrams, assembly steps and test sheets.

With parts:

1. Buy the battery and connectors. Measure them before ordering boards.
2. Assemble. Test power, wiring and motors with the propellers off.
3. Fly empty, then add weight in steps.
4. Spray water, starting with 2 litres.
5. Use chemicals only with the approvals your country requires. The
   [validation plan](verification/VALIDATION.md) lists the evidence to record.

## Where things are

| Path | Contents |
| --- | --- |
| [src/quiver](src/quiver/README.md) | Aircraft CAD assembly and checks |
| [src/pcb](src/pcb/README.md) | Four KiCad board projects |
| [src/manufacturing](src/manufacturing/README.md), [src/printing](src/printing/README.md) | Cut and print files |
| [bom](bom/README.md) | Parts list source |
| [docs](docs/index.md) | Arrow's build guides, pilot handbook and firmware |
| [profiles](profiles/README.md) | Design variants |
| [agri](agri/README.md) | Spray control, field coverage and mission software |
| [verification](verification/README.md) | Known issues and check baselines |

## Set up and check

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -e './src[dev]' -e './agri[dev]' -c src/constraints.txt
python -m quiver.bom validate
python -m pytest -q src/tests
(cd agri && python -m pytest -q)
```

The aircraft tests load the full CAD assembly several times and take a while.

## History

`origin` is this repository and `upstream` is Arrow's. Studies, grant records
and prototype logs were removed on 2026-12-30. To see them, check out commit `7287283`.
Arrow's files use the [CERN-OHL-S licence](LICENSE). `agri/` uses the
[GPL](agri/LICENSE).
