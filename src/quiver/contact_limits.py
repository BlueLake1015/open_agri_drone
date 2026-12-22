"""Find interior witnesses for battery overlap in the exported STEP regions."""

import argparse
from math import isclose, isfinite
from pathlib import Path

from build123d import import_step

from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT
from quiver.network_review import read


def radical(n, base):
    result, weight = 0.0, 1.0
    while n:
        n, digit = divmod(n, base)
        weight /= base
        result += digit * weight
    return result


def witness(solid, samples=128):
    """Distance to the nearest boundary gives a conservative ball at an interior point."""
    if not solid.is_valid or solid.volume <= 0:
        raise ValueError("invalid intersection solid")
    box, faces = solid.bounding_box(), solid.faces()
    best = None
    for i in range(samples):
        if i == 0:
            point = tuple(solid.center())
        else:
            point = tuple(
                a + b * radical(i, base)
                for a, b, base in zip(box.min, box.size, (2, 3, 5))
            )
        if not solid.is_inside(point, tolerance=1e-7):
            continue
        radius = min(face.distance_to(point) for face in faces)
        if isfinite(radius) and radius > 0.00001 and (best is None or radius > best[0]):
            best = radius, point
    if not best:
        raise ValueError("no interior witness found")
    radius, point = best
    # Reserve 10 microns for exchange / classification noise. This margin
    # is a numerical assumption and cannot bound error in a supplier model.
    return point, max(0.0, radius - 0.01)


def study(folder):
    regions = read(REPO_ROOT / "verification/clearance-study/regions.csv")
    for part in sorted({r["left"][:4] for r in regions}):
        rows = [r for r in regions if r["left"].startswith(part)]
        shape = import_step(folder / f"{part}_against_3410.step")
        for piece in shape.solids():
            box = piece.bounding_box()
            (row,) = [
                r
                for r in rows
                if isclose(
                    piece.volume, float(r["volume_mm3"]), rel_tol=0.0002, abs_tol=1e-6
                )
                and all(
                    abs(x - float(r[k + "_mm"])) < 0.001
                    for k, x in zip(
                        ("xmin", "ymin", "zmin", "xmax", "ymax", "zmax"),
                        (*box.min, *box.max),
                    )
                )
            ]
            rows.remove(row)
            point, radius = witness(piece)
            print(part, row["region"], radius, flush=True)
            yield dict(
                part=part,
                region=row["region"],
                pack_solid=row["right_solid"],
                **{k + "_mm": round(v, 8) for k, v in zip("xyz", point)},
                radius_mm=round(radius, 7),
                relative_translation_limit_mm=round(2 * radius, 7),
            )
        if rows:
            raise ValueError("missing contact geometry")


def verify_native(run, witnesses):
    """Independently verify every recorded ball in BOTH original assembled solids."""
    from build123d import import_brep

    from quiver.common import read_binary
    from quiver.equipment.pcb.assembly import battery_board
    from quiver.review_package import read_run

    if read_run(run)[0] != "clearance-study":
        raise ValueError("use clearance profile")
    models = run / "models"
    parts = {
        k: import_brep(next(models.glob(k + "*.brep"))).solids()
        for k in ("2312", "2313")
    }
    parts["3320"] = battery_board().solids()
    pack = read_binary(models / "3410_battery.binbrep").solids()
    source = read(REPO_ROOT / "verification/clearance-study/regions.csv")
    lookup = {(r["left"][:4], r["region"]): r for r in source}
    for r in witnesses:
        region = lookup.pop((r["part"], r["region"]))
        p = tuple(float(r[k + "_mm"]) for k in "xyz")
        radii = []
        for body in (
            parts[r["part"]][int(region["left_solid"])],
            pack[int(region["right_solid"])],
        ):
            if not body.is_inside(p, tolerance=1e-7):
                raise ValueError(f"{r}: outside native solid")
            radii.append(min(f.distance_to(p) for f in body.faces()))
        limit = min(float(r["radius_mm"]), min(radii) - 0.01)
        if limit <= 0:
            raise ValueError("no interior margin")
        yield r | {
            "part_boundary_mm": round(radii[0], 7),
            "pack_boundary_mm": round(radii[1], 7),
            "radius_mm": round(limit, 7),
            "relative_translation_limit_mm": round(2 * limit, 7),
        }
    if lookup:
        raise ValueError("incomplete witnesses")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--native",
        type=Path,
        help="Check a previous witness CSV against this mechanical run",
    )
    parser.add_argument("--output", type=Path, required=True)
    opt = parser.parse_args()
    if opt.output.exists():
        parser.error("output already exists")
    rows = (
        verify_native(opt.native, read(opt.folder)) if opt.native else study(opt.folder)
    )
    write_csv(opt.output, list(rows))
