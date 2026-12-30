"""Mass, balance, power and endurance of the Quiver carrying the spray unit.

This is not a sizing tool. The aircraft exists, Arrow has flown it and weighed
it, so every number here is either measured or derived from a measurement:

* **Power** comes from a fit to five instrumented flights (Arrow's T-03
  endurance study, listed in `config/quiver.yaml`). Momentum theory says
  hover power grows as mass^1.5, and the five flights follow that law to
  within 2.3 %, so one constant describes the whole aircraft:

      P_electrical = k * mass^1.5,   k = 32.0 W/kg^1.5 in hover

  That replaces the usual chain of guessed figure-of-merit, motor efficiency
  and thrust coefficient. It is only valid near the flights it was fitted to
  (17-25 kg, sea level, light wind) and it already includes the avionics,
  which is what we want for endurance.
* **Mass and inertia** come from Arrow's weigh-in plus the spray unit design.
* **Thrust margin** uses the "about 45 to 50 kg" maximum thrust from the PT1
  engineering report, taking the low end.

SPDX-License-Identifier: GPL-3.0-or-later
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from .config import INCH, load_design

# ArduPilot quad-X, from AP_MotorsMatrix.cpp setup_quad_matrix(), FRAME_TYPE_X:
# (angle clockwise from the nose [deg], which way the rotor turns, output channel).
# Motors 1 (front right) and 2 (back left) turn counter-clockwise.
QUAD_X_MOTORS = [(45, "CCW", 1), (-135, "CCW", 3), (-45, "CW", 4), (135, "CW", 2)]


# --------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------
def disc_area(prop_diameter_m: float) -> float:
    """Area swept by one rotor [m^2]."""
    return math.pi * (prop_diameter_m / 2.0) ** 2


def arm_radius(design: dict) -> float:
    """Hub centre to motor centre [m], from the CAD motor coordinates."""
    return design["frame"]["motor_xy_m"] * math.sqrt(2.0)


def motor_positions(design: dict) -> list[dict[str, Any]]:
    """Motor positions in the design frame (x forward, y LEFT, z up) and spin."""
    if design["frame"]["layout"] != "quad_x":
        raise ValueError(f"unsupported layout {design['frame']['layout']!r}")
    r = arm_radius(design)
    out = []
    for i, (ang, spin, channel) in enumerate(QUAD_X_MOTORS, start=1):
        a = math.radians(ang)
        out.append({"motor": i, "channel": channel, "angle_deg": ang, "spin": spin,
                    "x": r * math.cos(a), "y": -r * math.sin(a)})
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


def expand_mass_budget(design: dict, include_payload: bool = True,
                       payload_fraction: float = 1.0) -> list[MassItem]:
    """Turn the YAML mass budget into concrete items (per-arm items replicated)."""
    items: list[MassItem] = []
    for e in design["mass_budget"]:
        payload = bool(e.get("payload", False))
        m = float(e["mass"])
        if payload:
            if not include_payload:
                continue
            m *= payload_fraction
        if e.get("per_arm"):
            for mp in motor_positions(design):
                items.append(MassItem(f"{e['name']} #{mp['motor']}", m,
                                      np.array([mp["x"], mp["y"], float(e.get("z", 0.0))])))
        else:
            box = np.array(e["box"], dtype=float) if "box" in e else None
            items.append(MassItem(e["name"], m, np.array(e["position"], dtype=float), box, payload))
    return items


def mass_properties(items: list[MassItem]) -> dict[str, Any]:
    """Total mass, centre of gravity and inertia tensor about the centre of gravity.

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


def full_and_empty(design: dict) -> tuple[dict, dict]:
    """Mass properties with a full tank and with an empty one."""
    return (mass_properties(expand_mass_budget(design, include_payload=True)),
            mass_properties(expand_mass_budget(design, include_payload=False)))


