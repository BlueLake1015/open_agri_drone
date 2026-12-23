"""Rebuild the bare 3320 from a sketch and screen independent pose perturbations."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from math import hypot, isfinite
from multiprocessing import get_context
from pathlib import Path

from build123d import Axis, Solid, export_brep, export_step, import_brep, import_step

from quiver.board_fit import common_volume, compare_body, write_csv
from quiver.bom import REPO_ROOT
from quiver.bores import groups
from quiver.common import read_binary
from quiver.frame import number, sketch_face
from quiver.part_review import single_body

DEFAULT = REPO_ROOT / "profiles/3320-substrate.json"


def substrate(recipe, cut=True):
    if set(recipe) != {"sketch", "thickness_mm", "corner_mm"}:
        raise ValueError("unexpected substrate inputs")
    t = number(recipe["thickness_mm"])
    w, d = map(number, recipe["corner_mm"])
    if not (0 < t <= 4 and 3.5 <= w <= 4.6 and 3.5 <= d <= 4.6):
        raise ValueError("check thickness and corner dimensions")
    sketch = recipe["sketch"].copy()
    if cut:
        # Split the front and both sides at the two new chords.
        lines = list(sketch["outline"])
        lines.remove([[41.75, -151.75], [-41.75, -151.75]])
        lines.append([[41.75 - w, -151.75], [w - 41.75, -151.75]])
        for sign in (-1, 1):
            x = sign * 41.75
            a, b = [x, -140.9], [x, -151.75]
            lines.remove([a, b] if sign > 0 else [b, a])
            end = [x, d - 151.75]
            lines.extend([[a, end], [end, [sign * (41.75 - w), -151.75]]])
        sketch["outline"] = lines
    face = sketch_face("-Z", sketch)
    if len(face.inner_wires()) != 161:
        raise ValueError("expected 161 openings")
    return single_body(Solid.extrude(face, (0, 0, t)))


def build(recipe, out, board=None):
    out.mkdir(parents=True)
    records = {}
    for version in ("original", "trial"):
        body = substrate(recipe, version == "trial")
        step = out / (version + ".step")
        if not export_step(body, step) or not export_brep(
            body, out / (version + ".brep")
        ):
            raise ValueError("substrate export failed")
        matches = {"round_trip": compare_body(body, single_body(import_step(step)))}
        if board:
            reference = single_body(import_step(board / step.name)).translate(
                (-150, -1, -11.8)
            )
            matches["kicad"] = compare_body(body, reference)
        if any(m["status"] != "match" for m in matches.values()):
            raise ValueError(f"{version} shape mismatch {matches}")
        records[version] = matches
    (out / "check.json").write_text(
        json.dumps(dict(status="HOLD", **records), indent=2) + "\n"
    )


def poses():
    yield (0, 0, 0, 0)
    for bound in (0.025, 0.05, 0.1):
        yield from product((-bound, bound), repeat=4)


def screen(task):
    path, pack, mount, pose = task
    x, y, z, yaw = pose
    board = single_body(import_brep(path))
    pivot = Axis((0, -64, 0), (0, 0, 1))
    moved = board.rotate(pivot, yaw).translate((x, y, z))
    plug = read_binary(pack).solids()[18]
    gap = moved.distance_to(plug)
    overlap = common_volume(moved, plug)
    if not isfinite(gap) or gap < 0 or (gap > 1e-5 and overlap > 1e-6):
        raise ValueError("inconsistent plug proximity")
    posts = groups(single_body(import_brep(mount)))["Z/4/5"]
    holes = groups(moved)["Z/4.2/1.51"]
    if len(holes) != 3 or len(posts) != 3:
        raise ValueError("expected three PCB mounting axes")
    offsets = [
        min(hypot(h.start.X - p.start.X, h.start.Y - p.start.Y) for p in posts)
        for h in holes
    ]
    return {
        "x_mm": x,
        "y_mm": y,
        "z_mm": z,
        "yaw_deg": yaw,
        "plug_gap_mm": round(gap, 8),
        "overlap_mm3": round(overlap, 8),
        "max_post_offset_mm": round(max(offsets), 8),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--recipe", type=Path, default=DEFAULT)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument(
        "--board", type=Path, help="KiCad exports to verify in local board coordinates"
    )
    cli.add_argument("--pack", type=Path)
    cli.add_argument("--mount", type=Path)
    cli.add_argument("--jobs", type=int, default=4)
    args = cli.parse_args()
    if bool(args.pack) != bool(args.mount):
        cli.error("specify both pack and mount for pose screening")
    build(json.loads(args.recipe.read_text()), args.output, args.board)
    if args.pack:
        tasks = [
            (args.output / "trial.brep", args.pack, args.mount, p) for p in poses()
        ]
        with ProcessPoolExecutor(args.jobs, mp_context=get_context("spawn")) as workers:
            write_csv(args.output / "poses.csv", list(workers.map(screen, tasks)))
    print("HOLD. Bare substrate only.")
