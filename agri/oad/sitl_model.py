"""ArduPilot SITL frame model and simulator-only parameters for the Quiver.

What this is for
----------------
SITL flies real ArduCopter code against simulated physics. The physics come
from a JSON frame model (libraries/SITL/SIM_Frame.cpp), which derives:

  * thrust, from the model mass and `hoverThrOut`: motor thrust is proportional
    to the square of the normalised command and reaches mass*g/hoverThrOut at
    full command, so `hoverThrOut` sets the thrust margin;
  * power, from `refVoltage` * `refCurrent` at hover, which also drains the
    simulated battery;
  * drag, from a reference steady point (`refSpd` at `refAngle`);
  * inertia, from `moment_inertia`.

We fill those from `oad.aircraft`, so the simulated vehicle is the Quiver with
the spray unit on it, not a stock 2 kg quad.

What this is NOT
----------------
This does not generate parameters for the real aircraft. Arrow's
`docs/Operations/firmware/parameters/standard-params.param` is the tuning for
the real aircraft and `firmware/ardupilot/params/quiver-spray.param` is the
spray overlay; both are hand-reviewed. Here we only *read* them, so the
simulated aircraft is flown with the same tuning and the same spray settings,
and add the handful of parameters that exist only in simulation.

Known simulator limits
----------------------
* The simulated aircraft does not get lighter as it sprays. Everything in
  simulation therefore flies at full take-off mass, which makes endurance
  pessimistic by roughly a tenth; `oad.aircraft.spray_sortie` is the model that
  accounts for the draining tank.
* There is no CAN bus in this build of SITL, so the spray board cannot be on
  the simulated bus. `sitl/sim_tank.lua` stands in for it: it integrates the
  pump demand into a tank level and reports it as battery 3 exactly as the
  board would, which is what drives the low-tank failsafe.
* Sensors Arrow fits (radar altimeter, lidar, the Tattu bridge) are simulated
  generically or switched off.

SPDX-License-Identifier: GPL-3.0-or-later
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from .aircraft import (arm_radius, disc_area, flight_point, full_and_empty,
                       mass_properties, expand_mass_budget, motor_positions)
from .config import INCH, PROJECT_ROOT, REPO_ROOT, load_design

ARROW_PARAMS = PROJECT_ROOT / "docs/Operations/firmware/parameters/standard-params.param"
SPRAY_PARAMS = REPO_ROOT / "firmware/ardupilot/params/quiver-spray.param"
TANK_SCRIPT = REPO_ROOT / "firmware/ardupilot/sitl/sim_tank.lua"

# Groups of Arrow's parameters that mean the same thing in simulation: how the
# aircraft flies and what it does when something fails. Everything else in
# their file configures hardware this simulator does not have (serial ports,
# CAN, GPS models, lidar, proximity, Ethernet, logging) and loading it would
# only produce prearm failures.
TUNING_PREFIXES = ("ATC_", "MOT_", "WP_", "WPNAV_", "LOIT_", "PILOT_", "LAND_",
                   "RTL_", "FS_", "FENCE_", "THR_", "FRAME_", "DISARM_")
# ... except these, which the simulator sets for itself.
TUNING_EXCLUDE = {"FS_GCS_ENABLE", "FS_GCS_TIMEOUT", "FENCE_RADIUS", "FENCE_ENABLE",
                  "MOT_PWM_TYPE", "FS_DR_ENABLE", "FS_VIBE_ENABLE"}
# Battery thresholds are hardware configuration, not tuning, so they are not in
# the prefixes above - but these two decide when the aircraft gives up and goes
# home, which is exactly what the simulation is for.
TUNING_EXTRA = ("BATT_LOW_VOLT", "BATT_CRT_VOLT")


def read_param_file(path: str | Path) -> dict[str, float]:
    """Read an ArduPilot parameter file (`NAME,VALUE` or `NAME VALUE`)."""
    out: dict[str, float] = {}
    for line in Path(path).read_text().splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        parts = line.replace(",", " ").split()
        if len(parts) >= 2:
            out[parts[0]] = float(parts[1])
    return out


def arrow_tuning(path: str | Path | None = None) -> dict[str, float]:
    """Arrow's flight tuning, filtered to what is meaningful in simulation."""
    params = read_param_file(path or ARROW_PARAMS)
    return {k: v for k, v in params.items()
            if (k.startswith(TUNING_PREFIXES) or k in TUNING_EXTRA)
            and k not in TUNING_EXCLUDE}


