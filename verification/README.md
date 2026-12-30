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
| 20 Ah pack data | The 20 Ah pack does not speak DroneCAN. With the original bridge script the capacity failsafes never act ([issue 286](https://github.com/Arrow-air/project-quiver/issues/286)). | Use Arrow's version 2 bridge once reviewed, and test the failsafes on the bench. |
| Main board R8 | The schematic says 100 kΩ, the part code is 10 kΩ. See [resistors](resistor-values.csv). | Ask Arrow, or measure a working board. |
| Main board spacing | Five component [courtyards](courtyards.json) overlap. | Arrow has assembled this revision. Ask whether they hit a problem. |
| Navigation cables | J7 and J9 show supply and ground swapped between the wire table and the schematic. | Check with a meter before connecting a receiver. |
| Other harnesses | 21 of 28 need review: ESC signal pinouts, HM30 connector views, Ethernet pairs, and wire gauges outside connector ratings. See [harness](harness.csv) and [terminals](harness-terminals.csv). | Check each cable end to end against the real connectors. |
| Sensors | The guide names LiDAR S2L, the Dev-Kit uses S2M1-R2. The MR82 radar may be CAN or UART. See [suppliers](suppliers.csv). | Confirm the exact revision when ordering. |
| Top cap, Step 20 | A 5.7 mm insert is listed for a 4.65 mm deep hole, in line with the LiDAR. | Get the joint drawing from Arrow. |
| Fasteners | Step 6 lists two different head types. Step 12 may need eight M2×5 screws, not four. The cap seal needs about 1,092 mm plus allowance. | Dry-fit before buying in quantity. |
| Weight | 16 CAD instances have no mass. | Weigh every part, then the complete aircraft. |
| Flight settings | `MOT_BAT_VOLT_MAX`, `MOT_BAT_VOLT_MIN`, `MOT_PWM_TYPE` and `OA_OPTIONS` hold values outside the ArduPilot documentation. | Ask Arrow what they fly with. |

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
