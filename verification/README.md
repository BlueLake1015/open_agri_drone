# Known issues and check baselines

**Status: do not order boards, build or fly from this repository yet.** Nothing
here has been tested on real parts. This is the only list of open problems. The
CSV and JSON files beside it are the recorded results that the checks compare against.

## Fix or confirm before building

| Area | Problem | What closes it |
| --- | --- | --- |
| Battery fit | The CAD pack 3410 overlaps the battery board 3320 at both guides and all twelve connector columns, 18 places in total. In the original models it also overlaps prints 2312 and 2313. | Buy the pack and connectors first. Measure the case, guides and mating depth, then correct the CAD. |
| Battery connector J9/J10 | The layout drills 1.20 mm. Molex drawing SD-46437-9000 asks for a finished plated hole of 1.02 ± 0.05 mm. See [drills](battery-drills.csv). | Agree the finished hole size and press-fit process with the board maker. |
| Battery pre-charge | Arrow reported a pack without an output switch arcing on insertion and destroying the board's pre-charge circuit ([issue 290](https://github.com/Arrow-air/project-quiver/issues/290)). | Use a Tattu 4.0 pack. Keep the pre-charge circuit. |
| 20 Ah pack data | The 20 Ah pack does not speak DroneCAN. With the original bridge script the capacity failsafes never act ([issue 286](https://github.com/Arrow-air/project-quiver/issues/286)). | Use `tattu_bridge_v2.py`. It decoded all 93 messages of Arrow's recording here, but Arrow has not finished reviewing it. Test the failsafes on the bench. |
| 20 Ah pack fit | The CAD still shows the 30 Ah pack. The 20 Ah pack comes with a Molex or an ACES plug. | Ask Arrow which plug fits the battery board. Measure the pack. |
| Main board R8 | The schematic says 100 kΩ, the part code is 10 kΩ. See [resistors](resistor-values.csv). | Ask Arrow, or measure a working board. |
| Main board spacing | Five component [courtyards](courtyards.json) overlap. | Arrow has assembled this revision. Ask whether they hit a problem. |
| Navigation cables | J7 and J9 show supply and ground swapped between the wire table and the schematic. | Check with a meter before connecting a receiver. |
| Other harnesses | 21 of 28 need review: ESC signal pinouts, HM30 connector views, Ethernet pairs, and wire gauges outside connector ratings. See [harness](harness.csv) and [terminals](harness-terminals.csv). | Check each cable end to end against the real connectors. |
| Sensors | The guide names LiDAR S2L, the Dev-Kit uses S2M1-R2. The MR82 radar may be CAN or UART. See [suppliers](suppliers.csv). | Confirm the exact revision when ordering. |
| Top cap, Step 20 | A 5.7 mm insert is listed for a 4.65 mm deep hole, in line with the LiDAR. | Get the joint drawing from Arrow. |
| Fasteners | Step 6 lists two different head types. Step 12 may need eight M2×5 screws, not four. The cap seal needs about 1,092 mm plus allowance. | Dry-fit before buying in quantity. |
| Weight | 16 CAD instances have no mass. | Weigh every part, then the complete aircraft. |
| Flight settings | `MOT_BAT_VOLT_MAX`, `MOT_BAT_VOLT_MIN`, `MOT_PWM_TYPE` and `OA_OPTIONS` hold values outside the ArduPilot documentation. | Ask Arrow what they fly with. |

## Spray unit

A [design draft](../docs/Manufacturing/Spray-Unit.md). These points decide whether it works:

| Area | Problem | What closes it |
| --- | --- | --- |
| Pump pressure | The maker gives 5 L/min open flow and 3.5 bar, but no flow in between. On the straight line between those two points the pump cannot reach the first draft's 4 m/s working point, which is why the design now sprays at 3.5 m/s with 0.36 bar in hand. | Measure flow against pressure before buying nozzles. A flatter curve buys back the speed. |
| Speed band | Spraying only works between about 3.4 and 3.8 m/s: below that the nozzles drop under 1.5 bar and the fans collapse, above it the pump runs out. | Measure the pump, then set the band in the flight plan. Consider a second nozzle size for other rates. |
| Nothing holds the nozzles on | There is no part that attaches a nozzle to the boom, and none can be drawn yet. Mainstream nozzle bodies clamp to 20, 25 or 28 mm tubing; the boom is 16 mm. The CAD draws the nozzles as plain cylinders. | Order the nozzle bodies, measure them, then draw a printed bracket. Until then the unit cannot be assembled. |
| Check valve spring | The design budgets 0.5 bar for the nozzle check valves. The spring these bodies ship with is 10 psi, 0.69 bar, which would eat 0.14 bar of the 0.36 bar the pump has in hand. | Order the 8 psi spring (0.55 bar) explicitly, and confirm it on arrival. |
| Spray uniformity | Rests entirely on an unmeasured number. The modelled deposit varies 7 % across a lane and 10.5 % over a whole sprayed 0.3 ha rectangle, which would be acceptable - but that is at an assumed 80 degree effective fan. At 70 degrees it is 13 %, at 60 degrees 22 %, and nobody has measured which it is. Short lanes make it worse: on the 0.1 ha demo field the simulated flight gives 26 %, because the aircraft spends most of each lane accelerating or braking. | Measure the fan on water-sensitive paper (test sheet 2.5). That one measurement decides whether 2.8 m lanes hold. |
| Propeller handedness | The CAD labels the front-right and back-left propellers CW, while ArduPilot's quad X turns those two motors counter-clockwise. Probably a labelling convention in the STEP files. | Check which way each motor turns before the first flight, propellers off. |
| Belly port strength | 7.2 kg would hang from a latch with no published rating. | Ask Arrow, then do the 22 kg hang test. Use the tethers. |
| Mounting height | Arrow's document says -171 mm. The CAD halves only fit together at -175 mm. | Measure a clipped-together pair. |
| Weight margin | About 0.6 kg below the 25 kg limit with a full tank. | Weigh everything. Fill less if needed. |
| Control board | Never built. A [first review](spray-board-review.md) found seven things to fix or confirm. Two were fixed in the draft the same day: the demand input now has a clamp diode (D9), and the pump-live pull-up R13 is 47 kΩ. The two below can still change the hardware. | An independent reviewer, then the bench tests. |
| Pump switch failure | Every layer of the cutoff acts on one MOSFET's gate. If that MOSFET fails short the pump cannot be stopped, and the fuse will not clear at the working current. | Decide: a second series element, or say so in the pilot's drill and correct the claim in the build guide. |
| Fuse and unprotected harness | F1 breaks 50 A. A dead short on this pack draws 500 to 2,800 A, so F1 covers overload but not a short circuit, and no fuse of that size would. The supply harness 5402 sits upstream of it and is protected by nothing. | Decide where protection lives: a fuse rated for the pack, at the battery tap, covering the harness too. Needs the pack's measured internal resistance. |
| Altimeter view | The tank clears the radar beam by less than one degree, using a reseller's beam figure. | Test for false readings with a full tank. |
| Centre of gravity | The pump sits behind centre. | Balance the aircraft with the unit fitted. |

## What differs from Arrow's aircraft

Compared with Arrow's `main` at `5d94e3d`:

| Area | Difference | Decision |
| --- | --- | --- |
| Boards | Same connections, drills, masks and part positions on all four. Copper is the same apart from a rounding difference of about 0.2 mm in one filled area of the main board. Some printed labels and library links changed. | Keep. Either version makes the same board. |
| Battery board JP3 | The schematic now says "bridged", like its footprint. | Keep. |
| CAD | Extra options for design variants. With none selected, every part sits where Arrow put it. | Keep. |
| Landing gear tubes | The parts list states the cut lengths, 400 and 500 mm. | Keep. |
| Build guides | Warnings added where the guides contradict the drawings. | Keep until Arrow answers. |
| Battery | 20 Ah pack instead of 30 Ah. | Ours, for payload. |
| Spray unit | New. | Ours. |

## Limits the spray unit must respect

| Limit | Value | Source |
| --- | --- | --- |
| Maximum take-off mass | 25 kg | [Dev-Kit report](../docs/Engineering-Reports/Dev-Kit-Engineering-Report.md) |
| Payload with the 20 Ah pack | 7.45 kg | Same report |
| Payload with the 30 Ah pack | 3.95 kg | Same report |
| Heaviest logged payload in the endurance study | 4.50 kg | [T-03 study](../docs/Operations/T-03_Endurance-Metrics-Study/Report_of_T-03_Endurance_Metrics_Study.md) |
| Payload port power | About 13 W shared by three ports | [Issue 234](https://github.com/Arrow-air/project-quiver/issues/234) |
| Belly port load rating | Not published | Arrow interface document, version 1.0 draft |

Two lessons come from Arrow's pellet flights ([issue 233](https://github.com/Arrow-air/project-quiver/issues/233)).
Dispensing continued while the aircraft flew home after losing radio. Powering
the dispenser from the shared 12 V supply coincided with radio dropouts.

## Open questions for Arrow

Four answers that can change hardware are drafted in
[questions-for-arrow.md](questions-for-arrow.md), with space to record what
comes back.

## Spray missions in the simulator

[spray-mission-sitl.json](spray-mission-sitl.json) records six whole missions
flown in ArduPilot's simulator with this aircraft's mass and measured power:
a clean run, a tank that runs out, and four failures. It lists what each one
did, and what the simulation cannot show. Reproduce any of them with
`python scripts/run_mission.py --field <field> --failure <case>` from `agri/`.

## Board checks

`python -m quiver.board_review` runs KiCad 9 rule checks and compares each
board's connections with [connectivity.json](connectivity.json). Passing means
the files match the record. It does not prove that a board works.

## Board fit

`python -m quiver.variant build interface-v14 --board-fit` compares each KiCad
outline with its 3D model. It currently returns 1 because the bottom attachment
plate sits 0.08 mm off its spacer.

## Overlaps

[fit-review](fit-review/summary.json) records 23 overlapping pairs in the
reference assembly. Some are real conflicts, and some may be simplified models.
[battery-fit](battery-fit/summary.csv) lists the three pairs that involve the pack.
