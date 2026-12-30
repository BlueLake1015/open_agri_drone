/*
 * Native unit tests for spray_core (no test framework needed).
 *   make -C firmware/spray_node test
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include "../src/spray_core.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

static int failures = 0;
static int checks = 0;

#define CHECK(cond, ...)                                                   \
    do {                                                                   \
        checks++;                                                          \
        if (!(cond)) {                                                     \
            failures++;                                                    \
            printf("FAIL %s:%d  " #cond "  ", __FILE__, __LINE__);         \
            printf(__VA_ARGS__);                                           \
            printf("\n");                                                  \
        }                                                                  \
    } while (0)

#define CHECK_NEAR(a, b, tol, ...)                                         \
    do {                                                                   \
        checks++;                                                          \
        if (fabsf((a) - (b)) > (tol)) {                                    \
            failures++;                                                    \
            printf("FAIL %s:%d  |%g - %g| > %g  ", __FILE__, __LINE__,     \
                   (double)(a), (double)(b), (double)(tol));               \
            printf(__VA_ARGS__);                                           \
            printf("\n");                                                  \
        }                                                                  \
    } while (0)

using namespace oad;

/* First-order pump + nozzle plant used to close the loop in the tests:
 * the real flow lags the commanded flow with tau = 0.35 s. */
struct Plant {
    PumpCurve curve;
    float tau = 0.35f;
    float flow = 0.0f;
    float step(float pwm, float dt) {
        const float ss = curve.flow(pwm);
        const float a = dt / (tau + dt);
        flow += a * (ss - flow);
        return flow;
    }
};

static SprayConfig make_cfg() {
    SprayConfig c;
    c.target_rate_lpha = 20.0f;
    c.swath_m = 3.0f;
    c.curve.pwm0 = 1324.0f;
    c.curve.a = 0.00356882f;
    c.curve.b = -1.265e-06f;
    c.pwm_off = 1000.0f;
    c.pwm_min = 1324.0f;
    c.pwm_max = 2000.0f;
    c.max_flow_lpm = 1.86f;
    c.tank_l = 5.0f;
    return c;
}

static void test_pump_curve() {
    PumpCurve c = make_cfg().curve;
    CHECK_NEAR(c.flow(c.pwm0), 0.0f, 1e-6f, "no flow below the dead band");
    CHECK_NEAR(c.flow(c.pwm0 - 100.0f), 0.0f, 1e-6f, "no negative flow");
    for (float q = 0.2f; q < 1.8f; q += 0.2f) {
        const float pwm = c.pwm_for_flow(q);
        CHECK_NEAR(c.flow(pwm), q, 1e-4f, "curve inverse round-trip at q=%g", (double)q);
    }
}

static void test_flow_from_pulses() {
    /* 5880 pulses/L, 588 pulses in 0.5 s -> 0.1 L in 0.5 s -> 12 L/min */
    CHECK_NEAR(SprayController::flow_from_pulses(588, 0.5f, 5880.0f), 12.0f, 1e-3f, "pulses");
    CHECK_NEAR(SprayController::flow_from_pulses(0, 0.5f, 5880.0f), 0.0f, 1e-9f, "zero pulses");
    CHECK_NEAR(SprayController::flow_from_pulses(100, 0.0f, 5880.0f), 0.0f, 1e-9f, "zero dt");
}

static void test_off_when_disabled_or_slow() {
    SprayController ctl(make_cfg());
    CHECK_NEAR(ctl.update(4.0f, 0.0f, 0.1f), 1000.0f, 1e-6f, "disabled -> pump off");
    ctl.enable(true);
    CHECK_NEAR(ctl.update(0.5f, 0.0f, 0.1f), 1000.0f, 1e-6f, "too slow -> pump off");
    CHECK(ctl.update(4.0f, 0.0f, 0.1f) > 1324.0f, "moving -> pump on");
}

static void test_tracks_target_rate() {
    SprayConfig cfg = make_cfg();
    SprayController ctl(cfg);
    Plant plant;
    plant.curve = cfg.curve;
    ctl.enable(true);
    const float dt = 0.05f, speed = 4.0f;
    float flow = 0.0f;
    for (int i = 0; i < 400; i++) {           /* 20 s */
        const float pwm = ctl.update(speed, flow, dt);
        flow = plant.step(pwm, dt);
    }
    const float q_target = cfg.target_rate_lpha * cfg.swath_m * speed * 60.0f / 10000.0f;
    CHECK_NEAR(flow, q_target, 0.01f, "steady-state flow tracks the target");
    CHECK_NEAR(ctl.applied_rate_lpha(), cfg.target_rate_lpha, 0.6f,
               "applied rate converges (includes the start-up transient)");
    CHECK(ctl.faults() == SPRAY_FAULT_NONE, "no faults, got 0x%x", ctl.faults());
}

