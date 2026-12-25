"""Re-land the four J53 signal tracks on the moved 3310 candidate pads."""

import argparse
import gzip
import json
import re
import shutil
import subprocess
import uuid
from decimal import Decimal
from hashlib import sha256
from itertools import product
from pathlib import Path

from quiver.board_spacing import merge_zones
from quiver.bom import REPO_ROOT
from quiver.native_trial import drill_commands

# Preserve all bends and the three entering segments, shorten the fourth collinear tail.
PADS = [
    ("313.826509 169.829809", 325),
    ("315.594276 168.062042", 340),
    ("317.362042 166.294276", 333),
    ("319.129809 164.526509", 339),
]


def land(text):
    for point, net in PADS:
        (match,) = [
            s
            for s in re.findall(
                r"^\t\(segment\n.*?^\t\)$", text, re.MULTILINE | re.DOTALL
            )
            if f"(end {point})" in s and f"(net {net})" in s
        ]
        x, y = map(Decimal, point.split())
        offset = Decimal("0.45")
        end = f"{x + offset} {y - offset}"
        if net == 339:
            text = text.replace(match, match.replace(point, end))
        else:
            uid = uuid.uuid5(uuid.NAMESPACE_URL, f"quiver:3310:land:{net}")
            new = f'\t(segment\n\t\t(start {point})\n\t\t(end {end})\n\t\t(width 0.2)\n\t\t(layer "F.Cu")\n\t\t(net {net})\n\t\t(uuid "{uid}")\n\t)'
            text = text.replace(match, match + "\n" + new)
    return text


def recorded_fills(raw):
    """Apply the archived J53 zone delta. Verify both zone definitions and complete file."""
    path = REPO_ROOT / "verification/combined/landing-fills.json.gz"
    lines = raw.splitlines(keepends=True)
    for start, stop, replacement in reversed(
        json.loads(gzip.decompress(path.read_bytes()))
    ):
        lines[start:stop] = replacement
    text = merge_zones(raw, "".join(lines))
    digest = json.loads((REPO_ROOT / "verification/digital/landing.json").read_text())[
        "layout_sha256"
    ]
    if sha256(text.encode()).hexdigest() != digest:
        raise ValueError("unexpected J53 artwork or fills")
    return text


def run(folder, cli, out, *, recorded=False):
    import pcbnew as p

    record = json.loads(
        (REPO_ROOT / "verification/clearance-study/candidate.json").read_text()
    )
    (path,) = folder.glob("*.kicad_pcb")
    if sha256(path.read_bytes()).hexdigest() != record["layout_sha256"]:
        raise ValueError("unexpected source")
    out.mkdir(parents=True)
    target = out / "main_pcb" / path.name
    shutil.copytree(folder, target.parent)
    raw = land(path.read_text())
    target.write_text(raw)
    if recorded:
        text = recorded_fills(raw)
    else:
        board = p.LoadBoard(str(target))
        board.BuildListOfNets()
        if not p.ZONE_FILLER(board).Fill(board.Zones()) or not p.SaveBoard(
            str(target), board, True
        ):
            raise ValueError("could not update pours")
        text = merge_zones(raw, target.read_text())
    rows = []
    for i, (dx, dy) in enumerate([(0, 0), *product((-0.1, 0.1), repeat=2)]):
        (block,) = [
            b
            for b in re.findall(
                r"^\t\(footprint .*?^\t\)$", text, re.MULTILINE | re.DOTALL
            )
            if '(property "Reference" "J53"' in b
        ]
        at = re.search(r"^\t\t\(at ([\d.]+) ([\d.]+)", block, re.MULTILINE)
        pos = " ".join(
            str(Decimal(a) + Decimal(str(b))) for a, b in zip(at.groups(), (dx, dy))
        )
        target.write_text(
            text.replace(block, block[: at.start(1)] + pos + block[at.end(2) :])
        )
        result = out / f"{i}.json"
        subprocess.run(
            [
                cli,
                "pcb",
                "drc",
                "--all-track-errors",
                "--schematic-parity",
                "--format",
                "json",
                "-o",
                result,
                target,
            ],
            check=True,
        )
        data = json.loads(result.read_text())
        rows.append(
            {
                "x_mm": dx,
                "y_mm": dy,
                "unconnected": len(data["unconnected_items"]),
                "violations": sorted(v["type"] for v in data["violations"]),
            }
        )
        if data["schematic_parity"] or (
            not i and (data["unconnected_items"] or data["violations"])
        ):
            raise ValueError(f"review {result}")
    target.write_text(text)
    (out / "drills").mkdir()
    if drill_commands(cli, target, out / "drills") != record["drills"]:
        raise ValueError("drill change")
    (out / "landing.json").write_text(
        json.dumps(
            {
                "status": "HOLD",
                "trials": rows,
                "source": record["layout_sha256"],
                "layout_sha256": sha256(target.read_bytes()).hexdigest(),
                "drills": record["drills"],
            },
            indent=2,
        )
        + "\n"
    )
    (target.parent / "REVIEW_ONLY.md").write_text(
        "# HOLD for review\n\nTrial J53 routing on the 100 kΩ R8 hypothesis. Confirm electrical intent, routing and mechanical fit.\n"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("cli", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    run(args.folder, args.cli, args.output)
