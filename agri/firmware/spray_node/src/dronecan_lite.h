/*
 * dronecan_lite - the few DroneCAN messages the spray board needs, on classic CAN.
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Sends NodeStatus and BatteryInfo and answers GetNodeInfo. BatteryInfo carries
 * the tank: ArduPilot then shows it as a battery and can fly home when it is low.
 */
#ifndef OAD_DRONECAN_LITE_H
#define OAD_DRONECAN_LITE_H

#include <stddef.h>
#include <stdint.h>

namespace oad {

struct CanFrame {
    uint32_t id = 0;       /* 29 bit extended identifier */
    uint8_t len = 0;
    uint8_t data[8] = {0};
};

class DroneCanNode {
public:
    static const size_t MAX_FRAMES = 24;

    DroneCanNode(uint8_t node_id, const uint8_t unique_id[16], const char *name)
        : node_id_(node_id), uid_(unique_id), name_(name) {}

    /* Each returns the number of frames written to out[MAX_FRAMES]. */
    size_t node_status(CanFrame *out, uint32_t uptime_s, uint8_t health, uint16_t code);
    size_t tank_as_battery(CanFrame *out, uint8_t battery_id, float litres_per_hour,
                           float tank_fraction, float tank_l, bool fault);
    /* Answers a GetNodeInfo request addressed to this node, otherwise returns 0. */
    size_t handle(const CanFrame &rx, CanFrame *out, uint32_t uptime_s, uint8_t health, uint16_t code);

private:
    size_t send(CanFrame *out, uint32_t id, uint64_t signature, const uint8_t *payload,
                size_t len, uint8_t transfer_id);

    uint8_t node_id_;
    const uint8_t *uid_;
    const char *name_;
    uint8_t tid_status_ = 0, tid_battery_ = 0;
};

}  // namespace oad

#endif
