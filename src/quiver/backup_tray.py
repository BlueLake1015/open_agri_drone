"""Build and screen a removable tray concept for the 54 mm backup GNSS envelope."""

import argparse
import json
from math import dist
from pathlib import Path

from build123d import Plane, Solid, import_brep, import_step

from quiver.battery_bay import export
from quiver.board_fit import common_volume, overlaps
from quiver.bom import REPO_ROOT
from quiver.part_review import single_body

PROFILE = REPO_ROOT / "profiles/backup-tray.json"
Z = 36.195
Y = 85.5
POSTS = {
    30: (-15.25, 70.25),
    82: (15.25, 70.25),
    92: (-15.25, 100.75),
    96: (15.25, 100.75),
}


def model(data):
    limits = {
        "plate_mm": (3.5, 6),
        "clearance_hole_mm": (3, 3.6),
        "counterbore_mm": (6, 7),
        "recess_mm": (1.5, 2.5),
        "radial_gap_mm": (0.2, 1.5),
        "lip_height_mm": (1, 4),
        "lip_wall_mm": (1.5, 3),
        "cable_window_mm": (8, 20),
    }
    if data.keys() != limits.keys() or any(
        type(data[k]) not in (int, float) or not a <= data[k] <= b
        for k, (a, b) in limits.items()
    ):
        raise ValueError("invalid tray dimensions")
    t, hole, bore, recess, gap, h, w, slot = (data[k] for k in limits)
    radius = 27 + gap
    plate = Solid.make_cylinder(radius + w, t + h, Plane((0, Y, Z)))
    cut = [
        Solid.make_cylinder(radius, h + 1, Plane((0, Y, Z + t))),
        Solid.make_box(slot, 12, h + 1, Plane((-slot / 2, Y - 33, Z + t))),
    ]
    for x, y in POSTS.values():
        cut.extend(
            [
                Solid.make_cylinder(hole / 2, t, Plane((x, y, Z))),
                Solid.make_cylinder(bore / 2, recess, Plane((x, y, Z + t - recess))),
            ]
        )
    return single_body(plate.cut(*cut).clean()), Solid.make_cylinder(
        27, 14.5, Plane((0, Y, Z + t))
    )


def screen(folder, cap, out, recipe=PROFILE):
    data = json.loads(recipe.read_text())
    tray, proxy = model(data)
    solids = import_brep(folder / "models/3310-placed.brep").solids()
    if len(solids) != 233 or abs(solids[195].bounding_box().min.Z - Z) > 1e-5:
        raise ValueError("unrecognized board")
    for i, xy in POSTS.items():
        b = solids[i].bounding_box()
        if dist((*xy, Z), (b.center().X, b.center().Y, b.max.Z)) > 1e-4:
            raise ValueError("standoff datum mismatch")
    others = {str(i): s for i, s in enumerate(solids) if not 195 <= i <= 205}
    others["cap"] = import_step(cap)
    hits = {}
    for name, obj in [("tray", tray), ("envelope", proxy)]:
        for i, s in others.items():
            if overlaps(s.bounding_box(), obj.bounding_box()):
                v = common_volume(obj, s)
                if v > 1e-6:
                    hits[name + "-" + i] = v
    if common_volume(proxy, tray) > 1e-6:
        raise ValueError("proxy intersects tray")
    out.mkdir(parents=True)
    record = {
        "profile": data,
        "neighbors": len(others),
        "overlap_mm3": hits,
        "model": export(tray, out / "tray"),
        "status": "HOLD",
    }
    (out / "tray.json").write_text(json.dumps(record, indent=2) + "\n")
    return int(bool(hits))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("assembly", "cap", "output"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--recipe", type=Path, default=PROFILE)
    args = cli.parse_args()
    raise SystemExit(screen(args.assembly, args.cap, args.output, args.recipe))
