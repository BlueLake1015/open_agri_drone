# 2 · Build and calibrate a passive position sensor

Make a strip with five contact points. Touch a probe to a contact and infer
which position it represents from its resistance. This is a discrete position
sensor for a tabletop experiment. It has no battery, motor or vehicle connection.
The examples below use calculated or synthetic values. The physical build has
not been tested.

## 1. Lay out the part

[The CAD program](../hardware/bench/position_strip.py) works in millimetres.
The clipped corner indicates the origin end. Each hole has one more tick than
its zero-based station number. The five stations span four intervals.

```text
    clipped corner                                  top view
     /---------------------------------------------------+
    |                                                    |
    |     O         O         O         O         O      |  30 mm
    |     |         ||       |||       ||||     |||||    |
    +----------------------------------------------------+
          0        20        40        60        80         x (mm)
    | 12  |<------------- 4 × 20 mm ------------->| 12   |
```

With 12 mm of material from each end to the nearest hole centre, total length
is 4 × 20 + 24 = **104 mm**. The centreline is 15 mm from either long edge.
The model uses a 3 mm thick plate and 3.4 mm clearance holes, leaving a nominal
0.2 mm radial gap around a 3 mm screw. This is a design allowance. Measure the
actual fit before relying on it.

```sh
python -m hardware.bench.position_strip
python -m pytest -q tests/test_position_strip.py
```

Open `build/bench/position_strip.step` for dimension checks. Use the STL at
millimetre scale with its flat, ungrooved face down for printing on an
insulating material. Check the preview spans 104 × 30 × 3 mm. The three
CAD tests check the shape, an alternate pitch and invalid input. Measure
the printed end-to-end hole spacing separately. For equal-sized holes,
subtract one diameter from the outside-to-outside distance.

## 2. Gather parts

| Qty | Item | Check before assembly |
| ---: | --- | --- |
| 1 | Insulating strip, printed or made from sheet | Holes line up and accept screws without forcing |
| 5 each | Conductive M3 × 12 mm machine screws, flat washers and nuts | Heads exposed for probing, enough thread for contact stack |
| 8 | M3 solder lugs | Two per resistor, fit under the plate without touching adjacent stations |
| 4 | 1 kΩ axial resistors, 1%, ¼ W | Measure individually and label R1 through R4 |
| 1 | Multimeter with resistance range above 4 kΩ and two probes | Shorted probes give a stable baseline |
| 1 set | Ruler or calipers, hand tools and equipment for making the lug joints | Check the joints before installation |

## 3. Assemble and check continuity

```text
  black probe fixed at 0         red probe touches one screw at a time
       |                                            |
       o----[ R1 ]----o----[ R2 ]----o----[ R3 ]----o----[ R4 ]----o
       0              1              2              3              4

  Each station, top to bottom
  screw head → insulating plate → lug(s) → flat washer → nut
```

1. Lay out each resistor between two lugs on a 20 mm centre-spacing template.
   Join its leads to the lug tabs off the plate. Check each link on the meter.
2. Insert the screws from above. On the back, stack one lug at each outer
   station and two at each interior station. Put a washer and nut over each
   stack. Orient the links along the strip and keep the exposed leads apart.
3. Secure each joint against rotation without crushing the plate. Support
   the ends so the contacts underneath stay clear of conductive surfaces.
4. With only the meter attached, record the resistance from station zero to
   each screw head, including zero itself. Repeat three times, lifting the
   probe between readings. Keep separate rows for each trial, in ohms.

Four resistors in series add. Ideal readings are 0, 1000, 2000, 3000 and
4000 Ω before contact resistance. A 1% resistor can differ by 10 Ω, so four
in the same direction can move the total by 40 Ω. An open circuit after one
station suggests checking that link. Equal neighbouring readings suggest a
short. Changing values under light probe pressure suggest a loose contact.

## 4. Calibrate with two endpoints

Let L be the measured end span. Use the endpoint readings to estimate
position as `x = L × (R − R0) / (R4 − R0)`. This removes a constant offset
and a common scale error. The interior measurements test the assumption of
equal spacing and equal resistances.

```sh
python -m hardware.bench.calibrate 2 1007 1997 3002 4002 --span-mm 80
```

For these **synthetic** readings, station 1 gives
80 × (1007 − 2) / 4000 = 20.10 mm. The three interior errors are +0.10,
−0.10 and 0.00 mm. The endpoint errors are zero by construction.
[The calculation](../hardware/bench/calibrate.py) rejects missing, repeated,
descending or nonfinite readings. It cannot tell if all readings use the wrong
units or whether the holes are equally spaced.

**Exercise.** Generate a second strip with `--pitch 25 --out build/wide`.
Predict its length and span before opening the model. Expect 124 mm and
100 mm. Compare three sets of readings. A persistent error suggests bias,
while variation between repeated readings measures repeatability. With only
five contacts, you cannot infer arbitrary positions between them. The next
lesson explores what can be inferred between observations in **time**.
