#!/usr/bin/env bash
# Download the official ArduCopter SITL binary (x86_64 Linux) from
# firmware.ardupilot.org into third_party/ardupilot_sitl/.
#
# The spray work needs a binary with the sprayer compiled in
# (HAL_SPRAYER_ENABLED). The published stable build has it despite what its
# features.txt says; if yours does not, build your own - see the note printed
# at the end.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="$REPO_ROOT/third_party/ardupilot_sitl"
BRANCH="${1:-stable}"
URL="https://firmware.ardupilot.org/Copter/${BRANCH}/SITL_x86_64_linux_gnu"

mkdir -p "$DEST"
echo "Downloading ArduCopter SITL ($BRANCH) ..."
curl -sSfL -o "$DEST/arducopter" "$URL/arducopter"
curl -sSfL -o "$DEST/features.txt" "$URL/features.txt"
curl -sSfL -o "$DEST/firmware-version.txt" "$URL/firmware-version.txt"
curl -sSfL -o "$DEST/git-version.txt" "$URL/git-version.txt"
chmod +x "$DEST/arducopter"

echo
echo "version : $(cat "$DEST/firmware-version.txt")"
echo "sha256  : $(sha256sum "$DEST/arducopter" | cut -d' ' -f1)"
echo "binary  : $DEST/arducopter"

cat <<'EOF'

NOTE on features.txt: it lists features the build EXCLUDES (lines start with "!").
The published stable SITL build lists !HAL_SPRAYER_ENABLED, yet the sprayer is
really there. To check, run any mission from scripts/run_mission.py and look
for a pump value in flight.csv; to be sure of it, build your own:

    git clone --recursive https://github.com/ArduPilot/ardupilot
    cd ardupilot && ./waf configure --board sitl && ./waf copter
    # the sprayer is the SPRAYER feature (HAL_SPRAYER_ENABLED) in
    # Tools/scripts/build_options.py, on by default for SITL

Then point OAD_SITL_BIN at build/sitl/bin/arducopter.

EOF

