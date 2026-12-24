"""Experimental fixed-pose PT3 battery interface. Never edit the pack or the board."""

import argparse
import json
import shutil
from hashlib import sha256
from math import hypot, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from build123d import (
    Compound,
    Face,
    GeomType,
    Plane,
    Solid,
    Wire,
    export_brep,
    export_step,
    import_brep,
    import_step,
)
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common

from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT
from quiver.bores import expected_rims, groups, verify_rims
from quiver.clearance import export_trial, tool
from quiver.part_review import single_body
from quiver.variant import profile_path, resolve

DEFAULT = REPO_ROOT / "profiles/battery-bay.json"
# Study limits only. Stay inside the cover insert pattern and the available bridge height.
BOUNDS = {
    "window_width_mm": (92, 96),
    "back_y_mm": (-149, -147.5),
    "floor_mm": (1.5, 3),
    "soffit_z_mm": (10, 13),
    "nose_y_mm": (-153.3, -152.5),
    "tab_width_mm": (34, 46),
    "tab_depth_mm": (8, 11),
    "tab_base_z_mm": (15, 17),
    "tab_height_mm": (2, 4),
}
HALF = 44.0


def validate(data):
    if not isinstance(data, dict) or data.keys() != BOUNDS.keys():
        raise ValueError("expected the complete battery bay recipe")
    for key, (low, high) in BOUNDS.items():
        v = data[key]
        if type(v) not in (int, float) or not isfinite(v) or not low <= v <= high:
            raise ValueError(f"{key} must be in [{low}, {high}]")
    return data


def sections(data):
    validate(data)
    back, roof, nose = data["back_y_mm"], data["soffit_z_mm"], data["nose_y_mm"]
    z = -20 + data["floor_mm"]
    tab = data["tab_base_z_mm"]
    end = nose - data["tab_depth_mm"]
    top = tab + data["tab_height_mm"]
    return {
        "floor": [
            (-140, -20),
            (nose, -20),
            (nose, z - 0.5),
            (nose + 0.5, z),
            (-140, z),
        ],
        "bridge": [
            (-140.1, 0.268),
            (back, 0.268),
            (back, roof),
            (nose, roof),
            (nose, 22),
            (-140.1, 22),
        ],
        "tab": [
            (nose, tab),
            (end + 0.6, tab),
            (end, tab + 0.6),
            (end, top - 1),
            (end + 2, top),
            (nose, top),
        ],
    }


def prism(contour, width):
    wire = Wire.make_polygon([(-width / 2, y, z) for y, z in contour], close=True)
    return single_body(Solid.extrude(Face(wire), (width, 0, 0)))


def inserts(data):
    profiles = sections(data)
    floor = prism(profiles["floor"], 2 * HALF)
    bridge = prism(profiles["bridge"], 2 * HALF)
    tab = prism(profiles["tab"], data["tab_width_mm"])
    # Leave an opening behind the crossbar for solid 1 of the battery model.
    nose = data["nose_y_mm"]
    tab = single_body(tab.cut(tool([-15.25, nose - 5.2, 14, 15.25, nose + 1, 22])))
    bores = [
        Solid.make_cylinder(2, 7, Plane((sign * 34.6103221773526, -145.15, 16)))
        for sign in (-1, 1)
    ]
    return {"2312": floor, "2313": single_body(bridge.fuse(tab).cut(*bores))}


def revise(body, key, data, insert):
    rims = expected_rims(groups(body), {})
    if len(rims) != {"2312": 10, "2313": 6}[key]:
        raise ValueError(f"{key} reference bores changed")
    # Replace the central span. Extend only the window into the retained shoulders.
    stop = -140 if key == "2312" else -135
    split = tool([-HALF, -180, -30, HALF, stop, 30])
    width = data["window_width_mm"] / 2
    slot = tool(
        [
            -width,
            -180,
            -20 + data["floor_mm"],
            width,
            data["back_y_mm"],
            data["soffit_z_mm"],
        ]
    )
    sides = body.cut(split)
    if len(sides.solids()) != (1 if key == "2312" else 2):
        raise ValueError(f"{key} unexpected shoulder split")
    wings = [s.cut(slot) for s in sides.solids()]
    revised = single_body(insert.fuse(*wings))
    verify_rims(revised, rims)
    return revised


def export(body, path):
    rims = expected_rims(groups(body), {})
    digest = {}
    for ext, write, read in (
        ("brep", export_brep, import_brep),
        ("step", export_step, import_step),
    ):
        target = path.with_suffix("." + ext)
        if not write(body, target):
            raise ValueError(f"failed to write {target}")
        restored = single_body(read(target))
        verify_rims(restored, rims)
        delta = restored.volume - body.volume
        if abs(delta) > 0.0001 * body.volume:
            raise ValueError(f"exchange volume mismatch for {target}")
        digest[ext + "_sha256"] = sha256(target.read_bytes()).hexdigest()
        digest[ext + "_delta_mm3"] = round(delta, 7)
    return dict(bores=len(rims), volume_mm3=round(body.volume, 7), **digest)