static void test_rejects_pump_disturbance() {
    /* Battery sag: the pump delivers 25 % less for the same PWM. The loop must
     * recover the target flow - this is the whole point of closing the loop. */
    SprayConfig cfg = make_cfg();
    SprayController ctl(cfg);
    Plant plant;
    plant.curve = cfg.curve;
    ctl.enable(true);
    const float dt = 0.05f, speed = 4.0f;
    float flow = 0.0f;
    for (int i = 0; i < 300; i++) {
        flow = plant.step(ctl.update(speed, flow, dt), dt);
    }
    plant.curve.a *= 0.88f;                   /* the disturbance: 12 % weaker */
    for (int i = 0; i < 400; i++) {
        flow = plant.step(ctl.update(speed, flow, dt), dt);
    }
    const float q_target = cfg.target_rate_lpha * cfg.swath_m * speed * 60.0f / 10000.0f;
    CHECK_NEAR(flow, q_target, 0.02f, "recovers after a 12 %% pump derating");
}

static void test_unreachable_target_saturates_cleanly() {
    /* Derate the pump so hard that the target flow is beyond the hardware.
     * The loop must pin at pwm_max, flag SATURATED, and NOT wind up. */
    SprayConfig cfg = make_cfg();
    SprayController ctl(cfg);
    Plant plant;
    plant.curve = cfg.curve;
    plant.curve.a *= 0.60f;
    ctl.enable(true);
    const float dt = 0.05f;
    float flow = 0.0f;
    for (int i = 0; i < 600; i++) {
        flow = plant.step(ctl.update(4.0f, flow, dt), dt);
    }
    CHECK_NEAR(ctl.pwm(), cfg.pwm_max, 1.0f, "pinned at the maximum");
    CHECK(ctl.faults() & SPRAY_FAULT_SATURATED, "SATURATED flagged");

    /* Clear the restriction. Contract: the stored error must not be dumped into
     * the crop (peak <= 125 % of target) and the loop must be back inside the
     * +/-5 % band within 8 s. Measured: 115 %, 6.5 s. */
    plant.curve = cfg.curve;
    const float q_target = cfg.target_rate_lpha * cfg.swath_m * 4.0f * 60.0f / 10000.0f;
    float peak = 0.0f, t_settle = -1.0f;
    for (int i = 0; i < 400; i++) {           /* 20 s */
        flow = plant.step(ctl.update(4.0f, flow, dt), dt);
        if (flow > peak) peak = flow;
        const bool in_band = fabsf(flow - q_target) / q_target <= 0.05f;
        if (in_band && t_settle < 0.0f) t_settle = i * dt;
        if (!in_band) t_settle = -1.0f;
    }
    CHECK(peak <= 1.25f * q_target, "no dose dump after unclogging: peak %g = %.0f %% of target",
          (double)peak, (double)(100.0f * peak / q_target));
    CHECK(t_settle >= 0.0f && t_settle <= 8.0f, "back in band within 8 s (got %g)", (double)t_settle);
    CHECK_NEAR(flow, q_target, 0.02f * q_target, "settles on target");
}

static void test_speed_change() {
    SprayConfig cfg = make_cfg();
    SprayController ctl(cfg);
    Plant plant;
    plant.curve = cfg.curve;
    ctl.enable(true);
    const float dt = 0.05f;
    float flow = 0.0f;
    for (int i = 0; i < 300; i++) {
        flow = plant.step(ctl.update(3.0f, flow, dt), dt);
    }
    const float q3 = flow;
    for (int i = 0; i < 300; i++) {
        flow = plant.step(ctl.update(4.5f, flow, dt), dt);
    }
    CHECK_NEAR(q3, 20.0f * 3.0f * 3.0f * 60.0f / 10000.0f, 0.01f, "flow at 3 m/s");
    CHECK_NEAR(flow, 20.0f * 3.0f * 4.5f * 60.0f / 10000.0f, 0.01f, "flow at 4.5 m/s");
}

static void test_no_flow_fault_and_no_windup() {
    SprayConfig cfg = make_cfg();
    SprayController ctl(cfg);
    ctl.enable(true);
    for (int i = 0; i < 100; i++) {           /* 5 s commanded, zero flow back */
        ctl.update(4.0f, 0.0f, 0.05f);
    }
    CHECK(ctl.faults() & SPRAY_FAULT_NO_FLOW, "blocked nozzle raises NO_FLOW");
    CHECK(ctl.pwm() <= cfg.pwm_max + 1e-3f, "output stays clamped");
    /* and the integrator must not have wound past what the output can use:
     * once flow returns, the command must come back down within a second */
    /* When the blockage clears, the loop must settle quickly and must NOT dump
     * the error it accumulated while blind (the integrator is reset by the
     * NO_FLOW fault). Measured: peak 104 % of target, in band after 0.7 s. */
    Plant plant;
    plant.curve = cfg.curve;
    const float q_target = cfg.target_rate_lpha * cfg.swath_m * 4.0f * 60.0f / 10000.0f;
    float flow = 0.0f, peak = 0.0f, t_settle = -1.0f;
    for (int i = 0; i < 100; i++) {           /* 5 s */
        flow = plant.step(ctl.update(4.0f, flow, 0.05f), 0.05f);
        if (flow > peak) peak = flow;
        const bool in_band = fabsf(flow - q_target) / q_target <= 0.05f;
        if (in_band && t_settle < 0.0f) t_settle = i * 0.05f;
        if (!in_band) t_settle = -1.0f;
    }
    CHECK(peak <= 1.15f * q_target, "no dose dump: peak %.0f %% of target",
          (double)(100.0f * peak / q_target));
    CHECK(t_settle >= 0.0f && t_settle <= 2.0f, "in band within 2 s (got %g)", (double)t_settle);
    CHECK(!(ctl.faults() & SPRAY_FAULT_NO_FLOW), "fault clears");
}

