"""Controller behaviour, deposition accounting and the end-to-end simulation."""
import math

import numpy as np
import pytest
from shapely.geometry import Polygon

from oad.config import load_design
from oad.control import PID, RateControllerConfig, SprayRateController, first_order_plant_step
from oad.coverage import latency_compensation, plan_coverage
from oad.deposition import DepositionGrid, pattern_from_design, uniform_pattern
from oad.simulate import SimConfig, simulate_mission
from oad.spray import NozzleSet, PumpModel, fit_pump_curve, flow_required_lpm


@pytest.fixture(scope="module")
def design():
    return load_design()


@pytest.fixture(scope="module")
def pump_fit(design):
    noz, pump = NozzleSet.from_design(design), PumpModel.from_design(design)
    lo, hi = design["spray"]["pump_pwm_off"], design["spray"]["pump_pwm_max"]
    pwms = np.linspace(lo, hi, 25)
    return fit_pump_curve(pwms, [pump.steady_flow((p - lo) / (hi - lo), noz) for p in pwms])


# --------------------------------------------------------------------- PID
def test_pid_proportional_only():
    p = PID(kp=2.0)
    assert p.update(10.0, 4.0, 0.1) == pytest.approx(12.0)


def test_pid_integrator_removes_steady_state_error():
    """A positional PI computes its output from the integrator it already has
    and updates it afterwards, so after n steps the output reflects n-1 steps of
    integration. 99 * 0.01 * 1.0 = 0.99, not 1.0 - a one-step lag that matters
    when you compare an implementation against a continuous-time derivation."""
    p = PID(kp=0.0, ki=1.0)
    out = 0.0
    for _ in range(100):
        out = p.update(1.0, 0.0, 0.01)
    assert out == pytest.approx(0.99, rel=1e-9)


def test_pid_output_is_clamped():
    p = PID(kp=100.0, out_min=-1, out_max=1)
    assert p.update(10, 0, 0.1) == 1.0
    assert p.update(-10, 0, 0.1) == -1.0


def _windup_run(tracking_tc):
    """Hold an impossible target for 2 s against a first-order plant, then ask
    for an achievable one and time the recovery."""
    p = PID(kp=1.0, ki=50.0, out_min=0, out_max=10, tracking_tc=tracking_tc)
    y, dt, tau = 0.0, 0.01, 0.3
    for _ in range(200):
        y += dt / (tau + dt) * (p.update(100.0, y, dt) - y)
    i_after_saturation = p.integrator
    settle = None
    for i in range(800):
        y += dt / (tau + dt) * (p.update(5.0, y, dt) - y)
        settle = i * dt if (abs(y - 5.0) / 5.0 <= 0.02 and settle is None) else (
            settle if abs(y - 5.0) / 5.0 <= 0.02 else None)
    return i_after_saturation, settle, y


@pytest.mark.parametrize("tracking_tc", [0.2, None])
def test_anti_windup_bounds_the_integrator_and_recovers(tracking_tc):
    """Both schemes must leave the integrator inside the usable output span and
    recover within ~1.5 s. (With an integrator clamp in place the two perform
    almost identically here; back-calculation earns its keep when the clamp is
    loose or the saturation is long - see firmware/spray_node tests.)"""
    i_sat, settle, y = _windup_run(tracking_tc)
    assert 0.0 <= i_sat <= 10.0 + 1e-6
    assert settle is not None and settle < 1.5
    assert y == pytest.approx(5.0, rel=0.02)


def test_derivative_acts_on_measurement_not_setpoint():
    """A setpoint step must not produce a derivative kick - the reason every
    serious implementation differentiates the measurement."""
    p = PID(kp=0.0, kd=1.0, tau_d=1e-6)
    p.update(0.0, 0.0, 0.01)
    kick = p.update(100.0, 0.0, 0.01)       # setpoint jumps, measurement does not
    assert kick == pytest.approx(0.0, abs=1e-9)


def test_first_order_step_reaches_63_percent_at_tau():
    y = first_order_plant_step(1.0, 0.35, 0.001, 350)
    assert y[-1] == pytest.approx(1 - math.exp(-1), abs=0.01)


