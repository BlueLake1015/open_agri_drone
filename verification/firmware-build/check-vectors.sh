#!/usr/bin/env bash
# Run the pinned rebuild with one extra inspection before its temporary ELF disappears.
set -euo pipefail
STARTUP_RECORD=$(realpath -m "$1")
export STARTUP_RECORD
cd "$(dirname "$0")"
probe=$(mktemp ./startup.XXXXXXXX)
trap 'rm -f -- "$probe"' EXIT
sed '/^readelf -Wl "\$elf"$/a python -m quiver.vector_review --elf "$elf" --output "$STARTUP_RECORD"' rebuild.sh > "$probe"
grep -q 'python -m quiver.vector_review' "$probe"
bash "$probe" --readonly-trial
test -s "$STARTUP_RECORD"