# --------------------------------------------------------------------------
# Power, fitted to measured flights
# --------------------------------------------------------------------------
def fit_power_model(design: dict, phase: str = "hover") -> dict[str, Any]:
    """Least-squares fit of P = k * mass^1.5 to the measured flights.

    Fitting through the origin with the exponent fixed at 1.5 is deliberate:
    five points cannot support two free parameters, and the exponent is not a
    free choice - it is what momentum theory gives for a rotor holding a
    vehicle up. The residuals tell you whether the aircraft agrees.

    `phase` picks which measurement to fit, "hover" or "cruise". Hover costs
    more on this aircraft and its samples are shorter and noisier, so it is the
    default: planning should come out pessimistic, not optimistic.
    """
    flights = design["propulsion"]["measured_flights"]
    m = np.array([f["mass_kg"] for f in flights], dtype=float)
    p = np.array([f[f"{phase}_power_w"] for f in flights], dtype=float)
    x = m ** 1.5
    k = float((p * x).sum() / (x * x).sum())
    pred = k * x
    err = (pred - p) / p
    return {
        "phase": phase,
        "k_w_per_kg15": k,
        "n_flights": len(flights),
        "max_abs_error_pct": float(np.max(np.abs(err)) * 100),
        "rms_error_pct": float(np.sqrt(np.mean(err ** 2)) * 100),
        "mass_range_kg": [float(m.min()), float(m.max())],
        "per_flight": [{"log": f["log"], "mass_kg": f["mass_kg"], "measured_w": f[f"{phase}_power_w"],
                        "model_w": round(float(pr), 0), "error_pct": round(float(e * 100), 1)}
                       for f, pr, e in zip(flights, pred, err)],
    }


def cruise_power_w(design: dict, mass_kg: float) -> float:
    """Whole-aircraft electrical power at this take-off mass [W]."""
    return fit_power_model(design)["k_w_per_kg15"] * mass_kg ** 1.5


def pack_energy_wh(design: dict) -> float:
    pr = design["propulsion"]
    return pr["battery_capacity_ah"] * pr["cells_series"] * pr["cell_nominal_v"]


@dataclass
class FlightPoint:
    mass_kg: float
    power_w: float
    current_a: float
    thrust_per_rotor_n: float
    disc_loading_npm2: float
    induced_velocity_mps: float
    thrust_fraction: float
    thrust_to_weight: float
    endurance_min: float


def flight_point(design: dict, mass_kg: float, k: float | None = None) -> FlightPoint:
    """Everything that depends only on mass, at nominal pack voltage."""
    pr, env, fr = design["propulsion"], design["environment"], design["frame"]
    k = k if k is not None else fit_power_model(design)["k_w_per_kg15"]
    power = k * mass_kg ** 1.5
    v = pr["cells_series"] * pr["cell_nominal_v"]
    n = fr["n_rotors"]
    thrust = mass_kg * env["gravity"] / n
    area = disc_area(fr["prop_diameter_in"] * INCH)
    t_max = pr["max_total_thrust_kgf"] * env["gravity"]
    usable_wh = pack_energy_wh(design) * pr["battery_usable_fraction"]
    return FlightPoint(
        mass_kg=mass_kg,
        power_w=power,
        current_a=power / v,
        thrust_per_rotor_n=thrust,
        disc_loading_npm2=thrust / area,
        induced_velocity_mps=math.sqrt(thrust / (2.0 * env["air_density"] * area)),
        thrust_fraction=mass_kg * env["gravity"] / t_max,
        thrust_to_weight=t_max / (mass_kg * env["gravity"]),
        endurance_min=usable_wh / power * 60.0,
    )


def implied_rotor_efficiency(design: dict, mass_kg: float) -> float:
    """Measured power against the momentum-theory ideal: rotor times drive.

    P_ideal per rotor = T^1.5 / sqrt(2 rho A). A healthy large multirotor lands
    around 0.55-0.65 once the figure of merit, motor, ESC and avionics are all
    counted, so a number far outside that range means the fit or the areas are
    wrong.
    """
    fr, env = design["frame"], design["environment"]
    area = disc_area(fr["prop_diameter_in"] * INCH)
    thrust = mass_kg * env["gravity"] / fr["n_rotors"]
    ideal = fr["n_rotors"] * thrust ** 1.5 / math.sqrt(2.0 * env["air_density"] * area)
    return ideal / cruise_power_w(design, mass_kg)


