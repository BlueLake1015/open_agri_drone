"""Multirotor sizing for the OAD-H6 (and any design file with the same keys).

Every function is small, documented and unit-tested so it can be used as a
worked example in docs/02_mechanical_design.md and docs/03_propulsion_power.md.

Physics used
------------
* Momentum (actuator-disc) theory for hover:
      T = 2 * rho * A * v_i**2   ->   v_i = sqrt(T / (2 rho A))
      P_ideal = T * v_i = T**1.5 / sqrt(2 rho A)
  Real rotors need P_shaft = P_ideal / FM (figure of merit 0.6-0.7), and the
  electrical power is P_elec = P_shaft / eta_motor_esc.
* Propeller coefficients (n in rev/s): T = C_T rho n^2 D^4.
* Euler-Bernoulli cantilever for each arm (thrust load at the tip).
* Rigid-body inertia from point masses and solid boxes (parallel-axis theorem).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Any

import numpy as np

from .config import INCH, load_design

# ArduPilot hexa-X motor order: (angle clockwise from nose [deg], spin, test order)
# Source: libraries/AP_Motors/AP_MotorsMatrix.cpp, setup_hexa_matrix(), FRAME_TYPE_X
HEXA_X_MOTORS = [(90, "CW"), (-90, "CCW"), (-30, "CW"), (150, "CCW"), (30, "CCW"), (-150, "CW")]


# --------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------
def disc_area(prop_diameter_m: float) -> float:
    """Area swept by one rotor [m^2]."""
    return math.pi * (prop_diameter_m / 2.0) ** 2


def arm_radius_for_clearance(prop_diameter_m: float, tip_clearance_m: float, n_rotors: int) -> float:
    """Hub-centre-to-motor distance so that adjacent prop tips clear each other.

    Adjacent motors on a regular n-gon are 2 R sin(pi/n) apart. They must be at
    least D + clearance apart:  R = (D + c) / (2 sin(pi/n)).
    For a hexacopter sin(30 deg) = 0.5 so R = D + c.
    """
    return (prop_diameter_m + tip_clearance_m) / (2.0 * math.sin(math.pi / n_rotors))


def motor_positions(radius_m: float, layout: str = "hexa_x") -> list[dict[str, Any]]:
    """Motor positions in the design frame (x fwd, y LEFT, z up) + spin direction."""
    if layout != "hexa_x":
        raise ValueError("only hexa_x is implemented; add your layout here")
    out = []
    for i, (ang, spin) in enumerate(HEXA_X_MOTORS, start=1):
        a = math.radians(ang)
        out.append({"motor": i, "angle_deg": ang, "spin": spin,
                    "x": radius_m * math.cos(a), "y": -radius_m * math.sin(a)})
    return out


# --------------------------------------------------------------------------
# Mass properties
# --------------------------------------------------------------------------
@dataclass
class MassItem:
    name: str
    mass: float
    pos: np.ndarray
    box: np.ndarray | None = None
    payload: bool = False


def expand_mass_budget(design: dict, include_payload: bool = True, payload_fraction: float = 1.0) -> list[MassItem]:
    """Turn the YAML mass budget into concrete items (per-arm items replicated)."""
    fr = design["frame"]
    D = fr["prop_diameter_in"] * INCH
    R = arm_radius_for_clearance(D, fr["prop_tip_clearance"], fr["n_rotors"])
    items: list[MassItem] = []
    for e in design["mass_budget"]:
        payload = bool(e.get("payload", False))
        m = float(e["mass"])
        if payload:
            if not include_payload:
                continue
            m *= payload_fraction
        if e.get("per_arm"):
            r = R * float(e.get("radius_fraction", 1.0))
            for mp in motor_positions(r, fr["layout"]):
                items.append(MassItem(f"{e['name']} #{mp['motor']}", m,
                                      np.array([mp["x"], mp["y"], float(e.get("z", 0.0))])))
        else:
            box = np.array(e["box"], dtype=float) if "box" in e else None
            items.append(MassItem(e["name"], m, np.array(e["position"], dtype=float), box, payload))
    return items


def mass_properties(items: list[MassItem]) -> dict[str, Any]:
    """Total mass, centre of gravity and inertia tensor about the CG.

    Each item contributes its own box inertia  m/12 (b^2 + c^2)  plus the
    parallel-axis term  m (|r|^2 I - r r^T)  with r measured from the CG.
    """
    m_tot = sum(i.mass for i in items)
    cg = sum(i.mass * i.pos for i in items) / m_tot
    J = np.zeros((3, 3))
    for it in items:
        if it.box is not None:
            a, b, c = it.box
            J += np.diag([it.mass / 12 * (b * b + c * c),
                          it.mass / 12 * (a * a + c * c),
                          it.mass / 12 * (a * a + b * b)])
        r = it.pos - cg
        J += it.mass * (np.dot(r, r) * np.eye(3) - np.outer(r, r))
    return {"mass": m_tot, "cg": cg, "inertia": J}


# --------------------------------------------------------------------------
# Rotor / power
# --------------------------------------------------------------------------
def induced_velocity(thrust_n: float, area_m2: float, rho: float) -> float:
    return math.sqrt(thrust_n / (2.0 * rho * area_m2))


def ideal_hover_power(thrust_n: float, area_m2: float, rho: float) -> float:
    """Momentum-theory power for one rotor [W]."""
    return thrust_n ** 1.5 / math.sqrt(2.0 * rho * area_m2)


def rotor_speed_rps(thrust_n: float, ct: float, rho: float, d_m: float) -> float:
    """Rotor speed [rev/s] from T = C_T rho n^2 D^4."""
    return math.sqrt(thrust_n / (ct * rho * d_m ** 4))


def ardupilot_hover_throttle(t_hover: float, t_max: float) -> float:
    """MOT_THST_HOVER is expressed in the linearised thrust domain: T_hover/T_max."""
    return t_hover / t_max


def actuator_from_thrust(thrust_fraction: float, expo: float) -> float:
    """Invert ArduPilot's thrust curve  T/Tmax = (1-e) u + e u^2  (u = actuator 0..1)."""
    if expo <= 0:
        u = thrust_fraction
    else:
        u = ((expo - 1.0) + math.sqrt((1.0 - expo) ** 2 + 4.0 * expo * thrust_fraction)) / (2.0 * expo)
    return min(1.0, max(0.0, u))   # the quadratic can land a few ulps outside


