/*
 * Tests for the pump safety logic.  make -C firmware/spray_node test
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include "../src/spray_guard.h"

#include <stdio.h>

using namespace oad;

static int failures = 0, checks = 0;
#define CHECK(cond)                                                      \
    do {                                                                 \
        checks++;                                                        \
        if (!(cond)) {                                                   \
            failures++;                                                  \
            printf("FAIL %s:%d  " #cond "\n", __FILE__, __LINE__);       \
        }                                                                \
    } while (0)

enum Permit { BEAT, LOW, HIGH };

/* Board, pump and tank in one place. step() advances 10 ms. */
struct Rig {
    GuardConfig g;
    SprayConfig s;
    SprayGuard guard;
    uint32_t t = 5000;
    Permit permit = LOW;
    float demand = 1000.0f, flow = 0.0f;
    bool demand_present = true, blocked = false, leaking = false, tank_low = false;
    int stuck = 0;   /* +1 switch welded on, -1 switch dead */
    uint32_t flow_at = 0;

    static SprayConfig spray() {
        SprayConfig c;
        c.curve.pwm0 = 1100.0f;
        c.curve.a = 0.0035f;
        c.pwm_min = 1100.0f;
        c.pwm_max = 1950.0f;
        c.max_flow_lpm = 3.0f;
        c.swath_m = 2.8f;
        return c;
    }
    Rig() : s(spray()), guard(g, s) {}

    bool powered() const { return stuck > 0 || (stuck == 0 && guard.pump_enable()); }
    void step() {
        t += 10;
        GuardInput in;
        in.now_ms = t;
        in.permit_level = permit == HIGH || (permit == BEAT && (t / 50) % 2);
        in.demand_us = demand;
        in.demand_age_ms = demand_present ? 10 : 5000;
        in.tank_low = tank_low;
        in.pump_powered = powered();
        const float target = powered() && !blocked && guard.pump_us() > 1100.0f
                                 ? s.curve.flow(guard.pump_us()) : (leaking ? 0.5f : 0.0f);
        flow += (target - flow) * 0.03f;
        if (t - flow_at >= 250) {
            flow_at = t;
            in.flow_lpm = flow;
        }
        guard.update(in);
    }
    void run(uint32_t ms) { for (uint32_t i = 0; i < ms / 10; i++) step(); }
    void start_spraying() { permit = BEAT; demand = 1448.0f; run(6000); }
    /* ms until the pump loses power */
    uint32_t time_to_off() {
        const uint32_t from = t;
        while (guard.pump_enable() && t - from < 10000) step();
        return t - from;
    }
};

int main() {
    {   /* nothing happens without a permit, whatever the demand says */
        Rig r; r.demand = 2000.0f; r.run(5000);
        CHECK(!r.guard.pump_enable()); CHECK(r.guard.pump_us() == 0.0f);
        r.permit = HIGH; r.run(5000);
        CHECK(!r.guard.pump_enable());
    }
    {   /* power only after the permit has alternated for a second */
        Rig r; r.permit = BEAT; r.run(900); CHECK(!r.guard.pump_enable());
        r.run(300); CHECK(r.guard.pump_enable()); CHECK(r.guard.pump_us() == 1050.0f);
    }
    {   /* sprays at the demanded flow: 1448 us of a 3 L/min scale is 1.344 L/min */
        Rig r; r.start_spraying();
        CHECK(r.guard.spraying()); CHECK(r.guard.faults() == GUARD_OK);
        CHECK(r.flow > 1.27f && r.flow < 1.42f);
    }
    {   /* every way of losing the permit cuts power fast */
        const Permit p[] = {LOW, HIGH};
        for (Permit lost : p) {
            Rig r; r.start_spraying(); r.permit = lost;
            CHECK(r.time_to_off() <= 300); CHECK(r.guard.pump_us() == 0.0f);
            r.run(3000); CHECK(!r.guard.pump_enable()); CHECK(r.flow < 0.01f);
        }
    }
    {   /* end of a lane: demand off, power stays, no flow */
        Rig r; r.start_spraying(); r.demand = 1000.0f; r.run(1500);
        CHECK(r.guard.pump_enable()); CHECK(!r.guard.spraying()); CHECK(r.guard.pump_us() == 1050.0f);
        CHECK(r.guard.faults() == GUARD_OK);
    }
    {   /* demand cable falls off */
        Rig r; r.start_spraying(); r.demand_present = false; r.run(300);
        CHECK(!r.guard.spraying());
    }
    {   /* blocked line: stop, stay stopped, and allow a retry after the permit cycles */
        Rig r; r.start_spraying(); r.blocked = true; r.run(6000);
        CHECK(r.guard.faults() & GUARD_NO_FLOW); CHECK(!r.guard.pump_enable());
        r.blocked = false; r.run(3000); CHECK(!r.guard.pump_enable());
        r.permit = LOW; r.run(1000); r.permit = BEAT; r.run(3000);
        CHECK(r.guard.faults() == GUARD_OK); CHECK(r.guard.pump_enable());
    }
    {   /* float switch, and it must hold for half a second */
        Rig r; r.start_spraying(); r.tank_low = true; r.run(300); CHECK(r.guard.pump_enable());
        r.run(400); CHECK(r.guard.faults() & GUARD_TANK_EMPTY); CHECK(!r.guard.pump_enable());
        r.tank_low = false; r.permit = LOW; r.run(1000); r.permit = BEAT; r.run(3000);
        CHECK(!r.guard.pump_enable()); CHECK(r.guard.tank_fraction() == 0.0f);
    }
    {   /* measured volume empties the tank too: 5 L at 1.344 L/min is about 223 s */
        Rig r; r.start_spraying(); r.run(200000); CHECK(r.guard.faults() == GUARD_OK);
        CHECK(r.guard.tank_fraction() > 0.0f && r.guard.tank_fraction() < 0.15f);
        r.run(40000); CHECK(r.guard.faults() & GUARD_TANK_EMPTY); CHECK(!r.guard.pump_enable());
    }
    {   /* leak while nothing is demanded */
        Rig r; r.permit = BEAT; r.leaking = true; r.run(6000);
        CHECK(r.guard.faults() & GUARD_LEAK); CHECK(!r.guard.pump_enable());
    }
    {   /* welded power switch is reported and never cleared by cycling the permit */
        Rig r; r.stuck = 1; r.run(3000); CHECK(r.guard.faults() & GUARD_SWITCH_STUCK);
        r.permit = BEAT; r.run(3000); CHECK(!r.guard.pump_enable()); CHECK(r.guard.pump_us() == 0.0f);
    }
    {   /* fuse blown */
        Rig r; r.stuck = -1; r.permit = BEAT; r.run(4000);
        CHECK(r.guard.faults() & GUARD_NO_POWER); CHECK(!r.guard.pump_enable());
    }
    {   /* 32 bit millisecond counter wraps after 49.7 days */
        Rig r; r.t = 0xffffffffu - 3000u; r.flow_at = r.t; r.start_spraying(); CHECK(r.guard.spraying());
        r.permit = LOW; CHECK(r.time_to_off() <= 300);
    }
    printf("%s: %d checks, %d failures\n", failures ? "FAILED" : "PASSED", checks, failures);
    return failures ? 1 : 0;
}
