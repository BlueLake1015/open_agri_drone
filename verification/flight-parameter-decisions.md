# Four flight settings, decided here

`verification/README.md` carried one line about these: *"`MOT_BAT_VOLT_MAX`,
`MOT_BAT_VOLT_MIN`, `MOT_PWM_TYPE` and `OA_OPTIONS` hold values outside the
ArduPilot documentation. Ask Arrow what they fly with."*

They were decided here instead, from the ArduPilot source already checked out
on this machine (`build/firmware-source`, ArduCopter 4.8.0-dev at `20622a39`),
from the board files under `src/pcb/`, and from a run against the SITL binary in
`agri/third_party/ardupilot_sitl/`. Every line of source quoted below is from
4.8.0-dev; the read-back test further down ran on the 4.7.3 binary, which is
what the repository ships. Re-read the enum and the ranges if the aircraft is
ever flown on a later release.

Two of the four turned out to be correct as Arrow wrote them, and only looked
wrong because the published range in ArduPilot's parameter documentation stops
at 12S. The other two are inert — they do nothing today — but one of them is a
value ArduPilot has not defined, and both were changed.

| Parameter | Was | Now | Decision rests on |
| --- | --- | --- | --- |
| `MOT_BAT_VOLT_MAX` | 60.9 | **60.9, keep** | 14 x 4.35 V is the pack's full charge; the published range is documentation only |
| `MOT_BAT_VOLT_MIN` | 46.2 | **46.2, keep** | 14 x 3.3 V is ArduPilot's own written recommendation |
| `MOT_PWM_TYPE` | 10 | **0** | No value 10 exists. The enum ends at 9 |
| `OA_OPTIONS` | 1 | **0** | Bit 0 is Rover-only and unimplemented; the Copter bits need Dijkstra, and `OA_TYPE` is BendyRuler |

Changed in
[`standard-params.param`](../docs/Operations/firmware/parameters/standard-params.param)
and
[`params-object-avoidance.param`](../docs/Operations/firmware/parameters/params-object-avoidance.param).

---

## Why two of them looked wrong

`libraries/AP_Motors/AP_MotorsMulticopter.cpp` declares both voltage limits
with a range in the comment block above them:

```
// @Param: BAT_VOLT_MAX
// @Description: ... Recommend 4.2 * cell count, 0 = Disabled
// @Range: 6 53
...
// @Param: BAT_VOLT_MIN
// @Description: ... Recommend 3.3 * cell count, 0 = Disabled
// @Range: 6 42
```

Both ceilings are 12S numbers: 42 V is 12 x 3.5 V, and 53 V is a little over
12 x 4.35 V. The ranges were written for a 12-cell aircraft. This one has 14
cells, so it clears both of them on arithmetic alone, before anything about the
aircraft is considered.

Nothing reads those ranges at runtime. They are harvested by
`Tools/autotest/param_metadata` to build the parameter wiki and the ground
station's slider limits. We checked rather than assumed: SITL was started, both
values set over MAVLink and read back.

```
MOT_BAT_VOLT_MAX   set   60.9 -> reads back 60.900001525878906
MOT_BAT_VOLT_MIN   set   46.2 -> reads back 46.20000076293945
```

Neither was rejected, clamped or complained about, and neither moved after the
voltage-compensation loop had been running for three seconds.

## 1. `MOT_BAT_VOLT_MAX` = 60.9. Keep it

60.9 / 14 = **4.35 V per cell**, which is the full charge of a high-voltage
lithium polymer cell.

The pack is BOM item 3410. Grepow's product page names it *"Tattu 4.0 14S
20000mAh HV 25C 53.2V UAV Lipo Smart Battery"* and lists *"Norminal Voltage:
53.2V"* and *"Configuration: 14S1P / 14 Cells"*. 53.2 / 14 = 3.80 V per cell,
which is the HV nominal; an ordinary 4.2 V lithium polymer cell is sold as 3.7 V
nominal and the same pack would be advertised as 51.8 V. `agri/config/quiver.yaml`
already carries `cell_full_v: 4.35` from the same reasoning.

What this parameter does, in `AP_Motors_Thrust_Linearization.cpp`: the resting
voltage estimate is divided by `batt_voltage_max`, and the result scales the
maximum thrust the mixer believes it has. Set it too high and the aircraft
under-estimates its own lift all the way through the flight and commands more
throttle than it needs; too low and it over-estimates near full charge, which is
the dangerous direction. 60.9 is the right number for this pack.

**What would overturn this:** the Grepow page does not actually print a charge
voltage — it says only "5C Fast Charging". The 4.35 V comes from the "HV" in the
product name and the 3.80 V nominal, not from a quoted datasheet line. Read the
charger's cut-off on the first charge (Tattu's own TA7200 Pro is the recommended
charger). If the pack charges to 58.8 V and stops, it is a 4.2 V cell after all
and this parameter becomes 58.8.

## 2. `MOT_BAT_VOLT_MIN` = 46.2. Keep it

46.2 / 14 = **3.30 V per cell**, which is exactly what ArduPilot's own parameter
description recommends: *"Recommend 3.3 * cell count"*.

It is also consistent with the rest of the file: `BATT_LOW_VOLT` is 46.2,
`BATT_CRT_VOLT` is 44.8 (3.2 V per cell) and `BATT_ARM_VOLT` is 47.5 (3.39 V per
cell).

The firmware enforces one real constraint on this parameter, at
`AP_Motors_Thrust_Linearization.cpp:169`:

```cpp
batt_voltage_min.set(MAX(batt_voltage_min, batt_voltage_max * 0.6));
```

0.6 x 60.9 = 36.54 V. 46.2 is comfortably above it and is not silently raised.
The SITL read-back above confirms it.

