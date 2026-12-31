# Known issues and check baselines

**Status: do not order boards, build or fly from this repository yet.** Nothing
here has been tested on real parts. This is the only list of open problems.

This directory holds prose you read and data you do not:

| | |
| --- | --- |
| This file | The known issues, and what would close each one |
| [VALIDATION.md](VALIDATION.md) | What evidence a release would need |
| [spray-board-review.md](spray-board-review.md), [spray-board-decisions.md](spray-board-decisions.md) | The control board's findings and the one open judgement |
| [arrow-interface-decisions.md](arrow-interface-decisions.md) | Four interface questions settled from Arrow's own files |
| [flight-parameter-decisions.md](flight-parameter-decisions.md) | Four flight settings settled from the ArduPilot source |
| [baselines/](baselines) | Generated records the checks compare a later run against. Do not hand-edit; regenerate them. |

## Fix or confirm before building

| Area | Problem | What closes it |
| --- | --- | --- |
| Battery fit | The CAD pack 3410 overlaps the battery board 3320 at both guides and all twelve connector columns, 18 places in total. In the original models it also overlaps prints 2312 and 2313. | Buy the pack and connectors first. Measure the case, guides and mating depth, then correct the CAD. |
| Battery connector J9/J10 | The layout drills 1.20 mm. Molex drawing SD-46437-9000 asks for a finished plated hole of 1.02 ± 0.05 mm. See [drills](baselines/battery-drills.csv). | Agree the finished hole size and press-fit process with the board maker. |
| Battery pre-charge | Arrow reported a pack without an output switch arcing on insertion and destroying the board's pre-charge circuit ([issue 290](https://github.com/Arrow-air/project-quiver/issues/290)). | Use a Tattu 4.0 pack. Keep the pre-charge circuit. |
| 20 Ah pack data | The 20 Ah pack does not speak DroneCAN. With the original bridge script the capacity failsafes never act ([issue 286](https://github.com/Arrow-air/project-quiver/issues/286)). | Use `tattu_bridge_v2.py`. It decoded all 93 messages of Arrow's recording here, but Arrow has not finished reviewing it. Test the failsafes on the bench. |
| 20 Ah pack fit | The CAD still shows the 30 Ah pack. | Measure the pack. The plug is settled: order the **Molex** variant, because the battery board carries two Molex EXTreme Ten60Power connectors and no ACES footprint ([decision 2](arrow-interface-decisions.md#2-the-plug-is-molex)). |
| Main board R8 | The KiCad value says 100 kΩ; the part code and the retained Altium value both say 10 kΩ. See [resistors](baselines/resistor-values.csv). | Settled: **fit the 10 kΩ**, which is what the BOM orders. R8 sits behind an open jumper and is out of circuit as built, so Arrow's schematic was left alone ([decision 4](arrow-interface-decisions.md#4-main-board-r8-fit-the-10-kω-and-it-changes-nothing)). |
| Main board spacing | Five component [courtyards](baselines/courtyards.json) overlap. | Arrow has assembled this revision. Ask whether they hit a problem. |
| Navigation cables | J7 and J9 show supply and ground swapped between the wire table and the schematic. | Check with a meter before connecting a receiver. |
| Other harnesses | 21 of 28 need review: ESC signal pinouts, HM30 connector views, Ethernet pairs, and wire gauges outside connector ratings. See [harness](baselines/harness.csv) and [terminals](baselines/harness-terminals.csv). | Check each cable end to end against the real connectors. |
| Sensors | The guide names LiDAR S2L, the Dev-Kit uses S2M1-R2. The MR82 radar may be CAN or UART. See [suppliers](baselines/suppliers.csv). | Confirm the exact revision when ordering. |
| Top cap, Step 20 | A 5.7 mm insert is listed for a 4.65 mm deep hole, in line with the LiDAR. | Get the joint drawing from Arrow. |
| Fasteners | Step 6 lists two different head types. Step 12 may need eight M2×5 screws, not four. The cap seal needs about 1,092 mm plus allowance. | Dry-fit before buying in quantity. |
| Weight | 16 CAD instances have no mass. | Weigh every part, then the complete aircraft. |
| Thrust curve | `MOT_THST_EXPO` is 0.74, documented as calibrated for a T-Motor MN501S. The aircraft flies four Hobbywing XRotor X6 PLUS units ([Dev-Kit report](../docs/Engineering-Reports/Dev-Kit-Engineering-Report.md), BOM 3111), so the number was calibrated on a motor this aircraft does not have, or the note is wrong about which. Found while deciding the flight settings. | Ask Arrow which motor produced 0.74, or re-derive it from a thrust stand or a logged hover. It shapes every throttle command, so it is not a label-only problem. |
| Flight settings | `MOT_BAT_VOLT_MAX`, `MOT_BAT_VOLT_MIN`, `MOT_PWM_TYPE` and `OA_OPTIONS` held values outside the ArduPilot documentation. | Settled without asking: the two voltages are **correct** for a 14S HV pack and only fell outside a published range written for 12S; `MOT_PWM_TYPE` is now **0** because ArduPilot defines no value 10, and `OA_OPTIONS` is now **0** because every bit it has is unimplemented or Dijkstra-only ([flight parameters](flight-parameter-decisions.md)). Confirm the pack charges to 60.9 V on the first charge. |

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
| Belly port strength | 7.2 kg hangs from a latch with no published rating, and there will not be one: the quick release is an unrated COTS clamp, the 30 mm adapter under it is printed PETG-CF, and Arrow's PT3 report lists analysis and destructive testing of the printed structures as future work. | Nothing to ask. The **22 kg hang test is now the rating** — 30 minutes rather than 5, because printed thermoplastic fails by creep. Tethers must be webbing, slack under 100 mm ([decision 1](arrow-interface-decisions.md#1-the-bottom-port-has-no-load-rating-and-asking-would-not-have-produced-one)). |
| Mounting height | Arrow's document says -171 mm. The CAD halves only fit together at -175 mm. | Measure a clipped-together pair. |
| Weight margin | About 0.6 kg below the 25 kg limit with a full tank. | Weigh everything. Fill less if needed. |
| Control board | Never built. A [first review](spray-board-review.md) found seven things to fix or confirm. Two were fixed in the draft the same day: the demand input now has a clamp diode (D9), and the pump-live pull-up R13 is 47 kΩ. One of the two below can still change the hardware. | An independent reviewer, then the bench tests. |
| Pump switch failure | Every layer of the cutoff acts on one MOSFET's gate. If that MOSFET fails short the pump cannot be stopped; the tank empties in about four minutes. Detected, indicated, not stoppable. | A decision, not a fix. See the [decision note](spray-board-decisions.md). |
| Fuse breaking capacity | F1 breaks 50 A. A dead short on this pack draws 500 to 2,800 A, so F1 covers overload but not a short circuit. Arrow's F2 on the main board, which feeds the same branch, is the same series with the same rating. | Decided: **keep F1**. A cartridge that can break the fault exists (1,000 A at 72 V DC) but melts no faster than Arrow's fuse upstream, so it might simply move the failure inside the aircraft. Effort goes into making a short unlikely instead, and a spare F2 goes in the field kit. See the [decision note](spray-board-decisions.md#decision-1-is-50-a-of-breaking-capacity-enough-here-decided-yes-keep-f1). |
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
| Python project | `src/pyproject.toml` and `agri/pyproject.toml` replaced by one `pyproject.toml` at the root, and `src/constraints.txt` moved to `constraints.txt`. | Ours. One virtual environment and one `pytest` for both packages. Three files to re-resolve if Arrow ever changes theirs. |
| `quiver` layout | Our 20 analysis modules moved out of the top level into `quiver/review/` and `quiver/fit/`. Arrow's own modules and packages are untouched. | Ours. Every moved file was added by this fork, so upstream merges are unaffected. |
| `verification/` layout | Generated records moved from `verification/` into `verification/baselines/`. | Ours. This whole directory is ours. |
| Flight parameters | `MOT_PWM_TYPE` 10 -> 0 in `standard-params.param`; `OA_OPTIONS` 1 -> 0 in `params-object-avoidance.param`. | Ours. Neither changes how the aircraft flies today; both remove a value the firmware does not define. |

## Limits the spray unit must respect

| Limit | Value | Source |
| --- | --- | --- |
| Maximum take-off mass | 25 kg | [Dev-Kit report](../docs/Engineering-Reports/Dev-Kit-Engineering-Report.md) |
| Payload with the 20 Ah pack | 7.45 kg | Same report |
| Payload with the 30 Ah pack | 3.95 kg | Same report |
| Heaviest logged payload in the endurance study | 4.50 kg | [T-03 study](../docs/Operations/T-03_Endurance-Metrics-Study/Report_of_T-03_Endurance_Metrics_Study.md) |
| Payload port power | About 13 W shared by three ports | [Issue 234](https://github.com/Arrow-air/project-quiver/issues/234) |
| Belly port load rating | Not published, and not held by anyone | Arrow interface document, version 1.0 draft; [decision 1](arrow-interface-decisions.md) |
| Payload capacity, as Arrow state it | 5-8 kg over three interfaces | [Project overview](../docs/index.md) and the repository front page — design intent, not a rating |

Two lessons come from Arrow's pellet flights ([issue 233](https://github.com/Arrow-air/project-quiver/issues/233)).
Dispensing continued while the aircraft flew home after losing radio. Powering
the dispenser from the shared 12 V supply coincided with radio dropouts.

## Four interface questions, decided without asking

[arrow-interface-decisions.md](arrow-interface-decisions.md) holds four
questions that were drafted to send to Arrow and were decided here instead.
Three were answerable from Arrow's own files, which are in this repository: the
pack plug is Molex, the demand line is 3.3 V and unbuffered, and main board R8
should be the 10 kΩ its part code names. The fourth has no answer to give — the
bottom port's load rating has never been calculated or tested by anyone — so
the hang test became the rating.

## Four flight settings, decided from the source

[flight-parameter-decisions.md](flight-parameter-decisions.md) holds the other
set that was drafted as questions for Arrow. Two were right as written:
`MOT_BAT_VOLT_MAX` 60.9 and `MOT_BAT_VOLT_MIN` 46.2 are 4.35 V and 3.3 V per
cell on 14 cells, and only looked wrong because the range in ArduPilot's
parameter documentation was written for a 12S aircraft. Nothing reads that
range at runtime, which we confirmed by setting both over MAVLink in the
simulator and reading them back unchanged. The other two were changed:
`MOT_PWM_TYPE` 10 is a value the firmware does not define, and `OA_OPTIONS` 1
is a bit that exists only as a `ToDo` comment in Rover.

## Spray missions in the simulator

[spray-mission-sitl.json](baselines/spray-mission-sitl.json) records six whole missions
flown in ArduPilot's simulator with this aircraft's mass and measured power:
a clean run, a tank that runs out, and four failures. It lists what each one
did, and what the simulation cannot show. Reproduce any of them with
`python scripts/run_mission.py --field <field> --failure <case>` from `agri/`.

## Board checks

`python -m quiver.review.board` runs KiCad 9 rule checks and compares each
board's connections with [connectivity.json](baselines/connectivity.json). Passing means
the files match the record. It does not prove that a board works.

## Board fit

`python -m quiver.variant build interface-v14 --board-fit` compares each KiCad
outline with its 3D model. It currently returns 1 because the bottom attachment
plate sits 0.08 mm off its spacer.

## Overlaps

[fit-review](baselines/fit-review/summary.json) records 23 overlapping pairs in the
reference assembly. Some are real conflicts, and some may be simplified models.
[battery-fit](baselines/battery-fit/summary.csv) lists the three pairs that involve the pack.