@dataclass
class HoverResult:
    mass: float
    thrust_per_rotor_n: float
    induced_velocity_mps: float
    disc_loading_npm2: float
    power_ideal_w: float
    power_electrical_w: float
    current_a: float
    rotor_rpm: float
    tip_mach: float
    mot_thst_hover: float
    hover_actuator: float
    thrust_to_weight: float


def hover(design: dict, mass: float, voltage: float | None = None) -> HoverResult:
    fr, pr, env = design["frame"], design["propulsion"], design["environment"]
    rho, g = env["air_density"], env["gravity"]
    n = fr["n_rotors"]
    D = fr["prop_diameter_in"] * INCH
    A = disc_area(D)
    T = mass * g / n
    p_ideal = ideal_hover_power(T, A, rho)
    p_elec_rotor = p_ideal / pr["figure_of_merit"] / pr["motor_esc_efficiency"]
    v = voltage if voltage else pr["cells_series"] * pr["cell_nominal_v"]
    rps = rotor_speed_rps(T, pr["thrust_coefficient_ct"], rho, D)
    tip_speed = math.pi * D * rps
    thr = ardupilot_hover_throttle(T, pr["max_thrust_per_rotor_n"])
    return HoverResult(
        mass=mass,
        thrust_per_rotor_n=T,
        induced_velocity_mps=induced_velocity(T, A, rho),
        disc_loading_npm2=T / A,
        power_ideal_w=p_ideal * n,
        power_electrical_w=p_elec_rotor * n,
        current_a=p_elec_rotor * n / v,
        rotor_rpm=rps * 60.0,
        tip_mach=tip_speed / 343.0,
        mot_thst_hover=thr,
        hover_actuator=actuator_from_thrust(thr, pr["mot_thst_expo"]),
        thrust_to_weight=pr["max_thrust_per_rotor_n"] * n / (mass * g),
    )


