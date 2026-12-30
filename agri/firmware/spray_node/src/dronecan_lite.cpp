/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "dronecan_lite.h"

#include <string.h>

namespace oad {
namespace {

/* DroneCAN bit packing: little-endian bytes, most significant bit first. */
struct Writer {
    explicit Writer(uint8_t *b) : buf(b), bit(0) {}
    uint8_t *buf;
    size_t bit;
    void put(uint64_t v, unsigned bits) {
        while (bits) {
            const unsigned n = bits < 8 ? bits : 8;
            const uint8_t byte = (uint8_t)(v & ((1u << n) - 1));
            for (unsigned i = n; i-- > 0;) {
                if (byte >> i & 1) {
                    buf[bit / 8] |= (uint8_t)(0x80 >> (bit % 8));
                }
                bit++;
            }
            v >>= n;
            bits -= n;
        }
    }
    void f16(float f);
    size_t bytes() const { return (bit + 7) / 8; }
};

uint16_t half(float f) {
    uint32_t x;
    memcpy(&x, &f, 4);
    const uint16_t sign = (uint16_t)(x >> 16 & 0x8000);
    const int32_t e = (int32_t)(x >> 23 & 0xff) - 127 + 15;
    const uint32_t m = x & 0x7fffff;
    if (e <= 0) {
        return sign;              /* too small to matter here */
    }
    if (e >= 31) {
        return sign | 0x7bff;     /* saturate */
    }
    const uint32_t h = (uint32_t)e << 10 | m >> 13;
    return (uint16_t)(sign | (h + (m >> 12 & 1)));
}

void Writer::f16(float f) { put(half(f), 16); }

uint16_t crc_byte(uint16_t crc, uint8_t b) {
    crc ^= (uint16_t)(b << 8);
    for (int i = 0; i < 8; i++) {
        crc = crc & 0x8000 ? (uint16_t)(crc << 1 ^ 0x1021) : (uint16_t)(crc << 1);
    }
    return crc;
}

const uint64_t SIG_NODE_STATUS = 0x0f0868d0c1a7c6f1ULL;
const uint64_t SIG_BATTERY_INFO = 0x249c26548a711966ULL;
const uint64_t SIG_GET_NODE_INFO = 0xee468a8121c46a9eULL;

void put_status(Writer &w, uint32_t uptime_s, uint8_t health, uint16_t code) {
    w.put(uptime_s, 32);
    w.put(health, 2);
    w.put(0, 3);        /* operational */
    w.put(0, 3);
    w.put(code, 16);
}

}  // namespace

size_t DroneCanNode::send(CanFrame *out, uint32_t id, uint64_t signature, const uint8_t *payload,
                          size_t len, uint8_t transfer_id) {
    const uint8_t tid = transfer_id & 31;
    if (len <= 7) {
        out[0].id = id;
        memcpy(out[0].data, payload, len);
        out[0].data[len] = 0xc0 | tid;
        out[0].len = (uint8_t)(len + 1);
        return 1;
    }
    uint16_t crc = 0xffff;
    for (int i = 0; i < 8; i++) {
        crc = crc_byte(crc, (uint8_t)(signature >> (8 * i)));
    }
    for (size_t i = 0; i < len; i++) {
        crc = crc_byte(crc, payload[i]);
    }
    size_t n = 0, at = 0;
    const size_t total = len + 2;
    while (at < total && n < MAX_FRAMES) {
        CanFrame &f = out[n];
        f.id = id;
        uint8_t k = 0;
        for (; k < 7 && at < total; k++, at++) {
            f.data[k] = at == 0 ? (uint8_t)crc : at == 1 ? (uint8_t)(crc >> 8) : payload[at - 2];
        }
        f.data[k] = (uint8_t)((n == 0 ? 0x80 : 0) | (at == total ? 0x40 : 0) | (n & 1 ? 0x20 : 0) | tid);
        f.len = (uint8_t)(k + 1);
        n++;
    }
    return n;
}

size_t DroneCanNode::node_status(CanFrame *out, uint32_t uptime_s, uint8_t health, uint16_t code) {
    uint8_t p[8] = {0};
    Writer w(p);
    put_status(w, uptime_s, health, code);
    return send(out, 20u << 24 | 341u << 8 | node_id_, SIG_NODE_STATUS, p, w.bytes(), tid_status_++);
}

size_t DroneCanNode::tank_as_battery(CanFrame *out, uint8_t battery_id, float litres_per_hour,
                                     float tank_fraction, float tank_l, bool fault) {
    uint8_t p[48] = {0};
    Writer w(p);
    const char *model = "SPRAY TANK";
    w.f16(293.15f);                   /* temperature, not measured */
    w.f16(fault ? 2.0f : 12.0f);      /* a fault shows as a low voltage */
    w.f16(litres_per_hour);           /* 1 A for 1 h = 1 Ah, so 1 mAh reads as 1 mL */
    w.f16(0.0f);
    w.f16(tank_fraction * tank_l);
    w.f16(tank_l);
    w.f16(0.0f);
    w.put(1, 11);                     /* STATUS_FLAG_IN_USE */
    w.put(127, 7);                    /* state of health unknown */
    w.put((uint64_t)(tank_fraction * 100.0f + 0.5f), 7);
    w.put(5, 7);
    w.put(battery_id, 8);
    w.put(0, 32);
    for (const char *c = model; *c; c++) {
        w.put((uint8_t)*c, 8);
    }
    return send(out, 16u << 24 | 1092u << 8 | node_id_, SIG_BATTERY_INFO, p, w.bytes(), tid_battery_++);
}

size_t DroneCanNode::handle(const CanFrame &rx, CanFrame *out, uint32_t uptime_s, uint8_t health,
                            uint16_t code) {
    const bool service = rx.id >> 7 & 1, request = rx.id >> 15 & 1;
    const uint8_t dest = rx.id >> 8 & 0x7f, type = rx.id >> 16 & 0xff, src = rx.id & 0x7f;
    if (!service || !request || dest != node_id_ || type != 1 || rx.len < 1) {
        return 0;
    }
    uint8_t p[140] = {0};
    Writer w(p);
    put_status(w, uptime_s, health, code);
    w.put(1, 8);        /* software 1.0, no commit or image checksum */
    w.put(0, 8);
    w.put(0, 8);
    w.put(0, 32);
    w.put(0, 64);
    w.put(1, 8);        /* hardware revision A = 1.0 */
    w.put(0, 8);
    for (int i = 0; i < 16; i++) {
        w.put(uid_[i], 8);
    }
    w.put(0, 8);        /* no certificate of authenticity */
    for (const char *c = name_; *c; c++) {
        w.put((uint8_t)*c, 8);
    }
    const uint32_t id = (rx.id >> 24 & 31) << 24 | 1u << 16 | (uint32_t)src << 8 | 1u << 7 | node_id_;
    return send(out, id, SIG_GET_NODE_INFO, p, w.bytes(), rx.data[rx.len - 1] & 31);
}

}  // namespace oad
