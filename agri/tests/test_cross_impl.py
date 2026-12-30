"""The control law exists three times (Python, C++, Lua). Two of them can be
executed here, so check they agree step for step.

Why this matters: the offline simulator (Python) is what the design decisions
are based on; the C++ core is what runs on a spray node; the Lua applet is what
runs on the autopilot. If they drift apart, the simulation stops predicting the
hardware and every conclusion drawn from it becomes fiction. This test pins
them together, and the Lua file is checked for the same structure and constants.
"""
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from oad.config import REPO_ROOT, load_design
from oad.control import RateControllerConfig, SprayRateController
from oad.spray import NozzleSet, PumpModel, fit_pump_curve

NODE_DIR = REPO_ROOT / "firmware" / "spray_node"
STEP_BIN = NODE_DIR / "build" / "spray_step"

CURVE = {"pwm0": 1324.0, "a": 0.00356882, "b": -1.265e-06}
CFG = dict(rate=20.0, swath=3.0, kp=120.0, ki=120.0, pwm_off=1000.0, pwm_min=1324.0,
           pwm_max=2000.0, max_flow=1.86, tank=5.0)


def build_step_tool():
    # Always run make: an old binary would compare against outdated firmware.
    if shutil.which("make") is None:
        return False
    r = subprocess.run(["make", "tools"], cwd=NODE_DIR, capture_output=True, text=True)
    return r.returncode == 0 and STEP_BIN.exists()


requires_cxx = pytest.mark.skipif(not build_step_tool(), reason="C++ toolchain unavailable")


def run_cpp(steps):
    args = [str(STEP_BIN), str(CURVE["pwm0"]), str(CURVE["a"]), str(CURVE["b"]),
            str(CFG["kp"]), str(CFG["ki"]), str(CFG["rate"]), str(CFG["swath"]),
            str(CFG["pwm_off"]), str(CFG["pwm_min"]), str(CFG["pwm_max"]),
            str(CFG["max_flow"]), str(CFG["tank"])]
    stdin = "\n".join(f"{s} {f} {dt}" for s, f, dt in steps) + "\n"
    out = subprocess.run(args, input=stdin, capture_output=True, text=True, check=True).stdout
    rows = [line.split() for line in out.strip().splitlines()]
    return np.array([[float(v) for v in r] for r in rows])


def run_python(steps):
    ctl = SprayRateController(RateControllerConfig(
        target_rate_lpha=CFG["rate"], swath_m=CFG["swath"], pump_fit=CURVE,
        pwm_off=int(CFG["pwm_off"]), pwm_min=int(CFG["pwm_min"]), pwm_max=int(CFG["pwm_max"]),
        kp=CFG["kp"], ki=CFG["ki"], max_flow_lpm=CFG["max_flow"]))
    ctl.enable(True)
    out = []
    for speed, flow, dt in steps:
        pwm = ctl.update(speed, flow, dt)
        out.append([pwm, ctl.flow_target_lpm, ctl.applied_l, 0])
    return np.array(out)


def closed_loop_steps(seed=0, n=400, dt=0.05, flow_hz=2.0):
    """A realistic sequence: accelerate, spray, slow for a turn, speed up, with
    a 2 Hz flow sensor so most steps carry no fresh reading."""
    rng = np.random.default_rng(seed)
    steps = []
    flow = 0.0
    acc = 0.0
    k = 0
    pump_tau = 0.35
    for i in range(n):
        t = i * dt
        speed = 4.0 if t < 8 else (2.8 if t < 14 else 4.5)
        acc += flow / 60.0 * dt
        k += 1
        if k * dt >= 1.0 / flow_hz:
            meas = acc / (k * dt) * 60.0
            acc, k = 0.0, 0
        else:
            meas = -1.0
        steps.append((speed, meas, dt))
        # crude plant so the sequence is self-consistent for both implementations:
        # (the test only needs identical INPUTS, so any plant will do)
        target_pwm = 1324 + 400 * min(1.0, speed / 4.0)
        q_ss = max(0.0, CURVE["a"] * (target_pwm - CURVE["pwm0"])
                   + CURVE["b"] * (target_pwm - CURVE["pwm0"]) ** 2)
        flow += dt / (pump_tau + dt) * (q_ss - flow)
    return steps


