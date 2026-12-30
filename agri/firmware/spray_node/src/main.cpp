/*
 * Spray control board firmware for the ESP32 on src/pcb/spray_pcb, revision A.
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 * All decisions are made in spray_guard. This file only connects it to pins,
 * the CAN bus and the hardware watchdog. The radio is never started, and the
 * module on the board has no antenna.
 *
 * DRAFT: compiled, never run on real hardware. The pump curve and the flow
 * meter factor below are placeholders until they are measured with water.
 */
#ifdef ARDUINO
#include <Arduino.h>
#include <driver/twai.h>
#include <esp_mac.h>
#include <esp_task_wdt.h>

#include "dronecan_lite.h"
#include "spray_guard.h"

static const int PIN_PERMIT = 35;       /* 12VSW through a divider        */
static const int PIN_DEMAND = 34;       /* flight controller output 9     */
static const int PIN_LIVE_N = 32;       /* low while the pump has power   */
static const int PIN_ENABLE = 33;       /* second switch in the cutoff    */
static const int PIN_PUMP = 25;         /* isolated pulses to the pump    */
static const int PIN_FLOW = 26;
static const int PIN_LEVEL = 27;        /* low = tank nearly empty        */
static const int PIN_LED = 4;
static const gpio_num_t PIN_CAN_TX = GPIO_NUM_21, PIN_CAN_RX = GPIO_NUM_22;

static const uint8_t NODE_ID = 60, BATTERY_ID = 60;
static const float TANK_L = 5.0f;

/* Seeed M11x1.25 meter: litres per hour = pulses per minute / 73. MEASURE. */
static const float PULSES_PER_L = 73.0f * 60.0f;
/* Placeholder pump curve. MEASURE with water before the first flight. */
static const float PUMP_US0 = 1100.0f, PUMP_A = 0.0035f, PUMP_B = 0.0f;

static const int PWM_HZ = 50, PWM_BITS = 16, PWM_CH = 0;

static volatile uint32_t g_flow_pulses = 0;
static volatile uint32_t g_rise_us = 0, g_width_us = 0, g_width_ms = 0;

static void IRAM_ATTR on_flow() { g_flow_pulses = g_flow_pulses + 1; }

static void IRAM_ATTR on_demand() {
    const uint32_t now = micros();
    if (digitalRead(PIN_DEMAND)) {
        g_rise_us = now;
    } else {
        const uint32_t w = now - g_rise_us;
        if (w >= 800 && w <= 2200) {
            g_width_us = w;
            g_width_ms = millis();
        }
    }
}

static oad::SprayConfig spray_config() {
    oad::SprayConfig c;
    c.target_rate_lpha = 20.0f;
    c.swath_m = 2.8f;
    c.curve.pwm0 = PUMP_US0;
    c.curve.a = PUMP_A;
    c.curve.b = PUMP_B;
    c.pwm_min = PUMP_US0;
    c.pwm_max = 1950.0f;
    c.max_flow_lpm = 3.0f;
    c.speed_min_mps = 0.5f;
    c.tank_l = TANK_L;
    return c;
}

static oad::SprayGuard g_guard{oad::GuardConfig(), spray_config()};
static uint8_t g_uid[16];
static oad::DroneCanNode g_node(NODE_ID, g_uid, "org.openagridrone.spray");
static bool g_can = false;

static void write_pump(float us) {
    ledcWrite(PWM_CH, us <= 0.0f ? 0 : (uint32_t)(us * PWM_HZ * 65536.0f / 1e6f + 0.5f));
}

static void send(const oad::CanFrame *f, size_t n) {
    for (size_t i = 0; i < n; i++) {
        twai_message_t m = {};
        m.extd = 1;
        m.identifier = f[i].id;
        m.data_length_code = f[i].len;
        memcpy(m.data, f[i].data, f[i].len);
        if (twai_transmit(&m, 0) != ESP_OK) {
            return;   /* never wait for the bus */
        }
    }
}

static uint8_t health() {
    const uint8_t f = g_guard.faults();
    if (f & oad::GUARD_SWITCH_STUCK) {
        return 3;     /* critical */
    }
    return f ? 1 : 0;
}

