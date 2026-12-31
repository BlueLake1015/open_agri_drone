---
title: Build Pack
sidebar_label: Build Pack
---

# Build pack

Everything needed to turn this repository into a physical crop sprayer, in the
order you need it. The aircraft is Arrow's Quiver Dev-Kit, built from their
guides; the spray unit is ours and has never been built.

> **Read [known issues](../../verification/README.md) first.** Several
> aircraft parts have open questions, the spray control board has never been
> made, and the pump's flow at our working pressure is unmeasured. Nothing
> below has been through a physical build.

## The order of work

| Stage | What happens | Do not skip to the next stage until |
| --- | --- | --- |
| 1. Buy the few parts that set dimensions | Pump, jerrycan, quick release, battery, connectors | You have measured them and corrected the design files |
| 2. Order the long-lead items | Boards, laser cutting, carbon tube, motors | An independent reviewer has read the spray board |
| 3. Make | 3D prints, cut parts, harnesses | Everything fits dry, without force |
| 4. Assemble | Aircraft first, then the spray unit | The aircraft flies well on its own |
| 5. Test | [Test sheets](../Operations/Spray-Unit-Test-Sheets.md), water only | Every sheet is filled in and signed |

Stage 1 exists because five numbers in the design are catalogue figures rather
than measurements: the jerrycan's size, the pump's size and flow, the seated
height of the quick release, and the belly port's load rating. Each one can
move a hole.

## 1. What to buy

| List | Lines | Known cost | Download |
| --- | ---: | ---: | --- |
| Aircraft | 143 | about $5,800 of it priced | [quiver-bom.csv](./quiver-bom.csv) |
| Spray unit | 22 | not yet priced | [spray-unit-bom.csv](./spray-unit-bom.csv) |

Both CSVs have one row per line item with quantity to order, supplier, part
number, link and notes. The aircraft list is missing prices for 93 lines,
mostly fasteners and made parts, so treat the total as a floor, not a budget.

**Buy these five first, before anything is cut or ordered to fit:**

| Part | Why it comes first |
| --- | --- |
| 5201 pump | Its flow at 2.3 bar decides the ground speed, and its body sets the mount |
| 5202 jerrycan | Sizes differ between makers; the deck and guides are cut to it |
| 5207 quick release | Its seated height sets where everything hangs |
| 3410 battery | The 20 Ah pack's plug type is unconfirmed and the CAD still shows the 30 Ah pack |
| 5203 nozzles | The pressure window only works with ISO 110-01 tips |