# --------------------------------------------------------------------------
# Sorties
# --------------------------------------------------------------------------
def spray_sortie(design: dict, *, transit_time_s: float | None = None,
                 steps: int = 50) -> dict[str, float]:
    """Energy for one tank: fly out full, spray while the tank drains, fly back.

    Power follows the fitted law at the instantaneous mass, so the saving from
    a lightening aircraft is counted. Forward flight at 4-5 m/s costs about
    hover power on a multirotor of this disc loading, and the fit itself comes
    from figure-eight cruise, so no extra cruise allowance is applied.
    """
    sp, ms = design["spray"], design["mission"]
    transit = ms["transit_time_s"] if transit_time_s is None else transit_time_s
    full, empty = full_and_empty(design)
    k = fit_power_model(design)["k_w_per_kg15"]
    flow_lpm = sp["target_rate_lpha"] * sp["swath_m"] * sp["speed_mps"] * 0.006
    spray_s = sp["tank_volume_l"] / flow_lpm * 60.0

    wh = 0.0
    for i in range(steps):
        frac = (i + 0.5) / steps
        m = full["mass"] - (full["mass"] - empty["mass"]) * frac
        wh += k * m ** 1.5 * (spray_s / steps) / 3600.0
    wh += k * full["mass"] ** 1.5 * (transit / 2) / 3600.0
    wh += k * empty["mass"] ** 1.5 * (transit / 2) / 3600.0
    usable = pack_energy_wh(design) * design["propulsion"]["battery_usable_fraction"]
    return {
        "flow_lpm": flow_lpm,
        "spray_time_s": spray_s,
        "transit_time_s": transit,
        "area_per_tank_ha": sp["tank_volume_l"] / sp["target_rate_lpha"],
        "energy_wh": wh,
        "usable_wh": usable,
        "fraction_of_usable": wh / usable,
        "sorties_per_battery": usable / wh,
        "hectares_per_battery": usable / wh * sp["tank_volume_l"] / sp["target_rate_lpha"],
    }


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------
def describe(design: dict | None = None) -> dict[str, Any]:
    """Every derived number, as a JSON-serialisable dict."""
    d = design or load_design()
    fr, lim = d["frame"], d["limits"]
    full, empty = full_and_empty(d)
    fit = fit_power_model(d)
    k = fit["k_w_per_kg15"]
    hf, he = flight_point(d, full["mass"], k), flight_point(d, empty["mass"], k)
    D = fr["prop_diameter_in"] * INCH
    R = arm_radius(d)
    spray_unit = full["mass"] - lim["aircraft_with_20ah_kg"]
    return {
        "name": d["name"],
        "geometry": {
            "prop_diameter_m": D,
            "arm_radius_m": R,
            "wheelbase_m": 2 * R,
            "overall_span_m": 2 * R + D,
            "disc_area_total_m2": disc_area(D) * fr["n_rotors"],
            "motors": motor_positions(d),
        },
        "mass": {
            "take_off_kg": full["mass"],
            "dry_kg": empty["mass"],
            "liquid_kg": full["mass"] - empty["mass"],
            "spray_unit_full_kg": spray_unit,
            "mtow_kg": lim["mtow_kg"],
            "margin_to_mtow_kg": lim["mtow_kg"] - full["mass"],
            "margin_to_mtow_spec_kg": lim["mtow_kg"] - full["mass"]
            - (lim["spec_aircraft_with_20ah_kg"] - lim["aircraft_with_20ah_kg"]),
            "cg_full_m": full["cg"].tolist(),
            "cg_empty_m": empty["cg"].tolist(),
            "cg_shift_mm": float(np.linalg.norm(full["cg"] - empty["cg"]) * 1000),
            "inertia_full_kgm2": np.diag(full["inertia"]).tolist(),
            "inertia_empty_kgm2": np.diag(empty["inertia"]).tolist(),
        },
        "power_fit": fit,
        "power_fit_cruise": fit_power_model(d, "cruise"),
        "full": asdict(hf),
        "empty": asdict(he),
        "implied_rotor_and_drive_efficiency": implied_rotor_efficiency(d, full["mass"]),
        "sortie": spray_sortie(d),
    }


