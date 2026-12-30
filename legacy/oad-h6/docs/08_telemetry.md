# 8 · Check an archived simulation without running an autopilot

Use [the saved CSV](../out/sitl_test/flight.csv) to answer a narrow question.
Does the reported change in altitude agree with the recorded vertical velocity?

## 1. Identify the signal and clock

Read the `GLOBAL_POSITION_INT` branch in [the recorder](../oad/sitl.py).
The [MAVLink message definition](https://mavlink.io/en/messages/standard.html#GLOBAL_POSITION_INT)
describes a filtered position. Neither raw accelerometer samples nor an
independent truth trajectory appear in this message. Feeding this position
and its companion velocity into the teaching filter as independent sensors
would count correlated information twice.

| CSV | Message field | Conversion in the recorder |
| --- | --- | --- |
| `t` | `time_boot_ms` | Subtract the time origin and express simulated time in seconds |
| `alt` | `relative_alt` | Divide mm by 1,000 for metres above home |
| `vx, vy, vz` | `vx, vy, vz` | Divide cm/s by 100 for north, east and **down** in m/s |

The [local coordinate helper](../oad/geo.py) returns east, north, **up**.
Thus a north-east-down velocity of (2, 3, −1) would be (3, 2, 1) in
east-north-up coordinates. The CSV's altitude already increases upward.

## 2. Integrate the samples

```sh
python -m scripts.check_telemetry out/sitl_test/flight.csv
python -m pytest -q tests/test_telemetry.py
```

[The checker](../scripts/check_telemetry.py) uses the average velocity across
each adjacent pair. The first pair spans 0.1 s with velocities −0.71 and
−0.60 m/s. The implied rise is −0.1 × (−0.71 − 0.60) / 2 = 0.0655 m.
Subtracting the logged altitudes gives 2.412 − 2.345 = 0.067 m.

| Quantity | Archived SITL value |
| --- | ---: |
| Samples | 2,048 |
| Simulated elapsed time | 204.7 s |
| Minimum and maximum step | 0.1 s each |
| Last altitude minus first altitude | −2.347 m |
| Sum of integrated rises | −2.2835 m |
| Difference | −0.0635 m |

The first sample is already above home. A negative net change is consistent
with the final sample near zero. The [event record](../out/sitl_test/statustext.log)
reports disarming at 203.70 s. This checks internal consistency of one
recording. The 6.35 cm difference is **not a position accuracy measurement**.
Sampling, rounding and estimator corrections can all contribute.

## 3. Break a copy and diagnose it

1. Copy the first three rows including the header into a scratch CSV. Verify
   the first pair above. Duplicate the last row. Expect an error for a
   non-increasing timestamp.
2. Replace one velocity with a blank. Expect the checker to identify the
   row with the invalid numeric field. Replacing missing velocity with zero
   invents a measurement.
3. On a fresh copy remove a middle sample. The longest interval grows. The
   trapezoid now spans a missing observation and may hide a change of speed.
   The checker reports the gap through the maximum interval. It does not
   certify the resulting integral.
4. For a wheel encoder log on a ground robot, repeat the calculation with
   forward speed and distance along a straight track. Use a separate measured
   distance if you want to test accuracy.