## 3. `MOT_PWM_TYPE` = 10. Changed to 0

**There is no value 10.** `libraries/AP_Motors/AP_Motors_Class.h` defines the
whole enum:

```cpp
enum class PWMType : uint8_t {
    NORMAL = 0, ONESHOT = 1, ONESHOT125 = 2, BRUSHED = 3,
    DSHOT150 = 4, DSHOT300 = 5, DSHOT600 = 6, DSHOT1200 = 7,
    PWM_RANGE = 8, PWM_ANGLE = 9,
};
```

### It is inert today

Three places in the firmware read it, and we read all three:

* `AP_Motors_Class.cpp:130` switches on it to pick the output mode. The switch
  ends in `default: hal.rcout->set_output_mode(mask, MODE_PWM_NORMAL);` — so an
  unknown value falls through to normal PWM.
* `AP_Motors_Class.cpp:237` `is_digital_pwm_type()` lists every enumerator and
  returns false for anything that is not a DShot one. 10 matches nothing and
  returns false, which is what 0 does too.
* `AP_MotorsMulticopter.cpp:548` compares it against `PWM_RANGE` and
  `PWM_ANGLE`. Both false, as they are for 0.

So 10 behaves exactly like 0, and nothing in flight depends on the change.

### Why change it anyway

The enum is packed with no gaps, so **10 is the next value ArduPilot will hand
out**. A firmware update that adds a tenth output mode would silently switch the
motor outputs to it. That is a reconfiguration nobody asked for, arriving with a
routine upgrade.

And the PWM path is real on this aircraft. The main board's four ESC connectors
each carry CAN and one PWM line:

| Connector | Pin 1 | Pin 2 | Pin 3 | Pin 4 | Pin 5 |
| --- | --- | --- | --- | --- | --- |
| J27 | GND | `CAN1_L` | `CAN1_H` | GND | `/IO_CH1` |
| J32 | GND | `CAN1_L` | `CAN1_H` | GND | `/IO_CH2` |
| J40 | GND | `CAN1_L` | `CAN1_H` | GND | `/IO_CH3` |
| J23 | GND | `CAN1_L` | `CAN1_H` | GND | `/IO_CH4` |

Read from `src/pcb/main_pcb/Quiver_PT3_Main_PCB-rounded.kicad_pcb`. `SERVO1` to
`SERVO4_FUNCTION` are 33 to 36 — motors 1 to 4 — so `IO_CH1` to `IO_CH4` are the
motor outputs, and `MOT_PWM_TYPE` sets their mode. The motors are commanded over
DroneCAN (`CAN_D1_UC_ESC_BM` = 15, binary 1111), but the PWM wire to each ESC is
physically there and the autopilot drives it.

0 is the value that means what the aircraft does, and it is the only value that
cannot change meaning under a firmware update.

## 4. `OA_OPTIONS` = 1. Changed to 0

`AP_OAPathPlanner.h` defines the bits:

```cpp
enum OARecoveryOptions {
    OA_OPTION_DISABLED = 0,
    OA_OPTION_WP_RESET = (1 << 0),
    OA_OPTION_LOG_DIJKSTRA_POINTS = (1 << 1),
    OA_OPTION_FAST_WAYPOINTS = (1 << 2),
};
```

`OA_OPTIONS` = 1 is bit 0, `OA_OPTION_WP_RESET`. The parameter's own
documentation lists it for Rover only:

```
// @Bitmask{Rover}: 0: Reset the origin of the waypoint to the present location, 1: log Dijkstra points
// @Bitmask{Copter}: 1:log Dijkstra points, 2:Allow fast waypoints (Dijkastras only)
```

Grepping the whole tree for that constant returns exactly one hit, and it is a
comment:

```
libraries/AR_WPNav/AR_WPNav_OA.cpp:76:   // ToDo: handle "if (oa->get_options() & AP_OAPathPlanner::OA_OPTION_WP_RESET)"
```

So bit 0 is not implemented on any vehicle, let alone Copter. **`OA_OPTIONS` = 1
does nothing.**

Neither of the other two bits is useful here either. `OA_OPTION_LOG_DIJKSTRA_POINTS`
is read in `AP_OADijkstra.cpp` and `OA_OPTION_FAST_WAYPOINTS` in
`AC_WPNav_OA.cpp`, and both only run under the Dijkstra planner.
`params-object-avoidance.param` sets `OA_TYPE` = 1, BendyRuler. Every bit this
parameter has is either unimplemented or belongs to a planner this aircraft does
not use.

0 is therefore the honest value: avoidance is on, and none of its options apply.
Avoidance itself is not touched — `OA_TYPE` = 1 and `AVOID_ENABLE` = 3 are what
turn it on, and they stay.

**If the planner ever changes to Dijkstra**, revisit this. Spraying a field is a
long string of short straight lanes, and `OA_OPTION_FAST_WAYPOINTS` (value 4)
stops the aircraft braking to a halt at every turn. That is worth having — but
only with `OA_TYPE` = 2.

---

## What we did not change

`docs/Engineering-Reports/Dev-Kit-Engineering-Report.md` describes `OA_OPTIONS`
= 1 as *"Basic avoidance features enabled"*, which is not what the parameter
does — `OA_TYPE` is the enable. That report is Arrow's record of an aircraft
they flew, so it was left as written, the same way Arrow's schematic was left
alone over R8. The firmware index, which is an instruction rather than a record
and which this fork already maintains, was corrected.

The same index also described the pack as 12S in three rows and quoted a
`BATT_ARM_VOLT` of 42 that the parameter file has not held since Arrow's commit
`8dc01d2`. Both corrected.
