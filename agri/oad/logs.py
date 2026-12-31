"""Turn a recorded flight (SITL or real telemetry) into an as-applied map and
quality metrics.

Inputs it understands
---------------------
* the CSV written by `oad.sitl.run_mission` (t, lat, lon, alt, vx, vy, pump_pwm ...)
* any CSV with the same column names, e.g. exported from a .tlog with
  `mavlogdump.py --format csv --types GLOBAL_POSITION_INT,SERVO_OUTPUT_RAW`
* a .tlog directly (via pymavlink), see `read_tlog`

What it computes
----------------
* cross-track error against the planned spray lines (guidance quality),
* pump duty and the implied flow (from the calibrated pump curve, or from the
  measured flow sensor when present),
* the as-applied deposition map and the same metrics as the offline simulator,
  so simulated and flown results are directly comparable.
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np

from .coverage import CoveragePlan
from .deposition import DepositionGrid, pattern_from_design
from .geo import LocalFrame
from .spray import pump_curve_eval


def read_csv(path: str | Path) -> list[dict]:
    with open(path, newline="") as f:
        rows = []
        for r in csv.DictReader(f):
            rows.append({k: (float(v) if _isnum(v) else v) for k, v in r.items()})
        return rows


def _isnum(v: str) -> bool:
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


def read_tlog(path: str | Path, pump_channel: int = 9) -> list[dict]:
    """Extract a flight record from a MAVLink telemetry log."""
    from pymavlink import mavutil
    m = mavutil.mavlink_connection(str(path))
    rows: list[dict] = []
    state = {"lat": 0.0, "lon": 0.0, "alt": 0.0, "vx": 0.0, "vy": 0.0, "pump_pwm": 0.0,
             "groundspeed": 0.0, "flow_lpm": 0.0}
    t0 = None
    while True:
        msg = m.recv_match(blocking=False)
        if msg is None:
            break
        typ = msg.get_type()
        ts = getattr(msg, "_timestamp", None)
        if ts is None:
            continue
        t0 = t0 if t0 is not None else ts
        if typ == "SERVO_OUTPUT_RAW":
            state["pump_pwm"] = float(getattr(msg, f"servo{pump_channel}_raw", 0))
        elif typ == "VFR_HUD":
            state["groundspeed"] = msg.groundspeed
        elif typ == "RPM":
            state["flow_lpm"] = float(getattr(msg, "rpm1", 0.0))
        elif typ == "GLOBAL_POSITION_INT":
            state.update(lat=msg.lat / 1e7, lon=msg.lon / 1e7, alt=msg.relative_alt / 1000.0,
                         vx=msg.vx / 100.0, vy=msg.vy / 100.0)
            rows.append({"t": round(ts - t0, 3), **state})
    return rows


# ---------------------------------------------------------------------------
@dataclass
class FlightAnalysis:
    t: np.ndarray
    x: np.ndarray
    y: np.ndarray
    speed: np.ndarray
    pump_pwm: np.ndarray
    flow_lpm: np.ndarray
    grid: DepositionGrid
    xtrack: np.ndarray
    metrics: dict


def analyse_flight(rows: Sequence[dict], design: dict, plan: CoveragePlan, frame: LocalFrame,
                   pump_fit: dict | None = None, use_measured_flow: bool = False,
                   cell_m: float = 0.25) -> FlightAnalysis:
    t = np.array([r["t"] for r in rows], float)
    e, n = [], []
    for r in rows:
        ee, nn, _ = frame.to_enu(r["lat"], r["lon"], 0.0)
        e.append(ee)
        n.append(nn)
    x, y = np.array(e), np.array(n)
    vx = np.array([r.get("vx", 0.0) for r in rows], float)
    vy = np.array([r.get("vy", 0.0) for r in rows], float)
    speed = np.array([r.get("groundspeed", math.nan) for r in rows], float)
    if np.isnan(speed).all():
        speed = np.hypot(vx, vy)
    pwm = np.array([r.get("pump_pwm", 0.0) for r in rows], float)
    if use_measured_flow:
        flow = np.array([r.get("flow_lpm", 0.0) for r in rows], float)
    else:
        if pump_fit is None:
            raise ValueError("need pump_fit (calibration) to infer flow from PWM")
        flow = np.array([pump_curve_eval(pump_fit, p) for p in pwm])

    offsets, weights = pattern_from_design(design, cell_m=cell_m)
    grid = DepositionGrid.for_polygon(plan.field_poly, cell_m,
                                      margin_m=max(5.0, float(np.abs(offsets).max()) + 2))
    for i in range(1, len(t)):
        dt = t[i] - t[i - 1]
        if dt <= 0 or dt > 2.0:
            continue
        vol = flow[i] / 60.0 * dt
        if vol <= 0:
            continue
        dx, dy = x[i] - x[i - 1], y[i] - y[i - 1]
        hdg = math.atan2(dy, dx) if (dx or dy) else 0.0
        grid.deposit(x[i], y[i], hdg, vol, offsets, weights, travel_m=math.hypot(dx, dy))

    xt = cross_track_error(x, y, flow > 1e-3, plan)
    mask = grid.mask_for_polygon(plan.spray_poly)
    met = grid.metrics(mask, design["spray"]["target_rate_lpha"])
    met.update({
        "flight_time_s": float(t[-1] - t[0]),
        "applied_l_from_flow": float(np.trapezoid(flow / 60.0, t)),
        "spray_time_s": float(np.sum(np.diff(t)[flow[1:] > 1e-3])),
        "xtrack_rms_m": float(np.sqrt(np.nanmean(xt ** 2))) if xt.size else float("nan"),
        "xtrack_max_m": float(np.nanmax(np.abs(xt))) if xt.size else float("nan"),
        "mean_speed_spraying_mps": float(np.nanmean(speed[flow > 1e-3])) if (flow > 1e-3).any() else 0.0,
    })
    return FlightAnalysis(t, x, y, speed, pwm, flow, grid, xt, met)


def cross_track_error(x: np.ndarray, y: np.ndarray, spraying: np.ndarray,
                      plan: CoveragePlan) -> np.ndarray:
    """Perpendicular distance from the nearest planned spray line, while spraying."""
    segs = [(l.spray_on, l.spray_off) for l in plan.lines]
    out = []
    for xi, yi, s in zip(x, y, spraying):
        if not s or not segs:
            continue
        best = math.inf
        for a, b in segs:
            dx, dy = b[0] - a[0], b[1] - a[1]
            den = dx * dx + dy * dy
            if den == 0:
                continue
            tt = max(0.0, min(1.0, ((xi - a[0]) * dx + (yi - a[1]) * dy) / den))
            px, py = a[0] + tt * dx, a[1] + tt * dy
            d = math.hypot(xi - px, yi - py)
            best = min(best, d)
        out.append(best)
    return np.array(out)


def compare(sim_metrics: dict, flight_metrics: dict, keys: Iterable[str] | None = None) -> str:
    keys = list(keys or ("mean_rate_lpha", "cv_pct", "coverage_fraction", "off_target_fraction",
                         "applied_l", "spray_time_s"))
    w = max(len(k) for k in keys) + 2
    lines = [f"{'metric':<{w}}{'offline sim':>14}{'SITL flight':>14}{'delta':>12}"]
    for k in keys:
        a, b = sim_metrics.get(k), flight_metrics.get(k)
        if a is None or b is None:
            continue
        lines.append(f"{k:<{w}}{a:>14.3f}{b:>14.3f}{b - a:>12.3f}")
    return "\n".join(lines)
