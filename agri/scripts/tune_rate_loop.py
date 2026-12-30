#!/usr/bin/env python3
"""Tune the closed-loop spray-rate controller (Kp, Ki) against the plant model.

Why tune at all? The feedforward term already puts the pump within a few per
cent of the right flow, so the PI part only trims. But if its gains are too
low the loop cannot reject a battery sag or a partly blocked nozzle in a
reasonable time; too high and it chases the quantisation noise of a cheap
pulse-counting flow meter, hammering the pump.

The plant we tune against, all of it measurable on the bench
(docs/Operations/Spray-Unit-Test-Sheets.md, sheet 2):
  * pump + hose: first order, tau = spray.pump.time_constant_s
  * nozzle set : Q = n q_ref sqrt(P/P_ref), via oad.spray.PumpModel.steady_flow
  * sensor     : pulse counting at `flow_hz`, quantised to whole pulses,
                 i.e. an effective delay of ~1/(2 f) and a staircase in Q

Score = settling time to +/-5 % after a speed step, overshoot, steady-state
error after a 12 % pump derating, and pump command activity (PWM counts/s of
movement, which is wear). Each is normalised; lower is better.

    python scripts/tune_rate_loop.py --out out/tuning
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from oad.config import load_design                                   # noqa: E402
from oad.control import RateControllerConfig, SprayRateController    # noqa: E402
from oad.spray import NozzleSet, PumpModel, fit_pump_curve, flow_required_lpm  # noqa: E402


def simulate(design, kp, ki, *, speed_profile, derate_profile=None, flow_hz=2.0, dt=0.02,
             k_pulses_per_l=5880.0, pump_fit=None):
    """Closed-loop simulation. `derate_profile` is a list of (t, factor) pairs
    describing the pump losing authority (battery sag, wear, a partly blocked
    filter); it is interpolated like the speed profile."""
    sp = design["spray"]
    noz, pump = NozzleSet.from_design(design), PumpModel.from_design(design)
    lo, hi = sp["pump_pwm_off"], sp["pump_pwm_max"]
    if pump_fit is None:
        pwms = np.linspace(lo, hi, 25)
        pump_fit = fit_pump_curve(pwms, [pump.steady_flow((p - lo) / (hi - lo), noz) for p in pwms])
    ctl = SprayRateController(RateControllerConfig(
        target_rate_lpha=sp["target_rate_lpha"], swath_m=sp["swath_m"], pump_fit=pump_fit,
        pwm_off=lo, pwm_min=int(pump.deadband * (hi - lo) + lo), pwm_max=hi,
        kp=kp, ki=ki, max_flow_lpm=pump.max_flow(noz)))
    ctl.enable(True)

    st, sv = [p[0] for p in speed_profile], [p[1] for p in speed_profile]
    dprof = derate_profile or [(0, 1.0)]
    dt_, dv = [p[0] for p in dprof], [p[1] for p in dprof]

    flow = pulses = meas = 0.0
    last_meas_t = 0.0
    prev_pwm = lo
    ts, qs, qt, pwms_out, activity = [], [], [], [], 0.0
    n = int(speed_profile[-1][0] / dt)
    t = 0.0
    for i in range(n):
        t = i * dt
        speed = float(np.interp(t, st, sv))
        derate = float(np.interp(t, dt_, dv))
        pulses += flow / 60.0 * dt * k_pulses_per_l
        if t - last_meas_t >= 1.0 / flow_hz:
            whole = math.floor(pulses)
            meas = whole / k_pulses_per_l / (t - last_meas_t) * 60.0
            pulses -= whole
            last_meas_t = t
        pwm = ctl.update(speed, meas, dt)
        activity += abs(pwm - prev_pwm)
        prev_pwm = pwm
        u = (pwm - lo) / (hi - lo)
        q_ss = pump.steady_flow(u, noz) * derate
        a = dt / (pump.time_constant_s + dt)
        flow += a * (q_ss - flow)
        ts.append(t)
        qs.append(flow)
        qt.append(ctl.flow_target_lpm)
        pwms_out.append(pwm)
    return (np.array(ts), np.array(qs), np.array(qt), np.array(pwms_out),
            activity / max(t, 1e-9))


def _settle_and_overshoot(t, q, target, t_event, band=0.05):
    m = t >= t_event
    ta, qa = t[m], q[m]
    err = np.abs(qa - target) / target
    outside = np.where(err > band)[0]
    t_settle = float(ta[outside[-1]] - t_event) if outside.size else 0.0
    q0 = qa[0]
    crossed = np.where((qa - target) * np.sign(target - q0) >= 0)[0]
    overshoot = float(np.max(np.abs(qa[crossed[0]:] - target)) / target) if crossed.size else 0.0
    return t_settle, overshoot


def score(design, kp, ki, **kw):
    """Three scenarios, each a thing that really happens in a field."""
    sp = design["spray"]
    v = sp["speed_mps"]

    # 1. speed step: the vehicle slows to 70 % for a turn-in or a headwind
    prof = [(0, v), (10, v), (10.001, 0.7 * v), (25, 0.7 * v)]
    t, q, qt, pwm, act = simulate(design, kp, ki, speed_profile=prof, **kw)
    t_settle, overshoot = _settle_and_overshoot(t, q, qt[-1], 10.0)

    # 2. mid-run disturbance: the pack sags and the pump loses 12 % at t = 10 s
    prof2 = [(0, v), (25, v)]
    der2 = [(0, 1.0), (9.999, 1.0), (10.0, 0.88), (25, 0.88)]
    t2, q2, qt2, _, _ = simulate(design, kp, ki, speed_profile=prof2, derate_profile=der2, **kw)
    at15 = int(np.searchsorted(t2, 15.0))          # 5 s to recover
    dist_err = float(abs(q2[at15] - qt2[at15]) / qt2[at15])

    # 3. saturation recovery: a 40 % derate makes the target unreachable for
    #    10 s (clogged filter), then it clears. A wound-up loop dumps the
    #    stored error into the crop; measure the peak over-application.
    der3 = [(0, 0.60), (14.999, 0.60), (15.0, 1.0), (25, 1.0)]
    t3, q3, qt3, _, _ = simulate(design, kp, ki, speed_profile=prof2 + [(25, v)],
                                 derate_profile=der3, **kw)
    m3 = (t3 >= 15.0) & (t3 <= 20.0)
    sat_peak = float(np.max(q3[m3]) / qt3[-1] - 1)

    cost = (t_settle / 3.0 + max(overshoot, 0) * 4 + dist_err * 10
            + max(sat_peak, 0) * 2 + act / 400.0)
    return {"kp": kp, "ki": ki, "settle_s": t_settle, "overshoot": overshoot,
            "dist_err_5s": dist_err, "sat_peak": sat_peak,
            "pwm_activity": float(act), "cost": float(cost)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--design", default=None)
    ap.add_argument("--out", default="out/tuning")
    ap.add_argument("--flow-hz", type=float, default=2.0)
    args = ap.parse_args()
    design = load_design(args.design)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    kps = [30, 60, 120, 200, 300, 450, 650]
    kis = [60, 120, 250, 450, 700, 1000, 1500]
    rows = [score(design, kp, ki, flow_hz=args.flow_hz) for kp in kps for ki in kis]
    rows.sort(key=lambda r: r["cost"])

    print(f"{'Kp':>5} {'Ki':>6} {'settle s':>9} {'oversh':>8} {'sag err 5s':>11} "
          f"{'unclog pk':>10} {'PWM/s':>7} {'cost':>7}")
    for r in rows[:14]:
        print(f"{r['kp']:>5} {r['ki']:>6} {r['settle_s']:>9.2f} {r['overshoot']*100:>7.1f}% "
              f"{r['dist_err_5s']*100:>10.2f}% {r['sat_peak']*100:>9.1f}% "
              f"{r['pwm_activity']:>7.0f} {r['cost']:>7.3f}")
    best = rows[0]
    print(f"\nrecommended: OAD_KP = {best['kp']}, OAD_KI = {best['ki']}")
    (out / "tuning.json").write_text(json.dumps(rows, indent=1))

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        v = design["spray"]["speed_mps"]
        prof = [(0, v), (10, v), (10.001, 0.7 * v), (30, 0.7 * v)]
        fig, ax = plt.subplots(2, 1, figsize=(9, 6), sharex=True)
        for kp, ki, lbl in [(60, 120, "sluggish (60/120)"),
                            (best["kp"], best["ki"], f"tuned ({best['kp']}/{best['ki']})"),
                            (650, 1500, "twitchy (650/1500)")]:
            t, q, qt, pwm, _ = simulate(design, kp, ki, speed_profile=prof, flow_hz=args.flow_hz)
            ax[0].plot(t, q, label=lbl)
            ax[1].plot(t, pwm, label=lbl)
        ax[0].plot(t, qt, "k--", lw=1, label="target")
        ax[0].set_ylabel("flow [L/min]")
        ax[0].legend(fontsize=8)
        ax[0].grid(alpha=.3)
        ax[1].set_ylabel("pump PWM")
        ax[1].set_xlabel("time [s]")
        ax[1].grid(alpha=.3)
        fig.suptitle("Spray-rate loop: speed step at t=10 s (4.0 -> 2.8 m/s), 2 Hz flow sensor")
        fig.tight_layout()
        fig.savefig(out / "rate_loop_tuning.png", dpi=130)
        print(f"wrote {out}/rate_loop_tuning.png")
    except Exception as e:  # pragma: no cover
        print(f"(plot skipped: {e})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
