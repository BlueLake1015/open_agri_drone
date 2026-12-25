"""Sample the recorded KiCad ground fills immediately adjacent to routed differential nets."""

import argparse
import cmath
import json
from collections import defaultdict
from hashlib import sha256
from math import ceil, radians
from pathlib import Path

from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT
from quiver.network_review import read

ROOT = REPO_ROOT / "verification"


def samples(a, b, n, center=None, sweep=None):
    if n < 1:
        raise ValueError("empty segment")
    if center is None:
        for i in range(n):
            yield a + (b - a) * ((i + 0.5) / n)
    else:
        if abs(center + (a - center) * cmath.exp(1j * sweep) - b) > 150:
            raise ValueError("arc endpoints differ by over 0.15 micrometre")
        for i in range(n):
            yield center + (a - center) * cmath.exp(1j * sweep * ((i + 0.5) / n))


def scan(path, key, proof):
    import pcbnew as p

    if (
        sha256(path.read_bytes()).hexdigest()
        != json.loads((ROOT / proof).read_text())["layout_sha256"]
    ):
        raise ValueError("trial artwork changed")
    board = p.LoadBoard(str(path))
    layers = (
        [p.F_Cu]
        + [
            board.GetLayerID(f"In{i}.Cu")
            for i in range(1, board.GetCopperLayerCount() - 1)
        ]
        + [p.B_Cu]
    )
    (zone,) = [z for z in board.Zones() if z.GetNetname() == "GND"]
    fills = [zone.GetFilledPolysList(layer) for layer in layers]
    if any(not f.OutlineCount() for f in fills):
        raise ValueError("unfilled layer")
    tracks = list(board.GetTracks())
    ground = [
        complex(*t.GetPosition())
        for t in tracks
        if t.GetNetname() == "GND"
        and isinstance(t, p.PCB_VIA)
        and t.GetViaType() == p.VIATYPE_THROUGH
    ]
    names = {
        r[side]
        for r in read(ROOT / "combined/signals.csv")
        if r["board"] == key
        for side in ("plus", "minus")
    }
    routes = defaultdict(list)
    vias = []
    for t in tracks:
        name = t.GetNetname()
        if name not in names:
            continue
        if isinstance(t, p.PCB_VIA):
            xy = complex(*t.GetPosition())
            distance = min(abs(xy - g) for g in ground) / 1e6
            vias.append(
                {
                    "board": key,
                    "net": name,
                    "x_mm": xy.real / 1e6,
                    "y_mm": xy.imag / 1e6,
                    "nearest_gnd_via_mm": round(distance, 6),
                }
            )
            continue
        a, b = complex(*t.GetStart()), complex(*t.GetEnd())
        arc = (
            (complex(*t.GetCenter()), radians(t.GetAngle().AsDegrees()))
            if isinstance(t, p.PCB_ARC)
            else ()
        )
        if t.GetLength() > 0:
            routes[name, layers.index(t.GetLayer())].append(
                (a, b, arc, t.GetLength() / 1e6)
            )
    report = []
    for (name, k), segments in sorted(routes.items()):
        adjacent = [fills[j] for j in (k - 1, k + 1) if 0 <= j < len(layers)]
        for pitch in (0.2, 0.05):
            total = uncovered = 0.0
            count = 0
            for a, b, arc, length in segments:
                n = ceil(length / pitch)
                total += length
                count += n
                for pos in samples(a, b, n, *arc):
                    point = p.VECTOR2I(round(pos.real), round(pos.imag))
                    if not any(z.Contains(point) for z in adjacent):
                        uncovered += length / n
            report.append(
                {
                    "board": key,
                    "net": name,
                    "layer": board.GetLayerName(layers[k]),
                    "max_pitch_mm": pitch,
                    "samples": count,
                    "trace_mm": round(total, 7),
                    "no_adjacent_fill_mm": round(uncovered, 7),
                }
            )
    return report, sorted(vias, key=lambda v: (v["net"], v["x_mm"], v["y_mm"]))


def run(folder, out):
    out.mkdir(parents=True)
    records, holes = [], []
    for key, pattern, proof in (
        ("3310", "landing/main_pcb", "digital/landing.json"),
        ("3320", "edge/battery_pcb", "battery-edge/board.json"),
    ):
        (path,) = (folder / pattern).glob("*.kicad_pcb")
        rows, vias = scan(path, key, proof)
        records.extend(rows)
        holes.extend(vias)
    write_csv(out / "ground.csv", records)
    write_csv(out / "transitions.csv", holes)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("boards", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    run(args.boards, args.out)
