"""Cross-check each of the twelve 3320 contact positions in the fixed pack model."""

import argparse
import json
from collections import defaultdict
from itertools import pairwise
from math import isclose
from pathlib import Path
from statistics import mean

from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT

from quiver.board_fit import common_solids, common_volume, write_csv
from quiver.bom import REPO_ROOT
from quiver.clearance import tool
from quiver.common import read_binary
from quiver.desk_build import REFERENCE
from quiver.drill_history import BOARD, locations
from quiver.equipment.pcb.assembly import battery_board
from quiver.network_review import read
from quiver.stock_assembly import reference


def centers():
    # The plotted and assembled X datums agree. Only use X to identify the columns.
    columns = defaultdict(list)
    for (x, _), (ref, pin, _) in locations(
        (BOARD / "Front_PCB.kicad_pcb").read_text()
    ).items():
        columns[ref, pin].append(float(x))
    if len(columns) != 12 or any(len(xs) != 10 for xs in columns.values()):
        raise ValueError("unexpected connector pattern")
    return {key: mean(xs) for key, xs in columns.items()}


def inside(classifier, point):
    classifier.Perform(gp_Pnt(*point), 1e-6)
    if classifier.State() not in (TopAbs_IN, TopAbs_OUT):
        raise ValueError("ambiguous probe point")
    return classifier.State() == TopAbs_IN


def models(folder):
    _, items, steps = reference(folder, ["2312", "2313"], 1)
    pack = read_binary(steps[REPO_ROOT / items["3410"]["design_ref"]]).solids()[17]
    board = battery_board().solids()
    if not pack.is_valid or len(board) != 173:
        raise ValueError("review changed pack or board geometry")
    return board, pack


def split_check(folder):
    """J9 P2 disappears in the whole-body Boolean. Keep each partition result separate."""
    board, pack = models(folder)
    body = board[166]
    witness = [-25.9, -159.2, -5.2, -25.5, -158.8, -4.8]
    cube = tool(witness)
    covered = [common_volume(cube, s) for s in (body, pack)]
    if not all(isclose(vol, cube.volume, abs_tol=1e-8) for vol in covered):
        raise ValueError("J9 P2 interior cube changed")
    results = []
    for cuts in ([-164, -154], [-164, -158, -154], [-164, -160, -157, -154]):
        pieces = []
        for low, high in pairwise(cuts):
            (pin,) = common_solids(body, tool([-27, low, -11, -24, high, 0]))
            volume = common_volume(pin, pack)
            pieces.append(
                {
                    "y_mm": [low, high],
                    "pin_mm3": round(pin.volume, 8),
                    "overlap_mm3": round(volume, 8),
                }
            )
        results.append(
            {
                "slabs": pieces,
                "pin_mm3": round(sum(r["pin_mm3"] for r in pieces), 7),
                "overlap_mm3": round(sum(r["overlap_mm3"] for r in pieces), 7),
            }
        )
    if max(r["pin_mm3"] for r in results) - min(r["pin_mm3"] for r in results) > 1e-5:
        raise ValueError("inconsistent contact partitions")
    return {
        "status": "HOLD",
        "reference": "J9 P2",
        "cube_bounds_mm": witness,
        "cube_mm3": round(cube.volume, 8),
        "inside_166_mm3": round(covered[0], 8),
        "inside_17_mm3": round(covered[1], 8),
        "partitions": results,
    }


def probe(folder):
    board, pack = models(folder)
    case = BRepClass3d_SolidClassifier(pack.wrapped)
    columns = centers()
    regions = [
        r
        for r in read(REFERENCE / "regions.csv")
        if r["left"].startswith("3320")
        and r["left_solid"] in ("146", "166")
        and r["right_solid"] == "17"
    ]
    for i in (166, 146):
        pins = common_solids(board[i], tool([-35, -170, -11, 35, -154, 0]))
        if len(pins) != 6:
            raise ValueError("expected six protrusions per connector")
        connector = BRepClass3d_SolidClassifier(board[i].wrapped)
        for pin in sorted(pins, key=lambda s: s.center().X):
            x = pin.center().X
            (key,) = [k for k, v in columns.items() if abs(v - x) < 0.05]
            nominal = columns.pop(key)
            hits = [
                r
                for r in regions
                if int(r["left_solid"]) == i
                and float(r["xmin_mm"]) < x < float(r["xmax_mm"])
            ]
            for r in hits:
                regions.remove(r)
            clipped = common_volume(pin, pack)
            points = [(x, y, z) for y in (-156, -159, -161) for z in (-3, -5, -7)]
            common = [p for p in points if inside(connector, p) and inside(case, p)]
            row = {
                "reference": key[0],
                "pin": key[1],
                "board_solid": i,
                "plot_x_mm": nominal,
                "center_x_mm": round(x, 7),
                "assembly_regions": len(hits),
                "assembly_mm3": round(sum(float(r["volume_mm3"]) for r in hits), 7),
                "clipped_mm3": round(clipped, 7),
                "inside_both_of_9": len(common),
                "first_y_mm": common[0][1] if common else None,
                "first_z_mm": common[0][2] if common else None,
            }
            yield row
    if columns or regions:
        raise ValueError("unmatched contact evidence")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reference", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument(
        "--split", action="store_true", help="write partition check JSON for J9 P2"
    )
    opt = cli.parse_args()
    if opt.output.exists():
        cli.error("choose a new path")
    if opt.split:
        opt.output.write_text(
            json.dumps(split_check(opt.reference), indent=2, allow_nan=False) + "\n"
        )
    else:
        write_csv(opt.output, list(probe(opt.reference)))
