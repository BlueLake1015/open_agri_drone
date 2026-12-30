/*
 * spray_core.cpp - see spray_core.h
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include "spray_core.h"

#include <math.h>

namespace oad {

static inline float clampf(float v, float lo, float hi) {
    return v < lo ? lo : (v > hi ? hi : v);
}

float PumpCurve::flow(float pwm) const {
    const float d = pwm - pwm0;
    if (d <= 0.0f) {
        return 0.0f;
    }
    return a * d + b * d * d;
}

float PumpCurve::pwm_for_flow(float q) const {
    if (q <= 0.0f) {
        return pwm0;
    }
    if (fabsf(b) < 1e-12f) {
        return pwm0 + q / a;
    }
    /* solve b d^2 + a d - q = 0 for the positive root */
    const float disc = a * a + 4.0f * b * q;
    if (disc < 0.0f) {
        /* beyond the curve's turning point: the pump cannot reach this flow */
        return pwm0 + (-a) / (2.0f * b);
    }
    return pwm0 + (-a + sqrtf(disc)) / (2.0f * b);
}

void SprayController::enable(bool on) {
    if (on == enabled_) {
        return;
    }
    enabled_ = on;
    integrator_ = 0.0f;
    q_ref_ = 0.0f;
    no_flow_s_ = 0.0f;
    saturated_s_ = 0.0f;
    if (!on) {
        pwm_ = cfg_.pwm_off;
        q_target_ = 0.0f;
    }
}

void SprayController::clear_totals() {
    applied_l_ = 0.0f;
    sprayed_ha_ = 0.0f;
    faults_ = SPRAY_FAULT_NONE;
}

float SprayController::flow_from_pulses(uint32_t pulses, float dt_s, float k_pulses_per_litre) {
    if (dt_s <= 0.0f || k_pulses_per_litre <= 0.0f) {
        return 0.0f;
    }
    return (float)pulses / k_pulses_per_litre / dt_s * 60.0f;
}

float SprayController::update(float speed_mps, float flow_lpm, float dt_s) {
    const bool have_flow = flow_lpm >= 0.0f;
    if (have_flow) {
        last_flow_ = flow_lpm;
        have_reading_ = true;
        stale_s_ = 0.0f;
    }
    const float q = last_flow_;      /* zero-order hold between readings */

    if (dt_s <= 0.0f || dt_s > 1.0f) {
        dt_s = 0.1f;   /* a scheduling hiccup must not blow up the integrator */
    }

    if (applied_l_ >= cfg_.tank_l) {
        faults_ |= SPRAY_FAULT_TANK_EMPTY;
    }

    const bool run = enabled_ && speed_mps >= cfg_.speed_min_mps &&
                     !(faults_ & SPRAY_FAULT_TANK_EMPTY);
    if (!run) {
        integrator_ = 0.0f;
        q_target_ = 0.0f;
        q_ref_ = 0.0f;
        no_flow_s_ = 0.0f;
        stale_s_ = 0.0f;
        last_flow_ = 0.0f;
        have_reading_ = false;
        saturated_s_ = 0.0f;
        faults_ &= (uint8_t)~(SPRAY_FAULT_NO_FLOW | SPRAY_FAULT_SATURATED);
        pwm_ = cfg_.pwm_off;
        return pwm_;
    }

    /* --- target --------------------------------------------------------- */
    float q_target = cfg_.target_rate_lpha * cfg_.swath_m * speed_mps * 60.0f / 10000.0f;
    if (q_target > cfg_.max_flow_lpm) {
        q_target = cfg_.max_flow_lpm;
    }
    q_target_ = q_target;

    /* --- reference model ------------------------------------------------ */
    if (cfg_.ref_tau_s > 0.0f) {
        const float ar = dt_s / (cfg_.ref_tau_s + dt_s);
        q_ref_ += ar * (q_target - q_ref_);
    } else {
        q_ref_ = q_target;
    }

    /* --- feedforward ---------------------------------------------------- */
    const float ff = clampf(cfg_.curve.pwm_for_flow(q_target), cfg_.pwm_min, cfg_.pwm_max);

    if (!have_flow) {
        stale_s_ += dt_s;
    }
    /* With no feedback there is nothing to correct: run pure feedforward rather
     * than acting on a stale or absent measurement. This covers both "the
     * sensor has not spoken yet" (first moments after the pump starts, while the
     * line is still filling) and "the sensor has died". */
    const bool sensor_ok = have_reading_ && stale_s_ < cfg_.flow_timeout_s;

    /* --- PI correction with back-calculation anti-windup ---------------- */
    const float err = sensor_ok ? (q_ref_ - q) : 0.0f;
    const float raw = ff + cfg_.kp * err + integrator_;
    pwm_ = clampf(raw, cfg_.pwm_min, cfg_.pwm_max);
    if (have_flow && sensor_ok) {
        const float tt = cfg_.tracking_tc_s > 1e-3f ? cfg_.tracking_tc_s : 1e-3f;
        integrator_ += (cfg_.ki * err + (pwm_ - raw) / tt) * dt_s;
        /* belt and braces: the integrator alone may never drive the output
         * outside the achievable band */
        integrator_ = clampf(integrator_, cfg_.pwm_min - ff, cfg_.pwm_max - ff);
    }

    /* --- totals and faults ---------------------------------------------- */
    applied_l_ += q / 60.0f * dt_s;
    sprayed_ha_ += speed_mps * cfg_.swath_m * dt_s / 10000.0f;

    if (!sensor_ok && stale_s_ >= cfg_.flow_timeout_s) {
        faults_ |= SPRAY_FAULT_NO_FLOW;
        integrator_ = 0.0f;
    }
    if (q <= 1e-3f && pwm_ > cfg_.pwm_min + 1.0f) {
        no_flow_s_ += dt_s;
        if (no_flow_s_ >= cfg_.flow_timeout_s) {
            faults_ |= SPRAY_FAULT_NO_FLOW;
            /* A blocked nozzle, an empty line or a dead sensor all look like
             * this. Integrating against an error the pump cannot fix only
             * stores energy that is dumped into the crop the moment flow
             * returns, so drop back to pure feedforward until it does. */
            integrator_ = 0.0f;
        }
    } else {
        no_flow_s_ = 0.0f;
        faults_ &= (uint8_t)~SPRAY_FAULT_NO_FLOW;
    }

    if (pwm_ <= cfg_.pwm_min + 0.5f || pwm_ >= cfg_.pwm_max - 0.5f) {
        saturated_s_ += dt_s;
        if (saturated_s_ >= 2.0f) {
            faults_ |= SPRAY_FAULT_SATURATED;
        }
    } else {
        saturated_s_ = 0.0f;
        faults_ &= (uint8_t)~SPRAY_FAULT_SATURATED;
    }

    if (sprayed_ha_ > 1e-4f) {
        const float r = applied_l_ / sprayed_ha_;
        if (fabsf(r - cfg_.target_rate_lpha) > 0.2f * cfg_.target_rate_lpha) {
            faults_ |= SPRAY_FAULT_OVER_RATE;
        } else {
            faults_ &= (uint8_t)~SPRAY_FAULT_OVER_RATE;
        }
    }
    return pwm_;
}

}  // namespace oad
