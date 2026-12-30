# Spray software

Spray physics, flow control, field coverage planning, ArduPilot missions and
flight-log analysis. This came from an earlier hexacopter project called OAD-H6.

**Two parts are for Quiver, the rest still describes the hexacopter.** The board
firmware in `firmware/spray_node`, `spray_permit.lua` and `quiver-spray.param`
match the [spray unit](../docs/Manufacturing/Spray-Unit.md). The route planner,
`config/oad_h6.yaml`, `oad_h6.parm` and the simulator model still use the old
airframe. Do not load `oad_h6.parm` on an aircraft. Nothing here has been
tested on a real pump, nozzle or aircraft.

| Path | Contents |
| --- | --- |
| `oad/spray.py`, `oad/control.py` | Pump, nozzle and flow control |
| `oad/coverage.py`, `oad/mission.py` | Field lanes and mission files |
| `oad/simulate.py`, `oad/sitl.py` | Offline and ArduPilot simulation |
| `oad/deposition.py`, `oad/logs.py` | Where the liquid landed |
| `oad/sizing.py`, `oad/sitl_model.py` | Airframe model used by the simulator |
| `firmware/spray_node/` | Firmware for the [spray control board](../src/pcb/spray_pcb/README.md) |
| `firmware/ardupilot/` | Flight controller scripts and parameters |
| `scripts/permit_sitl.py` | Failure tests of the permit script in ArduPilot's simulator |

```sh
python -m pip install -e '.[dev]'
python -m pytest -q
make -C firmware/spray_node test
pio run -d firmware/spray_node      # ESP32 image, needs PlatformIO
```

The Python and C++ controllers are compared step by step in
`tests/test_cross_impl.py`. The Lua version is only checked for matching constants.

Licensed under [GPL-3.0-or-later](LICENSE).
