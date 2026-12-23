"""Measure registered rivet axes, propagate independent errors and compare complete assembly runs."""

import argparse
import json
from hashlib import sha256
from itertools import product
from math import hypot, isfinite, radians, sin
from pathlib import Path

from build123d import GeomType

from quiver.airframe_structure.beams.assembly import make_assembly
from quiver.board_fit import write_csv
from quiver.desk_build import compare
from quiver.network_review import read
from quiver.review_package import read_run


def interfaces(circles):
    plate_points = {}
    for row in circles:
        if float(row["diameter_mm"]) == 4.2:
            plate_points.setdefault(row["id"], []).append(
                tuple(float(row[k]) for k in ("dxf_x_mm", "dxf_y_mm"))
            )
    faces = {20: "1111", -20: "1112", -21: "1112", -121: "1113"}
    found = set()
    for i, beam in enumerate(make_assembly().children, 1):
        for edge in beam.edges():
            if (
                edge.geom_type != GeomType.CIRCLE
                or not edge.is_closed
                or abs(edge.radius - 2.1) > 1e-6
            ):
                continue
            x, y, z = edge.arc_center
            if round(z) not in faces or abs(round(z) - z) > 1e-5:
                continue
            key = faces[round(z)]
            distance, pt = min(
                (hypot(x - u, y - v), (u, v)) for u, v in plate_points[key]
            )
            if distance > 1 or (key, pt) in found:
                raise ValueError(f"{key} ambiguous or unmatched rivet")
            found.add((key, pt))
            yield {
                "plate": key,
                "beam": beam.label,
                "occurrence": i,
                "x_mm": pt[0],
                "y_mm": pt[1],
                "beam_x_mm": round(x, 7),
                "beam_y_mm": round(y, 7),
                "z_mm": round(z),
                "delta_mm": round(distance, 8),
                "radius_mm": round(hypot(x, y), 8),
            }


def residual(row, axis_error, angle, undersize, pin):
    if (
        not all(isfinite(x) for x in (axis_error, angle, undersize, pin))
        or min(axis_error, angle, undersize) < 0
        or not 0 < pin <= 4.2
        or angle > 180
    ):
        raise ValueError("invalid error or fastener diameter")
    # Two equal circular openings. A floating normal pin may translate in their common plane.
    demand = (
        float(row["delta_mm"])
        + 2 * axis_error
        + 2 * float(row["radius_mm"]) * sin(radians(angle) / 2)
    )
    return 4.2 - undersize - pin - demand


def budgets(rows):
    for e, rotation, d, p in product(
        (0, 0.025, 0.05, 0.10), (0, 0.01, 0.05), (0, 0.05), (4.0, 4.05)
    ):
        margins = [residual(r, e, rotation, d, p) for r in rows]
        yield {
            "axis_bound_each_mm": e,
            "relative_yaw_deg": rotation,
            "diameter_loss_each_mm": d,
            "pin_mm": p,
            "minimum_residual_mm": round(min(margins), 8),
            "positive": sum(m > 1e-9 for m in margins),
            "total": len(margins),
        }


def dimensions(folder):
    read_run(folder)
    data = {}
    for row in read(folder / "geometry/inspection.csv"):
        key = tuple(row[k] for k in ("id", "copy", "feature_id", "feature"))
        if key in data or Path(row["export"]).name != row["export"]:
            raise ValueError("duplicate or invalid drawing identity")
        data[key] = row
    for name, digest in {(r["export"], r["export_sha256"]) for r in data.values()}:
        if sha256((folder / "geometry" / name).read_bytes()).hexdigest() != digest:
            raise ValueError("changed drawing export")
    if not data:
        raise ValueError("no dimensions")
    return data


def revision(first, second):
    a, b = dimensions(first), dimensions(second)
    for k in sorted(a.keys() | b.keys()):
        old, new = a.get(k, {}), b.get(k, {})
        changed = [
            f
            for f in ("nominal_mm", "drawing_x_mm", "drawing_y_mm")
            if old.get(f) != new.get(f)
        ]
        same = old.get("export_sha256") == new.get("export_sha256")
        status = (
            "added"
            if not old
            else "removed"
            if not new
            else "dimension changed"
            if changed
            else ("same export" if same else "review new export")
        )
        yield {
            "id": k[0],
            "copy": k[1],
            "feature_id": k[2],
            "dimension": k[3],
            "status": status,
            "before_mm": old.get("nominal_mm"),
            "after_mm": new.get("nominal_mm"),
            "before_x": old.get("drawing_x_mm"),
            "before_y": old.get("drawing_y_mm"),
            "after_x": new.get("drawing_x_mm"),
            "after_y": new.get("drawing_y_mm"),
            "before_sha256": old.get("export_sha256"),
            "after_sha256": new.get("export_sha256"),
        }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("baseline", type=Path)
    cli.add_argument("candidate", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    pairs = list(interfaces(read(opt.baseline / "geometry/circles.csv")))
    if len(pairs) != 46:
        raise ValueError(f"expected 46 axes, got {len(pairs)}")
    diff = list(revision(opt.baseline, opt.candidate))
    report = compare(opt.candidate)
    opt.output.mkdir(parents=True)
    write_csv(opt.output / "axes.csv", pairs)
    write_csv(opt.output / "budgets.csv", list(budgets(pairs)))
    write_csv(opt.output / "drawing-changes.csv", diff)
    (opt.output / "collisions.json").write_text(json.dumps(report, indent=2) + "\n")