# ------------------------------------------------- spray rate controller
def closed_loop_run(design, pump_fit, speed, n=600, dt=0.05, derate=1.0, flow_hz=None):
    sp = design["spray"]
    noz, pump = NozzleSet.from_design(design), PumpModel.from_design(design)
    lo, hi = sp["pump_pwm_off"], sp["pump_pwm_max"]
    ctl = SprayRateController(RateControllerConfig(
        target_rate_lpha=sp["target_rate_lpha"], swath_m=sp["swath_m"], pump_fit=pump_fit,
        pwm_off=lo, pwm_min=int(pump.deadband * (hi - lo) + lo), pwm_max=hi,
        max_flow_lpm=pump.max_flow(noz)))
    ctl.enable(True)
    flow = 0.0
    acc = 0.0
    k = 0
    for i in range(n):
        meas = flow
        if flow_hz is not None:
            acc += flow / 60.0 * dt
            k += 1
            if k * dt >= 1.0 / flow_hz:
                meas = acc / (k * dt) * 60.0
                acc, k = 0.0, 0
            else:
                meas = -1.0
        pwm = ctl.update(speed, meas, dt)
        q_ss = pump.steady_flow((pwm - lo) / (hi - lo), noz) * derate
        a = dt / (pump.time_constant_s + dt)
        flow += a * (q_ss - flow)
    return ctl, flow


def test_closed_loop_hits_the_target_flow(design, pump_fit):
    ctl, flow = closed_loop_run(design, pump_fit, design["spray"]["speed_mps"])
    target = flow_required_lpm(design["spray"]["target_rate_lpha"],
                               design["spray"]["swath_m"], design["spray"]["speed_mps"])
    assert flow == pytest.approx(target, rel=0.02)


def test_closed_loop_beats_open_loop_off_design(design, pump_fit):
    """At 2.5 m/s the open-loop law is >10 % out; the closed loop should be
    within a couple of per cent."""
    from oad.spray import design_acsprayer_params, open_loop_rate_error
    open_err = abs(open_loop_rate_error(design, design_acsprayer_params(design), [2.5])[0]["error_pct"])
    ctl, flow = closed_loop_run(design, pump_fit, 2.5)
    target = flow_required_lpm(design["spray"]["target_rate_lpha"], design["spray"]["swath_m"], 2.5)
    closed_err = abs(flow / target - 1) * 100
    assert closed_err < 3.0
    assert closed_err < open_err / 3


def _target(design, speed):
    sp = design["spray"]
    return flow_required_lpm(sp["target_rate_lpha"], sp["swath_m"], speed)


def test_closed_loop_rejects_a_slightly_weak_pump(design, pump_fit):
    """A pump 5 % down on its curve - the whole margin this design has - must
    still be driven to the target flow by the integrator."""
    speed = design["spray"]["speed_mps"]
    ctl, flow = closed_loop_run(design, pump_fit, speed, n=1200, derate=0.95)
    assert flow == pytest.approx(_target(design, speed), rel=0.03)


def test_a_badly_weak_pump_saturates_instead_of_winding_up(design, pump_fit):
    """At 15 % down the pump cannot reach the target: there is no headroom to
    find. The loop must then sit at full command without winding up, so that
    flow comes back the moment the pump does - and the rate error is the
    operator's problem to see, not something the controller can hide."""
    speed = design["spray"]["speed_mps"]
    ctl, flow = closed_loop_run(design, pump_fit, speed, n=1200, derate=0.85)
    assert flow < _target(design, speed)
    assert ctl.pwm == pytest.approx(design["spray"]["pump_pwm_max"], abs=1)


def test_closed_loop_works_with_a_2hz_sensor(design, pump_fit):
    speed = design["spray"]["speed_mps"]
    ctl, flow = closed_loop_run(design, pump_fit, speed, n=1200, flow_hz=2.0)
    assert flow == pytest.approx(_target(design, speed), rel=0.05)


def test_controller_is_off_below_minimum_speed(design, pump_fit):
    ctl, flow = closed_loop_run(design, pump_fit, 0.5, n=40)
    assert ctl.pwm == design["spray"]["pump_pwm_off"]
    assert flow == pytest.approx(0.0, abs=1e-6)


def test_dead_sensor_falls_back_to_feedforward(design, pump_fit):
    """Same contract as firmware/spray_node: no feedback -> feedforward only,
    never a full-error proportional kick."""
    sp = design["spray"]
    noz, pump = NozzleSet.from_design(design), PumpModel.from_design(design)
    lo, hi = sp["pump_pwm_off"], sp["pump_pwm_max"]
    ctl = SprayRateController(RateControllerConfig(
        target_rate_lpha=20, swath_m=3, pump_fit=pump_fit, pwm_off=lo,
        pwm_min=int(pump.deadband * (hi - lo) + lo), pwm_max=hi,
        max_flow_lpm=pump.max_flow(noz)))
    ctl.enable(True)
    flow = 0.0
    for _ in range(200):
        pwm = ctl.update(4.0, -1.0, 0.05)       # never a reading
        q_ss = pump.steady_flow((pwm - lo) / (hi - lo), noz)
        flow += 0.05 / (pump.time_constant_s + 0.05) * (q_ss - flow)
    assert "no_flow" in ctl.faults
    assert flow == pytest.approx(flow_required_lpm(20, 3, 4.0), rel=0.08)