def max_rotor_electrical(design: dict) -> dict[str, float]:
    """Electrical power/current of ONE rotor at maximum thrust (momentum estimate)."""
    fr, pr, env = design["frame"], design["propulsion"], design["environment"]
    D = fr["prop_diameter_in"] * INCH
    T = pr["max_thrust_per_rotor_n"]
    p = ideal_hover_power(T, disc_area(D), env["air_density"]) / pr["figure_of_merit"] / pr["motor_esc_efficiency"]
    v = pr["cells_series"] * pr["cell_nominal_v"]
    rps = rotor_speed_rps(T, pr["thrust_coefficient_ct"], env["air_density"], D)
    return {"thrust_n": T, "power_w": p, "current_a": p / v, "rpm": rps * 60,
            "tip_mach": math.pi * D * rps / 343.0}


# --------------------------------------------------------------------------
# Endurance
# --------------------------------------------------------------------------
def hover_endurance_min(design: dict, mass: float) -> float:
    """Hover time [min] on usable capacity at constant mass."""
    pr = design["propulsion"]
    h = hover(design, mass)
    usable_ah = pr["battery_capacity_ah"] * pr["battery_usable_fraction"]
    return usable_ah / h.current_a * 60.0


def spray_sortie_energy(design: dict, m_full: float, m_empty: float, spray_time_s: float,
                        transit_time_s: float = 120.0) -> dict[str, float]:
    """Battery charge used by one sortie: transit at full mass, spraying while the
    tank drains linearly (power ~ m^1.5), transit back empty. Forward flight at
    4-5 m/s needs roughly hover power for a multirotor of this disc loading."""
    pr = design["propulsion"]
    n = 50
    ah = 0.0
    for k in range(n):
        m = m_full - (m_full - m_empty) * (k + 0.5) / n
        ah += hover(design, m).current_a * (spray_time_s / n) / 3600.0
    ah += hover(design, m_full).current_a * (transit_time_s / 2) / 3600.0
    ah += hover(design, m_empty).current_a * (transit_time_s / 2) / 3600.0
    usable = pr["battery_capacity_ah"] * pr["battery_usable_fraction"]
    return {"charge_ah": ah, "usable_ah": usable, "fraction_of_usable": ah / usable,
            "sorties_per_battery": usable / ah}


# --------------------------------------------------------------------------
# Arm structure
# --------------------------------------------------------------------------
def tube_section(od_mm: float, id_mm: float) -> dict[str, float]:
    """Area [mm^2], second moment I [mm^4], section modulus Z [mm^3], polar J [mm^4]."""
    A = math.pi / 4 * (od_mm ** 2 - id_mm ** 2)
    I = math.pi / 64 * (od_mm ** 4 - id_mm ** 4)
    return {"area_mm2": A, "I_mm4": I, "Z_mm3": I / (od_mm / 2), "J_mm4": 2 * I}


