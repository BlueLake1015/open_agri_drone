"""Standalone 2331 alternative with four folded supports for the F9P study."""

import argparse
import json
import shutil
from math import isfinite
from pathlib import Path

from build123d import Face, Plane, Solid, Wire

from quiver.battery_bay import export
from quiver.bom import REPO_ROOT
from quiver.bores import groups
from quiver.part_review import single_body
from quiver.stock_assembly import reference, rescan

PROFILE = REPO_ROOT / "profiles/gnss-bridge.json"


def model(data):
    limits = {
        "deck_width_mm": (36, 40),
        "deck_depth_mm": (46, 50),
        "leg_width_mm": (9, 11),
        "wall_mm": (2.5, 4),
        "elbow_z_mm": (57, 66),
        "access_diameter_mm": (5, 7),
        "foot_x_mm": (25, 27),
        "foot_y_mm": (18, 19),
        "foot_diameter_mm": (3, 3.5),
    }
    if data.keys() != limits.keys() | {"deck_bores_mm"} or any(
        type(data[k]) not in (int, float) or not a <= data[k] <= b
        for k, (a, b) in limits.items()
    ):
        raise ValueError("invalid bridge dimensions")
    holes = data["deck_bores_mm"]
    if len(holes) != 5 or any(
        len(h) != 3
        or any(type(n) not in (int, float) or not isfinite(n) for n in h)
        or not 2 <= h[2] <= 5
        for h in holes
    ):
        raise ValueError("invalid deck holes")
    w, d, l, t, z, access, x, y, foot = (data[k] for k in limits)
    deck = Solid.make_box(w, d, 5.7, Plane((-w / 2, -d / 2, 75.9)))
    cutters = [
        Solid.make_cylinder(dia / 2, 8, Plane((a, b, 75))) for a, b, dia in holes
    ]
    legs = []
    # Section through each support. Overlap the deck near the two corners.
    outer = 38.35
    for side in (-1, 1):
        for end in (-1, 1):
            contour = [
                (x, 45.15),
                (outer, 45.15),
                (outer, z),
                (w / 2, 81.6),
                (w / 2 - 2, 81.6),
                (w / 2 - 2, 75.9),
                (outer - t, z - t),
                (outer - t, 50.15),
                (x, 50.15),
            ]
            path = Wire.make_polygon(
                [(side * a, end * y - l / 2, b) for a, b in contour], close=True
            )
            leg = Solid.extrude(Face(path), (0, l, 0))
            plane = Plane((side * x, end * y, 45.15))
            legs.extend([leg, Solid.make_cylinder(l / 2 - 0.5, 5, plane)])
            cutters.extend(
                [
                    Solid.make_cylinder(foot / 2, 5, plane),
                    Solid.make_cylinder(access / 2, 40, Plane((side * x, end * y, 51))),
                ]
            )
    body = single_body(deck.fuse(*legs).clean().cut(*cutters).clean())
    if sum(map(len, groups(body).values())) != 9:
        raise ValueError("expected nine full mounting holes")
    return body


def run(recipe, out, assembly=None, jobs=4):
    data = json.loads(recipe.read_text())
    body = model(data)
    out.mkdir(parents=True)
    record = export(body, out / "2331")
    (out / "bridge.json").write_text(
        json.dumps({"profile": data, "model": record, "status": "HOLD"}, indent=2)
        + "\n"
    )
    if assembly:
        variant, items, steps = reference(assembly, ["2331"], jobs)
        shutil.copyfile(assembly / "profile.yaml", out / "profile.yaml")
        steps[REPO_ROOT / items["2331"]["design_ref"]] = out / "2331.brep"
        return rescan(variant, steps, out, jobs, "F9P bridge trial", {"bridge": record})
    return 0


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--recipe", type=Path, default=PROFILE)
    cli.add_argument("--assembly", type=Path)
    cli.add_argument("--jobs", type=int, default=4)
    opt = cli.parse_args()
    raise SystemExit(run(opt.recipe, opt.output, opt.assembly, opt.jobs))
