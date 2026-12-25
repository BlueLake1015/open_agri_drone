#!/usr/bin/env bash
# Use a clean build directory produced by archive-sim.sh.
set -euo pipefail
unshare --net bash -eu -c '
    ip link set lo up
    ip link set lo multicast on
    ip route add 224.0.0.0/4 dev lo
    "$1" -B -m quiver.restart_review "$2" "$3"
' _ "$(command -v python)" "$1" "$2"