# ------------------------------------------------------------- deposition
def test_deposit_conserves_volume():
    g = DepositionGrid(-10, -10, 10, 10, 0.25)
    offs, w = uniform_pattern(2.0, 21)
    g.deposit(0.0, 0.0, 0.0, 0.5, offs, w, travel_m=0.2)
    assert g.litres.sum() == pytest.approx(0.5, rel=1e-9)


def test_deposit_outside_the_grid_is_not_silently_counted():
    g = DepositionGrid(0, 0, 2, 2, 0.5)
    offs, w = uniform_pattern(1.0, 11)
    g.deposit(100.0, 100.0, 0.0, 1.0, offs, w)
    assert g.litres.sum() == 0.0


def test_rate_conversion():
    g = DepositionGrid(0, 0, 10, 10, 1.0)        # 1 m^2 cells = 1e-4 ha
    g.litres[0, 0] = 1e-4 * 20                   # 20 L/ha in that cell
    assert g.rate_lpha[0, 0] == pytest.approx(20.0)


def test_straight_pass_gives_the_expected_rate():
    """Fly 100 m at 4 m/s spraying 1.44 L/min with a 3 m top-hat pattern:
    the strip under the boom must read 20 L/ha."""
    g = DepositionGrid(-10, -10, 110, 10, 0.25)
    offs, w = uniform_pattern(3.0, 61)
    dt, v, q = 0.05, 4.0, 1.44
    x = 0.0
    while x < 100:
        g.deposit(x, 0.0, 0.0, q / 60 * dt, offs, w, travel_m=v * dt)
        x += v * dt
    # sample the middle of the sprayed strip, away from the ends
    j = slice(int((-1.0 - g.ymin) / g.cell_m), int((1.0 - g.ymin) / g.cell_m))
    i = slice(int((30 - g.xmin) / g.cell_m), int((70 - g.xmin) / g.cell_m))
    assert g.rate_lpha[j, i].mean() == pytest.approx(20.0, rel=0.05)


def test_metrics_on_a_perfect_application():
    g = DepositionGrid(0, 0, 10, 10, 0.5)
    g.litres[:] = 20.0 * g.cell_area_ha
    mask = np.ones_like(g.litres, bool)
    m = g.metrics(mask, 20.0)
    assert m["mean_rate_lpha"] == pytest.approx(20.0)
    assert m["cv_pct"] == pytest.approx(0.0, abs=1e-9)
    assert m["coverage_fraction"] == 1.0
    assert m["off_target_fraction"] == 0.0


def test_metrics_detect_a_gap():
    g = DepositionGrid(0, 0, 10, 10, 0.5)
    g.litres[:] = 20.0 * g.cell_area_ha
    g.litres[:, :5] = 0.0
    m = g.metrics(np.ones_like(g.litres, bool), 20.0)
    assert m["gap_fraction"] == pytest.approx(0.25, abs=0.01)
    assert m["cv_pct"] > 50


# ---------------------------------------------------------------- mission
@pytest.fixture(scope="module")
def small_plan(design):
    f = Polygon([(0, 0), (40, 0), (40, 24), (0, 24)])
    plan = plan_coverage(f, design["spray"]["swath_m"], 0.0, edge_buffer_m=1.0, run_in_m=3.0)
    return latency_compensation(plan, design["spray"]["speed_mps"], 0.4, max_shift_m=1.0)


def test_simulation_runs_and_conserves_volume(design, small_plan, pump_fit):
    r = simulate_mission(design, small_plan, SimConfig(controller="closed_loop"), pump_fit=pump_fit)
    s = r.summary()
    used = design["spray"]["tank_volume_l"] - s["tank_remaining_l"]
    assert s["applied_l"] == pytest.approx(used, rel=0.02)
    assert r.grid.litres.sum() == pytest.approx(used, rel=0.05)


def test_simulation_applies_close_to_the_target_rate(design, small_plan, pump_fit):
    r = simulate_mission(design, small_plan, SimConfig(controller="closed_loop"), pump_fit=pump_fit)
    m = r.grid.metrics(r.grid.mask_for_polygon(small_plan.spray_poly),
                       design["spray"]["target_rate_lpha"])
    assert abs(m["mean_rate_error_pct"]) < 10
    assert m["coverage_fraction"] > 0.9