def arm_analysis(design: dict) -> dict[str, float]:
    """Cantilever check of one arm under maximum thrust, plus first bending mode.

    Load case: the motor at the tip produces T_max (upward) - the motor weight is
    small and is ignored on the safe side for stress (it reduces the moment).
    Natural frequency: tip mass m_t on a massless cantilever plus 23.6% of the
    tube mass (Rayleigh):  f = 1/(2 pi) sqrt(3EI/L^3 / (m_t + 0.236 m_tube)).
    """
    fr, pr = design["frame"], design["propulsion"]
    D = fr["prop_diameter_in"] * INCH
    R = arm_radius_for_clearance(D, fr["prop_tip_clearance"], fr["n_rotors"])
    L = R - fr["hub_plate_diameter"] / 2.0 + 0.03  # tube is clamped 30 mm inside the plate edge
    sec = tube_section(fr["arm_tube_od_mm"], fr["arm_tube_id_mm"])
    E = fr["arm_cf_modulus_gpa"] * 1e3  # N/mm^2
    L_mm = L * 1000
    T = pr["max_thrust_per_rotor_n"]
    M = T * L_mm  # N mm
    sigma = M / sec["Z_mm3"]
    defl = T * L_mm ** 3 / (3 * E * sec["I_mm4"])
    slope = T * L_mm ** 2 / (2 * E * sec["I_mm4"])
    k = 3 * E * sec["I_mm4"] / L_mm ** 3 * 1000  # N/m
    m_tube = sec["area_mm2"] * 1e-6 * L * fr["cf_density"]
    m_tip = next(e["mass"] for e in design["mass_budget"] if e.get("per_arm") and e.get("radius_fraction", 0) == 1.0)
    f_n = math.sqrt(k / (m_tip + 0.236 * m_tube)) / (2 * math.pi)
    mass_full = mass_properties(expand_mass_budget(design))["mass"]
    rpm_hover = hover(design, mass_full).rotor_rpm
    return {
        "arm_radius_m": R,
        "cantilever_length_m": L,
        "max_moment_nm": M / 1000,
        "bending_stress_mpa": sigma,
        "safety_factor": fr["arm_cf_strength_mpa"] / sigma,
        "tip_deflection_mm": defl,
        "tip_slope_deg": math.degrees(slope),
        "stiffness_npm": k,
        "tube_mass_kg": m_tube,
        "first_bending_hz": f_n,
        "rotor_1p_hover_hz": rpm_hover / 60,
        "rotor_2p_hover_hz": 2 * rpm_hover / 60,
        "freq_ratio_1p_over_fn": (rpm_hover / 60) / f_n,
    }


# --------------------------------------------------------------------------
# Control authority -> ArduPilot starting parameters
# --------------------------------------------------------------------------
def control_authority(design: dict, mass_props: dict) -> dict[str, float]:
    """Maximum angular accelerations from differential thrust about each axis.

    For roll, motors on one side go up by dT and on the other side down by dT,
    where dT = min(T_max - T_h, T_h - T_min) keeps total thrust = weight.
    alpha = sum(|y_i| dT) / Ixx  (similarly pitch with x_i).
    Yaw: reaction torque Q = k_q * T with k_q = (C_Q/C_T) * D, C_Q/C_T ~ 0.064.
    """
    fr, pr, env = design["frame"], design["propulsion"], design["environment"]
    D = fr["prop_diameter_in"] * INCH
    R = arm_radius_for_clearance(D, fr["prop_tip_clearance"], fr["n_rotors"])
    J = mass_props["inertia"]
    Th = mass_props["mass"] * env["gravity"] / fr["n_rotors"]
    Tmin = pr["max_thrust_per_rotor_n"] * 0.05
    dT = min(pr["max_thrust_per_rotor_n"] - Th, Th - Tmin)
    mp = motor_positions(R, fr["layout"])
    roll_m = sum(abs(m["y"]) * dT for m in mp)
    pitch_m = sum(abs(m["x"]) * dT for m in mp)
    kq = 0.064 * D
    yaw_m = fr["n_rotors"] * kq * dT
    a = {
        "roll_rad_s2": roll_m / J[0, 0],
        "pitch_rad_s2": pitch_m / J[1, 1],
        "yaw_rad_s2": yaw_m / J[2, 2],
    }
    # ArduPilot ATC_ACCEL_x_MAX is in centi-degrees/s^2. The physical numbers
    # above ignore motor spin-up time (large props need 0.1-0.2 s to change
    # speed), so we start from ArduPilot's prop-size heuristic (initial tuning
    # parameters, used by Mission Planner / the Methodic Configurator) and check
    # that it is well below the physical limit.
    d_in = fr["prop_diameter_in"]
    rp = max(10000.0, round(-2.613267 * d_in ** 3 + 343.39216 * d_in ** 2 - 15083.7121 * d_in + 235771, -2))
    a["ATC_ACCEL_R_MAX"] = rp
    a["ATC_ACCEL_P_MAX"] = rp
    a["ATC_ACCEL_Y_MAX"] = round(math.degrees(a["yaw_rad_s2"]) * 100 * 0.5, -2)
    a["roll_heuristic_fraction_of_physical"] = rp / (math.degrees(a["roll_rad_s2"]) * 100)
    return a


