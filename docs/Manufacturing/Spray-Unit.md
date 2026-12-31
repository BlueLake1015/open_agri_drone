---
title: Spray Unit
sidebar_label: Spray Unit
---

# Spray unit build guide

> **Design draft, revision A. Nothing here has been built or tested.** Have
> someone experienced review the board and the mounting before you order parts.
> The pump circuit carries up to 61 V. Disconnect the battery before touching it.

A removable 5 litre sprayer for the belly port. It clips on with the aircraft's
own quick release. The aircraft is not modified, apart from one cable from the
main board to the belly.

![Spray unit with tank, pump, control box and boom](../images/spray-unit.png)

| | Value | Basis |
| --- | --- | --- |
| Rate and speed | 20 L/ha at 3.5 m/s on 2.8 m lanes | Set by the pump, see below |
| Total flow | 1.18 L/min | Calculated |
| Nozzle and pump pressure | 1.6 and 2.3 bar | Calculated; the pump can hold 2.68 bar there |
| Usable speed band | 3.4 to 3.8 m/s | Fans collapse below, pump runs out above |
| Area and time per tank | 0.25 ha, 4.25 minutes of spraying | Calculated |
| Battery per tank | 343 Wh, about 43 % of the usable pack | Fitted to Arrow's flights |
| Mass, dry and full | about 2.2 and 7.2 kg | CAD and catalogue |
| Take-off mass with the 20 Ah pack | about 24.4 kg, limit 25 kg | Arrow weighed 17.21 kg without payload |

