---
title: Spray Unit Test Sheets
sidebar_label: Spray Unit Test Sheets
---

# Spray unit test sheets

Print these and fill them in as you build. Every row is something the design
currently assumes and nobody has measured. Where a row has a predicted value,
it comes from the model in `agri/oad/aircraft.py` or from
`src/quiver/attachments/designs/spray_unit/design.py`; if your measurement
differs, change the design file and rerun the checks rather than quietly
carrying on.

Keep the finished sheets with the aircraft log. The
[validation plan](../../verification/VALIDATION.md) says which evidence you
need before spraying anything but water.

**Safety for every sheet below.** Propellers off unless the sheet says
otherwise. The pump circuit carries up to 61 V: disconnect the battery before
touching wiring. Water only until the whole set is complete.

---

## Sheet 1. Parts as they arrive

Weigh and measure before anything is cut or ordered to fit.

| # | Item | Predicted | Measured | Notes |
| --- | --- | --- | --- | --- |
| 1.1 | Pump 5201, mass | 388 g | | |
| 1.2 | Pump, body size (L x W x H) | 123 x 76 x 52 mm | | |
| 1.3 | Jerrycan 5202, mass empty | 270 g | | |
| 1.4 | Jerrycan, outside size | 251 x 145 x 189 mm | | Lying on its side |
| 1.5 | Jerrycan, usable volume to the shoulder | 5.0 L | | Fill with a measuring jug |
| 1.6 | Jerrycan neck | DIN 51 | | Cap must take a vent and a hose |
| 1.7 | Nozzle bodies 5203, mass of four | 100 g | | |
| 1.8 | Flow meter 5204, mass | 40 g | | |
| 1.9 | Quick release 5207, both halves together | — | | Measure the seated height |
| 1.10 | Belly port face to deck top, seated | -175 mm from the airframe centre | | Arrow's document says -171 |
| 1.11 | Carbon tube, outside and inside diameter | 16 and 14 mm | | |

If 1.4 or 1.10 differ by more than 2 mm, change `design.py` and rerun
`python -m pytest -q src/tests/test_spray_unit.py` before cutting anything.

---

## Sheet 2. Bench calibration

Pump, bucket, measuring jug, pressure gauge and a stopwatch. No aircraft.

### 2a. Pump curve — the most important measurement in this project

The maker publishes 5 L/min open flow and 3.5 bar shut-off and nothing in
between. The whole design rests on what the pump does at about 2.3 bar.

| Command | Pressure (bar) | Flow (L/min) | Current (A) | Notes |
| --- | --- | --- | --- | --- |
| 1100 µs | | | | |
| 1300 µs | | | | |
| 1500 µs | | | | |
| 1700 µs | | | | |
| 1950 µs | | | | |
| Full, nozzles fitted | | | | This is the working point |
| Full, outlet closed | | 0 | | Shut-off pressure |

Expected working point: **1.18 L/min at 2.32 bar at the pump**, which is
1.62 bar at the nozzles plus 0.5 bar of check valve and 0.2 bar of line loss.
The straight-line catalogue model says the pump can hold 2.68 bar there, so
0.36 bar in hand. If you measure less than 2.32 bar at 1.18 L/min, the aircraft
has to spray slower: drop the ground speed until the pressure fits, then put
the new speed in `design.py`.

### 2b. Flow meter k-factor

Run water into a measured jug and count pulses. Repeat three times.

| Run | Pulses | Litres | Pulses per litre |
| --- | --- | --- | --- |
| 1 | | | |
| 2 | | | |
| 3 | | | |

Assumed: 4380 pulses per litre, in both `PULSES_PER_L` in
`agri/firmware/spray_node/src/main.cpp` and `flowmeter.k_factor_ppl` in
`agri/config/quiver.yaml`. The maker publishes no such figure; 4380 is read
off the divisor in their example code, so treat it as a guess until this
sheet is filled in. Put the measured mean in both files.

### 2c. Nozzle and pattern

| # | Check | Expected | Measured |
| --- | --- | --- | --- |
| 2.1 | Flow per nozzle at 3 bar | 0.40 L/min | |
| 2.2 | Check valve closing pressure | 0.5 bar | |
| 2.3 | Pressure at which the fan collapses | about 1.5 bar | |
| 2.4 | Fan angle at 1.6 bar, in free air | 110 degrees | |
| 2.5 | Width one fan covers on the ground, boom at 2.45 m | 4.1 m, an 80 degree effective angle | |
| 2.6 | Even spread across 2.8 m, on paper under the boom at 2.45 m | CV under 10 % | |

Tests 2.5 and 2.6 need water-sensitive paper in a line across the boom, with
the boom held still at working height, and they decide whether 2.8 m lanes are
honest. **2.5 is the one that matters.** A flat fan does not reach the ground
at its free-air angle, and everything the model says about uniformity turns on
what it does reach. The design assumes 80 degrees, narrowed from 110 by rotor
downwash, and nobody has measured it:

| Effective angle | Modelled variation across a lane |
| --- | --- |
| 60 degrees | 22 % |
| 70 degrees | 13 % |
| 80 degrees, assumed | 7 % |
| 90 degrees | 2 % |

Measure it with the rotors stopped, then repeat in a hover if you can do it
safely. If the answer is below about 70 degrees, narrow the lanes rather than
accepting the rate as an average.