def ardupilot_filter_suggestions(design: dict) -> dict[str, float]:
    """Gyro low-pass and harmonic-notch starting points.

    Gyro filter: ArduPilot's tuning guide recommends ~20 Hz for 20-30 inch props
    (lower rotor speed -> lower vibration frequency). We take the larger of 20 Hz
    and half of the hover blade-pass... clipped to 20-40 Hz.
    Harmonic notch: centred on the rotor 1P hover frequency (throttle-based mode),
    with the 2P (blade-pass) harmonic enabled for 2-blade props.
    """
    full = mass_properties(expand_mass_budget(design))
    h = hover(design, full["mass"])
    f1p = h.rotor_rpm / 60.0
    return {
        "INS_GYRO_FILTER": float(min(40.0, max(20.0, round(f1p * 0.5)))),
        "INS_HNTCH_ENABLE": 1,
        "INS_HNTCH_MODE": 1,  # throttle-based (use 3 = ESC telemetry if available)
        "INS_HNTCH_FREQ": round(f1p, 1),
        "INS_HNTCH_BW": round(f1p / 2, 1),
        "INS_HNTCH_REF": round(h.mot_thst_hover, 3),
        "INS_HNTCH_HMNCS": 3,  # 1st and 2nd harmonics
    }


# --------------------------------------------------------------------------
# Wiring
# --------------------------------------------------------------------------
# AWG -> conductor area [mm^2]. 0 means 1/0 ("one aught").
AWG_AREA_MM2 = {18: 0.823, 16: 1.31, 14: 2.08, 12: 3.31, 10: 5.26, 8: 8.37,
                6: 13.3, 4: 21.2, 2: 33.6, 1: 42.4, 0: 53.5}


def pick_awg(current_a: float, max_density_a_mm2: float = 7.0) -> int:
    """Smallest AWG whose current density stays below the limit.

    7 A/mm^2 suits bundled main leads; short single leads sitting in rotor
    downwash (the ESC leads) tolerate ~10 A/mm^2 with silicone insulation.
    Raises if even 1/0 is too small - at that point the answer is parallel
    conductors, a busbar, or splitting the pack, not a thicker wire.
    """
    for awg in sorted(AWG_AREA_MM2, reverse=True):
        if current_a / AWG_AREA_MM2[awg] <= max_density_a_mm2:
            return awg
    raise ValueError(f"{current_a:.0f} A needs more than 1/0 at "
                     f"{max_density_a_mm2} A/mm^2: use parallel conductors or a busbar")


def voltage_drop(current_a: float, length_m: float, awg: int) -> float:
    """Round-trip drop [V] in copper (rho = 1.72e-8 ohm m) for a +/- pair of length L."""
    r = 1.72e-8 * (2 * length_m) / (AWG_AREA_MM2[awg] * 1e-6)
    return current_a * r


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------
def size_design(design: dict | None = None) -> dict[str, Any]:
    """Run every calculation and return a nested dict (JSON-serialisable)."""
    d = design or load_design()
    fr, pr, sp = d["frame"], d["propulsion"], d["spray"]
    full = mass_properties(expand_mass_budget(d, include_payload=True))
    empty = mass_properties(expand_mass_budget(d, include_payload=False))
    h_full, h_empty = hover(d, full["mass"]), hover(d, empty["mass"])
    max_e = max_rotor_electrical(d)
    q_lpm = sp["target_rate_lpha"] * sp["swath_m"] * sp["speed_mps"] / 166.667
    spray_time = sp["tank_volume_l"] / q_lpm * 60
    sortie = spray_sortie_energy(d, full["mass"], empty["mass"], spray_time)
    total_max_current = max_e["current_a"] * fr["n_rotors"]
    arm = arm_analysis(d)
    D = fr["prop_diameter_in"] * INCH
    R = arm["arm_radius_m"]
    return {
        "name": d["name"],
        "geometry": {
            "prop_diameter_m": D,
            "arm_radius_m": R,
            "wheelbase_m": 2 * R,
            "overall_span_m": 2 * R + D,
            "disc_area_total_m2": disc_area(D) * fr["n_rotors"],
            "motors": motor_positions(R, fr["layout"]),
        },
        "mass": {
            "mtom_kg": full["mass"],
            "empty_kg": empty["mass"],
            "payload_kg": full["mass"] - empty["mass"],
            "payload_fraction": (full["mass"] - empty["mass"]) / full["mass"],
            "cg_full_m": full["cg"].tolist(),
            "cg_empty_m": empty["cg"].tolist(),
            "inertia_full_kgm2": np.diag(full["inertia"]).tolist(),
            "inertia_empty_kgm2": np.diag(empty["inertia"]).tolist(),
        },
        "hover_full": asdict(h_full),
        "hover_empty": asdict(h_empty),
        "max_rotor": max_e,
        "endurance": {
            "hover_full_min": hover_endurance_min(d, full["mass"]),
            "hover_empty_min": hover_endurance_min(d, empty["mass"]),
            "spray_flow_lpm": q_lpm,
            "spray_time_per_tank_s": spray_time,
            "area_per_tank_ha": sp["tank_volume_l"] / sp["target_rate_lpha"],
            "sortie": sortie,
        },
        "arm": arm,
        "control": control_authority(d, full),
        "filters": ardupilot_filter_suggestions(d),
        "wiring": {
            "esc_lead_current_a": max_e["current_a"],
            "esc_lead_awg": pick_awg(max_e["current_a"], 10.0),
            "battery_lead_max_current_a": total_max_current,
            "battery_lead_hover_current_a": h_full.current_a,
            "battery_lead_awg": pick_awg(h_full.current_a * 1.6),  # sized for sustained manoeuvring
            "battery_lead_drop_v_at_hover_0p3m": voltage_drop(h_full.current_a, 0.3, pick_awg(h_full.current_a * 1.6)),
        },
    }