@requires_cxx
def test_python_and_cpp_agree_on_a_realistic_sequence():
    steps = closed_loop_steps()
    c = run_cpp(steps)
    p = run_python(steps)
    assert c.shape[0] == p.shape[0]
    assert np.allclose(c[:, 0], p[:, 0], atol=0.5), (
        f"max PWM difference {np.max(np.abs(c[:, 0] - p[:, 0])):.3f}")
    assert np.allclose(c[:, 1], p[:, 1], atol=1e-4)      # flow target
    assert np.allclose(c[:, 2], p[:, 2], atol=1e-4)      # applied litres


@requires_cxx
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_agreement_under_random_inputs(seed):
    rng = np.random.default_rng(seed)
    steps = []
    for i in range(300):
        speed = float(rng.uniform(0.0, 6.0))
        flow = float(rng.uniform(0.0, 2.0)) if rng.random() < 0.3 else -1.0
        steps.append((speed, flow, 0.05))
    c, p = run_cpp(steps), run_python(steps)
    assert np.allclose(c[:, 0], p[:, 0], atol=0.5)


@requires_cxx
def test_agreement_when_the_pump_saturates():
    steps = [(6.0, 0.0, 0.05)] * 200 + [(6.0, 1.8, 0.05)] * 200
    c, p = run_cpp(steps), run_python(steps)
    assert np.allclose(c[:, 0], p[:, 0], atol=1.0)


# ------------------------------------------------------------------ Lua
LUA = (REPO_ROOT / "firmware" / "ardupilot" / "scripts" / "oad_rate_control.lua").read_text()


def test_lua_uses_the_same_structure():
    """We cannot execute the applet here, so pin the parts that must not drift."""
    assert "q_ref = q_ref + (dt / (REF_TAU + dt)) * (q_target - q_ref)" in LUA
    assert "integrator + (OAD_KI:get() * err + (pwm - raw) / 0.2) * dt" in LUA
    assert "err = q_ref - flow" in LUA
    assert "OAD_RATE:get() * OAD_SWATH:get() * speed * 60.0 / 10000.0" in LUA


def test_lua_defaults_match_the_tuned_gains():
    kp = float(re.search(r'bind_param\("KP",\s*\d+,\s*([\d.]+)\)', LUA).group(1))
    ki = float(re.search(r'bind_param\("KI",\s*\d+,\s*([\d.]+)\)', LUA).group(1))
    assert (kp, ki) == (CFG["kp"], CFG["ki"])


def test_lua_reference_tau_matches_the_design():
    design = load_design()
    tau = float(re.search(r"REF_TAU = ([\d.]+)", LUA).group(1))
    assert tau == pytest.approx(design["spray"]["pump"]["time_constant_s"])


def test_lua_param_table_is_consistent():
    count = int(re.search(r'param:add_table\(PARAM_TABLE_KEY, PARAM_TABLE_PREFIX, (\d+)\)', LUA).group(1))
    added = re.findall(r'bind_param\("([A-Z_0-9]+)",\s*(\d+)', LUA)
    assert len(added) == count, "declared parameter count does not match bind_param calls"
    idx = sorted(int(i) for _, i in added)
    assert idx == list(range(1, count + 1)), "parameter indices must be 1..n with no gaps"


def test_generated_params_cover_every_lua_parameter():
    from oad.sitl_model import lua_params
    names = {f"OAD_{n}" for n, _ in re.findall(r'bind_param\("([A-Z_0-9]+)",\s*(\d+)', LUA)}
    assert names == set(lua_params(load_design()))
