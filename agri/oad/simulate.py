"""Fast offline simulation of a complete spray mission.

Scope: the *mission-level* behaviour - path following, speed profile, sprayer
switching, pump dynamics, flow measurement, deposition on the ground. The
attitude loop is abstracted into a first-order velocity response, which is a
good approximation for a 17 kg multirotor flying 4 m/s lines (the attitude loop
settles in ~0.3 s, the position loop in ~2 s).

Full 6-DOF, EKF, failsafes and real timing come from ArduPilot SITL
(`oad/sitl.py`) - this module is the cheap, deterministic loop you can run
hundreds of times while designing. Running both and comparing is the point:
simple model for insight, SITL for fidelity.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Literal

import numpy as np

from .control import RateControllerConfig, SprayRateController
from .coverage import CoveragePlan
from .deposition import DepositionGrid, pattern_from_design
from .spray import (ACSprayer, ACSprayerParams, NozzleSet, PumpModel, design_acsprayer_params,
                    flow_required_lpm, pump_curve_eval)


# ---------------------------------------------------------------------------
@dataclass
class VehicleParams:
    """Reduced-order model of the ArduCopter position/velocity controller."""
    speed_max: float = 5.0
    accel: float = 1.0            # m/s^2 (WPNAV_ACCEL/100)
    vel_tau: float = 0.8          # velocity loop time constant [s]
    wp_radius: float = 2.0        # WPNAV_RADIUS [m]
    track_tau: float = 1.2        # cross-track correction time constant [s]
    yaw_rate_max: float = math.radians(60)
    turn_speed: float = 2.0       # speed held through a corner


@dataclass
class SimConfig:
    dt: float = 0.05
    wind_mps: tuple[float, float] = (0.0, 0.0)
    wind_gust_std: float = 0.0
    nav_noise_std: float = 0.0      # position estimate noise [m] (1 sigma)
    flow_sensor_hz: float = 2.0     # pulse-counting update rate
    flow_sensor_quantum_l: float = 1 / 5880 * 10  # 10 pulses resolution
    controller: Literal["acsprayer", "closed_loop"] = "closed_loop"
    grid_cell_m: float = 0.25
    max_time_s: float = 3600.0
    tank_l: float = 5.0
    seed: int = 1


@dataclass
class SimResult:
    t: np.ndarray
    x: np.ndarray
    y: np.ndarray
    speed: np.ndarray
    pwm: np.ndarray
    flow_true: np.ndarray
    flow_meas: np.ndarray
    spraying: np.ndarray
    tank_l: np.ndarray
    rate_lpha: np.ndarray
    grid: DepositionGrid
    events: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        spray = self.spraying.astype(bool)
        return {
            "duration_s": float(self.t[-1]),
            "distance_m": float(np.sum(np.hypot(np.diff(self.x), np.diff(self.y)))),
            "applied_l": float(np.trapezoid(self.flow_true / 60.0, self.t)),
            "spray_time_s": float(spray.sum() * (self.t[1] - self.t[0])) if len(self.t) > 1 else 0.0,
            "mean_speed_spraying": float(self.speed[spray].mean()) if spray.any() else 0.0,
            "mean_flow_spraying_lpm": float(self.flow_true[spray].mean()) if spray.any() else 0.0,
            "tank_remaining_l": float(self.tank_l[-1]),
        }


# ---------------------------------------------------------------------------
def _closest_point_on_segment(p, a, b):
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    den = dx * dx + dy * dy
    if den == 0:
        return a, 0.0
    t = ((px - ax) * dx + (py - ay) * dy) / den
    t = max(0.0, min(1.0, t))
    return (ax + t * dx, ay + t * dy), t


def simulate_mission(design: dict, plan: CoveragePlan, cfg: SimConfig | None = None,
                     veh: VehicleParams | None = None,
                     pump_fit: dict | None = None) -> SimResult:
    """Fly the plan, spray it, and accumulate the deposition map."""
    cfg = cfg or SimConfig()
    sp = design["spray"]
    veh = veh or VehicleParams(speed_max=design["mission"]["transit_speed_mps"],
                               accel=design["mission"]["accel_mps2"])
    rng = np.random.default_rng(cfg.seed)

    nozzles = NozzleSet.from_design(design)
    pump = PumpModel.from_design(design)
    pwm_off, pwm_max = sp["pump_pwm_off"], sp["pump_pwm_max"]

    # Build the waypoint list: (x, y, speed, spray_state)
    wps: list[tuple[float, float, float, bool]] = []
    for line in plan.lines:
        wps.append((*line.start, design["mission"]["transit_speed_mps"], False))
        wps.append((*line.spray_on, sp["speed_mps"], False))
        wps.append((*line.spray_off, sp["speed_mps"], True))
        wps.append((*line.end, sp["speed_mps"], False))

    # Controllers
    if pump_fit is None:
        pwms = np.linspace(pwm_off, pwm_max, 25)
        flows = [pump.steady_flow((p - pwm_off) / (pwm_max - pwm_off), nozzles) for p in pwms]
        from .spray import fit_pump_curve
        pump_fit = fit_pump_curve(pwms, flows)
    ac_params = design_acsprayer_params(design)
    ac = ACSprayer(ac_params)
    cl = SprayRateController(RateControllerConfig(
        target_rate_lpha=sp["target_rate_lpha"], swath_m=sp["swath_m"], pump_fit=pump_fit,
        pwm_off=pwm_off, pwm_min=int(pump.deadband * (pwm_max - pwm_off) + pwm_off), pwm_max=pwm_max,
        max_flow_lpm=pump.max_flow(nozzles)))

    offsets, weights = pattern_from_design(design, cell_m=cfg.grid_cell_m)
    grid = DepositionGrid.for_polygon(plan.field_poly, cfg.grid_cell_m,
                                      margin_m=max(5.0, float(np.abs(offsets).max()) + 2))

    # State
    x, y = wps[0][0], wps[0][1]
    vx = vy = 0.0
    tank = cfg.tank_l
    flow = 0.0            # true flow through the nozzles [L/min]
    pulses = 0.0
    flow_meas = 0.0
    last_flow_update = 0.0
    wp_i = 0
    spray_cmd = False
    t = 0.0
    rec: dict[str, list[float]] = {k: [] for k in
                                   ("t", "x", "y", "speed", "pwm", "flow_true", "flow_meas", "spraying", "tank", "rate")}
    events: list[str] = []
    prev = (x, y)

    while wp_i < len(wps) and t < cfg.max_time_s:
        tx, ty, v_des, spray_leg = wps[wp_i]
        seg_a = prev if wp_i == 0 else (wps[wp_i - 1][0], wps[wp_i - 1][1])
        dist = math.hypot(tx - x, ty - y)
        if dist < veh.wp_radius * (0.5 if spray_leg else 1.0):
            # waypoint reached -> DO command for this leg fires here
            wp_i += 1
            if wp_i < len(wps):
                spray_cmd = wps[wp_i][3]
                events.append(f"{t:7.2f}s wp{wp_i} spray={'ON' if spray_cmd else 'off'}")
            continue

        # --- guidance: desired velocity = along-track + cross-track correction
        ux, uy = (tx - x) / dist, (ty - y) / dist
        closest, _ = _closest_point_on_segment((x, y), seg_a, (tx, ty))
        ex, ey = closest[0] - x, closest[1] - y
        # slow down near the waypoint only when the next leg turns sharply
        v_cmd = min(v_des, math.sqrt(max(0.0, 2 * veh.accel * max(dist - veh.wp_radius, 0.0))) + veh.turn_speed)
        vx_des = ux * v_cmd + ex / veh.track_tau
        vy_des = uy * v_cmd + ey / veh.track_tau
        n = math.hypot(vx_des, vy_des)
        if n > v_des:
            vx_des, vy_des = vx_des / n * v_des, vy_des / n * v_des
        # --- first-order velocity response + acceleration limit
        a = cfg.dt / (veh.vel_tau + cfg.dt)
        dvx, dvy = a * (vx_des - vx), a * (vy_des - vy)
        amag = math.hypot(dvx, dvy) / cfg.dt
        if amag > veh.accel:
            dvx *= veh.accel / amag
            dvy *= veh.accel / amag
        vx += dvx
        vy += dvy
        wx = cfg.wind_mps[0] + rng.normal(0, cfg.wind_gust_std)
        wy = cfg.wind_mps[1] + rng.normal(0, cfg.wind_gust_std)
        # wind acts as a disturbance the position controller mostly rejects:
        # 20 % leaks through as ground-track error
        px, py = x, y
        x += (vx + 0.2 * wx) * cfg.dt
        y += (vy + 0.2 * wy) * cfg.dt
        speed = math.hypot(vx, vy)

        # --- flow sensor (pulse counting at a finite rate)
        pulses += flow / 60.0 * cfg.dt
        if t - last_flow_update >= 1.0 / cfg.flow_sensor_hz:
            dtm = t - last_flow_update
            q = math.floor(pulses / cfg.flow_sensor_quantum_l) * cfg.flow_sensor_quantum_l
            flow_meas = q / dtm * 60.0
            pulses -= q
            last_flow_update = t

        # --- sprayer control
        meas_speed = speed if cfg.nav_noise_std == 0 else speed + rng.normal(0, cfg.nav_noise_std)
        if cfg.controller == "acsprayer":
            ac.run(spray_cmd and tank > 0)
            pwm = ac.step(int(t * 1000), meas_speed)
        else:
            cl.enable(spray_cmd and tank > 0)
            pwm = cl.update(meas_speed, flow_meas, cfg.dt)
        if tank <= 0:
            pwm = pwm_off

        # --- pump + hose dynamics toward the steady operating point
        u = (pwm - pwm_off) / (pwm_max - pwm_off)
        q_ss = pump.steady_flow(u, nozzles) if tank > 0 else 0.0
        b = cfg.dt / (pump.time_constant_s + cfg.dt)
        flow += b * (q_ss - flow)
        vol = flow / 60.0 * cfg.dt
        vol = min(vol, max(tank, 0.0))
        tank -= vol

        # --- deposition
        if vol > 0:
            hdg = math.atan2(y - py, x - px) if (x != px or y != py) else math.atan2(vy, vx)
            grid.deposit(x, y, hdg, vol, offsets, weights, travel_m=math.hypot(x - px, y - py))

        rate = (flow / 60.0) / (speed * sp["swath_m"] / 10000.0) if speed > 0.1 and flow > 0 else 0.0
        for k, val in zip(rec, (t, x, y, speed, pwm, flow, flow_meas,
                                1.0 if flow > 0.01 else 0.0, tank, rate)):
            rec[k].append(val)
        t += cfg.dt

    return SimResult(
        t=np.array(rec["t"]), x=np.array(rec["x"]), y=np.array(rec["y"]),
        speed=np.array(rec["speed"]), pwm=np.array(rec["pwm"]),
        flow_true=np.array(rec["flow_true"]), flow_meas=np.array(rec["flow_meas"]),
        spraying=np.array(rec["spraying"]), tank_l=np.array(rec["tank"]),
        rate_lpha=np.array(rec["rate"]), grid=grid, events=events)