def markdown_report(r: dict[str, Any]) -> str:
    g, m, hf, he = r["geometry"], r["mass"], r["hover_full"], r["hover_empty"]
    a, e, c, w = r["arm"], r["endurance"], r["control"], r["wiring"]
    lines = [
        f"# Sizing report - {r['name']}",
        "",
        "Generated by `python -m oad.sizing` from `config/oad_h6.yaml`. Do not edit by hand.",
        "",
        "## Geometry",
        f"- Propeller: {g['prop_diameter_m']*1000:.0f} mm ({g['prop_diameter_m']/0.0254:.0f} in)",
        f"- Arm radius (hub centre to motor): **{g['arm_radius_m']:.3f} m**, wheelbase {g['wheelbase_m']:.3f} m, "
        f"span over props {g['overall_span_m']:.2f} m",
        f"- Total disc area: {g['disc_area_total_m2']:.3f} m^2",
        "",
        "## Mass",
        f"- MTOM (full 5 L tank): **{m['mtom_kg']:.2f} kg**; empty: {m['empty_kg']:.2f} kg; "
        f"payload fraction {m['payload_fraction']*100:.0f} %",
        f"- CG full (x,y,z): {', '.join(f'{v*1000:.0f}' for v in m['cg_full_m'])} mm; "
        f"CG empty: {', '.join(f'{v*1000:.0f}' for v in m['cg_empty_m'])} mm",
        f"- Inertia full Ixx/Iyy/Izz: {', '.join(f'{v:.3f}' for v in m['inertia_full_kgm2'])} kg m^2",
        "",
        "## Hover (sea level)",
        "| quantity | full tank | empty tank |",
        "|---|---|---|",
        f"| thrust per rotor | {hf['thrust_per_rotor_n']:.1f} N | {he['thrust_per_rotor_n']:.1f} N |",
        f"| disc loading | {hf['disc_loading_npm2']:.0f} N/m^2 | {he['disc_loading_npm2']:.0f} N/m^2 |",
        f"| induced velocity (downwash) | {hf['induced_velocity_mps']:.1f} m/s | {he['induced_velocity_mps']:.1f} m/s |",
        f"| electrical power | {hf['power_electrical_w']:.0f} W | {he['power_electrical_w']:.0f} W |",
        f"| battery current @44.4 V | {hf['current_a']:.1f} A | {he['current_a']:.1f} A |",
        f"| rotor speed | {hf['rotor_rpm']:.0f} rpm | {he['rotor_rpm']:.0f} rpm |",
        f"| tip Mach | {hf['tip_mach']:.2f} | {he['tip_mach']:.2f} |",
        f"| thrust/weight | {hf['thrust_to_weight']:.2f} | {he['thrust_to_weight']:.2f} |",
        f"| MOT_THST_HOVER | {hf['mot_thst_hover']:.3f} | {he['mot_thst_hover']:.3f} |",
        "",
        f"Max thrust per rotor {r['max_rotor']['thrust_n']:.0f} N needs ~{r['max_rotor']['power_w']:.0f} W, "
        f"{r['max_rotor']['current_a']:.1f} A per ESC (momentum estimate).",
        "",
        "## Endurance and productivity",
        f"- Hover endurance on 80 % of the pack: {e['hover_full_min']:.1f} min (full) / {e['hover_empty_min']:.1f} min (empty)",
        f"- Spray flow at design point: {e['spray_flow_lpm']:.2f} L/min -> one 5 L tank lasts {e['spray_time_per_tank_s']:.0f} s "
        f"and covers {e['area_per_tank_ha']:.2f} ha",
        f"- One sortie (tank + 2 min transit) uses {e['sortie']['charge_ah']:.2f} Ah = "
        f"{e['sortie']['fraction_of_usable']*100:.0f} % of usable charge -> {e['sortie']['sorties_per_battery']:.1f} sorties/battery",
        "",
        "## Arm structure (one arm, T_max at tip)",
        f"- Cantilever length {a['cantilever_length_m']*1000:.0f} mm, moment {a['max_moment_nm']:.1f} N m",
        f"- Bending stress {a['bending_stress_mpa']:.1f} MPa -> safety factor {a['safety_factor']:.1f}",
        f"- Tip deflection {a['tip_deflection_mm']:.2f} mm, tip slope {a['tip_slope_deg']:.2f} deg",
        f"- First bending mode {a['first_bending_hz']:.1f} Hz vs rotor 1P at hover {a['rotor_1p_hover_hz']:.1f} Hz "
        f"(ratio {a['freq_ratio_1p_over_fn']:.2f}; keep outside 0.8-1.2)",
        "",
        "## Control authority -> ArduPilot starting values",
        f"- Max angular acceleration roll/pitch/yaw: {math.degrees(c['roll_rad_s2']):.0f} / "
        f"{math.degrees(c['pitch_rad_s2']):.0f} / {math.degrees(c['yaw_rad_s2']):.0f} deg/s^2",
        f"- ATC_ACCEL_R_MAX {c['ATC_ACCEL_R_MAX']:.0f}, ATC_ACCEL_P_MAX {c['ATC_ACCEL_P_MAX']:.0f}, "
        f"ATC_ACCEL_Y_MAX {c['ATC_ACCEL_Y_MAX']:.0f} (cdeg/s^2); roll/pitch value = "
        f"{c['roll_heuristic_fraction_of_physical']*100:.0f} % of the physical limit",
        "- Filters: " + ", ".join(f"{k}={v}" for k, v in r["filters"].items()),
        "",
        "## Wiring",
        f"- ESC leads: {w['esc_lead_current_a']:.0f} A peak -> AWG {w['esc_lead_awg']}",
        f"- Battery leads: hover {w['battery_lead_hover_current_a']:.0f} A, theoretical all-max "
        f"{w['battery_lead_max_current_a']:.0f} A -> AWG {w['battery_lead_awg']} "
        f"(drop {w['battery_lead_drop_v_at_hover_0p3m']:.2f} V at hover over 0.3 m)",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover
    import argparse
    import json
    from pathlib import Path

    ap = argparse.ArgumentParser(description="Size the multirotor described in a design YAML")
    ap.add_argument("--design", default=None)
    ap.add_argument("--json", help="write full results as JSON")
    ap.add_argument("--md", help="write markdown report")
    args = ap.parse_args()
    res = size_design(load_design(args.design))
    md = markdown_report(res)
    print(md)
    if args.json:
        Path(args.json).write_text(json.dumps(res, indent=2))
    if args.md:
        Path(args.md).write_text(md)
