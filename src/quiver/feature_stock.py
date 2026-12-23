"""Decompose the molded PT3 prints into native unbored solids and independent machining features."""

import argparse
import json
from hashlib import sha256
from math import isclose, isfinite, pi
from pathlib import Path
from tempfile import TemporaryDirectory

from build123d import GeomType, SkipClean, Vector, export_brep, import_brep, import_step

from quiver.bom import REPO_ROOT, load_bom
from quiver.bores import Bore, groups
from quiver.part_review import printable_body, single_body

KEYS = ("2211", "2311", "2312", "2313", "2321", "2331", "2333", "2411", "2412")


def volume(body):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(body.wrapped, props, 1e-8)
    return props.Mass()


def check_cylinders(body, targets):
    """Boolean operations can split either rim at the seam in the old blank."""
    from build123d import CenterOf

    faces = [
        f
        for f in body.faces()
        if f.geom_type == GeomType.CYLINDER
        and (f.center() - f.center(CenterOf.MASS)).dot(f.normal_at()) < 0
    ]
    for b in targets:
        for i, f in enumerate(faces):
            if abs(f.radius - b.radius) > 1e-6 or not isclose(
                f.area, 2 * pi * b.radius * b.length, rel_tol=1e-6
            ):
                continue
            arcs = [e for e in f.edges() if e.geom_type == GeomType.CIRCLE]
            if all(
                isclose(
                    sum(e.length for e in arcs if (e.arc_center - p).length < 1e-5),
                    2 * pi * b.radius,
                    rel_tol=1e-6,
                )
                for p in (b.start, b.end)
            ):
                faces.pop(i)
                break
        else:
            raise ValueError(f"interrupted or missing cylinder at {b.start}")


def oblique(body):
    """Recover complete inward cylinders with two circular rims away from global axes."""
    from build123d import CenterOf

    for face in body.faces():
        if (
            face.geom_type != GeomType.CYLINDER
            or (face.center() - face.center(CenterOf.MASS)).dot(face.normal_at()) >= 0
        ):
            continue
        rims = [
            e.arc_center
            for e in face.edges()
            if e.geom_type == GeomType.CIRCLE and e.is_closed
        ]
        if len(rims) != 2:
            continue
        a, b = sorted(rims, key=lambda p: tuple(round(c, 6) for c in p))
        span = b - a
        if max(map(abs, span.normalized())) > 1 - 1e-10:
            continue
        if isclose(face.area, 2 * pi * face.radius * span.length, rel_tol=1e-7):
            yield Bore(a, b, face.radius, "O")


def extract(key, folder):
    if key not in KEYS:
        raise ValueError("unsupported molded body")
    source = REPO_ROOT / load_bom().by_id()[key].design_ref
    digest = sha256(source.read_bytes()).hexdigest()
    with TemporaryDirectory() as tmp:
        body = printable_body(key, import_step(source), digest, Path(tmp))
    features = {}
    plugs = []
    patterns = groups(body)
    for bore in oblique(body):
        patterns.setdefault(bore.key, []).append(bore)
    for group, bores in sorted(patterns.items()):
        for i, bore in enumerate(sorted(bores, key=lambda b: tuple(b.start)), 1):
            features[f"{group}/{i}"] = {
                "axis": bore.axis,
                **(
                    {"direction": list((bore.end - bore.start).normalized())}
                    if bore.axis == "O"
                    else {}
                ),
                "start": list(bore.start),
                "depth": bore.length,
                "diameter": bore.radius * 2,
            }
            plugs.append(bore.cylinder(bore.radius * 2))
    if not plugs:
        raise ValueError("no removable features")
    with SkipClean():
        blank = single_body(body.fuse(*plugs))
    if not isclose(
        volume(blank),
        volume(body) + sum(p.volume for p in plugs),
        abs_tol=0.02,
        rel_tol=1e-6,
    ):
        raise ValueError(f"{key} inconsistent tool volume")
    stock = folder / (key + ".brep")
    if not export_brep(blank, stock):
        raise ValueError("stock export failed")
    spec = {
        "part": key,
        "source_sha256": digest,
        "stock_sha256": sha256(stock.read_bytes()).hexdigest(),
        "source_volume_mm3": volume(body),
        "source_area_mm2": body.area,
        "bores": features,
    }
    (folder / (key + ".json")).write_text(
        json.dumps(spec, indent=2, allow_nan=False) + "\n"
    )
    return spec


def parse(row):
    required = {"axis", "start", "depth", "diameter"}
    if row.get("axis") == "O":
        required.add("direction")
    if set(row) != required or row["axis"] not in ("X", "Y", "Z", "O"):
        raise ValueError("incomplete bore")
    start, diameter, depth = row["start"], row["diameter"], row["depth"]
    if (
        len(start) != 3
        or any(
            type(x) not in (int, float) or not isfinite(x)
            for x in [*start, diameter, depth]
        )
        or min(depth, diameter) <= 0
    ):
        raise ValueError("invalid bore")
    if row["axis"] == "O":
        values = row["direction"]
        if (
            len(values) != 3
            or any(type(x) not in (int, float) or not isfinite(x) for x in values)
            or not isclose(Vector(*values).length, 1.0, abs_tol=1e-9)
        ):
            raise ValueError("expected a unit direction")
        vec = Vector(*values) * depth
    else:
        vec = Vector(*(depth if c == row["axis"] else 0 for c in "XYZ"))
    return Bore(Vector(*start), Vector(*start) + vec, diameter / 2, row["axis"])


