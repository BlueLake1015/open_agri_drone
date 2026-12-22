#!/usr/bin/env bash
# Rebuild and compare locally. No device or uploader is used.
set -euo pipefail
cd "$(dirname "$0")/../.."
root=$PWD
case "${1:-}" in
    ""|--readonly-trial) ;;
    *) echo "usage: $0 [--readonly-trial]" >&2; exit 2 ;;
esac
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
    if [[ ${1:-} == --readonly-trial ]]; then
        # Modify only the generated copy inside this temporary build.
        link=build/Pixhawk6C/common.ld
        cmp "$link" libraries/AP_HAL_ChibiOS/hwdef/common/common.ld
        grep -q '^    constructors : ALIGN(4) SUBALIGN(4)$' "$link"
        sed -i 's/^    constructors :/    .init_array (READONLY) :/' "$link"
    fi
    ./waf copter -j"${JOBS:-4}"
)
bin="$work/source/build/Pixhawk6C/bin"
elf="$bin/arducopter"
readelf -Wl "$elf"
readelf -WS "$elf" | grep -E ' constructors | \.init_array | startup | \.text '
if [[ ${1:-} == --readonly-trial ]]; then
    readelf -Wl "$elf" > "$work/segments.txt"
    readelf -WS "$elf" > "$work/sections.txt"
    grep -Eq ' \.init_array +INIT_ARRAY .* A +' "$work/sections.txt"
    grep -Eq 'LOAD .* R E ' "$work/segments.txt"
    if grep -Eq 'LOAD .* RWE ' "$work/segments.txt"; then
        echo 'Trial still contains an RWX segment' >&2
        exit 1
    fi
fi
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