Then fill in [sheet 1](../Operations/Spray-Unit-Test-Sheets.md#sheet-1-parts-as-they-arrive)
and, if anything differs, edit
`src/quiver/attachments/designs/spray_unit/design.py` and rerun
`python -m pytest -q src/tests/test_spray_unit.py`.

## 2. What to make

### Spray unit

```sh
python -m quiver.attachments.designs.spray_unit.assembly --export build/spray-unit
```

writes, into `build/spray-unit/`:

| File | Part | Make | Process |
| --- | --- | --- | --- |
| `5101-deck.dxf` | Deck | 1 | Laser cut, 3 mm aluminium (5083 or 6061) |
| `5102-post_socket_left.stl` | Boom post socket | 2 | 3D print, PETG-CF |
| `5103-boom_clamp_left.stl` | Boom clamp | 2 | 3D print, PETG-CF |
| `5106-can_guide_rear.stl` | Tank guide | 2 | 3D print, PETG-CF |
| `5107-foot_1.stl` | Foot | 4 | 3D print, PETG-CF |
| `5108-control_box.stl`, `5109-control_lid.stl` | Electronics box | 1 each | 3D print, PETG-CF |
| `spray_unit.step` | Whole unit | — | For your own CAD |
| `mass.json` | Mass of every part | — | Weigh the real ones against it |

Left and right parts are identical prints, so only one of each pair is
exported. The whole unit comes to 2.204 kg dry, of which 0.92 kg is made here.

Cut to length yourself: boom 1240 mm and two posts of 212 mm, from 16 x 14 mm
carbon tube. Cut square, deburr, and seal the ends.

> **One part is missing and cannot be drawn yet: the nozzle bracket.** Nothing
> in this list holds a nozzle on the boom. Agricultural nozzle bodies clamp to
> 20, 25 or 28 mm tubing and this boom is 16 mm, so it needs a printed bracket,
> and that cannot be dimensioned until a nozzle body is in hand and measured.
> Order the nozzles first. See [known issues](../../verification/README.md).

### What it costs

Not much of it is priced, and the parts list says so rather than guessing. What
is known: the pump is the expensive item at around USD 86, with retail prices
ranging from 70 to 112; the can is about USD 4; the payload-side interface board
is USD 10, the same as the aircraft's own line for it. The nozzles, flow meter,
plumbing, control board assembly, laser cutting and prints are all unpriced,
because nobody has asked for a quote. Treat any total you build from this as an
order of magnitude, not a budget.

### Spray control board

`src/pcb/spray_pcb/production/` holds the draft gerbers, the parts list and
the placement file. **Do not order it until someone else has reviewed it.**
It has never been made, and it switches up to 61 V.

### Aircraft parts

Arrow's own files and guides:
[manufacturing guide](./Manufacturing-Guide.md),
[assembly guides](./Assembly-Guides),
[harness guide](./Harness-Manufacturing-Guide.mdx). The four aircraft boards
are in `src/pcb/`, each with a `production/` folder. Print and cut geometry is
regenerated with `python -m quiver.review.part`.

## 3. Wiring

The aircraft harness is Arrow's. The spray unit adds three cables, all drawn
in the [spray unit build guide](./Spray-Unit.md#wiring):

| Cable | From | To | Carries |
| --- | --- | --- | --- |
| 5401 | Belly port | Control board J1 | CAN, 12VSW permit, ground |
| 5402 | Main battery | Control board J2 | Up to 61 V pump supply |
| 5403 | Control board J3/J4 | Pump | Switched supply and the pump's control pulse |

Two rules that the design depends on: the aircraft's signal ground and the
battery negative stay separate, exactly as Arrow keeps them, and relay 2 on
FMU_CH2 is the permit - relay 1 is the main power switch and must not be
reused.

## 4. Assembly

1. Build and fly the aircraft on its own, following Arrow's guides and the
   [first flight checklist](../Operations/First-Flight-Checklist.md).
2. Build the spray unit dry: deck, posts, boom, tank guides, box.
3. Fit the board, the pump and the plumbing, still off the aircraft.
4. Bench test the board with the pump disconnected
   ([sheet 3](../Operations/Spray-Unit-Test-Sheets.md#sheet-3-board-bring-up)).
5. Hang the unit on the belly port, fit both safety tethers, and do the hang
   test before any propeller turns.

The step-by-step is in the [spray unit build guide](./Spray-Unit.md#assembly).

## 5. Settings and test flights

Load, in this order: Arrow's `standard-params.param`, then
`params-battery-20Ah.param`, then our `agri/firmware/ardupilot/params/quiver-spray.param`.
Copy `spray_permit.lua` to the autopilot's `APM/scripts`. Never copy
`sim_tank.lua` to an aircraft - it invents a tank level and is for the
simulator only.

Then work through the [test sheets](../Operations/Spray-Unit-Test-Sheets.md)
in order: parts, bench, board, fitting, hover, spraying. Water only until the
whole set is complete, and chemicals only with the approvals your country
requires.

## What the simulation already says

Flown in ArduPilot's simulator with this aircraft's mass and measured power
([results](./Spray-Unit.md#flown-in-simulation)): the pump stops within about
a second of a radio failure, at once when the pilot takes over, and the
aircraft goes home when the tank runs low. A full tank covers 0.25 ha in 4.25
minutes of spraying and costs 43 % of the usable battery, so about two tanks
per charge.

None of that has been flown. It is what the design should do.
