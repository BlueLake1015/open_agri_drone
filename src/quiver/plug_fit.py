"""Nominal rectangular connector envelopes at three hypothetical insertion depths."""

import argparse
import json
from pathlib import Path

import numpy as np
from build123d import Compound, Plane, Solid, Vector, export_step

from quiver.board_fit import common_volume, overlaps, write_csv
from quiver.exit_paths import DEFAULT, ROOT, geometry, installed, screen
from quiver.network_review import read

# Part, solid index and local width / height / insertion axes in aircraft coordinates.
SITES = {
    ("HAR-0002", "A"): ("3320", 91),
    ("HAR-0002", "B"): ("3310", 113),
    ("HAR-0003", "A"): ("3320", 13),
    ("HAR-0003", "B"): ("3310", 85),
}
WIDTH = {"1704857": 11.1, "1704858": 13.6, "1704859": 16.1}


def envelope(row):
    """Recover a box from its recorded free-end center for the review STEP."""
    s = 1 if row["harness"] == "HAR-0002" else -1
    x, z = axes(row["end"], s)
    center = Vector(*(float(row["exit_" + k + "_mm"]) for k in "xyz"))
    width = float(row["width_mm"])
    body = Solid.make_box(
        width,
        5,
        15,
        Plane(center - z * 15 - x * (width / 2) - z.cross(x) * 2.5, x_dir=x, z_dir=z),
    )
    body.label = row["harness"] + "-" + row["end"]
    return body


def axes(end, s):
    if end == "A":
        return Vector(1, 0, 0), Vector(0, 0, 1)
    return Vector(1, -s, 0).normalized(), Vector(-s, -1, 0).normalized()


def plugs(parts, depth):
    if depth not in (3, 5, 7):
        raise ValueError("unreviewed insertion depth")
    labels = {(r["id"], r["end"]): r for r in read(ROOT / "harness-terminals.csv")}
    for (name, end), (key, index) in SITES.items():
        row = labels[name, end]
        width = WIDTH[row["plug"]]
        ((instance, board),) = [v for v in parts.items() if v[0].startswith(key)]
        header = board.solids()[index]
        s = 1 if name == "HAR-0002" else -1
        x, z = axes(end, s)
        y = z.cross(x)
        vertices = np.array([tuple(v.center()) for v in header.vertices()])
        projected = vertices @ np.array([tuple(axis) for axis in (x, y, z)]).T
        lo, hi = projected.min(axis=0), projected.max(axis=0)
        if abs(hi[0] - lo[0] - width - 4.5) > 0.001:
            raise ValueError("header mismatch")
        start = (
            x * float((lo[0] + hi[0] - width) / 2)
            + y * float((lo[1] + hi[1] - 5) / 2)
            + z * float(hi[2] - depth)
        )
        body = Solid.make_box(width, 5, 15, Plane(start, x_dir=x, z_dir=z))
        body.label = name + "-" + end
        center = start + x * (width / 2) + y * 2.5 + z * 15
        yield (
            body,
            {
                "harness": name,
                "end": end,
                "plug": row["plug"],
                "width_mm": width,
                "depth_mm": depth,
                "header": instance,
                "index": index,
                "exit_x_mm": round(center.X, 6),
                "exit_y_mm": round(center.Y, 6),
                "exit_z_mm": round(center.Z, 6),
                "source": row["source"],
            },
        )


def adjust(profile, depth):
    if depth not in (3, 5, 7):
        raise ValueError("unreviewed insertion depth")
    return {
        k: v + 5 - depth
        if k in ("battery_z_mm", "j43_offset_mm", "j46_offset_mm")
        else v
        for k, v in profile.items()
    }


def wire_boxes(parts, folder, depth):
    profile = adjust(json.loads(DEFAULT.read_text()), depth)
    paths = geometry(profile)
    boxes = list(plugs(parts, depth))
    rows = []
    for key, (p, e, w) in paths.items():
        for b, r in boxes:
            distance = None
            if key.startswith(r["harness"]):
                end = p[0] if r["end"] == "A" else p[-1]
                delta = end - [r["exit_" + k + "_mm"] for k in "xyz"]
                along = (
                    delta[2]
                    if r["end"] == "A"
                    else (np.sign(end[0]) * delta[0] + delta[1]) / np.sqrt(2)
                )
                if (
                    abs(along) > 1e-5
                    or (r["end"] == "A" and abs(delta[1]) > 1e-5)
                    or (r["end"] == "B" and abs(delta[2]) > 1e-5)
                ):
                    raise ValueError("end is off the plug plane")
                distance = round(float(np.linalg.norm(delta)), 6)
                if distance + profile["radius_mm"] > r["width_mm"] / 2:
                    raise ValueError("wire exceeds plug width")
            vol = (
                common_volume(w, b)
                if overlaps(w.bounding_box(), b.bounding_box())
                else 0
            )
            rows.append(
                {
                    "path": key,
                    "box": b.label,
                    "depth_mm": depth,
                    "offset_mm": distance,
                    "overlap_mm3": round(vol, 7),
                }
            )
    write_csv(folder / f"wire-boxes-{depth}.csv", rows)
    return int(any(r["overlap_mm3"] > 1e-6 for r in rows))


def pilot(parts, folder):
    folder.mkdir(parents=True)
    records = []
    for depth in (3, 5, 7):
        group = list(plugs(parts, depth))
        if depth == 5 and not export_step(
            Compound(children=[b for b, r in group], label="Plug boxes HOLD"),
            folder / "plugs.step",
        ):
            raise ValueError("STEP export failed")
        for b, r in group:
            box = b.bounding_box()
            hits = {}
            for name, part in parts.items():
                for j, solid in enumerate(part.solids()):
                    if (name, j) == (r["header"], r["index"]):
                        continue
                    if overlaps(box, solid.bounding_box(optimal=False)):
                        volume = common_volume(b, solid)
                        if volume > 1e-6:
                            hits[f"{name}/{j}"] = round(volume, 6)
            for other, _ in group:
                if other is not b and overlaps(box, other.bounding_box()):
                    volume = common_volume(b, other)
                    if volume > 1e-6:
                        hits[other.label] = round(volume, 6)
            records.append(dict(**r, clashes=json.dumps(hits, sort_keys=True)))
            print(records[-1], flush=True)
    write_csv(folder / "plugs.csv", records)
    status = int(any(r["clashes"] != "{}" for r in records))
    for depth in (3, 5, 7):
        status |= wire_boxes(parts, folder, depth)
        status |= screen(
            parts,
            adjust(json.loads(DEFAULT.read_text()), depth),
            folder / f"depth-{depth}",
        )
    return status


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "cad", "out"):
        cli.add_argument(name, type=Path)
    opt = cli.parse_args()
    raise SystemExit(pilot(installed(opt.reference, opt.cad), opt.out))