void setup() {
    pinMode(PIN_ENABLE, OUTPUT);
    digitalWrite(PIN_ENABLE, LOW);
    ledcSetup(PWM_CH, PWM_HZ, PWM_BITS);
    ledcAttachPin(PIN_PUMP, PWM_CH);
    write_pump(0.0f);

    pinMode(PIN_PERMIT, INPUT);
    pinMode(PIN_DEMAND, INPUT);
    pinMode(PIN_LIVE_N, INPUT);
    pinMode(PIN_FLOW, INPUT);
    pinMode(PIN_LEVEL, INPUT);
    pinMode(PIN_LED, OUTPUT);
    attachInterrupt(digitalPinToInterrupt(PIN_FLOW), on_flow, FALLING);
    attachInterrupt(digitalPinToInterrupt(PIN_DEMAND), on_demand, CHANGE);

    Serial.begin(115200);
    Serial.println("spray board rev A, DRAFT firmware");
    esp_read_mac(g_uid, ESP_MAC_WIFI_STA);

    /* The belly port shares CAN 2 with the radar: 500 kbit/s. */
    twai_general_config_t gc = TWAI_GENERAL_CONFIG_DEFAULT(PIN_CAN_TX, PIN_CAN_RX, TWAI_MODE_NORMAL);
    gc.tx_queue_len = 32;
    gc.rx_queue_len = 32;
    twai_timing_config_t tc = TWAI_TIMING_CONFIG_500KBITS();
    twai_filter_config_t fc = TWAI_FILTER_CONFIG_ACCEPT_ALL();
    g_can = twai_driver_install(&gc, &tc, &fc) == ESP_OK && twai_start() == ESP_OK;

    /* If loop() stalls for a second the chip resets and the enable pin drops. */
    esp_task_wdt_init(1, true);
    esp_task_wdt_add(NULL);
}

void loop() {
    static uint32_t last_step = 0, last_flow = 0, last_status = 0, last_tank = 0, last_print = 0;
    oad::CanFrame out[oad::DroneCanNode::MAX_FRAMES];
    esp_task_wdt_reset();

    const uint32_t now = millis();
    if (now - last_step >= 10) {
        last_step = now;
        oad::GuardInput in;
        in.now_ms = now;
        in.permit_level = digitalRead(PIN_PERMIT);
        noInterrupts();
        in.demand_us = (float)g_width_us;
        const uint32_t seen = g_width_ms;
        interrupts();
        in.demand_age_ms = seen ? now - seen : 0xffffffffu;
        in.tank_low = digitalRead(PIN_LEVEL) == LOW;
        in.pump_powered = digitalRead(PIN_LIVE_N) == LOW;
        if (now - last_flow >= 250) {
            noInterrupts();
            const uint32_t n = g_flow_pulses;
            g_flow_pulses = 0;
            interrupts();
            in.flow_lpm = oad::SprayController::flow_from_pulses(n, (now - last_flow) / 1000.0f, PULSES_PER_L);
            last_flow = now;
        }
        g_guard.update(in);
        digitalWrite(PIN_ENABLE, g_guard.pump_enable() ? HIGH : LOW);
        write_pump(g_guard.pump_us());
        digitalWrite(PIN_LED, g_guard.faults() ? (now / 100) % 2 : (now / 1000) % 2);
    }

    if (g_can) {
        twai_message_t m;
        while (twai_receive(&m, 0) == ESP_OK) {
            if (m.extd && !m.rtr) {
                oad::CanFrame rx;
                rx.id = m.identifier;
                rx.len = m.data_length_code <= 8 ? m.data_length_code : 8;
                memcpy(rx.data, m.data, rx.len);
                send(out, g_node.handle(rx, out, now / 1000, health(), g_guard.faults()));
            }
        }
        twai_status_info_t st;
        if (twai_get_status_info(&st) == ESP_OK) {
            if (st.state == TWAI_STATE_BUS_OFF) {
                twai_initiate_recovery();
            } else if (st.state == TWAI_STATE_STOPPED) {
                twai_start();
            }
        }
        if (now - last_status >= 1000) {
            last_status = now;
            send(out, g_node.node_status(out, now / 1000, health(), g_guard.faults()));
        }
        if (now - last_tank >= 500) {
            last_tank = now;
            send(out, g_node.tank_as_battery(out, BATTERY_ID, g_guard.flow_lpm() * 60.0f, g_guard.tank_fraction(),
                                             TANK_L, g_guard.faults() != 0));
        }
    }

    if (now - last_print >= 500) {
        last_print = now;
        Serial.printf("permit=%d power=%d demand=%lu pump=%.0f flow=%.2f used=%.3f faults=%02x\n",
                      g_guard.permitted(), g_guard.pump_enable(), (unsigned long)g_width_us, g_guard.pump_us(),
                      g_guard.flow_lpm(), g_guard.applied_l(), g_guard.faults());
    }
}
#endif  /* ARDUINO */