def rebuild(key, folder, out, *, reference=False, step=False):
    """No original STEP dependency. Each entry describes one complete cylindrical segment."""
    if key not in KEYS:
        raise ValueError("unknown print")
    spec = json.loads((folder / (key + ".json")).read_text())
    stock = folder / (key + ".brep")
    if (
        spec["part"] != key
        or spec["stock_sha256"] != sha256(stock.read_bytes()).hexdigest()
    ):
        raise ValueError("wrong stock for feature list")
    blank = single_body(import_brep(stock))
    targets = [parse(row) for row in spec["bores"].values()]
    expected = volume(blank) - sum(pi * b.radius**2 * b.length for b in targets)
    if not targets or expected <= 0:
        raise ValueError("invalid machining volume")
    with SkipClean():
        result = single_body(blank.cut(*(b.cylinder(2 * b.radius) for b in targets)))
    path = out / (key + ".brep")
    if not export_brep(result, path):
        raise ValueError("cannot save body")
    reread = single_body(import_brep(path))
    check_cylinders(reread, targets)
    actual = volume(reread)
    if not isclose(actual, expected, rel_tol=1e-6, abs_tol=0.01):
        raise ValueError("a bore left the material or crossed another feature")
    delta = actual - spec["source_volume_mm3"]
    area = reread.area - spec["source_area_mm2"]
    if reference and (abs(delta) > 0.02 or abs(area) > 0.02):
        raise ValueError(f"baseline changed by {delta} mm³ / {area} mm²")
    exchange = {}
    if step:
        from tempfile import TemporaryDirectory

        from build123d import export_step

        with TemporaryDirectory(dir=out) as tmp:
            candidate = Path(tmp) / (key + ".step")
            if not export_step(reread, candidate):
                raise ValueError("STEP export failed")
            check = single_body(import_step(candidate))
            check_cylinders(check, targets)
            new_volume = volume(check)
            if not isclose(new_volume, actual, rel_tol=0.0001) or not isclose(
                check.area, reread.area, rel_tol=0.0001
            ):
                raise ValueError("STEP exchange drift exceeds the study limit")
            candidate.rename(out / candidate.name)
            exchange = {
                "step_volume_delta_mm3": new_volume - actual,
                "step_area_delta_mm2": check.area - reread.area,
            }
    return {
        **exchange,
        "part": key,
        "features": len(targets),
        "volume_mm3": actual,
        "volume_delta_mm3": delta,
        "area_delta_mm2": area,
        "valid": reread.is_valid,
    }


def pattern_digest(spec):
    """Match the recovered axes independently of kernel enumeration and BREP serialization."""
    rows = []
    for feature in spec["bores"].values():
        b = parse(feature)
        rows.append(
            tuple(
                0 if abs(x) < 1e-7 else round(x, 6)
                for x in (*b.start, *b.end, b.radius)
            )
        )
    return sha256(json.dumps(sorted(rows), separators=(",", ":")).encode()).hexdigest()


def editor(folder, target, keys=KEYS):
    data = {}
    import re

    for part in keys:
        model = json.loads((folder / (part + ".json")).read_text())
        if (
            part not in KEYS
            or model["part"] != part
            or not model["bores"]
            or any(
                not re.fullmatch(r"[XYZO]/[0-9.e+-]+/[0-9.e+-]+/[0-9]+", name)
                for name in model["bores"]
            )
        ):
            raise ValueError("unexpected part or feature identifier")
        for r in model["bores"].values():
            parse(r)
        data[part] = model
    raw = json.dumps(data, allow_nan=False).replace("<", "\\u003c")
    with target.open("x") as stream:
        stream.write(
            (REPO_ROOT / "profiles/stock.html.in")
            .read_text()
            .replace("__STOCK_DATA__", raw)
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--extract", action="store_true")
    cli.add_argument(
        "--step",
        action="store_true",
        help="also export, reimport and check each STEP solid",
    )
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--parts", nargs="+", choices=KEYS, default=KEYS)
    opt = cli.parse_args()
    if opt.extract:
        opt.folder.mkdir(parents=True)
    opt.output.mkdir(parents=True)
    results = []
    for key in opt.parts:
        if opt.extract:
            extract(key, opt.folder)
        results.append(
            rebuild(key, opt.folder, opt.output, reference=opt.extract, step=opt.step)
        )
        print(results[-1], flush=True)
    editor(opt.folder, opt.output / "editor.html", opt.parts)
    (opt.output / "review.json").write_text(json.dumps(results, indent=2) + "\n")
