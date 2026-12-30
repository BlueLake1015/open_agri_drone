# Spray software

Spray physics, flow control, field coverage planning, ArduPilot missions and
flight-log analysis. This came from an earlier hexacopter project called OAD-H6.

**It still describes the hexacopter.** `config/oad_h6.yaml`, the ArduPilot
parameters and the simulator model use the old airframe. They will be retargeted
to Quiver. Do not load these parameters on an aircraft. Nothing here has been
tested on a real pump, nozzle or aircraft.

| Path | Contents |
| --- | --- |
| `oad/spray.py`, `oad/control.py` | Pump, nozzle and flow control |
| `oad/coverage.py`, `oad/mission.py` | Field lanes and mission files |
| `oad/simulate.py`, `oad/sitl.py` | Offline and ArduPilot simulation |
| `oad/deposition.py`, `oad/logs.py` | Where the liquid landed |
| `oad/sizing.py`, `oad/sitl_model.py` | Airframe model used by the simulator |
| `firmware/spray_node/` | C++ controller for an ESP32 board |
| `firmware/ardupilot/` | Lua flow control and parameters |

```sh
python -m pip install -e '.[dev]'
python -m pytest -q
make -C firmware/spray_node test
```

The Python and C++ controllers are compared step by step in
`tests/test_cross_impl.py`. The Lua version is only checked for matching constants.

Licensed under [GPL-3.0-or-later](LICENSE).
