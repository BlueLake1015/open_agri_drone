# Start here

**Goal:** build a crop-spraying drone from Arrow's Quiver aircraft and a
removable 5 litre spray unit on its belly port.

**Status:** design stage, nothing tested on real parts. Read the
[known issues](verification/README.md) before ordering anything.

## The design

| | Aircraft | Spray unit |
| --- | --- | --- |
| Mechanical | Arrow's frame, plus corrections we can justify | New: tank mount, boom, pump mount, belly-port adapter |
| Electronics | Arrow's four boards | New: one control board with a fused pump switch, flow and tank sensing, and an independent cutoff |
| Firmware | ArduPilot. Arrow's build already includes the sprayer. | New: board firmware, permit script and settings. Route planning still uses the old airframe. |

Working assumptions, to be replaced by measurements:

- Liquid spraying at 20 litres per hectare on 2.8 m lanes at 3.5 m/s, which is
  as fast as the pump can hold the nozzle pressure
- 20 Ah Tattu 4.0 pack, because the 30 Ah pack leaves only 3.95 kg of payload
- About 7.2 kg for the full spray unit, 24.4 kg on take-off against a 25 kg limit
- About 0.25 hectares per tank, two tanks per battery charge

## Plan

Without parts:

1. **Clean up.** Done.
2. **Fix the aircraft version.** Done. See [what differs from Arrow](verification/README.md#what-differs-from-arrows-aircraft).
3. **Design the spray unit.** First draft done. See the [build guide](docs/Manufacturing/Spray-Unit.md).
4. **Set up the software.** Done. `agri/` now describes this aircraft, with its
   mass and power fitted to Arrow's own flight logs. Whole spray missions fly in
   ArduPilot's simulator, including a lost radio, a low battery, a tank that runs
   out and the flight home: [results](docs/Manufacturing/Spray-Unit.md#flown-in-simulation).
5. **Produce the build pack.** Done. [What to buy, make, wire, assemble and
   test](docs/Manufacturing/Build-Pack.md), with printable
   [test sheets](docs/Operations/Spray-Unit-Test-Sheets.md).

With parts, following the [build pack](docs/Manufacturing/Build-Pack.md):

1. Buy the battery, connectors, pump and jerrycan. Measure them before ordering boards.
2. Assemble. Test power, wiring and motors with the propellers off.
3. Fly empty, then add weight in steps.
4. Spray water, starting with 2 litres.
5. Use chemicals only with the approvals your country requires. The
   [validation plan](verification/VALIDATION.md) lists the evidence to record.

## Where things are

Two Python packages, one install. `quiver` is the aircraft: CAD, boards, parts
list and the checks over them. `oad` is the spray unit's software.

| Path | Contents |
| --- | --- |
| [src/quiver](src/quiver/README.md) | `quiver` package: aircraft CAD assembly and checks |
| &nbsp;&nbsp;↳ [review/](src/quiver/review/__init__.py) | Static checks on boards, harness, parts and footprints |
| &nbsp;&nbsp;↳ [fit/](src/quiver/fit/__init__.py) | Clearance, interference and seating between placed parts |
| [src/pcb](src/pcb/README.md) | Four aircraft boards and the spray control board |
| [src/manufacturing](src/manufacturing/README.md), [src/printing](src/printing/README.md) | Cut and print files |
| [src/tests](src/tests) | Tests for the aircraft side |
| [agri](agri/README.md) | `oad` package: spray control, field coverage and mission software |
| [bom](bom/README.md) | Parts list source, one YAML file per assembly |
| [profiles](profiles/README.md) | Design variants |
| [docs](docs/index.md) | Arrow's build guides, pilot handbook and firmware |
| [build pack](docs/Manufacturing/Build-Pack.md) | What to buy, make, wire, assemble and test |
| [verification](verification/README.md) | Known issues, decisions and the validation plan |
| &nbsp;&nbsp;↳ [baselines/](verification/baselines) | Generated check records the tests compare against |

`build/` is disposable output and is not tracked.

## Set up and check

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]' -c constraints.txt
python -m quiver.bom validate
python -m pytest -q                              # aircraft and spray: 501 pass, 4 skip
make -C agri/firmware/spray_node test            # the C++ controller
```

One virtual environment covers both packages, and `pytest` with no arguments
runs both suites. The aircraft tests load the full CAD assembly several times
and take a while; `python -m pytest -q agri/tests` is the fast half.

## History

`origin` is this repository and `upstream` is Arrow's. Studies, grant records
and prototype logs were removed on 2026-12-30. To see them, check out commit `7287283`.
Arrow's files use the [CERN-OHL-S licence](LICENSE). `agri/` uses the
[GPL](agri/LICENSE).