def spray_overlay(path: str | Path | None = None) -> dict[str, float]:
    """The real spray parameters, adapted where the simulator differs.

    Only two things change, and both are about hardware the simulator does not
    have: the tank arrives from a Lua script instead of the CAN bus, and relay
    2 moves to a pin the simulator provides. Every threshold - when the tank
    counts as low, what the aircraft then does - is the real one under test.
    """
    params = read_param_file(path or SPRAY_PARAMS)
    params.pop("BATT2_SERIAL_NUM", None)        # no Tattu bridge in simulation
    params["BATT3_MONITOR"] = 29                # 29 = Scripting, instead of 8 = DroneCAN
    params.pop("BATT3_SERIAL_NUM", None)
    params["RELAY2_PIN"] = 1                    # simulator GPIO
    return params


# A simulated aircraft still refuses to arm until its simulated sensors have
# been calibrated. These are the values ArduPilot's own SITL defaults use
# (Tools/autotest/default_params/copter.parm): small non-zero offsets, which
# is how the firmware recognises a calibration as having been done.
CALIBRATED_SENSORS = {
    **{f"INS_ACC{n}OFFS_{a}": 0.001 for n in ("", "2") for a in "XYZ"},
    **{f"INS_ACC{n}SCAL_{a}": 1.001 for n in ("", "2") for a in "XYZ"},
    **{f"COMPASS_OFS{n}_{a}": v for n in ("", "2")
       for a, v in (("X", 5.0), ("Y", 13.0), ("Z", -18.0))},
    # the simulated transmitter sends 1000-2000 on every channel
    **{f"RC{c}_{k}": v for c in (1, 2, 3, 4, 11)
       for k, v in (("MIN", 1000), ("MAX", 2000))},
    **{f"RC{c}_TRIM": 1500 for c in (1, 2, 4)},
}


def simulator_params(design: dict) -> dict[str, float]:
    """Parameters that exist only because this is a simulation."""
    pr, sp, ms = design["propulsion"], design["spray"], design["mission"]
    v_nom = pr["cells_series"] * pr["cell_nominal_v"]
    return {
        **CALIBRATED_SENSORS,
        # main battery: the simulator's own analog monitor, sized like the pack
        "BATT_MONITOR": 4,
        "BATT_CAPACITY": int(pr["battery_capacity_ah"] * 1000),
        "BATT_LOW_MAH": int(pr["battery_capacity_ah"] * 1000 * 0.25),
        "BATT_CRT_MAH": int(pr["battery_capacity_ah"] * 1000 * 0.15),
        "BATT_FS_LOW_ACT": 2,                   # return to launch
        "BATT_FS_CRT_ACT": 1,                   # land
        "BATT2_MONITOR": 0,                     # the Tattu bridge is not simulated
        # the simulated pack starts FULL, not at its nominal voltage: starting
        # at 53.2 V means starting a third discharged, and the aircraft sinks
        # out of the sky part way through the mission
        "SIM_BATT_VOLTAGE": round(pr["cells_series"] * pr["cell_full_v"], 1),
        "SIM_BATT_CAP_AH": pr["battery_capacity_ah"],
        # radar altimeter: the permit script needs a height, and Arrow's real
        # one (RNGFND1_TYPE 39, NanoRadar) has no simulator driver
        "RNGFND1_TYPE": 100,                    # simulated rangefinder
        "RNGFND1_ORIENT": 25,                   # down
        "RNGFND1_MIN": 0.7,
        "RNGFND1_MAX": 90,
        "RNGFND1_GNDCLR": 0.75,
        # geofence big enough for a field; Arrow's 60 m circle is for test flights
        "FENCE_ENABLE": 0,
        # scripting: the permit script and the stand-in for the spray board
        "SCR_ENABLE": 1,
        "SCR_HEAP_SIZE": 200000,
        "SIM_SPR_ENABLE": 0,                    # see "Known simulator limits"
        # the simulator has no safety switch
        "BRD_SAFETY_DEFLT": 0,
        # The flight is recorded over MAVLink, so the on-board log is dead
        # weight: at 20x speed it writes hundreds of megabytes and the disk
        # becomes the thing limiting the simulation.
        "LOG_BITMASK": 0,
        "LOG_DISARMED": 0,
        # mission speed the spray plan asks for; Arrow's WP_SPD is 3.5 m/s,
        # which is below the 4 m/s this spray rate is calculated at
        "WP_SPD": ms["transit_speed_mps"],
        # sim_tank.lua reads these: tank size and the flow at full demand
        "SCR_USER1": sp["tank_volume_l"],
        "SCR_USER2": sp["pump"]["full_scale_lpm"],
    }


def sitl_params(design: dict) -> dict[str, float]:
    """Everything the simulated aircraft is booted with."""
    p: dict[str, float] = {}
    p.update(arrow_tuning())
    p.update(spray_overlay())
    p.update(simulator_params(design))
    # Make the autopilot's idea of hover throttle agree with where the frame
    # model actually hovers. SITL thrust is proportional to the square of the
    # command, ArduPilot's own curve is (1-expo) u + expo u^2, so the two only
    # agree if we convert. Without this the aircraft hunts for its hover point
    # on every takeoff.
    full, _ = full_and_empty(design)
    hover_fraction = flight_point(design, full["mass"]).thrust_fraction
    u = math.sqrt(hover_fraction)
    e = design["propulsion"]["mot_thst_expo"]
    p["MOT_THST_HOVER"] = round((1 - e) * u + e * u * u, 3)
    p["MOT_HOVER_LEARN"] = 0        # keep the value we just computed
    return p


