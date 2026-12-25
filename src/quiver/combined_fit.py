"""Generate candidate drawings, check insert pockets and screen straight cable corridors."""

import argparse
from math import dist, pi
from pathlib import Path

from build123d import Plane, Solid, Vector, import_brep

from quiver.battery_bay import export
from quiver.board_fit import common_volume, overlaps, write_csv
from quiver.bom import REPO_ROOT
from quiver.bores import groups
from quiver.digital_sheets import render_parts
from quiver.network_review import read
from quiver.part_review import single_body
from quiver.supporting_structure.equipment_mount.assembly import _MAIN_PCB_MOUNT_DZ


def cables(models):
    from quiver.airframe_structure.beams.assembly import make_assembly as beam_model
    from quiver.airframe_structure.plates.assembly import make_assembly as plate_model

    bodies = [*beam_model().children[:3], plate_model().children[0]]
    shapes = [(b.label, b) for b in bodies]
    shapes.extend(
        [
            (
                "2311",
                import_brep(models / "2311-installed.brep").translate(
                    (0, 0, _MAIN_PCB_MOUNT_DZ)
                ),
            ),
            ("2312", import_brep(models / "2312-trial.brep")),
            ("2313", import_brep(models / "2313-trial.brep")),
        ]
    )
    obstacles = [
        (name, s, s.bounding_box()) for name, part in shapes for s in part.solids()
    ]
    cuts = {
        r["id"]: r["longest_mm"]
        for r in read(REPO_ROOT / "verification/harness-stock.csv")
    }
    for row in read(REPO_ROOT / "verification/combined/endpoints.csv"):
        a, b = [Vector(*(float(row[k + j]) for j in "xyz")) for k in "ab"]
        length = dist(a, b)
        for radius in (0.75, 1.5):
            probe = Solid.make_cylinder(radius, length, Plane(a, z_dir=b - a))
            hits = {}
            box = probe.bounding_box()
            for name, solid, bounds in obstacles:
                if overlaps(bounds, box):
                    volume = common_volume(solid, probe)
                    if volume > 1e-6:
                        hits[name] = hits.get(name, 0) + volume
            yield {
                "id": row["id"],
                "wire": row["wire"],
                "radius_mm": radius,
                "span_mm": round(length, 5),
                "cut_minus_span_mm": round(float(cuts[row["id"]]) - length, 5),
                "obstacles": " ".join(sorted(hits)),
                "overlap_mm3": round(sum(hits.values()), 7),
            }


def pocket(body, depth):
    if not 5.7 <= depth <= 6:
        raise ValueError("outside trial depth interval")
    targets = groups(body)["Z/4/5"]
    if len(targets) != 3:
        raise ValueError("expected three shallow bores")
    cutters = [
        Solid.make_cylinder(b.radius, depth, Plane(b.end - Vector(0, 0, depth)))
        for b in targets
    ]
    trial = single_body(body.cut(*cutters).clean())
    if (
        abs(body.volume - trial.volume - 3 * pi * 4 * (depth - 5)) > 1e-5
        or sum(map(len, groups(trial).values())) != 10
    ):
        raise ValueError("unexpected pocket removal")
    rows = []
    for b in targets:
        remaining = b.end.Z - depth + 20
        # Test that the entire nominal floor disk is solid, stopping short of both faces.
        probe = Solid.make_cylinder(
            b.radius, remaining - 0.002, Plane((b.start.X, b.start.Y, -19.999))
        )
        if abs(common_volume(trial, probe) - probe.volume) > 1e-5:
            raise ValueError("incomplete pocket floor")
        rows.append(
            {
                "x_mm": round(b.start.X, 5),
                "y_mm": round(b.start.Y, 5),
                "depth_mm": depth,
                "remaining_mm": round(remaining, 6),
            }
        )
    return trial, rows


def run(folder, out):
    models = folder / "models"
    parts = [
        ("2311", folder / "adapter/2311.brep", "Controller adapter"),
        ("2312", models / "2312-trial.brep", "Battery mount"),
        ("2313", models / "2313-trial.brep", "Battery cover"),
        ("2321", models / "2321.brep", "Sensor frame"),
        ("2331", models / "2331.brep", "F9P bridge"),
    ]
    render_parts(out, parts)
    rows = []
    for key, path, _ in parts:
        for group, bores in sorted(groups(single_body(import_brep(path))).items()):
            for bore in sorted(bores, key=lambda b: tuple(b.start)):
                rows.append(
                    dict(
                        part=key,
                        group=group,
                        **{
                            f"{end}_{axis}_mm": round(val, 7)
                            for end, point in (("start", bore.start), ("end", bore.end))
                            for axis, val in zip("xyz", point)
                        },
                    )
                )
    write_csv(out / "bores.csv", rows)
    body = single_body(import_brep(models / "2312-trial.brep"))
    trial, rows = pocket(body, 6)
    export(trial, out / "2312-pocket-only")
    write_csv(out / "pockets.csv", rows)
    write_csv(out / "cables.csv", list(cables(models)))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("out", type=Path)
    opt = cli.parse_args()
    run(opt.folder, opt.out)
