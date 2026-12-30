/*
 * OAD spray node - ESP32 / Arduino wrapper around the portable controller.
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 * WHAT THIS IS FOR
 *   The drone does not need this board: the autopilot can drive the pump and
 *   read the flow meter directly (firmware/ardupilot/). This node exists so the
 *   SAME spray system can be bolted onto a robot that has no autopilot - a
 *   field rover, a gantry, a tractor implement. Feed it a speed over serial and
 *   it does the rest.
 *
 * HARDWARE (see hardware/electrical/spray_node_schematic.png)
 *   GPIO 25  pump PWM  -> gate driver -> logic-level N-MOSFET -> pump (12 V)
 *                        flyback diode across the pump, snubber on the MOSFET
 *   GPIO 26  flow meter input (hall turbine, open collector, 10 k pull-up)
 *   GPIO 27  tank level float switch (low = empty), active low
 *   GPIO 32  ADC: pump current sense (ACS712/INA181), optional
 *   GPIO 33  spray ENABLE input from the vehicle (e.g. autopilot AUX), active high
 *
 * SERIAL PROTOCOL (115200 8N1, newline terminated, human readable on purpose)
 *   ->  S <speed_mps>            report ground speed (required, >= 2 Hz)
 *   ->  E <0|1>                  enable / disable spraying
 *   ->  R <rate_lpha>            set target application rate
 *   ->  W <swath_m>              set swath width
 *   ->  C <pwm0> <a> <b>         set the pump curve (from the bench calibration)
 *   ->  Z                        zero the applied-volume totals
 *   ->  ?                        print the configuration
 *   <-  T <t_ms> <speed> <q_target> <q_meas> <pwm> <lpha> <litres> <faults>
 *                                telemetry at 10 Hz
 *
 * FAILSAFE: if no "S" message arrives for 1 s the node stops the pump. A robot
 * that stops talking is a robot that has stopped driving, or has crashed;
 * either way, do not keep spraying one spot.
 */
#ifdef ARDUINO
#include <Arduino.h>

#include "spray_core.h"

static const int PIN_PUMP = 25;
static const int PIN_FLOW = 26;
static const int PIN_TANK = 27;
static const int PIN_ENABLE = 33;

static const int PWM_CHANNEL = 0;
static const int PWM_FREQ_HZ = 100;     /* a brushed pump dislikes high-frequency
                                         * switching; 100 Hz with a flyback diode
                                         * is kind to the motor and the MOSFET  */
static const int PWM_BITS = 12;         /* 0..4095                               */

static const float K_PULSES_PER_L = 5880.0f;   /* CALIBRATE: docs/11 test S-3    */
static const uint32_t CONTROL_PERIOD_MS = 50;  /* 20 Hz                          */
static const uint32_t FLOW_WINDOW_MS = 500;    /* 2 Hz flow update               */
static const uint32_t SPEED_TIMEOUT_MS = 1000;

static volatile uint32_t g_pulses = 0;

static void IRAM_ATTR flow_isr() { g_pulses++; }

static oad::SprayConfig g_cfg;
static oad::SprayController *g_ctl = nullptr;

static float g_speed = 0.0f;
static uint32_t g_last_speed_ms = 0;
static uint32_t g_last_control_ms = 0;
static uint32_t g_last_flow_ms = 0;
static uint32_t g_last_telem_ms = 0;
static float g_flow_lpm = -1.0f;        /* negative = no fresh reading           */
static bool g_enable_cmd = false;
static char g_line[96];
static uint8_t g_line_len = 0;

/* map a PWM in microseconds (1000-2000, the autopilot convention the whole
 * project uses) onto the duty cycle this board drives */
static void write_pump(float pwm_us) {
    const float duty = (pwm_us - 1000.0f) / 1000.0f;
    const int v = (int)(duty * ((1 << PWM_BITS) - 1) + 0.5f);
    ledcWrite(PWM_CHANNEL, v < 0 ? 0 : (v > (1 << PWM_BITS) - 1 ? (1 << PWM_BITS) - 1 : v));
}

static void print_config() {
    Serial.printf("# rate=%.2f L/ha swath=%.2f m curve=(%.0f, %.6f, %.3e) "
                  "kp=%.0f ki=%.0f tank=%.2f L K=%.0f p/L\n",
                  g_cfg.target_rate_lpha, g_cfg.swath_m, g_cfg.curve.pwm0,
                  g_cfg.curve.a, g_cfg.curve.b, g_cfg.kp, g_cfg.ki, g_cfg.tank_l,
                  K_PULSES_PER_L);
}

