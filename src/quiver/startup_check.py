"""Verify the read-only constructor table against the archived Pixhawk6C image."""

import argparse
import json
import struct
import subprocess
from hashlib import sha256
from pathlib import Path

from quiver.bom import REPO_ROOT
from quiver.firmware_compare import REFERENCE, decode

BASE = 0x08020000
START = 0x080202E0
COUNT = 40


def constructors(raw):
    pointers = struct.unpack_from(f"<{COUNT}I", raw, START - BASE)
    if any(
        not x & 1 or not START + 4 * COUNT <= x - 1 < BASE + len(raw) - 1
        for x in pointers
    ):
        raise ValueError("unexpected Thumb constructor entry")
    return pointers


def audit(elf):
    package = json.loads(REFERENCE.read_bytes())
    raw = decode(package, "image", package["image_maxsize"])
    section = json.loads(
        (REPO_ROOT / "verification/firmware-build/linker.json").read_text()
    )["readonly_trial"]
    if (
        sha256(raw).hexdigest() != section["images"]["arducopter.bin"]
        or elf.with_suffix(".bin").read_bytes() != raw
    ):
        raise ValueError("image mismatch")
    symbols = subprocess.check_output(["readelf", "-Ws", elf], text=True).splitlines()
    functions = {}
    addresses = {}
    for line in symbols:
        cols = line.split()
        if len(cols) >= 8 and cols[0].endswith(":") and cols[0][:-1].isdigit():
            address = int(cols[1], 16)
            addresses[cols[7]] = address
            if cols[3] == "FUNC" and cols[6] != "UND":
                functions[address | 1] = cols[7]
    if (
        addresses["__init_array_base__"] != START
        or addresses["__init_array_end__"] != START + 4 * COUNT
    ):
        raise ValueError("constructor boundary mismatch")
    pointers = constructors(raw)
    return {
        "status": "HOLD",
        "image_sha256": sha256(raw).hexdigest(),
        "start": hex(START),
        "end": hex(START + 4 * COUNT),
        "entries": [{"pointer": hex(x), "function": functions[x]} for x in pointers],
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--elf", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    record = audit(opt.elf)
    with opt.output.open("x") as stream:
        stream.write(json.dumps(record, indent=2) + "\n")