---

## Sheet 3. Board bring-up

Follow the thirteen steps in the [spray unit build guide](../Manufacturing/Spray-Unit.md#tests-before-flight)
and record them here. The pump stays disconnected until step 9.

| Step | What it proves | Pass | Measured | Signature |
| --- | --- | --- | --- | --- |
| 1 | No short between 12VSW and ground | | | |
| 2 | Board powers up, LED pattern | | | |
| 3 | A 5 V demand signal never lifts PWM_IN above 3.7 V | | | |
| 4 | DroneCAN node appears, battery 3 shows 5000 mL | | | |
| 5 | Permit alternating, pump output enabled | | | |
| 6 | Permit stopped, pump output off within 1.5 s | | | |
| 7 | Processor held in reset, pump output off | | | |
| 8 | Flow meter pulses counted correctly | | | |
| 9 | Pump runs, current within rating | | | |
| 10 | Demand to flow follows the straight line | | | |
| 11 | Tank-low switch stops the pump | | | |
| 12 | No-flow fault raised when the hose is pinched | | | |
| 13 | Spray switch off stops everything | | | |

---

## Sheet 4. Fitting the unit to the aircraft

| # | Check | Expected | Measured |
| --- | --- | --- | --- |
| 4.1 | Dry unit mass, complete | 2.20 kg | |
| 4.2 | Full unit mass | 7.20 kg | |
| 4.3 | Aircraft mass, no payload, 20 Ah pack | 17.21 kg | |
| 4.4 | Take-off mass, full tank | 24.41 kg, limit 25.00 | |
| 4.5 | Hang test, 22 kg on the quick release for 30 minutes. This is the port's rating - no published one exists | No movement, no damage | |
| 4.5a | Gap between the quick-release halves, before and after 4.5 | Unchanged. Any growth is the printed adapter creeping | |
| 4.6 | Safety tethers fitted, both sides. Webbing, not wire rope | | |
| 4.6a | Slack in each tether with the unit hanging | 100 mm or less | |
| 4.7 | Centre of gravity, full tank | 15 mm behind centre | |
| 4.8 | Centre of gravity, empty tank | 15 mm behind centre | |
| 4.9 | Radar altimeter reading on the ground, full tank | Matches a tape measure | |
| 4.10 | Radar altimeter, aircraft tilted 15 degrees each way | No false low readings | |
| 4.11 | Ground clearance under the nozzles | 80 mm or more | |
| 4.12 | Boom clears the skids with the unit swinging | | |

Row 4.4 has about 0.6 kg of margin, and 0.25 kg if the aircraft weighs what
Arrow's table says rather than what they weighed. If 4.4 exceeds 25 kg, fill
the tank less; do not fly it anyway.

---

## Sheet 5. Hover checks, propellers on

Open space, hover at 2 to 3 m, 60 seconds each, in light wind. Record mean
current from the pack over the steady part. The predictions come from the fit
to Arrow's five instrumented flights, `P = 32.0 x mass^1.5 W`.

| # | Load | Mass | Predicted power | Predicted current | Measured power | Measured current | Hover throttle |
| --- | --- | ---: | ---: | ---: | --- | --- | --- |
| 5.1 | No payload | 17.21 kg | 2283 W | 42.9 A | | | |
| 5.2 | Dry unit | 19.41 kg | 2735 W | 51.4 A | | | |
| 5.3 | 2 L of water | 21.41 kg | 3168 W | 59.6 A | | | |
| 5.4 | Full 5 L | 24.41 kg | 3857 W | 72.5 A | | | |

A measurement more than 10 % above the prediction means the endurance numbers
in this repository are wrong and the flight times must be recalculated before
planning any real work. Expected flight times on 75 % of the pack: 21.0, 17.5,
15.1 and 12.4 minutes.

| # | Check | Expected | Measured |
| --- | --- | --- | --- |
| 5.5 | Attitude holds steady with a full tank | No slosh oscillation | |
| 5.6 | Yaw response with the boom fitted | | |
| 5.7 | Vibration levels (VIBE log) | Below 30 m/s² | |
| 5.8 | Behaviour as the tank empties in flight | Trim change only | |

---

## Sheet 6. First spraying, water only

Fly the mission from `agri/scripts/run_mission.py` over a measured area.

| # | Check | Expected | Measured |
| --- | --- | --- | --- |
| 6.1 | Permit starts when the switch goes on, in AUTO | | |
| 6.2 | Pump stops within 1 s of switching off the radio | 1.0 s in simulation | |
| 6.3 | Pump stops when the pilot takes over | At once | |
| 6.4 | Aircraft returns home when the tank reads low | At 250 mL left | |
| 6.5 | Volume used over a measured area | 20 L/ha ± 10 % | |
| 6.6 | Tank reading against actual volume used | ± 0.2 L | |
| 6.7 | Spray time per full tank | 4.25 minutes | |
| 6.8 | Area per full tank | 0.25 ha | |
| 6.9 | Deposit on paper across three lanes | Even, no stripes | |
| 6.10 | Pack used for one tank including transit | 343 Wh, 43 % of usable | |
| 6.11 | Drift visible outside the sprayed edge | None at 3 m/s wind or less | |

Only after every sheet above is complete, and the approvals your country
requires are in hand, should anything other than water go in the tank.
