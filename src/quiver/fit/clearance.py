"""Profile-only clearance studies for the support and cover. Dimensions in millimetres."""
from copy import deepcopy
from hashlib import sha256
from math import cos, isclose, isfinite, radians, sin
from pathlib import Path

from build123d import Compound, Plane, SkipClean, Solid, export_brep, import_brep, import_step

from quiver.fit.board import common_volume
from quiver.bores import expected_rims, groups, verify_rims
from quiver.review.part import printable_body, single_body


def source_digest(key):
    from quiver.bom import REPO_ROOT
    from quiver.review.network import read
    row, = [r for r in read(REPO_ROOT/"verification/baselines/parts.csv") if r["id"] == key]
    return row["source_sha256"]


def dimensions(values, lengths):
    if (not isinstance(values, list) or len(values) not in lengths
            or any(type(v) not in (int, float) or not isfinite(v) for v in values)):
        raise ValueError("expected finite box or head dimensions")


def tool(values):
    dimensions(values, (6, 7))
    x, y, z, a, b, c, *angle = values
    if not angle:
        a, b, c = a-x, b-y, c-z
    if min(a, b, c) <= 0 or max(a, b, c) > 400:
        raise ValueError("invalid relief lengths")
    theta = radians(angle[0]) if angle else 0
    return Solid.make_box(a, b, c, Plane((x, y, z), x_dir=(cos(theta), 0, -sin(theta)),
                                         z_dir=(sin(theta), 0, cos(theta))))


def relief(body, cuts):
    """Allow subtractive changes only. Preserve every complete cylindrical bore."""
    rims = expected_rims(groups(body), {})
    rows = []
    for name, values in cuts.items():
        cutter = tool(values)
        with SkipClean():
            revised = single_body(body.cut(cutter))
        # Small cuts on curved shells can be below the integration error of
        # subtracting two whole-body volumes. Measure the local solid directly.
        removed = common_volume(deepcopy(body), deepcopy(cutter))
        if (not 1e-6 < removed <= cutter.volume + 0.001
                or common_volume(deepcopy(revised), deepcopy(cutter)) > 1e-6):
            raise ValueError(f"{name}: no cut or inconsistent relief volume")
        verify_rims(revised, rims)
        rows.append(dict(feature=name, removed_mm3=round(removed, 7), complete_bores=len(rims)))
        body = revised
    return body, rows


def envelopes(shape, head):
    """Five bounding cylinders with nominal shanks. Retain all other hardware."""
    diameter, height = head
    solids = [single_body(child) for child in shape.children]
    if len(solids) != 34:
        raise ValueError("unexpected adapter hardware")
    for i in range(23, 28):
        box = solids[i].bounding_box()
        if (not shape.children[i].label.startswith("97654A674_")
                or not isclose(box.size.X, 6.9, abs_tol=1e-5)
                or not isclose(box.size.Z, 7.65, abs_tol=1e-5)):
            raise ValueError("unexpected lower screw")
        x, y, seat = box.center().X, box.center().Y, box.max.Z - 6
        cap = Solid.make_cylinder(diameter/2, height, Plane((x, y, seat-height)))
        shank = Solid.make_cylinder(1.5, 6, Plane((x, y, seat)))
        solids[i] = single_body(cap.fuse(shank))
    return Compound(solids)


def export_trial(key, source: Path, settings, target: Path, pads=None):
    if sha256(source.read_bytes()).hexdigest() != source_digest(key):
        raise ValueError(f"{key}: clearance trial requires reviewed geometry")
    shape = import_step(source)
    if key == "2311":
        result, rows = envelopes(shape, settings), []
    else:
        body = printable_body(key, shape, source_digest(key), target.parent)
        result, rows = relief(body, settings)
        if pads:
            from quiver.fit.surface_pads import add
            for name, spec in pads.items():
                result, volume = add(result, spec)
                if volume < 0:
                    rows.append(dict(feature=name, removed_mm3=round(-volume, 7),
                                     complete_bores=len(expected_rims(groups(result), {}))))
                else:
                    rows.append(dict(feature=name, added_mm3=round(volume, 7)))
    if not export_brep(result, target):
        raise ValueError("failed BREP export")
    restored = import_brep(target)
    if (not restored.is_valid or len(restored.solids()) != len(result.solids())
            or not isclose(restored.volume, result.volume, rel_tol=1e-8)):
        raise ValueError("invalid clearance geometry after export")
    if key != "2311":
        verify_rims(restored, expected_rims(groups(body), {}))
    return [dict(part=key, **row) for row in rows]
