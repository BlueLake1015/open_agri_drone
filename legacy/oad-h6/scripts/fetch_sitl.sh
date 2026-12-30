#!/usr/bin/env bash
# Download the official ArduCopter SITL binary (x86_64 Linux) from
# firmware.ardupilot.org into third_party/ardupilot_sitl/.
#
# The stable build does NOT include the sprayer (its features.txt lists
# !HAL_SPRAYER_ENABLED), so this script also prints how to build a SITL binary
# with the sprayer enabled, which scripts/build_sitl_sprayer.sh automates.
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
      The published stable SITL build lists !HAL_SPRAYER_ENABLED, but that list is
      not reliable for this artefact - the sprayer really is present (verify with
      `python -m scripts.check_sitl_features`, which sets SPRAY_ENABLE and watches
      the simulated pump). If a future build really does drop it, build your own
      with scripts/build_sitl_sprayer.sh.

EOF

# Base SITL defaults from ArduPilot's own autotest (GPL-3.0, ArduPilot project).
# They calibrate the simulated IMUs/compasses and set RC ranges so the vehicle
# can pass arming checks. We keep them out of git (third_party/ is ignored).
BASE="$DEST/copter_base.parm"
curl -sSfL -o "$BASE" \
  "https://raw.githubusercontent.com/ArduPilot/ardupilot/master/Tools/autotest/default_params/copter.parm"
echo "base defaults: $BASE"
