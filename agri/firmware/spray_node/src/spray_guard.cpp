/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "spray_guard.h"

namespace oad {

/* True once cond has been true for need ms. since == 0 means "not started". */
bool SprayGuard::held(bool cond, uint32_t now, uint32_t need, uint32_t &since) {
    if (!cond) {
        since = 0;
        return false;
    }
    if (since == 0) {
        since = now ? now : 1;
    }
    return now - since >= need;
}

bool SprayGuard::watch_permit(const GuardInput &in) {
    const bool edge = in.permit_level != last_level_;
    last_level_ = in.permit_level;
    if (edge) {
        if (!edges_ || in.now_ms - last_edge_ms_ > cfg_.permit_gap_ms) {
            first_edge_ms_ = in.now_ms;
        }
        edges_ = true;
        last_edge_ms_ = in.now_ms;
    }
    if (!edges_ || in.now_ms - last_edge_ms_ > cfg_.permit_gap_ms) {
        edges_ = false;
        return false;
    }
    return in.now_ms - first_edge_ms_ >= cfg_.permit_hold_ms;
}

float SprayGuard::tank_fraction() const {
    if (faults_ & GUARD_TANK_EMPTY) {
        return 0.0f;
    }
    const float f = 1.0f - applied_l_ / tank_l_;
    return f < 0.0f ? 0.0f : f;
}

void SprayGuard::update(const GuardInput &in) {
    if (!started_) {
        started_ = true;
        last_level_ = in.permit_level;
        last_ms_ = in.now_ms;
    }
    const float dt = (in.now_ms - last_ms_) / 1000.0f;
    last_ms_ = in.now_ms;

    const bool was_permitted = permitted_;
    permitted_ = watch_permit(in);
    if (was_permitted && !permitted_) {
        faults_ &= GUARD_TANK_EMPTY | GUARD_SWITCH_STUCK;
    }

    if (in.flow_lpm >= 0.0f) {
        flow_ = in.flow_lpm;
    }
    applied_l_ += flow_ / 60.0f * dt;

    if (held(in.tank_low, in.now_ms, cfg_.tank_low_ms, low_since_) || applied_l_ >= tank_l_) {
        faults_ |= GUARD_TANK_EMPTY;
    }

    const bool want = permitted_ && faults_ == GUARD_OK;
    if (want && !enable_) {
        enabled_at_ms_ = in.now_ms;
    }
    enable_ = want;

    /* The switch must follow the command, both ways. */
    if (held(!enable_ && in.pump_powered, in.now_ms, cfg_.switch_ms, stuck_since_)) {
        faults_ |= GUARD_SWITCH_STUCK;
    }
    if (held(enable_ && !in.pump_powered, in.now_ms, cfg_.switch_ms, dead_since_)) {
        faults_ |= GUARD_NO_POWER;
    }

    const bool ready = enable_ && in.now_ms - enabled_at_ms_ >= cfg_.start_ms;
    const bool demand = in.demand_age_ms <= cfg_.pwm_timeout_ms && in.demand_us >= cfg_.demand_off_us;
    spraying_ = ready && demand;

    if (held(spraying_ && flow_ < 0.05f, in.now_ms, cfg_.dry_ms, dry_since_)) {
        faults_ |= GUARD_NO_FLOW;
    }
    if (held(!spraying_ && flow_ > cfg_.leak_lpm, in.now_ms, cfg_.leak_ms, leak_since_)) {
        faults_ |= GUARD_LEAK;
    }

    /* The demand pulse encodes a flow. Hand it to the rate controller as the
     * ground speed that would need this flow. */
    const SprayConfig &sc = ctl_.config();
    const float lpm = (in.demand_us - 1000.0f) / 1000.0f * cfg_.full_scale_lpm;
    const float speed = spraying_ ? lpm / (sc.target_rate_lpha * sc.swath_m * 0.006f) : 0.0f;
    ctl_.enable(spraying_);
    const float us = ctl_.update(speed, in.flow_lpm, dt);

    if (faults_ != GUARD_OK) {
        enable_ = false;
        spraying_ = false;
    }
    pump_us_ = !enable_ ? 0.0f : (spraying_ && us > cfg_.idle_us ? us : cfg_.idle_us);
}

}  // namespace oad
