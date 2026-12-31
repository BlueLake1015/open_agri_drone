# Spray software

Everything that decides where the liquid goes: the aircraft's mass and power
model, field coverage planning, ArduPilot missions, the spray board firmware,
and the simulations that check the whole chain. It started life in an earlier
hexacopter project called OAD-H6 and now describes the Quiver with the
belly-port [spray unit](../docs/Manufacturing/Spray-Unit.md).

**Nothing here has been run on a real pump, nozzle or aircraft.** The aircraft
numbers come from Arrow's measurements; the spray numbers are catalogue
figures waiting to be replaced by bench measurements.

| Path | Contents |
| --- | --- |
| `config/quiver.yaml` | The design file everything reads. Aircraft numbers are sourced line by line. |
| `oad/aircraft.py` | Mass, balance, power and endurance, fitted to five of Arrow's flights |
| `oad/spray.py`, `oad/control.py` | Nozzles, pump, and the rate controller the board runs |
| `oad/coverage.py`, `oad/mission.py` | Field lanes, headlands and ArduPilot mission files |
| `oad/simulate.py`, `oad/sitl.py` | Offline simulation, and flying the real firmware in ArduPilot's simulator |
| `oad/sitl_model.py` | The simulated aircraft: physics model plus simulator-only parameters |
| `oad/deposition.py`, `oad/logs.py` | Where the liquid landed, from a simulation or a real flight log |
| `firmware/spray_node/` | Firmware for the [spray control board](../src/pcb/spray_pcb/README.md) |
| `firmware/ardupilot/` | The permit script, aircraft parameters, and simulator-only files |
| `scripts/run_mission.py` | Plan a field, simulate it, fly it in the simulator, report |

## Where each number comes from

The aircraft already exists, so this is not a sizing exercise:

* **Power** is a fit to Arrow's T-03 endurance study - five instrumented
  flights between 17.2 and 25.0 kg. Momentum theory says power grows as
  mass^1.5 and the flights follow that to within 7 %, so one constant covers
  the aircraft: `P = 32.0 * mass^1.5 W`. No guessed figure of merit.
* **Mass** is Arrow's weigh-in (17.21 kg with the 20 Ah pack) plus the spray
  unit from the CAD. Take-off is 24.41 kg against a 25 kg limit.
* **Tuning** for the simulator is read from Arrow's own
  `standard-params.param`, so the simulated aircraft flies like theirs.
* **Spray** numbers come from `src/quiver/attachments/designs/spray_unit/design.py`.
  `src/tests/test_spray_unit.py` fails if the two files drift apart.

```sh
python -m oad.aircraft          # the mass and power report
python -m oad.sitl_model        # regenerate the simulator model and parameters
```

## Controllers

There is one spray rate controller and it runs on the board, which is the only
part that can see the flow meter. The autopilot sends an open-loop flow demand
through ArduPilot's own AC_Sprayer (`SPRAY_PUMP_RATE`), and the board turns
that demand into flow, closing its loop on measured pulses. The Python version
in `oad/control.py` is the twin of the C++ in `firmware/spray_node`, and
`tests/test_cross_impl.py` runs both step for step and compares them.

## Simulation

`oad` installs with the rest of the repository, so set the environment up once
from the repository root:

```sh
python -m pip install -e '.[dev]' -c constraints.txt
python -m pytest -q agri/tests       # or plain `pytest` for the aircraft too
make -C agri/firmware/spray_node test
pio run -d agri/firmware/spray_node  # ESP32 image, needs PlatformIO
```

The rest of this section runs from `agri/`:

```sh
scripts/fetch_sitl.sh               # or point OAD_SITL_BIN at your own build
python scripts/run_mission.py --field fields/demo_40x24.yaml --out out/demo
python scripts/run_mission.py --field fields/demo_40x24.yaml --failure radio_loss
python -m scripts.permit_sitl path/to/arducopter   # the failure matrix on a short flight
```

The simulator has no CAN bus, so the spray board cannot be on the simulated
bus. `firmware/ardupilot/sitl/sim_tank.lua` stands in for it: it watches the
permit relay and the pump demand exactly as the board does and reports the tank
as battery 3, which is what makes the low-tank failsafe fire. Never load that
file on an aircraft.

Licensed under [GPL-3.0-or-later](LICENSE).
