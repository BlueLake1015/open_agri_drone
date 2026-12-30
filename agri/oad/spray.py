"""Spray-system physics, ArduPilot sprayer control law and calibration helpers.

Key equation (memorise it):  Q [L/min] = R [L/ha] * w [m] * v [m/s] / 166.67
  because 1 ha = 10 000 m^2 and 1 min = 60 s:  Q = R * (w * v * 60) / 10 000.

Nozzle law (turbulent orifice):  Q = Q_ref * sqrt(P / P_ref)
  so doubling the flow needs FOUR times the pressure. This limits how far
  pressure-based rate control can stretch (the "turn-down ratio").

Pump model (DC diaphragm pump + affinity laws). With speed fraction s (0..1):
  P_pump(Q, s) = P0 * s^2 - (P0 / Qf) * s * Q        (bar)
  System curve (n nozzles + check valves):  P_sys(Q) = P_crack + P_ref * (Q / (n Q_ref))^2
  The operating point is where the two curves meet.

ArduPilot AC_Sprayer (libraries/AC_Sprayer/AC_Sprayer.cpp, Copter 4.7):
  pump % = clamp(SPRAY_PUMP_RATE * v_ground[m/s], SPRAY_PUMP_MIN, 100)
  on only after v >= SPRAY_SPEED_MIN for > 100 ms, off after v < min for > 1000 ms,
  updated at 3 Hz; PWM = SERVOn_MIN + % * (SERVOn_MAX - SERVOn_MIN).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np

LPM_PER_LPHA_M2PS = 60.0 / 10000.0  # (L/ha * m * m/s) -> L/min


# ---------------------------------------------------------------------------
# Application-rate arithmetic
# ---------------------------------------------------------------------------
def flow_required_lpm(rate_lpha: float, swath_m: float, speed_mps: float) -> float:
    """Total flow [L/min] that delivers *rate_lpha* at *speed_mps* over *swath_m*."""
    return rate_lpha * swath_m * speed_mps * LPM_PER_LPHA_M2PS


def rate_from_flow(q_lpm: float, swath_m: float, speed_mps: float) -> float:
    """Applied rate [L/ha] for a given flow, swath and speed."""
    if speed_mps <= 0:
        return math.inf
    return q_lpm / (swath_m * speed_mps * LPM_PER_LPHA_M2PS)


def work_rate_ha_per_h(swath_m: float, speed_mps: float, field_efficiency: float = 0.7) -> float:
    """Effective field capacity [ha/h]; efficiency covers turns, refills, battery swaps."""
    return swath_m * speed_mps * 3600 / 10000 * field_efficiency


# ---------------------------------------------------------------------------
# Nozzles
# ---------------------------------------------------------------------------
def nozzle_flow_lpm(p_bar: float, q_ref_lpm: float, p_ref_bar: float = 3.0) -> float:
    return q_ref_lpm * math.sqrt(max(p_bar, 0.0) / p_ref_bar)


def nozzle_pressure_bar(q_lpm: float, q_ref_lpm: float, p_ref_bar: float = 3.0) -> float:
    return p_ref_bar * (q_lpm / q_ref_lpm) ** 2


@dataclass
class NozzleSet:
    count: int
    q_ref_lpm: float
    p_ref_bar: float = 3.0
    crack_bar: float = 0.5
    p_min_bar: float = 1.5
    p_max_bar: float = 5.0

    @classmethod
    def from_design(cls, design: dict) -> "NozzleSet":
        n = design["spray"]["nozzle"]
        return cls(n["count"], n["q_ref_lpm"], n["p_ref_bar"], n["check_valve_crack_bar"],
                   n["p_min_bar"], n["p_max_bar"])

    def system_pressure(self, q_total_lpm: float) -> float:
        """Pump outlet pressure needed to push q_total through all nozzles [bar]."""
        if q_total_lpm <= 0:
            return 0.0
        return self.crack_bar + nozzle_pressure_bar(q_total_lpm / self.count, self.q_ref_lpm, self.p_ref_bar)

    def nozzle_pressure(self, q_total_lpm: float) -> float:
        return nozzle_pressure_bar(q_total_lpm / self.count, self.q_ref_lpm, self.p_ref_bar)

    def flow_window_lpm(self) -> tuple[float, float]:
        """Total flow range that keeps every nozzle inside its pressure window."""
        lo = self.count * nozzle_flow_lpm(self.p_min_bar, self.q_ref_lpm, self.p_ref_bar)
        hi = self.count * nozzle_flow_lpm(self.p_max_bar, self.q_ref_lpm, self.p_ref_bar)
        return lo, hi

    def speed_window_mps(self, rate_lpha: float, swath_m: float) -> tuple[float, float]:
        lo, hi = self.flow_window_lpm()
        k = rate_lpha * swath_m * LPM_PER_LPHA_M2PS
        return lo / k, hi / k


# ---------------------------------------------------------------------------
# Pump
# ---------------------------------------------------------------------------
@dataclass
class PumpModel:
    """DC diaphragm pump driven through an ESC: u = normalised PWM (0..1)."""
    free_flow_lpm: float = 5.0
    shutoff_bar: float = 6.0
    deadband: float = 0.12
    time_constant_s: float = 0.35

    @classmethod
    def from_design(cls, design: dict) -> "PumpModel":
        p = design["spray"]["pump"]
        return cls(p["free_flow_lpm"], p["shutoff_bar"], p["deadband"], p["time_constant_s"])

    def speed_fraction(self, u: float) -> float:
        u = min(max(u, 0.0), 1.0)
        return max(0.0, (u - self.deadband) / (1.0 - self.deadband))

    def pressure(self, q_lpm: float, u: float) -> float:
        s = self.speed_fraction(u)
        return self.shutoff_bar * s * s - self.shutoff_bar / self.free_flow_lpm * s * q_lpm

    def steady_flow(self, u: float, nozzles: NozzleSet) -> float:
        """Operating point: P_pump(Q,s) = P_crack + k Q^2  ->  quadratic in Q."""
        s = self.speed_fraction(u)
        p0 = self.shutoff_bar * s * s
        if p0 <= nozzles.crack_bar:
            return 0.0
        k = nozzles.p_ref_bar / (nozzles.count * nozzles.q_ref_lpm) ** 2
        b = self.shutoff_bar / self.free_flow_lpm * s
        c = nozzles.crack_bar - p0
        return (-b + math.sqrt(b * b - 4 * k * c)) / (2 * k)

    def command_for_flow(self, q_lpm: float, nozzles: NozzleSet) -> float:
        """Inverse of steady_flow (closed form). Returns u in 0..1 (clipped)."""
        if q_lpm <= 0:
            return 0.0
        p_sys = nozzles.system_pressure(q_lpm)
        P0, Qf = self.shutoff_bar, self.free_flow_lpm
        a, b, c = P0, -P0 * q_lpm / Qf, -p_sys
        s = (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a)
        if s > 1.0:
            return 1.0
        return self.deadband + s * (1.0 - self.deadband)

    def max_flow(self, nozzles: NozzleSet) -> float:
        return self.steady_flow(1.0, nozzles)


# ---------------------------------------------------------------------------
# ArduPilot AC_Sprayer replica
# ---------------------------------------------------------------------------
@dataclass
class ACSprayerParams:
    pump_rate: float = 10.0      # SPRAY_PUMP_RATE  [% per m/s]
    pump_min: float = 0.0        # SPRAY_PUMP_MIN   [%]
    speed_min_cms: float = 100.0  # SPRAY_SPEED_MIN [cm/s]
    servo_min: int = 1000        # SERVOn_MIN of the pump channel
    servo_max: int = 2000        # SERVOn_MAX
    on_delay_ms: int = 100       # AC_SPRAYER_DEFAULT_TURN_ON_DELAY (compile-time)
    off_delay_ms: int = 1000     # AC_SPRAYER_DEFAULT_SHUT_OFF_DELAY (compile-time)
    update_hz: float = 3.0       # scheduler rate in ArduCopter/Copter.cpp


def acsprayer_pump_percent(speed_mps: float, p: ACSprayerParams) -> float:
    return min(100.0, max(p.pump_min, p.pump_rate * speed_mps))


def percent_to_pwm(pct: float, p: ACSprayerParams) -> float:
    return p.servo_min + pct / 100.0 * (p.servo_max - p.servo_min)


class ACSprayer:
    """Time-stepped replica of AC_Sprayer::update(). Call step() at any rate;
    the internal logic only runs at update_hz like the real scheduler."""

    def __init__(self, params: ACSprayerParams):
        self.p = params
        self.running = False      # DO_SPRAYER / RC switch state
        self.spraying = False
        # ArduPilot uses 0 as "timer not started" because millis() is never 0
        # on a real boot; we use None so that a test starting at t = 0 behaves
        # the same as the firmware does at t = 40000.
        self._over_ms: int | None = None
        self._under_ms: int | None = None
        self._next_ms = 0
        self.pwm = 0.0            # 0 = output disabled (SERVOn_MIN when stopped; see stop())
        self._stopped_pwm = float(params.servo_min)

    def run(self, activate: bool) -> None:
        if self.running == activate:
            return
        self.running = activate
        if not activate:
            self._stop()

    def _stop(self) -> None:
        self.spraying = False
        self.pwm = self._stopped_pwm

    def step(self, t_ms: int, speed_mps: float) -> float:
        if t_ms < self._next_ms:
            return self.pwm
        self._next_ms = t_ms + int(1000 / self.p.update_hz)
        if not self.running:
            self._stop()
            return self.pwm
        v_cms = speed_mps * 100
        should = self.spraying
        if v_cms >= self.p.speed_min_cms:
            if not self.spraying:
                if self._over_ms is None:
                    self._over_ms = t_ms
                elif t_ms - self._over_ms > self.p.on_delay_ms:
                    should = True
                    self._over_ms = None
            self._under_ms = None
        else:
            if self.spraying:
                if self._under_ms is None:
                    self._under_ms = t_ms
                elif t_ms - self._under_ms > self.p.off_delay_ms:
                    should = False
                    self._under_ms = None
            self._over_ms = None
        if should:
            self.pwm = percent_to_pwm(acsprayer_pump_percent(speed_mps, self.p), self.p)
            self.spraying = True
        else:
            self._stop()
        return self.pwm


def design_acsprayer_params(design: dict, linearise_deadband: bool = True) -> ACSprayerParams:
    """Choose SPRAY_PUMP_RATE (and the pump SERVO_MIN) for the design point.

    With linearise_deadband the pump channel's SERVOn_MIN is raised to the pump's
    stall threshold, so 0 % = "just about to turn" and the % command maps onto
    the pump speed fraction. That removes the dead-zone error of a pure
    proportional law. SPRAY_PUMP_RATE is then chosen so that the flow at the
    design speed is exact.
    """
    sp = design["spray"]
    pump, noz = PumpModel.from_design(design), NozzleSet.from_design(design)
    q = flow_required_lpm(sp["target_rate_lpha"], sp["swath_m"], sp["speed_mps"])
    u = pump.command_for_flow(q, noz)
    lo, hi = sp["pump_pwm_off"], sp["pump_pwm_max"]
    servo_min = lo + (pump.deadband * (hi - lo) if linearise_deadband else 0)
    pct = (lo + u * (hi - lo) - servo_min) / (hi - servo_min) * 100
    return ACSprayerParams(pump_rate=round(pct / sp["speed_mps"], 2), pump_min=0.0,
                           speed_min_cms=100.0, servo_min=int(round(servo_min)), servo_max=hi)


def open_loop_rate_error(design: dict, params: ACSprayerParams, speeds: Sequence[float]) -> list[dict]:
    """Applied rate vs speed for the open-loop AC_Sprayer law (steady state)."""
    sp = design["spray"]
    pump, noz = PumpModel.from_design(design), NozzleSet.from_design(design)
    out = []
    for v in speeds:
        pwm = percent_to_pwm(acsprayer_pump_percent(v, params), params) if v * 100 >= params.speed_min_cms else sp["pump_pwm_off"]
        u = (pwm - sp["pump_pwm_off"]) / (sp["pump_pwm_max"] - sp["pump_pwm_off"])
        q = pump.steady_flow(u, noz)
        r = rate_from_flow(q, sp["swath_m"], v) if v > 0 else 0.0
        out.append({"speed_mps": v, "pwm": pwm, "flow_lpm": q, "rate_lpha": r,
                    "error_pct": (r / sp["target_rate_lpha"] - 1) * 100,
                    "nozzle_bar": noz.nozzle_pressure(q) if q > 0 else 0.0})
    return out


# ---------------------------------------------------------------------------
# Calibration fitting (bench data -> parameters)
# ---------------------------------------------------------------------------
def kfactor_from_bucket(pulses: int, volume_l: float) -> float:
    """Flow-meter K-factor [pulses/L] from a catch test (collect water, count pulses)."""
    return pulses / volume_l


def fit_pump_curve(pwm: Sequence[float], flow_lpm: Sequence[float]) -> dict[str, float]:
    """Fit  Q = a*(pwm - pwm0) + b*(pwm - pwm0)^2  for pwm > pwm0, else 0.

    Grid-search pwm0 (the stall PWM), least-squares a, b. Returns the parameters
    and RMS error. Use it with the catch test in sheet 2c of
    docs/Operations/Spray-Unit-Test-Sheets.md (catch test at
    6-8 PWM steps).
    """
    x = np.asarray(pwm, float)
    y = np.asarray(flow_lpm, float)
    best = None
    for p0 in np.arange(x.min() - 100, x[y > 0].min() if (y > 0).any() else x.max(), 1.0):
        m = x > p0
        if m.sum() < 2:
            continue
        dx = x[m] - p0
        A = np.column_stack([dx, dx * dx])
        coef, *_ = np.linalg.lstsq(A, y[m], rcond=None)
        pred = np.where(x > p0, coef[0] * (x - p0) + coef[1] * (x - p0) ** 2, 0.0)
        rms = float(np.sqrt(np.mean((pred - y) ** 2)))
        if best is None or rms < best["rms_lpm"]:
            best = {"pwm0": float(p0), "a": float(coef[0]), "b": float(coef[1]), "rms_lpm": rms}
    return best


def pump_curve_eval(fit: dict[str, float], pwm: float) -> float:
    d = pwm - fit["pwm0"]
    return 0.0 if d <= 0 else fit["a"] * d + fit["b"] * d * d


def pump_curve_inverse(fit: dict[str, float], q_lpm: float) -> float:
    """PWM that gives q_lpm according to the fitted curve."""
    if q_lpm <= 0:
        return fit["pwm0"]
    a, b = fit["a"], fit["b"]
    if abs(b) < 1e-12:
        return fit["pwm0"] + q_lpm / a
    return fit["pwm0"] + (-a + math.sqrt(a * a + 4 * b * q_lpm)) / (2 * b)


# ---------------------------------------------------------------------------
# Spray pattern / swath width
# ---------------------------------------------------------------------------
def lateral_pattern(design: dict, dx: float = 0.05) -> tuple[np.ndarray, np.ndarray]:
    """Model of the across-track deposit (fraction of flow per metre).

    Each nozzle lays a triangular profile of half-width h*tan(theta_eff/2)
    centred under the nozzle (flat-fan nozzles give roughly triangular/
    trapezoidal profiles). The sum is normalised to integrate to 1.
    REPLACE this with the measured patternator / water-sensitive-paper
    profile (test sheet 2.5) before trusting any swath width.
    """
    sp = design["spray"]
    noz = sp["nozzle"]
    b = sp["height_m"] * math.tan(math.radians(noz["effective_angle_deg"] / 2))
    ys = np.array(noz["y_positions_m"], float)
    x = np.arange(ys.min() - b - 0.5, ys.max() + b + 0.5 + dx, dx)
    prof = np.zeros_like(x)
    for y0 in ys:
        prof += np.clip(1 - np.abs(x - y0) / b, 0, None)
    prof /= np.trapezoid(prof, x)
    return x, prof


def overlapped_cv(x: np.ndarray, prof: np.ndarray, spacing: float, back_and_forth: bool = True) -> float:
    """Coefficient of variation of the summed deposit when passes are *spacing* apart.

    Classic swath test analysis (ASABE S386 / ISO 5682 style): tile the single
    pass profile at the lane spacing, sum, and compute std/mean across one period.
    back_and_forth mirrors every other pass (drone flies alternate directions).
    """
    dx = x[1] - x[0]
    period = np.arange(0, spacing, dx)
    total = np.zeros_like(period)
    span = x.max() - x.min()
    k_max = int(math.ceil(span / spacing)) + 2
    for k in range(-k_max, k_max + 1):
        centre = k * spacing
        xp = -x[::-1] if (back_and_forth and k % 2) else x
        pp = prof[::-1] if (back_and_forth and k % 2) else prof
        total += np.interp(period - centre, xp, pp, left=0.0, right=0.0)
    return float(np.std(total) / np.mean(total))


def effective_swath(x: np.ndarray, prof: np.ndarray, cv_limit: float = 0.10,
                    candidates: Sequence[float] | None = None) -> dict[str, float]:
    """Largest lane spacing whose overlapped CV is below *cv_limit*."""
    cand = np.arange(1.0, 10.0, 0.1) if candidates is None else np.asarray(candidates)
    cvs = [overlapped_cv(x, prof, s) for s in cand]
    ok = [s for s, c in zip(cand, cvs) if c <= cv_limit]
    return {"swath_m": float(max(ok)) if ok else float("nan"), "cv_limit": cv_limit,
            "spacings": [float(s) for s in cand], "cvs": cvs}