def markdown_report(r: dict[str, Any]) -> str:
    g, m, f, e, s = r["geometry"], r["mass"], r["full"], r["empty"], r["sortie"]
    fit = r["power_fit"]
    lines = [
        f"# {r['name']}: mass and power",
        "",
        "Generated by `python -m oad.aircraft` from `config/quiver.yaml`. Do not edit by hand.",
        "",
        "## Geometry",
        f"- Propeller {g['prop_diameter_m'] * 1000:.0f} mm, hub to motor {g['arm_radius_m'] * 1000:.0f} mm, "
        f"motor to motor {g['wheelbase_m'] * 1000:.0f} mm, span over propellers {g['overall_span_m']:.2f} m",
        f"- Total disc area {g['disc_area_total_m2']:.3f} m^2",
        "",
        "## Mass",
        f"- Take-off with a full tank **{m['take_off_kg']:.2f} kg** against a {m['mtow_kg']:.0f} kg limit: "
        f"**{m['margin_to_mtow_kg']:.2f} kg spare** ({m['margin_to_mtow_spec_kg']:.2f} kg if the "
        "aircraft weighs what Arrow's table says rather than what they weighed)",
        f"- Spray unit full {m['spray_unit_full_kg']:.2f} kg, of which {m['liquid_kg']:.2f} kg is liquid",
        f"- Centre of gravity moves {m['cg_shift_mm']:.0f} mm as the tank empties, "
        f"from {m['cg_full_m'][2] * 1000:.0f} mm to {m['cg_empty_m'][2] * 1000:.0f} mm below the airframe centre",
        f"- Inertia full Ixx/Iyy/Izz {', '.join(f'{v:.2f}' for v in m['inertia_full_kgm2'])} kg m^2",
        "",
        "## Power, fitted to Arrow's flights",
        f"- P = {fit['k_w_per_kg15']:.1f} * mass^1.5 W, fitted to {fit['n_flights']} flights "
        f"between {fit['mass_range_kg'][0]:.1f} and {fit['mass_range_kg'][1]:.1f} kg; "
        f"worst flight off by {fit['max_abs_error_pct']:.1f} %, rms {fit['rms_error_pct']:.1f} %",
        f"- Fitted to the hover samples. The figure-eight cruise fit is "
        f"{r['power_fit_cruise']['k_w_per_kg15']:.1f} * mass^1.5 W, "
        f"{(1 - r['power_fit_cruise']['k_w_per_kg15'] / fit['k_w_per_kg15']) * 100:.0f} % lower, "
        "so flying a pattern costs slightly less than holding still.",
        "",
        "| log | mass (kg) | measured (W) | model (W) | error |",
        "|---|---:|---:|---:|---:|",
        *[f"| {p['log']} | {p['mass_kg']:.2f} | {p['measured_w']:.0f} | {p['model_w']:.0f} | {p['error_pct']:+.1f} % |"
          for p in fit["per_flight"]],
        "",
        "| | full tank | empty tank |",
        "|---|---|---|",
        f"| mass | {f['mass_kg']:.2f} kg | {e['mass_kg']:.2f} kg |",
        f"| electrical power | {f['power_w']:.0f} W | {e['power_w']:.0f} W |",
        f"| pack current at {r['full']['power_w'] / r['full']['current_a']:.1f} V | {f['current_a']:.0f} A | {e['current_a']:.0f} A |",
        f"| thrust per rotor | {f['thrust_per_rotor_n']:.0f} N | {e['thrust_per_rotor_n']:.0f} N |",
        f"| downwash under the disc | {f['induced_velocity_mps']:.1f} m/s | {e['induced_velocity_mps']:.1f} m/s |",
        f"| thrust used of the maximum | {f['thrust_fraction'] * 100:.0f} % | {e['thrust_fraction'] * 100:.0f} % |",
        f"| flight time on 75 % of the pack | {f['endurance_min']:.1f} min | {e['endurance_min']:.1f} min |",
        "",
        f"Rotor and drive efficiency implied by the fit: "
        f"{r['implied_rotor_and_drive_efficiency'] * 100:.0f} % of the momentum-theory ideal.",
        "",
        "## One tank",
        f"- {s['flow_lpm']:.2f} L/min, so a {s['area_per_tank_ha'] * 10000:.0f} m^2 (= {s['area_per_tank_ha']:.2f} ha) "
        f"tank lasts {s['spray_time_s'] / 60:.1f} min of spraying",
        f"- With {s['transit_time_s']:.0f} s of flying out and back, one tank costs {s['energy_wh']:.0f} Wh, "
        f"{s['fraction_of_usable'] * 100:.0f} % of the usable pack",
        f"- About {s['sorties_per_battery']:.1f} tanks per battery charge, "
        f"so {s['hectares_per_battery']:.2f} ha between battery swaps",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover
    import argparse
    import json
    from pathlib import Path

    ap = argparse.ArgumentParser(description="Mass and power of the Quiver with the spray unit")
    ap.add_argument("--design", default=None)
    ap.add_argument("--json", help="write the full results as JSON")
    ap.add_argument("--md", help="write the markdown report")
    args = ap.parse_args()
    res = describe(load_design(args.design))
    md = markdown_report(res)
    print(md)
    if args.json:
        Path(args.json).write_text(json.dumps(res, indent=2))
    if args.md:
        Path(args.md).write_text(md)
