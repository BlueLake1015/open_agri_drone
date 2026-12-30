# Open Agri Drone

OAD-H6 is an experimental ArduPilot-based robotics project. The repository
contains design assumptions, research code, firmware drafts and recorded
software-in-the-loop (SITL) output. **There is no physical validation of this
aircraft in this repository.** Treat the configuration as a design study.
Flight and chemical application remain outside this lab and require qualified
operators with the applicable approvals.

## Start with the offline lessons

From the repository root, use Python 3.10 or later. These examples use a
POSIX shell and were checked with Python 3.12. They need no autopilot, radio
or simulator download.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
python -m scripts.estimation_lab
python -m scripts.check_telemetry out/sitl_test/flight.csv
python -m pytest -q tests/test_estimation.py tests/test_telemetry.py tests/test_bench_calibration.py
```

| Lesson | What to do | Result to check |
| --- | --- | --- |
| [Foundation review](docs/01_foundation.md) | Compare maintenance, source, licensing and field evidence | Identify which claims belong to the upstream autopilot |
| [Position sensor](docs/02_bench.md) | Model a printable fixture, read a passive circuit and fit its scale | Three independent checks between two calibration points |
| [Sensor fusion](docs/06_estimation.md) | Recover a cart's position during an eight-second sensor outage | Compare the estimate with known motion in `build/estimation/cart.png` |
| [Feedback control](docs/07_control.md) | Compare a proportional and an integral controller on a virtual wheel | Predict the steady speed and run seven existing checks |
| [Telemetry](docs/08_telemetry.md) | Inspect the archived SITL recording | Verify timing, units and the sign of vertical speed |

The [bench CAD](hardware/bench/position_strip.py) is optional. To generate
STEP and STL and check them locally, run the following.

```sh
python -m pip install -e '.[dev,cad]'
python -m hardware.bench.position_strip
python -m pytest -q tests/test_position_strip.py
```

## Evidence and open work

| Evidence | Status |
| --- | --- |
| Synthetic cart | Seed 42 gives 1.122 m RMS position error from acceleration alone and 0.202 m with position fixes. |
| Archived SITL | [2,048 samples](out/sitl_test/flight.csv) cover 204.7 seconds of simulated time. The vertical consistency check gives a −0.0635 m residual. |
| CAD | Default model and a second pitch checked numerically, including STEP reimport. Fabrication and contact quality are unverified. |
| Physical OAD-H6 | No bench measurements, water trials or flight results established. |
| Controller integration | Earlier Python/C++ comparisons in `tests/test_cross_impl.py` had unresolved failures. The lesson tests above do not check controller parity. |

The old configuration comments describe planned work. There is no root
`make all` target, complete aircraft fabrication package or verified aircraft
parts list. The frame dimensions and mass entries in
[the YAML file](config/oad_h6.yaml) are assumptions. The bench fixture is
a separate teaching aid. The [saved outputs](out/sitl_test/) predate some
working-tree changes and cannot certify the current code.

See [LICENSE](LICENSE) and [package metadata](pyproject.toml) for the project's
GPL-3.0-or-later terms.
