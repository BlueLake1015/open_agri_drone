"""Perturb individual 3310 artwork placements and extract three converter-to-fuse routes."""

import argparse
import heapq
import json
import math
import re
import shutil
import subprocess
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from itertools import product
from pathlib import Path

from quiver.board_fit import write_csv
from quiver.board_spacing import LAYOUT, MOVES, SOURCE
from quiver.bom import REPO_ROOT

RAILS = [("PS1", "F3", "C9"), ("PS2", "F4", "C10"), ("U4", "F5", "C12")]


def route(board, ref, fuse, cap):
    import pcbnew as p

    def pad(key, num):
        return board.FindFootprintByReference(key).FindPadByNumber(str(num))

    a, b = pad(ref, 6), pad(fuse, 1)
    net = a.GetNetname()
    if (
        not net
        or b.GetNetname() != net
        or pad(cap, 1).GetNetname() != net
        or pad(cap, 2).GetNetname() != "GND"
    ):
        raise ValueError(f"{ref} topology changed")
    if any(z.GetNetname() == net for z in board.Zones()):
        raise ValueError("review parallel zone conduction")
    graph = {}
    for t in board.GetTracks():
        if t.GetNetname() != net or t.GetLayer() != p.F_Cu or isinstance(t, p.PCB_VIA):
            continue
        x, y = tuple(t.GetStart()), tuple(t.GetEnd())
        if x == y:
            continue
        length = p.ToMM(t.GetLength())
        width = p.ToMM(t.GetWidth())
        if length + 1e-5 < math.dist(x, y) * 1e-6 or width <= 0:
            raise ValueError("invalid track length")
        for i, j in ((x, y), (y, x)):
            graph.setdefault(i, []).append((j, length, width))
    todo = [(0, tuple(a.GetPosition()), 0, 0)]
    visited = set()
    while todo:
        length, node, squares, count = heapq.heappop(todo)
        if node in visited:
            continue
        visited.add(node)
        if b.HitTest(p.VECTOR2I(*node)):
            return {
                "ref": ref,
                "fuse": fuse,
                "cap": cap,
                "net": net,
                "segments": count,
                "length_mm": length,
                "squares": squares,
                "end_offset_mm": math.dist(node, tuple(b.GetPosition())) * 1e-6,
            }
        for end, d, w in graph[node]:
            heapq.heappush(todo, (length + d, end, squares + d / w, count + 1))
    raise ValueError(f"no front copper route to {fuse}")


def run(folder, cli, out):
    import pcbnew as p

    out.mkdir(parents=True)
    records = []
    (layout,) = folder.glob("*.kicad_pcb")
    report = json.loads(
        (REPO_ROOT / "verification/clearance-study/candidate.json").read_text()
    )
    for name, path, digest in (
        ("original", SOURCE / layout.name, LAYOUT),
        ("candidate", layout, report["layout_sha256"]),
    ):
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("unexpected layout")
        board = p.LoadBoard(str(path))
        records.extend(dict(version=name, **route(board, *group)) for group in RAILS)
    write_csv(out / "routes.csv", records)
    shutil.copytree(folder, out / "trial")
    target = out / "trial" / layout.name
    rows = []
    for i, (ref, x, y) in enumerate(
        [("control", 0, 0), *product(MOVES, (-0.1, 0.1), (-0.1, 0.1))]
    ):
        # Keep every other character including copper pours and footprint library data.
        text = layout.read_text()
        if i:
            (block,) = [
                b
                for b in re.findall(
                    r"^\t\(footprint .*?^\t\)$", text, re.MULTILINE | re.DOTALL
                )
                if f'(property "Reference" "{ref}"' in b
            ]
            hit = re.search(r"^\t\t\(at ([\d.]+) ([\d.]+)", block, re.MULTILINE)
            new = " ".join(
                str(Decimal(a) + Decimal(str(b))) for a, b in zip(hit.groups(), (x, y))
            )
            text = text.replace(
                block, block[: hit.start(1)] + new + block[hit.end(2) :]
            )
        target.write_text(text)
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
        if not data["kicad_version"].startswith("9.") or data["schematic_parity"]:
            raise ValueError("KiCad version or parity changed")
        counts = Counter(
            r["type"] for r in data["violations"] + data["unconnected_items"]
        )
        rows.append(
            {
                "ref": ref,
                "x_mm": x,
                "y_mm": y,
                "findings": sum(counts.values()),
                "types": " | ".join(f"{k} {v}" for k, v in sorted(counts.items())),
            }
        )
        if i == 0 and counts:
            raise ValueError(f"control changed {counts}")
    write_csv(out / "layout.csv", rows)
    shutil.rmtree(out / "trial")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("cli", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    run(args.folder, args.cli, args.output)