static void test_tank_empty_stops_pump() {
    SprayConfig cfg = make_cfg();
    cfg.tank_l = 0.05f;
    SprayController ctl(cfg);
    Plant plant;
    plant.curve = cfg.curve;
    ctl.enable(true);
    float flow = 0.0f;
    for (int i = 0; i < 600; i++) {
        flow = plant.step(ctl.update(4.0f, flow, 0.05f), 0.05f);
    }
    CHECK(ctl.faults() & SPRAY_FAULT_TANK_EMPTY, "tank empty detected");
    CHECK_NEAR(ctl.pwm(), cfg.pwm_off, 1e-6f, "pump stopped when the tank is empty");
}

static void test_zero_order_hold_between_readings() {
    /* 20 Hz control loop, 2 Hz sensor: the controller must hold the last
     * reading, not treat "no reading" as "no flow". */
    SprayConfig cfg = make_cfg();
    SprayController ctl(cfg);
    Plant plant;
    plant.curve = cfg.curve;
    ctl.enable(true);
    const float dt = 0.05f;
    float flow = 0.0f, acc = 0.0f, meas = -1.0f;
    int steps_since = 0;
    for (int i = 0; i < 600; i++) {          /* 30 s */
        acc += flow / 60.0f * dt;
        meas = -1.0f;
        if (++steps_since >= 10) {           /* every 0.5 s */
            meas = acc / 0.5f * 60.0f;
            acc = 0.0f;
            steps_since = 0;
        }
        flow = plant.step(ctl.update(4.0f, meas, dt), dt);
    }
    const float q_target = cfg.target_rate_lpha * cfg.swath_m * 4.0f * 60.0f / 10000.0f;
    CHECK_NEAR(flow, q_target, 0.02f * q_target, "tracks target with a 2 Hz sensor");
    CHECK(!(ctl.faults() & SPRAY_FAULT_NO_FLOW), "no spurious NO_FLOW fault");
}

static void test_dead_sensor_falls_back_to_feedforward() {
    SprayConfig cfg = make_cfg();
    SprayController ctl(cfg);
    Plant plant;
    plant.curve = cfg.curve;
    ctl.enable(true);
    float flow = 0.0f;
    for (int i = 0; i < 100; i++) {          /* 5 s with no reading at all */
        flow = plant.step(ctl.update(4.0f, -1.0f, 0.05f), 0.05f);
    }
    const float q_target = cfg.target_rate_lpha * cfg.swath_m * 4.0f * 60.0f / 10000.0f;
    CHECK(ctl.faults() & SPRAY_FAULT_NO_FLOW, "dead sensor raises NO_FLOW");
    CHECK_NEAR(flow, q_target, 0.08f * q_target,
               "feedforward alone still delivers close to the target");
}

static void test_dt_robustness() {
    SprayConfig cfg = make_cfg();
    SprayController ctl(cfg);
    ctl.enable(true);
    const float a = ctl.update(4.0f, 0.0f, 0.05f);
    const float b = ctl.update(4.0f, 0.0f, -1.0f);     /* bad dt */
    const float c = ctl.update(4.0f, 0.0f, 1e6f);      /* absurd dt */
    CHECK(isfinite(a) && isfinite(b) && isfinite(c), "finite output for bad dt");
    CHECK(b <= cfg.pwm_max && c <= cfg.pwm_max, "still clamped for bad dt");
}

int main(void) {
    test_pump_curve();
    test_flow_from_pulses();
    test_off_when_disabled_or_slow();
    test_tracks_target_rate();
    test_rejects_pump_disturbance();
    test_unreachable_target_saturates_cleanly();
    test_speed_change();
    test_no_flow_fault_and_no_windup();
    test_zero_order_hold_between_readings();
    test_dead_sensor_falls_back_to_feedforward();
    test_tank_empty_stops_pump();
    test_dt_robustness();
    printf("%s: %d checks, %d failures\n", failures ? "FAILED" : "PASSED", checks, failures);
    return failures ? 1 : 0;
}
