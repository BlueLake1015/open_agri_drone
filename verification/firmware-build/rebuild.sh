#!/usr/bin/env bash
# Rebuild and compare locally. No device or uploader is used.
set -euo pipefail
cd "$(dirname "$0")/../.."
root=$PWD
recipe=$root/verification/firmware-build
cache=${ARM_CACHE:-$root/build/arm-cache}
python -m quiver.firmware_source
mkdir -p "$cache"
work=$(mktemp -d "$root/build/rebuild.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
base=arm-gnu-toolchain-14.3.rel1
linux=$base-x86_64-arm-none-eabi
darwin=$base-darwin-arm64-arm-none-eabi
for name in "$linux" "$darwin"; do
    file=$name.tar.xz
    if [[ ! -f $cache/$file ]]; then
        curl --fail --location --retry 2 -o "$work/$file" \
            "https://developer.arm.com/-/media/Files/downloads/gnu/14.3.rel1/binrel/$file"
        mv -n "$work/$file" "$cache/$file"
    fi
done
(cd "$cache" && sha256sum --check "$recipe/archives.sha256")
tar -xJf "$cache/$linux.tar.xz" -C "$work" --no-same-owner
# These two libraries contain ARM object files. Never execute a macOS host tool.
lib=arm-none-eabi/lib/thumb/v7e-m+dp/hard
tar -xJf "$cache/$darwin.tar.xz" -C "$work" --no-same-owner \
    "$darwin/$lib/libc_nano.a" "$darwin/$lib/libm.a"
cp "$work/$darwin/$lib/"*.a "$work/$linux/$lib/"
python -m venv "$work/env"
"$work/env/bin/python" -m pip install -r "$recipe/requirements.txt"
# Refuse cached build products even when Git normally ignores them.
(
    cd build/firmware-source
    test -z "$(git status --porcelain --ignored)"
    git submodule foreach --quiet --recursive 'test -z "$(git status --porcelain --ignored)"'
)
cp -a build/firmware-source "$work/source"
(
    cd "$work/source"
    export PATH="$work/$linux/bin:$work/env/bin:$PATH"
    unset PYTHONPATH
    arm-none-eabi-gcc --version
    ./waf configure --board Pixhawk6C --no-submodule-update --extra-hwdef "$recipe/quiver.hwdef"
    ./waf copter -j"${JOBS:-4}"
)
bin="$work/source/build/Pixhawk6C/bin"
# Waf emits JSON without a final line feed. Keep its original hash visible.
(cd "$bin" && sha256sum arducopter.apj)
{ cat "$bin/arducopter.apj"; printf '\n'; } > "$bin/archived-format.apj"
python -m quiver.firmware_compare "$bin/archived-format.apj"
cmp "$bin/arducopter.bin" <(python -c 'from quiver.firmware_compare import REFERENCE, decode
import json, sys
p = json.loads(REFERENCE.read_bytes())
sys.stdout.buffer.write(decode(p, "image", p["image_maxsize"]))')
cmp "$bin/arducopter.abin" docs/Operations/firmware/arducopter-pixhawk6c.abin
(cd "$bin" && sha256sum archived-format.apj arducopter.abin arducopter.bin)
