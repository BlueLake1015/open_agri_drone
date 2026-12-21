# Bench electronics · two passive boards

Measure a set of fixed resistances, then infer a moving contact's position.
Both projects have editable KiCad 9 schematics and two-layer board layouts.
You can also do the experiments on a solderless breadboard. No battery,
aircraft, motor, processor or programming cable is involved.

**Use resistance mode on the isolated board with no external power.** The
test headers are meter contacts. Keep them disconnected from all other
equipment. Review [Fluke's resistance measurement guide](https://www.fluke.com/en-us/learn/blog/digital-multimeters/how-to-measure-resistance)
and the instructions for your own meter.

| 01 · Fixed resistance | 02 · Wiper position |
| --- | --- |
| ![KiCad render of the ladder board](ladder/layout.png) | ![KiCad render of the position board](position/layout.png) |
| [KiCad project](ladder/ladder.kicad_pro) · [Lesson](#1-diagnose-a-resistor-ladder) | [KiCad project](position/position.kicad_pro) · [Lesson](#2-estimate-electrical-position) |

These are top views of the **bare boards**. The square pad marks pin 1.
Both designs passed KiCad 9.0.9 ERC, DRC and schematic parity checks locally.
All measurements below are synthetic examples. Neither board has been
fabricated or measured here.

## Materials and preparation

- One digital multimeter with an ohms range covering 12 kΩ, probes and a
  small trimmer screwdriver. Use the meter's COM and resistance inputs.
- Four 1 kΩ, 1%, ¼ W axial resistors. The ladder board uses DIN0207 bodies
  with a 10.16 mm lead pitch.
- One Bourns 3296W-1-103LF 10 kΩ trimmer. Check the
  [manufacturer drawing](https://www.bourns.com/docs/Product-Datasheets/3296.pdf)
  if substituting another part. Terminal 2 is the wiper.
- One 5-pin and one 3-pin straight header on a 2.54 mm pitch. See the
  [board-by-board parts list](bom.csv) for footprint names.
- For the PCB version use a soldering workstation with suitable ventilation,
  eye protection and lead cutters. A breadboard and jumper wires suffice
  for the unassembled version.

Make a copy of [worksheet.csv](worksheet.csv). Enter all values in ohms,
even if the display shows kΩ. Keep the range and the probe connections
consistent. Touch the two probe tips together and record the lead reading.
With the probes apart the meter should indicate an open circuit. Avoid
touching exposed probe metal while measuring.

The commands below run from the folder containing this file. In a repository
checkout, first change into `labs/electronics`. The calculators need Python
3.10 or later and only its standard library.

## 1. Diagnose a resistor ladder

**Goal.** Detect a faulty section even when the total resistance looks right.

[Editable schematic](ladder/ladder.kicad_sch) · [PCB](ladder/ladder.kicad_pcb)

<img src="ladder/circuit.png" width="510" alt="Four series resistors with taps T0 to T4 connected to header J1">

1. Inspect the schematic. Labels with identical names on this sheet are
   electrically joined. Draw the path from T0 to T3. It crosses R1, R2 and R3.
2. On a breadboard, place four resistors in series with five distinct rows
   for the taps. On the PCB, install R1 through R4 at the marked outlines,
   then J1. Resistors may face either way. Check each joint visually.
3. Hold the common probe at T0. Record the readings at T0 through T4. T0
   to itself is the baseline. Use the first four numeric tap columns in the
   worksheet for the other readings.
4. Calculate each difference between adjacent readings. If the readings
   are `M0 ... M4`, the section at index i is `Mi − M(i−1)`. The same
   lead offset appears in both terms and cancels.
5. Check the arithmetic with the synthetic example below.

```sh
python3 measure.py ladder 2 1000 2004 3005 4002
```

| Section | Calculation in Ω | Result |
| --- | --- | ---: |
| R1 | 1000 − 2 | 998 Ω |
| R2 | 2004 − 1000 | 1004 Ω |
| R3 | 3005 − 2004 | 1001 Ω |
| R4 | 4002 − 3005 | 997 Ω |

The nominal component band is 990–1010 Ω. A measured value close to a
limit needs a meter uncertainty check. If each reading can be off by
±2 Ω, the difference can be off by ±4 Ω in the worst case. The calculator
compares with nominal limits only. Probe adjacent taps directly to cross-check
a suspicious result.

**Exercise.** Run `python3 measure.py ladder 0 950 2000 3000 4000`.
The total is 4000 Ω but the first two sections measure 950 Ω and 1050 Ω.
Their errors cancel in the total. Repeat your physical measurements three
times, lifting the probes between runs. Record the spread for each section.

## 2. Estimate electrical position

**Goal.** Use a fixed end-to-end reading and two wiper readings to estimate
how much of the resistive track lies between A and W.

[Editable schematic](position/position.kicad_sch) · [PCB](position/position.kicad_pcb)

<img src="position/circuit.png" width="510" alt="Potentiometer with A and B ends and centre wiper W">

1. Match the trimmer's terminal numbers to the silkscreen. Looking from
   above with the title upright, the board numbers run **3, 2, 1** from
   left to right. Fit RV1 and then J1. On a breadboard use three separate
   rows and identify the wiper from the drawing.
2. Measure A–B. Subtract the shorted-probe reading. The 10 kΩ part has
   a nominal ±10% tolerance, so use the measured total in the calculation.
3. Keeping the adjustment fixed, record A–W and W–B. Call the three
   lead-corrected readings T, L and R, respectively.
4. Let f be the electrical fraction from A. If both wiper readings include
   the same extra contact resistance c, then L = fT + c and R = (1−f)T + c.
   Subtracting eliminates c. Adding eliminates f.

```text
f = 0.5 + (L − R) / (2T)
c = (L + R − T) / 2
```

```sh
python3 measure.py position 10002 2507 7507 --leads 2
```

Corrected readings are 10000, 2505 and 7505 Ω. The estimate is **25.00%**
from A, with **5 Ω** shared excess. The estimate describes the electrical
track. It does not measure knob angle. Excess can also include meter error
or changing probe contacts. A small negative result calls for a repeat
measurement.

**Exercise.** Repeat at three different settings. Predict which pair stays
roughly constant. Verify that swapping A and B complements f while preserving
the excess. For the example the new position is 75%. Compare changes in
position with the spread across repeated measurements at one setting.

## 3. Trace an unexpected result

| Observation | Check |
| --- | --- |
| All readings are near zero | Confirm the probe tips are separate and on different rows. |
| One ladder tap and all later taps read open | Inspect the joint or resistor immediately before that tap. |
| A later reading is smaller than the preceding one | Check tap order and whether the meter changed units. |
| A–B changes with adjustment | Verify that terminal 2 is the wiper and that A and B are the outer terminals. |
| Position outside 0–100% | Repeat all three readings without moving the adjustment and confirm the lead correction. |
| Repeated readings change when a probe moves | Inspect header joints and contact pressure. |

## 4. Review the design like an engineer

1. Open a project in KiCad. Compare the labelled schematic nets with the
   corresponding PCB pads. Follow T1 and T3 on the back copper of the ladder.
2. Run the independent design check with KiCad 9 and its standard symbol and
   footprint libraries installed. Add `--cli /path/to/kicad-cli` if needed.

   ```sh
   python3 check_design.py --export
   ```

3. The check runs ERC and DRC with schematic parity, then exports each
   netlist. It compares all header connections with the lesson and checks
   component references, values and footprints against the CSV. Expect two
   passes with no reported violations. A failed run leaves earlier outputs
   untouched. Only use the output after a successful run.
4. Inspect the two generated ZIPs under `build/bench-electronics/`. Each
   contains six Gerbers, a job file and an Excellon drill file. Check for
   13 holes in the 44 × 48 mm ladder and 6 in the 44 × 32 mm position board.
   Both are two-layer designs drawn for a 1.6 mm board.
5. In a scratch copy, change the schematic value of R1 to 2 kΩ. A board
   can be electrically connected yet contain a wrong part. Expect the
   parity or parts-list check to catch this change.

For the Python tests install pytest and run `python3 -m pytest -q` in
this directory. The 21 cases cover arithmetic, measurement errors and
netlist comparisons. The actual KiCad checks run separately.

The two small boards illustrate why source inspection, electrical rules,
layout rules and real measurements answer different questions. A working
meter reading is evidence about the tested specimen only.

The hardware designs follow the repository's [CERN-OHL-S-2.0 licence](../../LICENSE).
Python lessons use the [lab licence](../LICENSE). The schematic symbols and
footprints come from the [KiCad standard libraries](https://www.kicad.org/libraries/license/).

## Offline SPICE check

Use KiCad 9 and ngspice 42 from the repository root. Supply a fresh
directory. Use `--cli` and `--ngspice` to select the executables.

```sh
python -m labs.electronics.spice --output build/bench-models
```

This checks both schematics and layouts, then derives six independent
DC decks from the validated XML. An ideal 1 mA simulation source probes
the ladder taps and five intermediate wiper settings. The program compares
14 equivalent resistances with analytical values and keeps the decks
and CSV results. This is purely numerical. No physical source is required.
The simulation omits meter loading, contact resistance and tolerances.