def seat(body, pos, normal):
    (face,) = [
        f
        for f in body.faces()
        if f.geom_type == GeomType.PLANE
        and abs(f.normal_at().Z - normal) < 1e-8
        and any(
            e.geom_type == GeomType.CIRCLE and (e.arc_center - pos).length < 1e-6
            for e in f.edges()
        )
    ]
    return face


def mates(parts, version):
    """Measure coplanar contact on the two faces adjoining each pair of bore rims."""
    mount, cover = parts["2312"], parts["2313"]
    bases = groups(mount)["Z/4/6"]
    lids = groups(cover)
    for name in ("Z/4/3", "Z/4/4"):
        for bore in sorted(lids[name], key=lambda b: b.start.X):
            key = bore.start
            (root,) = [b for b in bases if (b.end - key).length < 0.001]
            delta = root.end - key
            if abs(delta.Z) > 1e-6:
                raise ValueError("axially separated seating faces")
            a, b = seat(mount, root.end, 1), seat(cover, key, -1)
            algo = BRepAlgoAPI_Common(a.wrapped, b.wrapped)
            if not algo.IsDone() or algo.Shape().IsNull():
                raise ValueError("seat comparison failed")
            land = Compound(algo.Shape())
            if not land.is_valid or not land.faces():
                raise ValueError("missing seating land")
            area = sum(p.area for p in land.faces())
            yield {
                "model": version,
                "x_mm": round(key.X, 7),
                "y_mm": round(key.Y, 7),
                "z_mm": round(key.Z, 7),
                "offset_mm": round(hypot(delta.X, delta.Y), 8),
                "common_mm2": round(area, 7),
            }


def generate(reference_paths, data, out, *, rib=None):
    centers = inserts(data)
    out.mkdir(parents=True)
    models = out / "models"
    models.mkdir()
    (out / "recipe.json").write_text(json.dumps(data, indent=2) + "\n")
    rows = []
    previous = {k: single_body(import_brep(reference_paths[k])) for k in centers}
    trial = {}
    for key, center in centers.items():
        body = revise(previous[key], key, data, center)
        if key == "2312" and rib is not None:
            from quiver.bay_rib import add_rib

            body = add_rib(body, rib)
            (out / "rib.json").write_text(json.dumps(rib, indent=2) + "\n")
        for label, solid in (("center", center), ("trial", body)):
            target = models / (key + "-" + label)
            rows.append(
                dict(
                    part=key,
                    model=label,
                    reference_mm3=round(previous[key].volume, 7),
                    **export(solid, target),
                )
            )
        trial[key] = single_body(import_brep(models / (key + "-trial.brep")))
    write_csv(out / "models.csv", rows)
    write_csv(
        out / "mates.csv", [*mates(previous, "reference"), *mates(trial, "trial")]
    )
    return rows


def parts_only(data, out, *, rib=None):
    variant = resolve(profile_path("clearance-study"))
    with TemporaryDirectory() as tmp:
        paths = {}
        for key in ("2312", "2313"):
            src = REPO_ROOT / variant.bom.by_id()[key].design_ref
            paths[key] = Path(tmp) / (key + ".brep")
            export_trial(key, src, variant.clearance[key], paths[key])
        return generate(paths, data, out, rib=rib)


def run(folder, recipe, out, jobs, rib_path=None):
    from quiver.stock_assembly import reference, rescan

    data = validate(json.loads(recipe.read_text()))
    rib = json.loads(rib_path.read_text()) if rib_path else None
    if folder is None:
        parts_only(data, out, rib=rib)
        print("HOLD. Parts only. Assembly interference was not checked.")
        return 0
    keys = ["2312", "2313"]
    variant, items, steps = reference(folder, keys, jobs)
    sources = {k: REPO_ROOT / items[k]["design_ref"] for k in keys}
    rows = generate({k: steps[src] for k, src in sources.items()}, data, out, rib=rib)
    shutil.copyfile(folder / "profile.yaml", out / "profile.yaml")
    for key, src in sources.items():
        steps[src] = out / "models" / (key + "-trial.brep")
    return rescan(
        variant,
        steps,
        out,
        jobs,
        "Battery bay geometry trial",
        {
            "battery_bay": data,
            "models": rows,
            **({"rib": rib} if rib is not None else {}),
        },
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reference", type=Path, nargs="?", help="full clearance-study run")
    cli.add_argument(
        "--parts-only", action="store_true", help="build models with no assembly checks"
    )
    cli.add_argument("--recipe", type=Path, default=DEFAULT)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--jobs", type=int, default=4)
    cli.add_argument("--rib", type=Path)
    opt = cli.parse_args()
    if opt.parts_only == (opt.reference is not None):
        cli.error("specify either a reference directory or --parts-only")
    raise SystemExit(run(opt.reference, opt.recipe, opt.output, opt.jobs, opt.rib))
