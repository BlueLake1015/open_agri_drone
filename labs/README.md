# Offline robotics labs

The position and timestamp exercises were adapted from the previous workspace and retain its
[GPL-3.0-or-later licence](LICENSE). They run independently of the aircraft
model and use synthetic measurements. Run the examples from the repository root
with the development environment activated.

## Hands-on electronics

Begin with [the two meter exercises](electronics/README.md). Read the
schematics, predict a resistance, and compare your prediction with a
measurement. The boards have separate KiCad projects, a parts list, a blank
worksheet and command-line calculators. Their design checks run independently
of the Quiver board audit.

## Position estimation

Work through [the Kalman filter exercise](estimation.md). The cart has known
motion, so the error can be measured directly. The plots and CSV are written
to the ignored `build/` directory.

```sh
python -m labs.estimation_lab
python -m labs.estimation_lab --no-outage --out build/continuous
python -m labs.estimation_lab --bias 0.06 --out build/bias
```

## Timestamp and sign check

```sh
python -m labs.check_telemetry labs/synthetic.csv
python -m pytest -q labs
```

In [the example](synthetic.csv), a vertical stage rises one metre and returns
to the origin. The columns are elapsed seconds, height in metres (positive up)
and velocity in metres per second (positive down). Expect five samples, four
seconds and zero net displacement. The first interval gives a rise of 0.5 m.
Deliberately duplicate a timestamp in a scratch copy to see a validation error.

This checks whether two recorded channels agree. It cannot determine absolute
accuracy without an independent reference. The archived Quiver flight reports
are narrative records and are not inputs for this exercise.
