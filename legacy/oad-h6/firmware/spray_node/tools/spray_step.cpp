/*
 * spray_step - run the portable controller over a sequence of steps read from
 * stdin, so another implementation can be compared with it line by line.
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 *   argv: pwm0 a b kp ki rate swath pwm_off pwm_min pwm_max max_flow tank
 *   stdin:  one "<speed_mps> <flow_lpm|-1> <dt_s>" per line
 *   stdout: one "<pwm> <q_target> <applied_l> <faults>" per line
 */
#include "../src/spray_core.h"
#include <cstdio>
#include <cstdlib>

int main(int argc, char **argv) {
    if (argc < 13) {
        fprintf(stderr, "usage: spray_step pwm0 a b kp ki rate swath pwm_off pwm_min pwm_max max_flow tank\n");
        return 2;
    }
    oad::SprayConfig c;
    c.curve.pwm0 = atof(argv[1]);
    c.curve.a = atof(argv[2]);
    c.curve.b = atof(argv[3]);
    c.kp = atof(argv[4]);
    c.ki = atof(argv[5]);
    c.target_rate_lpha = atof(argv[6]);
    c.swath_m = atof(argv[7]);
    c.pwm_off = atof(argv[8]);
    c.pwm_min = atof(argv[9]);
    c.pwm_max = atof(argv[10]);
    c.max_flow_lpm = atof(argv[11]);
    c.tank_l = atof(argv[12]);
    oad::SprayController ctl(c);
    ctl.enable(true);
    double speed, flow, dt;
    while (scanf("%lf %lf %lf", &speed, &flow, &dt) == 3) {
        const float pwm = ctl.update((float)speed, (float)flow, (float)dt);
        printf("%.6f %.6f %.6f %u\n", pwm, ctl.flow_target_lpm(), ctl.applied_l(),
               (unsigned)ctl.faults());
    }
    return 0;
}
