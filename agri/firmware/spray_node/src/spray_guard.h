/*
 * spray_guard - decides when the pump may have power and what it is told.
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Portable C++, no Arduino. Rules, in order of importance:
 *
 *  1. The pump has power only while the permit line keeps alternating. The
 *     flight controller script alternates it only when spraying is allowed.
 *     A line stuck high, stuck low or cut all mean "stop". The board repeats
 *     this check in hardware, so this code cannot override it.
 *  2. Without power the pump also gets no control pulses. Its own controller
 *     then shuts down by itself after one second.
 *  3. A fault stops the pump until the permit has gone away and come back.
 *     An empty tank stops it until the board restarts, because refilling means
 *     taking the unit off the aircraft.
 */
#ifndef OAD_SPRAY_GUARD_H
#define OAD_SPRAY_GUARD_H

#include <stdint.h>

#include "spray_core.h"

namespace oad {

struct GuardConfig {
    uint32_t permit_gap_ms = 250;      /* longest time between edges           */
    uint32_t permit_hold_ms = 1000;    /* must alternate this long before power */
    uint32_t start_ms = 1000;          /* power on before the first flow demand */
    uint32_t pwm_timeout_ms = 200;     /* demand signal lost                   */
    float demand_off_us = 1040.0f;     /* demand below this means "no spray"   */
    float full_scale_lpm = 3.0f;       /* flow asked for by a 2000 us demand   */
    float idle_us = 1050.0f;           /* pump controller's lowest command     */
    uint32_t dry_ms = 3000;            /* demanded, but no flow                */
    uint32_t leak_ms = 1500;           /* flow with nothing demanded           */
    float leak_lpm = 0.15f;
    uint32_t switch_ms = 1000;         /* power switch disagrees with command  */
    uint32_t tank_low_ms = 500;
};

enum GuardFault : uint8_t {
    GUARD_OK           = 0,
    GUARD_TANK_EMPTY   = 1 << 0,
    GUARD_NO_FLOW      = 1 << 1,
    GUARD_LEAK         = 1 << 2,
    GUARD_SWITCH_STUCK = 1 << 3,   /* pump powered when it must not be */
    GUARD_NO_POWER     = 1 << 4,   /* pump not powered when it should be */
};

struct GuardInput {
    uint32_t now_ms = 0;
    bool permit_level = false;     /* permit line, sampled every call */
    float demand_us = 0.0f;        /* pulse from the flight controller */
    uint32_t demand_age_ms = 0xffffffffu;
    float flow_lpm = -1.0f;        /* negative: no new reading */
    bool tank_low = false;
    bool pump_powered = false;     /* measured after the power switch */
};

class SprayGuard {
public:
    SprayGuard(const GuardConfig &g, const SprayConfig &s) : cfg_(g), ctl_(s), tank_l_(s.tank_l) {}

    void update(const GuardInput &in);

    bool pump_enable() const { return enable_; }
    float pump_us() const { return pump_us_; }     /* 0 means "send no pulses" */
    bool permitted() const { return permitted_; }
    bool spraying() const { return spraying_; }
    uint8_t faults() const { return faults_; }
    float flow_lpm() const { return flow_; }
    float applied_l() const { return applied_l_; }
    float tank_fraction() const;

private:
    bool watch_permit(const GuardInput &in);
    static bool held(bool cond, uint32_t now, uint32_t need, uint32_t &since);

    GuardConfig cfg_;
    SprayController ctl_;
    float tank_l_;
    bool started_ = false, last_level_ = false, permitted_ = false;
    bool enable_ = false, spraying_ = false;
    uint32_t last_ms_ = 0, last_edge_ms_ = 0, first_edge_ms_ = 0, enabled_at_ms_ = 0;
    uint32_t dry_since_ = 0, leak_since_ = 0, stuck_since_ = 0, dead_since_ = 0, low_since_ = 0;
    bool edges_ = false;
    float pump_us_ = 0.0f, flow_ = 0.0f, applied_l_ = 0.0f;
    uint8_t faults_ = GUARD_OK;
};

}  // namespace oad

#endif
