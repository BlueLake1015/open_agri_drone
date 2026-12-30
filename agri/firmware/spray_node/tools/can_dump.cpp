/*
 * can_dump - print the CAN frames the spray board would send, so a DroneCAN
 * library can decode them.  Lines: <tag> <id hex> <data hex>
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include "../src/dronecan_lite.h"

#include <stdio.h>

using namespace oad;

static void show(const char *tag, const CanFrame *f, size_t n) {
    for (size_t i = 0; i < n; i++) {
        printf("%s %08X ", tag, (unsigned)f[i].id);
        for (int k = 0; k < f[i].len; k++) {
            printf("%02X", f[i].data[k]);
        }
        printf("\n");
    }
}

int main() {
    static const uint8_t uid[16] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16};
    DroneCanNode node(60, uid, "org.openagridrone.spray");
    CanFrame f[DroneCanNode::MAX_FRAMES];
    show("status", f, node.node_status(f, 123456, 1, 0x0204));
    show("tank", f, node.tank_as_battery(f, 60, 80.6f, 0.42f, 5.0f, false));
    show("fault", f, node.tank_as_battery(f, 60, 0.0f, 0.0f, 5.0f, true));
    CanFrame rx;
    rx.id = 30u << 24 | 1u << 16 | 1u << 15 | 60u << 8 | 1u << 7 | 10u;
    rx.len = 1;
    rx.data[0] = 0xc0 | 5;
    show("info", f, node.handle(rx, f, 99, 0, 0));
    rx.id = 30u << 24 | 1u << 16 | 1u << 15 | 61u << 8 | 1u << 7 | 10u;   /* for another node */
    show("other", f, node.handle(rx, f, 99, 0, 0));
    return 0;
}
