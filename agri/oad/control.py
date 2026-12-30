"""Controllers: a teaching PID, the cascade used by multirotors, and the
closed-loop spray-rate controller that is the heart of this project.

Why a closed loop at all?
------------------------
ArduPilot's built-in AC_Sprayer is *open loop*: pump PWM is proportional to
ground speed. It assumes the pump+nozzle system is linear and time-invariant.
It is neither: the pump has a dead zone, the nozzle law is Q ~ sqrt(P), battery
sag changes the pump speed, and the tank level changes the head. Measuring the
flow and closing the loop removes all of those errors at once.

Structure (same shape as every well-behaved servo loop):

    rate target [L/ha] --+--> flow target [L/min] --> FEEDFORWARD (inverse pump
    ground speed --------+                            curve from calibration)
                                                       |
                       measured flow --> PI correction +--> pump PWM

The feedforward does the work; the integrator only trims the residual, so the
loop stays stable even with a slow (1-2 Hz) flow sensor.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .spray import flow_required_lpm, pump_curve_inverse


# ---------------------------------------------------------------------------
@dataclass
class PID:
    """Positional PID with derivative-on-measurement, output clamping and
    back-calculation anti-windup.

    Anti-windup by back-calculation (tracking):

        raw = ff + kp e + I + d
        out = clamp(raw)
        I  += (ki e + (out - raw)/Tt) dt

    While the output sits on a limit the last term bleeds the integrator down in
    proportion to the unrealisable demand, so the loop comes off the limit as
    soon as the plant can follow. With `tracking_tc = None` the integrator is
    simply frozen while saturated (conditional integration), which is what
    ArduPilot's AC_PID does - try both in docs/07, exercise E7-3."""
    kp: float = 0.0
    ki: float = 0.0
    kd: float = 0.0
    out_min: float = -math.inf
    out_max: float = math.inf
    tau_d: float = 0.05           # derivative low-pass time constant [s]
    tracking_tc: float | None = 0.2   # Tt [s]; None = conditional integration
    integrator: float = 0.0
    _prev_meas: float | None = field(default=None, repr=False)
    _dfilt: float = field(default=0.0, repr=False)

    def reset(self, integrator: float = 0.0) -> None:
        self.integrator = integrator
        self._prev_meas = None
        self._dfilt = 0.0

    def update(self, target: float, measurement: float, dt: float, feedforward: float = 0.0,
               integrate: bool = True) -> float:
        """One step. Pass `integrate=False` when `measurement` is a held, stale value."""
        if dt <= 0:
            return self._clamp(feedforward + self.kp * (target - measurement) + self.integrator)
        err = target - measurement
        d = 0.0
        if self.kd:
            if self._prev_meas is not None:
                raw = -(measurement - self._prev_meas) / dt   # derivative on measurement
                a = dt / (self.tau_d + dt)
                self._dfilt += a * (raw - self._dfilt)
                d = self.kd * self._dfilt
            self._prev_meas = measurement
        p = self.kp * err
        raw = feedforward + p + self.integrator + d
        out = self._clamp(raw)
        if self.ki and integrate:
            if self.tracking_tc is None:
                if (out == raw) or (err > 0 and raw < self.out_min) or (err < 0 and raw > self.out_max):
                    self.integrator += self.ki * err * dt
            else:
                self.integrator += (self.ki * err + (out - raw) / max(self.tracking_tc, 1e-3)) * dt
            self.integrator = max(self.out_min - feedforward,
                                  min(self.out_max - feedforward, self.integrator))
        return out

    def _clamp(self, v: float) -> float:
        return max(self.out_min, min(self.out_max, v))


# ---------------------------------------------------------------------------
@dataclass
class RateControllerConfig:
    target_rate_lpha: float
    swath_m: float
    pump_fit: dict             # from spray.fit_pump_curve (or a modelled curve)
    pwm_off: int = 1000
    pwm_min: int = 1120        # pump starts turning here
    pwm_max: int = 2000
    kp: float = 120.0          # PWM per (L/min) of error   (scripts/tune_rate_loop.py)
    ki: float = 120.0          # PWM per (L/min * s)        (scripts/tune_rate_loop.py)
    ref_tau_s: float = 0.35    # reference-model lag = pump+hose time constant
    speed_min_mps: float = 1.0
    max_flow_lpm: float = 1.9  # hardware limit, used to clamp the demand
    flow_timeout_s: float = 1.5  # no fresh reading for this long -> open loop
    tracking_tc_s: float = 0.2   # back-calculation anti-windup