**Why 3.5 m/s and not 4.** The pump's maker publishes two numbers: 5 L/min with
the outlet open, and 0.35 MPa working pressure. On the straight line between
them, the pump can hold 2.56 bar at the 1.34 L/min that 4 m/s needs, and the
nozzles need 2.82 bar. It does not reach the first draft's working point.
At 3.5 m/s there is 0.36 bar in hand. Measure the real curve
([sheet 2a](../Operations/Spray-Unit-Test-Sheets.md#2a-pump-curve--the-most-important-measurement-in-this-project));
a flatter one buys the speed back, a worse one costs more.

Change dimensions in `src/quiver/attachments/designs/spray_unit/design.py`. Then run:

```sh
python -m quiver.attachments.designs.spray_unit.assembly --export build/spray-unit
python -m pytest -q src/tests/test_spray_unit.py
```

The first command writes the deck DXF, the print STLs, a STEP file and the mass list.

## How the pump is stopped

The pump runs only while every link in this chain agrees. Any one of them stops
it - as long as the switch itself works. Every link acts on the gate of one
MOSFET, so if that MOSFET fails short the pump runs until the battery is
disconnected, and the fuse will not clear at the working current. The board
reports the fault; it cannot act on it, and the red light on the board watches
the pump itself, so it stays lit while the pump has power. If the pump will not
stop, land and pull the battery before going near the boom. See the
[board review](../../verification/spray-board-review.md).

| Link | Stops the pump when |
| --- | --- |
| Flight controller script | Not armed, not in AUTO, no radio, spray switch off, battery or tank low, or too high |
| Permit signal | It stops alternating. Stuck on, stuck off and a cut wire all count. |
| Board hardware | The permit has gone, even if the board's own processor has crashed |
| Board processor | No flow, a leak, an empty tank, or a power switch that does not obey |
| Pump controller | Its control pulses have been missing for one second |
| Check valves | Pressure at the nozzles falls below 0.5 bar |

Simulated with Arrow's ArduPilot version. Times run from the failure:

| Failure | Permit signal stops | Pump command stops |
| --- | ---: | ---: |
| Radio loss | 1.0 s | 1.0 s |
| Spray switch off | 0.3 s | 0.3 s |
| Pilot changes mode | at once | at once |
| Main battery low | 1.5 s | 2.0 s |
| Above 5 m | at once | keeps going, the board cuts power |
| Script stops | at once | keeps going, the board cuts power |
| Radio loss **without** the script | no permit exists | **14.3 s** |

## Flown in simulation

Those were single failures on a short test flight. The table below is whole
spray missions: the planner lays out the lanes, ArduPilot flies them in AUTO
with this aircraft's mass and measured power, and the spray board is replaced
by a script that drains the tank exactly as the board would. Run them with:

```sh
cd agri
python scripts/run_mission.py --field fields/demo_40x24.yaml --out out/demo
python scripts/run_mission.py --field fields/demo_40x24.yaml --failure radio_loss
python scripts/run_mission.py --field fields/demo_0p3ha.yaml --out out/big
```

| Mission | What happened |
| --- | --- |
| 0.096 ha field, nothing broken | 12 lanes in 4 min 18 s. 1.35 L used, 18.4 L/ha average, 94 % of the field covered, 2 cm cross-track error. Pack used 4,789 mAh, a quarter of it. The modelled deposit varies by 26 % on a field this small, where every lane is 21 m long and the aircraft is accelerating or braking for most of it; the offline model gives 10.5 % over a 0.3 ha rectangle. |
| 0.31 ha field, more than one tank | Sprayed until the tank read 250 mL left at 6 min 11 s, then returned home on its own and landed at 7 min 13 s. 4.75 L out, 78 % of the field. The rest needs a second tank. |
| Radio loss while spraying | Permit stopped after 0.98 s, pump demand at once, aircraft returned home. |
| Pilot takes over | Permit and pump stopped at once, aircraft held position. |
| Main battery below its threshold | Permit stopped after 1.4 s, pump at once, aircraft landed. |
| Permit script stopped | Permit stopped at once. The autopilot keeps asking for pump flow, which is the case the board's hardware cutoff exists for; in simulation the stand-in board stops too, so the tank stops draining. |

What the simulation cannot show: the simulator has no CAN bus, so the real
board is not in the loop; the simulated aircraft does not get lighter as it
sprays; and the pump is assumed to deliver what it is asked for. The spray
pattern itself is a model, not a measurement.

After the permit stops, the board removes power within 0.3 s in software. The
hardware does it within 1.5 s by itself, which is a calculated worst case.
Repeat the simulation from `agri/` with `python -m scripts.permit_sitl path/to/arducopter`.

## Buy and measure first

The full list is in [spray-unit-bom.csv](./spray-unit-bom.csv). Start with these:

1. **Pump 5201.** Measure flow at 2, 2.5, 3 and 3.5 bar
   ([sheet 2a](../Operations/Spray-Unit-Test-Sheets.md#2a-pump-curve--the-most-important-measurement-in-this-project)).
   You need 1.18 L/min at 2.3 bar to spray at 3.5 m/s. Below about 3.4 m/s the
   nozzle fans collapse, so a weaker pump means a lower application rate or
   bigger nozzles, not just a slower aircraft.
2. **Jerrycan 5202.** Measure length, width, height and the neck position.
3. **Quick release 5207.** Measure from the aircraft's lower plate to the payload
   half's bolt face. The CAD assumes 50 mm. It carries no load rating and will
   not get one - it is a generic clamp bolted to a printed adapter - so step 10
   of the tests below is what authorises flying a full tank.

Enter the measurements in `design.py`, then rerun the tests before cutting or
printing. The [build pack](./Build-Pack.md) is the full order of work and the
[test sheets](../Operations/Spray-Unit-Test-Sheets.md) are printable records.

## Wiring

Colours are suggestions. Check every cable end to end with a meter.

**5401, belly port to control board.** 24 AWG, about 250 mm. One end plugs into J1
on the payload-side attachment board, the other is a 6-way Molex Micro-Fit plug.

| Attachment board J1 | Signal | Control board J1 |
| --- | --- | --- |
| 6 and 8 | GND | 1 |
| 10 | 12 V supply | 2 |
| 2 and 4 | 12VSW, the permit signal | 3 |
| 12 | FMU_CH1, pump demand | 4 |
| 11 | CAN high | 5 |
| 9 | CAN low | 6 |

**5402, pump supply.** 20 AWG, from Main PCB J26 to the belly, ending in a female
XT30. It mates with J2 on the control board.

| Main PCB J26 | Signal | Control board J2 |
| --- | --- | --- |
| 1 | Switched battery negative | 1, marked minus |
| 2 | Battery positive | 2, marked plus |

> This run is fused at both ends: F2, a 5 A fuse on the aircraft's main board,
> and F1, 4 A, on ours. Both break 50 A, against a pack that can deliver
> hundreds of amps into a short, so they cover a stalled pump and not a short
> circuit. Fitting a cartridge that can break the fault was considered and
> rejected: it melts no faster than F2 does, so it might simply let the
> aircraft's fuse blow instead of ours. The protection against a short is
> therefore how the cable is run, not what is in series with it:
>
> * one continuous length, no joints anywhere along it;
> * strain-relieved at both ends, so nothing pulls on a terminal;
> * sleeved where it crosses the frame or any edge.
>
> Being 4 A and 5 A of the same family the two fuses will not discriminate, so a
> fault here can take out the main board's fuse as well - **carry a spare F2
> cartridge**, a 5 A Nano2, because that one is inside the aircraft. Do not
> leave the aircraft battery connected while anyone works on this cable. See the
> [board review](../../verification/spray-board-review.md) and the
> [decision note](../../verification/spray-board-decisions.md).

**5403, pump.** 20 AWG for power, 24 AWG for the signal.

| Control board | Pump wire |
| --- | --- |
| J3 pin 1, marked minus | Black |
| J3 pin 2, marked plus | Red |
| J4 pin 1 | White, control signal |
| J4 pin 2 | Brown, signal ground |

**Never join the pump's black or brown wire to the aircraft's GND.** Arrow keeps
battery negative separate from signal ground, and so does this board.

The flow meter plugs into J5: 1 is 5 V, 2 is the pulse, 3 is GND. An optional
float switch that closes when the tank is low goes on J6.

## Assembly

1. Cut the deck and print the parts: four walls, 40 % infill, PETG-CF. Print the
   post sockets and boom clamps so the layers run along the tubes.
2. Bolt the payload half of the quick release to the deck with M3 screws and
   locking nuts. Fit the payload-side attachment board.
3. Fit the four feet with M5 screws and rubber tips. Adjust them until they just
   touch the lower plate with the unit clipped on.
4. Clamp the posts into the sockets, then the boom into its clamps.
5. Fit the nozzles 450 mm and 600 mm either side of centre, fans across the
   direction of flight.
6. Strap the empty can under the deck, neck to the right and near the top, with
   2 mm foam above it.
7. Band the pump under the rear of the deck.
8. Plumb: weighted suction hose in the can, filter, pump, flow meter, tees, nozzles.
9. Screw the control board into its box, seal the cable glands and close the lid.
10. Fit both safety tethers between the deck and the frame. **Webbing, not wire
    rope**, and take up the slack until no more than 100 mm is loose. A 350 mm
    webbing sling catches the full unit at about 0.97 kN from 100 mm of slack;
    wire rope of the same length catches it at about 2.4 kN, past the rating of
    a 2 kN sling.

Fill the can only with the unit off the aircraft.

## Tests before flight

Stop at the first failure. Use water only.

| Step | Test | Pass |
| --- | --- | --- |
| 1 | Control board alone, 12 V supply limited to 0.15 A | 5.0 V and 3.3 V present, green light blinking |
| 2 | Still powered, a 3.3 V then a 5 V square wave into J1 pin 4, measured on PWM_IN at D9's anode | Follows the input up to 3.3 V, and never above 3.7 V on 5 V |
| 3 | Resistance between GND and J2 minus | Above 1 MΩ |
| 4 | 48 V limited to 0.5 A on J2, 470 Ω 10 W load on J3, permit held low, then held at 12 V | No voltage on J3 either way |
| 5 | As 4, with a 10 Hz 12 V square wave as the permit | J3 on after 1 to 1.5 s |
| 6 | As 5, with PUMP_EN tied to 3.3 V to take the processor out, then stop the wave high and low | J3 off within 1.5 s both times |
| 7 | Pump and nozzles on a bucket, 3.5 bar for 10 minutes | No leaks |
| 8 | Collect 1 litre through the flow meter, three times | Within 3 % after calibration |
| 9 | Collect from each nozzle for one minute | All within 5 % of the mean |
| 10 | Hang 22 kg from the clipped-on deck for 30 minutes, tethers slack. Measure the gap between the quick-release halves at the start and the end | No movement, no damage, and the gap unchanged |
| 11 | On the aircraft, **propellers off**: spray switch, mode change and radio off while pumping | Pump stops every time |
| 12 | As 11, while watching radio signal strength | No change when the pump runs |
| 13 | Altimeter reading with a full tank, pump on and off | No false readings |

Then fly the empty unit, then 2 litres, then 3.5, then 5. Arrow's logged payload
flights reached 4.5 kg, and the belly port has no published limit and will not
get one. A unit holding 2 litres already weighs 4.2 kg.

Re-torque the four M3 screws through the printed adapter after the first three
flights. PETG relaxes under bolt preload, and a joint that loses preload works
loose rather than breaking.

## Settings

1. Load Arrow's standard parameters, `params-battery-20Ah.param`, then
   `agri/firmware/ardupilot/params/quiver-spray.param`.
2. Copy `agri/firmware/ardupilot/scripts/spray_permit.lua` to `APM/scripts/` on the
   flight controller's SD card.
3. Measure the pump curve and flow meter factor. Enter them in
   `agri/firmware/spray_node/src/main.cpp`, then build and flash the board:
   `pio run -d agri/firmware/spray_node -t upload`.

The tank appears as battery 3. Its "mAh" are millilitres and its "amps" are
litres per hour. At 250 mL, or on any board fault, the aircraft returns home.