def test_closed_loop_applies_closer_to_target_than_open_loop(design, small_plan, pump_fit):
    out = {}
    for c in ("acsprayer", "closed_loop"):
        r = simulate_mission(design, small_plan, SimConfig(controller=c), pump_fit=pump_fit)
        m = r.grid.metrics(r.grid.mask_for_polygon(small_plan.spray_poly),
                           design["spray"]["target_rate_lpha"])
        out[c] = abs(m["mean_rate_error_pct"])
    assert out["closed_loop"] <= out["acsprayer"] + 1.0


def test_deposition_is_independent_of_grid_resolution(design, small_plan, pump_fit):
    """Refining the grid must not change the answer.

    It used to. Each sample of the across-track pattern was dropped whole into
    whichever cell its centre fell in, so the result depended on where the grid
    lines happened to sit: halving the cell size took the modelled variation
    from 17 % to 33 %, and none of it was real. A cell holds the *average* rate
    over its area, so a sample now spreads over one cell width, and the sample
    spacing follows the cell size. Both are needed; either alone still drifts.
    """
    out = {}
    for cell in (0.25, 0.125):
        r = simulate_mission(design, small_plan, SimConfig(grid_cell_m=cell), pump_fit=pump_fit)
        out[cell] = r.grid.metrics(r.grid.mask_for_polygon(small_plan.spray_poly),
                                   design["spray"]["target_rate_lpha"])
    assert out[0.25]["cv_pct"] == pytest.approx(out[0.125]["cv_pct"], abs=1.5)
    assert out[0.25]["mean_rate_lpha"] == pytest.approx(out[0.125]["mean_rate_lpha"], rel=0.02)


def test_interior_deposit_agrees_with_the_pattern_model(design, small_plan, pump_fit):
    """Away from the field edge, the map must reproduce the across-track model.

    The two are independent: one tiles a single-pass profile at the lane
    spacing, the other flies the plan and accumulates litres on a grid. Inside
    the field they agree. Over the whole sprayed polygon the figure is far
    worse, and that part is real: the spray boundary is inset from the field
    boundary, so the outer couple of metres get a single pass instead of two.
    """
    from oad.spray import lateral_pattern, overlapped_cv
    r = simulate_mission(design, small_plan, SimConfig(), pump_fit=pump_fit)
    interior = r.grid.mask_for_polygon(small_plan.spray_poly.buffer(-2.0))
    whole = r.grid.mask_for_polygon(small_plan.spray_poly)
    x, prof = lateral_pattern(design)
    expected = overlapped_cv(x, prof, design["spray"]["swath_m"]) * 100
    assert r.grid.metrics(interior, 20.0)["cv_pct"] == pytest.approx(expected, abs=2.0)
    assert r.grid.metrics(whole, 20.0)["cv_pct"] > expected + 4


def test_a_sample_lands_as_a_cell_sized_box(design):
    """One pulse, deposited between two cells, splits between them."""
    g = DepositionGrid(0, 0, 4, 4, 1.0)
    offs, w = np.array([0.0]), np.array([1.0])
    g.deposit(2.5, 2.0, 0.0, 1.0, offs, w)        # on a cell boundary in y
    assert g.litres.sum() == pytest.approx(1.0)
    assert g.litres[1, 2] == pytest.approx(0.5)
    assert g.litres[2, 2] == pytest.approx(0.5)
    g = DepositionGrid(0, 0, 4, 4, 1.0)
    g.deposit(2.5, 2.5, 0.0, 1.0, offs, w)        # dead centre of one cell
    assert g.litres[2, 2] == pytest.approx(1.0)


def test_simulation_is_deterministic(design, small_plan, pump_fit):
    a = simulate_mission(design, small_plan, SimConfig(seed=7), pump_fit=pump_fit)
    b = simulate_mission(design, small_plan, SimConfig(seed=7), pump_fit=pump_fit)
    assert np.allclose(a.x, b.x) and np.allclose(a.flow_true, b.flow_true)


def test_empty_tank_stops_the_spray(design, small_plan, pump_fit):
    r = simulate_mission(design, small_plan, SimConfig(tank_l=0.3), pump_fit=pump_fit)
    assert r.tank_l[-1] == pytest.approx(0.0, abs=1e-6)
    assert r.flow_true[-1] == pytest.approx(0.0, abs=1e-3)
    assert r.summary()["applied_l"] == pytest.approx(0.3, rel=0.05)


def test_wind_degrades_tracking_but_not_volume(design, small_plan, pump_fit):
    calm = simulate_mission(design, small_plan, SimConfig(), pump_fit=pump_fit)
    windy = simulate_mission(design, small_plan, SimConfig(wind_mps=(4.0, 0.0)), pump_fit=pump_fit)
    assert windy.summary()["applied_l"] == pytest.approx(calm.summary()["applied_l"], rel=0.15)
    assert windy.grid.litres.sum() > 0
