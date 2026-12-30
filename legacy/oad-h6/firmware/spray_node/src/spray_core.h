/*
 * spray_core.h - portable closed-loop spray-rate controller.
 *
 * Part of the Open Agri Drone project.  Copyright (C) 2026.
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 * NO hardware dependencies: no Arduino, no HAL, no dynamic memory, no floats
 * larger than the platform's double.  Feed it ground speed and measured flow,
 * get back a pump command.  That is deliberate:
 *
 *   - the same code runs on an ESP32/AVR spray node, on a Raspberry Pi
 *     companion, inside a ROS 2 node, or on a ground robot's motor board;
 *   - it compiles and runs on a laptop, so the controller is unit-tested
 *     natively (test/test_spray_core.cpp) and cross-checked against the Python
 *     reference implementation in oad/control.py (tests/test_cross_impl.py);
 *   - there is exactly ONE definition of the control law in the project, and
 *     three places that use it: the offline simulator, the ArduPilot Lua
 *     applet and this firmware.
 *
 * Control law
 *   Q* [L/min] = rate [L/ha] * swath [m] * v [m/s] * 60 / 10000
 *   Qref      <- Qref + dt/(tau+dt) (Q* - Qref)      (reference model)
 *   u_raw      = ff(Q*) + Kp (Qref - Q) + I
 *   u          = clamp(u_raw, pwm_min, pwm_max)
 *   I         += (Ki (Qref - Q) + (u - u_raw)/Tt) dt      <- back-calculation
 *
 * The reference model stops the integrator from reacting to the pump's own
 * transport lag after a speed change: the feedforward handles transients, the
 * integrator handles steady-state error.
 *
 * The (u - u_raw)/Tt term is anti-windup by back-calculation: while the output
 * is on a limit it bleeds the integrator down at a rate proportional to how far
 * the demand exceeds what the hardware can do, so the loop leaves saturation
 * the instant the plant can follow again instead of first unwinding a large
 * stored error into the crop. Tt = 0.2 s.
 *
 * Units: SI except flow, which is litres per minute throughout (the unit every
 * nozzle catalogue and flow meter uses).
 */
#ifndef OAD_SPRAY_CORE_H
#define OAD_SPRAY_CORE_H

#include <stdint.h>

namespace oad {

/* Pump curve fitted on the bench: Q = a d + b d^2, d = pwm - pwm0 (d > 0). */
struct PumpCurve {
    float pwm0 = 1120.0f;
    float a = 0.0015f;
    float b = 0.0f;

    float flow(float pwm) const;        /* L/min for a PWM */
    float pwm_for_flow(float q) const;  /* inverse, clamped at pwm0 */
};

struct SprayConfig {
    float target_rate_lpha = 20.0f;
    float swath_m = 3.0f;
    PumpCurve curve;
    float kp = 120.0f;                  /* PWM per (L/min)        */
    float ki = 120.0f;                  /* PWM per (L/min . s)    */
    float tracking_tc_s = 0.2f;         /* back-calculation anti-windup */
    float ref_tau_s = 0.35f;            /* reference model = pump+hose lag */
    float pwm_off = 1000.0f;
    float pwm_min = 1120.0f;
    float pwm_max = 2000.0f;
    float speed_min_mps = 1.0f;
    float max_flow_lpm = 1.9f;          /* hardware ceiling       */
    float flow_timeout_s = 1.5f;        /* sensor watchdog        */
    float tank_l = 5.0f;                /* usable volume          */
};

enum SprayFault : uint8_t {
    SPRAY_FAULT_NONE       = 0,
    SPRAY_FAULT_NO_FLOW    = 1 << 0,   /* commanded, but no pulses       */
    SPRAY_FAULT_TANK_EMPTY = 1 << 1,   /* delivered >= tank_l            */
    SPRAY_FAULT_SATURATED  = 1 << 2,   /* output on a limit > 2 s        */
    SPRAY_FAULT_OVER_RATE  = 1 << 3,   /* |applied - target| > 20 %      */
};

class SprayController {
public:
    explicit SprayController(const SprayConfig &cfg) : cfg_(cfg) {}

    void set_config(const SprayConfig &cfg) { cfg_ = cfg; }
    const SprayConfig &config() const { return cfg_; }

    /* Arm/disarm the loop (mission section control, operator switch, ...). */
    void enable(bool on);
    bool enabled() const { return enabled_; }

    /*
     * One control step.
     *   speed_mps   ground speed
     *   flow_lpm    measured flow; pass a NEGATIVE value when the sensor has
     *               produced no new reading this step. The controller then
     *               holds the last measurement for the proportional term and
     *               skips integration (a zero-order hold), which is what lets a
     *               20 Hz control loop run on a 2 Hz flow sensor. If nothing
     *               fresh arrives for flow_timeout_s the loop declares
     *               SPRAY_FAULT_NO_FLOW and falls back to feedforward only.
     *   dt_s        time since the previous call
     * Returns the pump command in PWM microseconds.
     */
    float update(float speed_mps, float flow_lpm, float dt_s);

    /* Convenience for pulse-counting sensors: converts pulses to L/min. */
    static float flow_from_pulses(uint32_t pulses, float dt_s, float k_pulses_per_litre);

    float pwm() const { return pwm_; }
    float flow_target_lpm() const { return q_target_; }
    float applied_l() const { return applied_l_; }
    float sprayed_ha() const { return sprayed_ha_; }
    float applied_rate_lpha() const {
        return sprayed_ha_ > 1e-9f ? applied_l_ / sprayed_ha_ : 0.0f;
    }
    uint8_t faults() const { return faults_; }
    void clear_totals();

private:
    SprayConfig cfg_;
    bool enabled_ = false;
    float pwm_ = 1000.0f;
    float q_target_ = 0.0f;
    float q_ref_ = 0.0f;
    float integrator_ = 0.0f;
    float applied_l_ = 0.0f;
    float sprayed_ha_ = 0.0f;
    float last_flow_ = 0.0f;
    bool have_reading_ = false;
    float no_flow_s_ = 0.0f;
    float stale_s_ = 0.0f;
    float saturated_s_ = 0.0f;
    uint8_t faults_ = SPRAY_FAULT_NONE;
};

}  // namespace oad

#endif  /* OAD_SPRAY_CORE_H */