# ---------------------------------------------------------------------------
def frame_model(design: dict, payload_fraction: float = 1.0) -> dict:
    """The SITL JSON physics model of this aircraft at this tank level."""
    fr, pr = design["frame"], design["propulsion"]
    mp = mass_properties(expand_mass_budget(design, include_payload=True,
                                            payload_fraction=payload_fraction))
    mass = mp["mass"]
    point = flight_point(design, mass)
    D = fr["prop_diameter_in"] * INCH
    v_nom = pr["cells_series"] * pr["cell_nominal_v"]

    # Drag reference: a steady lean of 25 degrees. Arrow's loiter speed limit is
    # 12.5 m/s (LOIT_SPEED_MS) and that is the fastest this aircraft is asked to
    # fly, so we take it as the terminal speed at that lean. UNVERIFIED: nobody
    # has measured the drag of a Quiver with a jerrycan hanging under it, and
    # the spray unit adds frontal area the real aircraft did not have.
    ref_angle, ref_speed = 25.0, 12.5
    # SIM_Frame.cpp reads refCurrent * refVoltage as the power needed TO HOVER
    # (see its update_parameters), not the power at the reference speed.
    hover_power = point.power_w
    model = {
        "mass": round(mass, 3),
        "diagonal_size": round(2 * arm_radius(design), 3),
        "refSpd": ref_speed,
        "refAngle": ref_angle,
        "refVoltage": round(v_nom, 2),
        "refCurrent": round(hover_power / v_nom, 2),
        "refAlt": 0,
        "refTempC": 25,
        "refBatRes": pr["battery_internal_resistance_ohm"],
        "maxVoltage": round(pr["cells_series"] * pr["cell_full_v"], 2),
        "battCapacityAh": pr["battery_capacity_ah"],
        "propExpo": pr["mot_thst_expo"],
        "refRotRate": 90,
        "hoverThrOut": round(point.thrust_fraction, 4),
        "pwmMin": pr["pwm_min"],
        "pwmMax": pr["pwm_max"],
        "spin_min": pr["spin_min"],
        "spin_max": pr["spin_max"],
        "disc_area": round(disc_area(D) * fr["n_rotors"], 4),
        "mdrag_coef": 0.2,
        "bbdrag_coef": 1.0,
        "num_motors": fr["n_rotors"],
        "moment_inertia": [round(float(mp["inertia"][i, i]), 4) for i in range(3)],
    }
    # SIM_Frame.cpp reads per-motor overrides as flat keys motorN_position /
    # motorN_vector / motorN_yaw, 1-indexed, in the FRD body frame
    # (x forward, y RIGHT, z DOWN).
    for m in motor_positions(design):
        i = m["motor"]
        model[f"motor{i}_position"] = [round(m["x"], 4), round(-m["y"], 4), 0.0]
        model[f"motor{i}_vector"] = [0.0, 0.0, -1.0]
        model[f"motor{i}_yaw"] = 1.0 if m["spin"] == "CCW" else -1.0
    return model


def write_frame_model(path: str | Path, design: dict | None = None, **kw) -> Path:
    d = design or load_design()
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(frame_model(d, **kw), indent=2) + "\n")
    return p


def write_params(path: str | Path, design: dict | None = None, header: str | None = None) -> Path:
    d = design or load_design()
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# {h}" for h in (header or "").strip().splitlines() if header]
    for k, v in sitl_params(d).items():
        lines.append(f"{k},{v:g}" if isinstance(v, float) else f"{k},{v}")
    p.write_text("\n".join(lines) + "\n")
    return p


HEADER = """Quiver with the spray unit: SIMULATOR parameters, generated by
`python -m oad.sitl_model`. Do not load these on an aircraft.
Flight tuning is read from Arrow's standard-params.param and the spray
settings from quiver-spray.param; only hardware the simulator lacks is
changed. Use with --model json:quiver_spray.json and sim_tank.lua."""


if __name__ == "__main__":  # pragma: no cover
    import argparse
    ap = argparse.ArgumentParser(description="Generate the SITL model for the spray aircraft")
    ap.add_argument("--design")
    ap.add_argument("--model-out", default="firmware/ardupilot/sitl/quiver_spray.json")
    ap.add_argument("--params-out", default="firmware/ardupilot/sitl/quiver_spray_sitl.parm")
    a = ap.parse_args()
    d = load_design(a.design)
    print(write_frame_model(a.model_out, d))
    print(write_params(a.params_out, d, header=HEADER))