static void handle_line(char *s) {
    switch (s[0]) {
        case 'S': g_speed = atof(s + 1); g_last_speed_ms = millis(); break;
        case 'E': g_enable_cmd = atoi(s + 1) != 0; break;
        case 'R': g_cfg.target_rate_lpha = atof(s + 1); g_ctl->set_config(g_cfg); break;
        case 'W': g_cfg.swath_m = atof(s + 1); g_ctl->set_config(g_cfg); break;
        case 'C': {
            char *p = s + 1;
            g_cfg.curve.pwm0 = strtod(p, &p);
            g_cfg.curve.a = strtod(p, &p);
            g_cfg.curve.b = strtod(p, &p);
            g_cfg.pwm_min = g_cfg.curve.pwm0;
            g_ctl->set_config(g_cfg);
            print_config();
            break;
        }
        case 'Z': g_ctl->clear_totals(); break;
        case '?': print_config(); break;
        default: break;
    }
}

void setup() {
    Serial.begin(115200);
    pinMode(PIN_FLOW, INPUT_PULLUP);
    pinMode(PIN_TANK, INPUT_PULLUP);
    pinMode(PIN_ENABLE, INPUT_PULLDOWN);
    attachInterrupt(digitalPinToInterrupt(PIN_FLOW), flow_isr, FALLING);

    ledcSetup(PWM_CHANNEL, PWM_FREQ_HZ, PWM_BITS);
    ledcAttachPin(PIN_PUMP, PWM_CHANNEL);
    write_pump(1000.0f);

    g_cfg.target_rate_lpha = 20.0f;
    g_cfg.swath_m = 3.0f;
    g_cfg.curve.pwm0 = 1324.0f;        /* replace with YOUR bench calibration */
    g_cfg.curve.a = 0.00356882f;
    g_cfg.curve.b = -1.265e-06f;
    g_cfg.pwm_min = g_cfg.curve.pwm0;
    static oad::SprayController ctl(g_cfg);
    g_ctl = &ctl;

    g_last_flow_ms = g_last_control_ms = millis();
    Serial.println("# OAD spray node ready");
    print_config();
}

void loop() {
    /* ---- serial input --------------------------------------------------- */
    while (Serial.available()) {
        const char c = (char)Serial.read();
        if (c == '\n' || c == '\r') {
            if (g_line_len) {
                g_line[g_line_len] = '\0';
                handle_line(g_line);
                g_line_len = 0;
            }
        } else if (g_line_len < sizeof(g_line) - 1) {
            g_line[g_line_len++] = c;
        }
    }

    const uint32_t now = millis();

    /* ---- flow measurement ----------------------------------------------- */
    if (now - g_last_flow_ms >= FLOW_WINDOW_MS) {
        noInterrupts();
        const uint32_t pulses = g_pulses;
        g_pulses = 0;
        interrupts();
        g_flow_lpm = oad::SprayController::flow_from_pulses(
            pulses, (now - g_last_flow_ms) / 1000.0f, K_PULSES_PER_L);
        g_last_flow_ms = now;
    }

    /* ---- control step ---------------------------------------------------- */
    if (now - g_last_control_ms >= CONTROL_PERIOD_MS) {
        const float dt = (now - g_last_control_ms) / 1000.0f;
        g_last_control_ms = now;

        const bool speed_fresh = (now - g_last_speed_ms) < SPEED_TIMEOUT_MS;
        const bool tank_ok = digitalRead(PIN_TANK) == HIGH;   /* float switch */
        const bool hw_enable = digitalRead(PIN_ENABLE) == HIGH;
        g_ctl->enable(g_enable_cmd && hw_enable && speed_fresh && tank_ok);

        const float pwm = g_ctl->update(speed_fresh ? g_speed : 0.0f, g_flow_lpm, dt);
        write_pump(pwm);
        g_flow_lpm = -1.0f;        /* consumed; next step has no fresh reading */
    }

    /* ---- telemetry ------------------------------------------------------- */
    if (now - g_last_telem_ms >= 100) {
        g_last_telem_ms = now;
        Serial.printf("T %lu %.2f %.3f %.3f %.0f %.1f %.3f %u\n",
                      (unsigned long)now, g_speed, g_ctl->flow_target_lpm(),
                      g_flow_lpm < 0 ? 0.0f : g_flow_lpm, g_ctl->pwm(),
                      g_ctl->applied_rate_lpha(), g_ctl->applied_l(),
                      (unsigned)g_ctl->faults());
    }
}
#endif  /* ARDUINO */
