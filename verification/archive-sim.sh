#!/usr/bin/env bash
# Build the pinned host simulator, then start each defaults case inside an isolated network namespace.
set -euo pipefail
cd "$(dirname "$0")/.."
dest=${1:?Use a new output directory}
waf_python=${2:?Specify the Python interpreter in the Waf environment}
waf_dir="$(cd "$(dirname "$waf_python")" && pwd)"
py="$(python3.12 -c 'import sys; print(sys.executable)')"
"$py" -m quiver.firmware_source
if [[ -n "$(git -C build/firmware-source status --porcelain --ignored)" ||
      -n "$(git -C build/firmware-source submodule foreach --quiet --recursive 'git status --porcelain --ignored')" ]]; then
    echo "Expected a clean firmware checkout" >&2
    exit 2
fi
mkdir "$dest"
work="$(cd "$dest" && pwd)"
cp -a build/firmware-source "$work/source"
(
    cd "$work/source"
    unset PYTHONPATH
    export PATH="$waf_dir:$PATH"
    export AP_BUILD_ROOT=.
    ./waf configure --board sitl --no-submodule-update
    ./waf copter "-j${JOBS:-4}"
    PYTHONPATH="$PWD/modules/mavlink" "$waf_dir/python" -B modules/mavlink/pymavlink/tools/mavgen.py \
        --lang Python3 --wire-protocol=2.0 --output ../dialect.py \
        modules/mavlink/message_definitions/v1.0/ardupilotmega.xml
) > "$work/build.log" 2>&1
unshare --net bash -eu -c '
    ip link set lo up
    ip link set lo multicast on
    ip route add 224.0.0.0/4 dev lo
    "$1" -m quiver.archive_sim "$2/source/build/sitl/bin/arducopter" "$2/dialect.py" --output "$2/results"
' _ "$py" "$work"
