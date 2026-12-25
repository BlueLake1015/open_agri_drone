"""Inspect vector addresses and the startup section in the read-only ELF and archive."""

import argparse
import json
import struct
import subprocess
from hashlib import sha256
from pathlib import Path

from quiver.bom import REPO_ROOT
from quiver.firmware_compare import REFERENCE, decode
from quiver.startup_check import BASE, COUNT, START, audit


def vectors(raw):
    words = struct.unpack_from(f"<{(START - BASE) // 4}I", raw)
    if words[0] != 0x24000600 or any(
        (x & 1) == 0 or not START + COUNT * 4 <= x - 1 < BASE + len(raw) - 1
        for x in words[1:]
    ):
        raise ValueError("unexpected stack or handler address")
    return {
        "stack": hex(words[0]),
        "reset": hex(words[1]),
        "handlers": len(words) - 1,
        "unique_targets": len(set(words[1:])),
        "table_sha256": sha256(raw[: START - BASE]).hexdigest(),
    }


def check(elf):
    constructors = audit(elf)
    if constructors != json.loads(
        (REPO_ROOT / "verification/digital/startup.json").read_text()
    ):
        raise ValueError("unexpected constructor table")
    package = json.loads(REFERENCE.read_bytes())
    raw = decode(package, "image", package["image_maxsize"])
    report = vectors(raw)
    sections = subprocess.check_output(["readelf", "-WS", elf], text=True).splitlines()
    (startup,) = [
        s.split("startup", 1)[1].split() for s in sections if " startup " in s
    ]
    if (
        startup[0] != "PROGBITS"
        or int(startup[1], 16) != BASE
        or int(startup[3], 16) != START - BASE
        or startup[5] != "AX"
    ):
        raise ValueError("unexpected startup section")
    offset = int(startup[2], 16)
    if elf.read_bytes()[offset : offset + START - BASE] != raw[: START - BASE]:
        raise ValueError("startup bytes changed")
    symbols = subprocess.check_output(["readelf", "-Ws", elf], text=True).splitlines()
    symbols = [
        s.split()
        for s in symbols
        if len(s.split()) >= 8
        and s.split()[0].endswith(":")
        and s.split()[0][:-1].isdigit()
    ]
    reset = sorted(
        s[7]
        for s in symbols
        if s[3] == "FUNC" and int(s[1], 16) | 1 == int(report["reset"], 16)
    )
    if not reset:
        raise ValueError("missing reset symbol")
    return dict(
        **report, reset_symbols=reset, image=constructors["image_sha256"], status="HOLD"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--elf", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    record = check(args.elf)
    with args.output.open("x") as stream:
        stream.write(json.dumps(record, indent=2) + "\n")
