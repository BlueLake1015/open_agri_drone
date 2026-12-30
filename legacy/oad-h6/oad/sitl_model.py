"""Generate the ArduPilot SITL JSON frame model + parameter file for the design.

ArduPilot's SITL multicopter physics (libraries/SITL/SIM_Frame.cpp) takes a JSON
model and derives everything else from it:

  * drag: from a reference steady flight point (refSpd at refAngle) it solves for
    momentum drag + bluff-body drag so the simulated vehicle has the right
    terminal speed;
  * thrust/power: from hover thrust, hover power (refVoltage * refCurrent) and
    hoverThrOut it builds the motor model;
  * inertia: taken from `moment_inertia` or estimated from mass if omitted.

We feed it numbers from `oad.sizing`, so the simulated vehicle is the vehicle we
calculated - not a stock 2 kg quad. `--model json:path` selects it.

The SITL sprayer (SIM_Sprayer.cpp) models a *fixed* pump of 0.01 L/s at full
PWM, a 0.25 L tank and a 20 %/s slew. Its `payload_mass()` feeds back into the
vehicle mass, so the copter really does get lighter as it sprays. Those
constants are compile-time, so our 5 L tank at 1.44 L/min cannot be represented
exactly: in SITL we validate *control, timing and coverage*, and use the offline
model in `oad.simulate` (and the bench rig) for *volumes*.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from .config import INCH, load_design
from .sizing import (actuator_from_thrust, arm_radius_for_clearance, expand_mass_budget, hover,
                     mass_properties, motor_positions, size_design, ardupilot_filter_suggestions,
                     control_authority)
from .spray import design_acsprayer_params


def frame_model(design: dict, payload_fraction: float = 1.0) -> dict:
    """Build the SITL JSON model dict. Motor order matches ArduPilot hexa-X."""
    fr, pr = design["frame"], design["propulsion"]
    items = expand_mass_budget(design, include_payload=True, payload_fraction=payload_fraction)
    mp = mass_properties(items)
    mass = mp["mass"]
    D = fr["prop_diameter_in"] * INCH
    R = arm_radius_for_clearance(D, fr["prop_tip_clearance"], fr["n_rotors"])
    h = hover(design, mass)
    v_nom = pr["cells_series"] * pr["cell_nominal_v"]

    # Reference point for the drag solve: a steady 12 m/s cruise at 25 deg lean.
    # Power there is roughly hover power / cos(angle) (thrust must support the
    # same weight at a tilt) times a small profile-power allowance.
    ref_angle = 25.0
    ref_speed = 12.0
    ref_power = h.power_electrical_w / math.cos(math.radians(ref_angle)) * 1.15
    motors = motor_positions(R, fr["layout"])
    model = {
        "mass": round(mass, 3),
        "diagonal_size": round(2 * R, 3),
        "refSpd": ref_speed,
        "refAngle": ref_angle,
        "refVoltage": round(v_nom, 2),
        "refCurrent": round(ref_power / v_nom, 2),
        "refAlt": 0,
        "refTempC": 25,
        "refBatRes": pr["battery_internal_resistance_ohm"],
        "maxVoltage": round(pr["cells_series"] * pr["cell_full_v"], 2),
        "battCapacityAh": pr["battery_capacity_ah"],
        "propExpo": pr["mot_thst_expo"],
        "refRotRate": 90,
        # SITL motor thrust is proportional to the SQUARE of the normalised PWM
        # command and reaches T_hover/hoverThrOut at full command (SIM_Frame.cpp
        # update_parameters + SIM_Motor.cpp calc_thrust). Setting hoverThrOut to
        # the thrust-space hover throttle therefore gives the simulated vehicle
        # exactly the design thrust margin (1/0.355 = 2.8x weight). The price is
        # that hover happens at command sqrt(hoverThrOut), not at the actuator
        # value ArduPilot computes through MOT_THST_EXPO - so the SITL parameter
        # file overrides MOT_THST_HOVER to match. See docs/09.
        "hoverThrOut": round(h.mot_thst_hover, 4),
        "pwmMin": pr["pwm_min"],
        "pwmMax": pr["pwm_max"],
        "spin_min": pr["spin_min"],
        "spin_max": pr["spin_max"],
        "disc_area": round(math.pi * (D / 2) ** 2 * fr["n_rotors"], 4),
        "mdrag_coef": 0.2,
        "bbdrag_coef": 1.0,
        "num_motors": fr["n_rotors"],
        "moment_inertia": [round(float(mp["inertia"][0, 0]), 4),
                           round(float(mp["inertia"][1, 1]), 4),
                           round(float(mp["inertia"][2, 2]), 4)],
    }
    # SIM_Frame.cpp reads per-motor overrides as FLAT keys motorN_position /
    # motorN_vector / motorN_yaw (1-indexed), not as a "motors" array.
    # Positions are in the FRD body frame (x fwd, y RIGHT, z DOWN).
    for i, m in enumerate(motors, start=1):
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


# ---------------------------------------------------------------------------
def ardupilot_params(design: dict, *, for_sitl: bool = False) -> dict[str, float]:
    """Starting parameter set derived from the design.

    Values that come from a calculation carry a comment in docs/08. Everything
    tuning-related is a *starting point* - the aircraft must still be tuned.
    """
    fr, pr, sp, ms = design["frame"], design["propulsion"], design["spray"], design["mission"]
    r = size_design(design)
    full = mass_properties(expand_mass_budget(design))
    h = hover(design, full["mass"])
    ac = design_acsprayer_params(design)
    ch = sp["pump_servo_channel"]
    p: dict[str, float] = {
        # --- frame & motors
        "FRAME_CLASS": 2,           # hexacopter
        "FRAME_TYPE": 1,            # X
        "MOT_PWM_TYPE": 0,          # normal PWM (set 6 for DShot600 if ESCs allow)
        "MOT_PWM_MIN": pr["pwm_min"],
        "MOT_PWM_MAX": pr["pwm_max"],
        "MOT_SPIN_ARM": 0.10,
        "MOT_SPIN_MIN": pr["spin_min"],
        "MOT_SPIN_MAX": pr["spin_max"],
        "MOT_THST_EXPO": pr["mot_thst_expo"],
        "MOT_THST_HOVER": round(h.mot_thst_hover, 3),   # thrust-space: T_hover / T_max
        "MOT_HOVER_LEARN": 2,
        "MOT_BAT_VOLT_MAX": round(pr["cells_series"] * pr["cell_full_v"], 1),
        "MOT_BAT_VOLT_MIN": round(pr["cells_series"] * pr["cell_empty_v"], 1),
        # --- battery
        "BATT_MONITOR": 4,
        "BATT_CAPACITY": int(pr["battery_capacity_ah"] * 1000),
        "BATT_LOW_VOLT": round(pr["cells_series"] * 3.55, 1),
        "BATT_CRT_VOLT": round(pr["cells_series"] * 3.40, 1),
        "BATT_LOW_MAH": int(pr["battery_capacity_ah"] * 1000 * 0.30),
        "BATT_CRT_MAH": int(pr["battery_capacity_ah"] * 1000 * 0.20),
        "BATT_FS_LOW_ACT": 2,       # RTL on low battery
        "BATT_FS_CRT_ACT": 1,       # Land on critical
        # --- attitude limits from the control-authority calculation
        "ATC_ACCEL_R_MAX": r["control"]["ATC_ACCEL_R_MAX"],
        "ATC_ACCEL_P_MAX": r["control"]["ATC_ACCEL_P_MAX"],
        "ATC_ACCEL_Y_MAX": r["control"]["ATC_ACCEL_Y_MAX"],
        "ATC_ANG_RLL_P": 4.5,
        "ATC_ANG_PIT_P": 4.5,
        "ATC_ANG_YAW_P": 4.5,
        "ATC_RAT_RLL_P": 0.10, "ATC_RAT_RLL_I": 0.10, "ATC_RAT_RLL_D": 0.004,
        "ATC_RAT_PIT_P": 0.10, "ATC_RAT_PIT_I": 0.10, "ATC_RAT_PIT_D": 0.004,
        "ATC_RAT_YAW_P": 0.50, "ATC_RAT_YAW_I": 0.05, "ATC_RAT_YAW_D": 0.0,
        "ATC_THR_MIX_MAN": 0.5,
        # --- filtering (large props -> low frequencies)
        **{k: v for k, v in ardupilot_filter_suggestions(design).items()},
        # --- navigation for spray lines
        "WPNAV_SPEED": int(ms["transit_speed_mps"] * 100),
        "WPNAV_SPEED_UP": 150,
        "WPNAV_SPEED_DN": 100,
        "WPNAV_ACCEL": int(ms["accel_mps2"] * 100),
        "WPNAV_ACCEL_C": 100,
        "WPNAV_RADIUS": 200,        # cm - tight corners so DO_SPRAYER fires on the line
        "WPNAV_JERK": 2,
        "PSC_POSXY_P": 1.0,
        "PSC_VELXY_P": 2.0,
        "ANGLE_MAX": 2000,          # 20 deg - a sloshing tank punishes aggressive lean
        "RTL_ALT": 1500,
        "LAND_SPEED": 40,
        # --- safety
        "FENCE_ENABLE": 1,
        "FENCE_TYPE": 7,            # max alt + circle + polygon
        "FENCE_ALT_MAX": 30,
        "FENCE_RADIUS": 150,
        "FENCE_ACTION": 1,          # RTL
        "FS_EKF_ACTION": 1,
        "FS_THR_ENABLE": 1,
        "FS_OPTIONS": 0,
        "AVOID_ENABLE": 0,
        # --- sprayer (AC_Sprayer)
        "SPRAY_ENABLE": 1,
        "SPRAY_PUMP_RATE": ac.pump_rate,
        "SPRAY_PUMP_MIN": ac.pump_min,
        "SPRAY_SPEED_MIN": ac.speed_min_cms,
        "SPRAY_SPINNER": 1300,
        f"SERVO{ch}_FUNCTION": 22,  # k_sprayer_pump
        f"SERVO{ch}_MIN": ac.servo_min,
        f"SERVO{ch}_MAX": ac.servo_max,
        f"SERVO{ch}_TRIM": ac.servo_min,
        # --- flow sensor on RPM1 (hall-effect turbine on an AUX pin)
        "RPM1_TYPE": 2,             # GPIO/AUX pin pulse counting
        "RPM1_PIN": 54,             # AUX5 on a Pixhawk 6C (see docs/08)
        # RPM*_SCALING = 1.0 makes RPM:get_rpm() report PULSES PER MINUTE
        # (AP_RPM: rpm = scaling * 1e6/dt_us * 60). The Lua applet divides
        # by OAD_FLOW_KF (pulses per litre) to get L/min. See docs/11 test S-3.
        "RPM1_SCALING": 1.0,
        "RPM1_MIN": 10,
        "RPM1_MAX": 20000,
        # --- logging & scripting
        "LOG_BITMASK": 180222,
        "LOG_DISARMED": 0,
        "SCR_ENABLE": 1,
        "SCR_HEAP_SIZE": 100000,
    }
    if for_sitl:
        # make MOT_THST_HOVER agree with where the SITL model actually hovers
        c = math.sqrt(h.mot_thst_hover)
        e = pr["mot_thst_expo"]
        p.update({
            "MOT_THST_HOVER": round((1 - e) * c + e * c * c, 3),
            "SIM_SPR_ENABLE": 1,
            "SIM_SPR_PUMP": ch,
            "SIM_SPR_SPIN": ch + 1,
            f"SERVO{ch+1}_FUNCTION": 23,   # k_sprayer_spinner
            f"SERVO{ch+1}_MIN": 1000,
            f"SERVO{ch+1}_MAX": 2000,
            # SITL has no AUX GPIOs, so the hall-effect flow sensor cannot be
            # simulated on a pin: "PreArm: RPM1_PIN=54 invalid" blocks arming.
            # Flow in SITL comes from SIM_Sprayer instead (see docs/09).
            "RPM1_TYPE": 0,
            "RPM1_PIN": -1,
            "ARMING_CHECK": 1,
        })
    return p


def lua_params(design: dict, pump_fit: dict | None = None) -> dict[str, float]:
    """OAD_* parameters for firmware/ardupilot/scripts/oad_rate_control.lua.

    The pump curve comes from the physical model until you run the bench
    calibration (docs/11 test S-2); then pass the fitted dict and regenerate.
    """
    sp = design["spray"]
    if pump_fit is None:
        import numpy as np
        from .spray import NozzleSet, PumpModel, fit_pump_curve
        noz, pump = NozzleSet.from_design(design), PumpModel.from_design(design)
        lo, hi = sp["pump_pwm_off"], sp["pump_pwm_max"]
        pwms = np.linspace(lo, hi, 25)
        pump_fit = fit_pump_curve(pwms, [pump.steady_flow((p - lo) / (hi - lo), noz) for p in pwms])
    return {
        "OAD_ENABLE": 1,
        "OAD_RATE": sp["target_rate_lpha"],
        "OAD_SWATH": sp["swath_m"],
        "OAD_PWM0": round(pump_fit["pwm0"], 0),
        "OAD_CURVE_A": round(pump_fit["a"], 8),
        "OAD_CURVE_B": round(pump_fit["b"], 10),
        "OAD_KP": 120.0,    # from scripts/tune_rate_loop.py
        "OAD_KI": 120.0,    # from scripts/tune_rate_loop.py
        "OAD_PWM_MIN": round(pump_fit["pwm0"], 0),
        "OAD_PWM_MAX": sp["pump_pwm_max"],
        "OAD_SPD_MIN": 1.0,
        "OAD_FLOW_KF": sp["flowmeter"]["k_factor_ppl"],
        "OAD_FLOW_RPMI": 0,
        "OAD_TANK_L": sp["tank_volume_l"],
    }


def write_params(path: str | Path, design: dict | None = None, *, for_sitl: bool = False,
                 header: str | None = None) -> Path:
    d = design or load_design()
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    if header:
        lines += [f"# {h}" for h in header.strip().splitlines()]
    params = ardupilot_params(d, for_sitl=for_sitl)
    if not for_sitl:
        params.update(lua_params(d))
    for k, v in params.items():
        lines.append(f"{k},{v:g}" if isinstance(v, float) else f"{k},{v}")
    p.write_text("\n".join(lines) + "\n")
    return p


if __name__ == "__main__":  # pragma: no cover
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--design")
    ap.add_argument("--model-out", default="firmware/ardupilot/sitl/oad_h6.json")
    ap.add_argument("--params-out", default="firmware/ardupilot/params/oad_h6.parm")
    ap.add_argument("--sitl-params-out", default="firmware/ardupilot/sitl/oad_h6_sitl.parm")
    a = ap.parse_args()
    d = load_design(a.design)
    print(write_frame_model(a.model_out, d))
    print(write_params(a.params_out, d, header="OAD-H6 starting parameters - generated by oad.sitl_model"))
    print(write_params(a.sitl_params_out, d, for_sitl=True,
                       header="OAD-H6 SITL parameters - generated by oad.sitl_model"))