class SprayRateController:
    """Closed-loop L/ha controller (feedforward + PI on measured flow)."""

    def __init__(self, cfg: RateControllerConfig):
        self.cfg = cfg
        self.pid = PID(cfg.kp, cfg.ki, 0.0, out_min=cfg.pwm_min, out_max=cfg.pwm_max,
                       tracking_tc=cfg.tracking_tc_s)
        self.enabled = False
        self.pwm = float(cfg.pwm_off)
        self.flow_target_lpm = 0.0
        self.flow_ref_lpm = 0.0
        self.last_flow_lpm = 0.0
        self.have_reading = False
        self.stale_s = 0.0
        self.no_flow_s = 0.0
        self.faults: set[str] = set()
        self.flow_meas_lpm = 0.0
        self.applied_l = 0.0
        self.sprayed_area_ha = 0.0

    def enable(self, on: bool) -> None:
        if on == self.enabled:
            return
        self.enabled = on
        self.flow_ref_lpm = 0.0
        if not on:
            self.pwm = float(self.cfg.pwm_off)
            self.pid.reset()
        else:
            self.pid.reset(0.0)

    def update(self, speed_mps: float, measured_flow_lpm: float, dt: float) -> float:
        """One control step.

        `measured_flow_lpm` < 0 means "no fresh reading this step": the loop
        holds the last value for the proportional term and does not integrate,
        so a 20 Hz controller can run on a 2 Hz flow meter. After
        `flow_timeout_s` without a reading it falls back to pure feedforward.
        This matches firmware/spray_node/src/spray_core.cpp exactly - see
        tests/test_cross_impl.py, which checks the two step for step.
        """
        c = self.cfg
        have_flow = measured_flow_lpm >= 0
        if have_flow:
            self.last_flow_lpm = measured_flow_lpm
            self.have_reading = True
            self.stale_s = 0.0
        else:
            self.stale_s += dt
        self.flow_meas_lpm = self.last_flow_lpm
        if not self.enabled or speed_mps < c.speed_min_mps:
            self.pwm = float(c.pwm_off)
            self.flow_target_lpm = 0.0
            self.flow_ref_lpm = 0.0
            self.last_flow_lpm = 0.0
            self.have_reading = False
            self.stale_s = 0.0
            self.no_flow_s = 0.0
            self.pid.reset()
            return self.pwm
        q = min(c.max_flow_lpm, flow_required_lpm(c.target_rate_lpha, c.swath_m, speed_mps))
        self.flow_target_lpm = q
        # Reference model: the pump cannot change flow faster than its own time
        # constant, so ask the PI part to track what the hardware CAN do. Without
        # this the integrator reacts to the unavoidable transport lag after every
        # speed change and overshoots; with it the feedforward owns transients and
        # the integrator owns steady-state error - which is what each is good at.
        if c.ref_tau_s > 0:
            a = dt / (c.ref_tau_s + dt)
            self.flow_ref_lpm += a * (q - self.flow_ref_lpm)
        else:
            self.flow_ref_lpm = q
        ff = pump_curve_inverse(c.pump_fit, q)
        ff = max(c.pwm_min, min(c.pwm_max, ff))
        sensor_ok = self.have_reading and self.stale_s < c.flow_timeout_s
        if sensor_ok:
            self.pwm = self.pid.update(self.flow_ref_lpm, self.last_flow_lpm, dt, feedforward=ff,
                                       integrate=have_flow)
        else:
            # no feedback: pure feedforward, and do not keep an integral term
            if self.stale_s >= c.flow_timeout_s:
                self.faults.add("no_flow")
                self.pid.reset()
            self.pwm = self.pid.update(0.0, 0.0, dt, feedforward=ff, integrate=False)
        # Pump driven but no flow: blocked nozzle, empty line or dead sensor. Do not
        # store a correction that would be dumped into the crop when flow returns.
        if self.last_flow_lpm <= 1e-3 and self.pwm > c.pwm_min + 1.0:
            self.no_flow_s += dt
            if self.no_flow_s >= c.flow_timeout_s:
                self.faults.add("no_flow")
                self.pid.reset()
        else:
            self.no_flow_s = 0.0
        self.applied_l += self.last_flow_lpm / 60.0 * dt
        self.sprayed_area_ha += speed_mps * c.swath_m * dt / 10000.0
        return self.pwm

    @property
    def applied_rate_lpha(self) -> float:
        return self.applied_l / self.sprayed_area_ha if self.sprayed_area_ha > 0 else 0.0


# ---------------------------------------------------------------------------
# Teaching helpers used in docs/07
# ---------------------------------------------------------------------------
def second_order_response(wn: float, zeta: float, t: float) -> float:
    """Unit step response of 1/(s^2/wn^2 + 2 zeta s/wn + 1) - the shape every
    well-tuned attitude loop should have (zeta ~ 0.7)."""
    if zeta < 1.0:
        wd = wn * math.sqrt(1 - zeta ** 2)
        return 1 - math.exp(-zeta * wn * t) * (math.cos(wd * t) + zeta / math.sqrt(1 - zeta ** 2) * math.sin(wd * t))
    if abs(zeta - 1.0) < 1e-9:
        return 1 - math.exp(-wn * t) * (1 + wn * t)
    a = wn * (zeta - math.sqrt(zeta ** 2 - 1))
    b = wn * (zeta + math.sqrt(zeta ** 2 - 1))
    return 1 - (b * math.exp(-a * t) - a * math.exp(-b * t)) / (b - a)


def first_order_plant_step(k: float, tau: float, dt: float, n: int) -> list[float]:
    """Discrete step response of k/(tau s + 1) - the pump model."""
    y, out = 0.0, []
    a = dt / (tau + dt)
    for _ in range(n):
        y += a * (k - y)
        out.append(y)
    return out


def ziegler_nichols_pi(ku: float, tu: float) -> tuple[float, float]:
    """Classic ZN tuning for a PI loop from the ultimate gain/period."""
    return 0.45 * ku, 0.54 * ku / tu
