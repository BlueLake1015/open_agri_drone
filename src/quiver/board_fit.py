"""Compare KiCad substrate solids with the selected assembly and check 3331 mounts."""
from __future__ import annotations

import csv
from itertools import permutations
from math import dist, isfinite, tau
from pathlib import Path
import subprocess

from build123d import Compound, GeomType
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader

from quiver.bom import REPO_ROOT
from quiver.design import use_design
from quiver.equipment.pcb.assembly import attachment_boards
from quiver.supporting_structure.attachment_interface.assembly import make_assembly as mounts

# Numerical allowances for the two STEP translators, not manufacturing tolerances.
VOLUME_EPS_MM3 = 0.001
LENGTH_EPS_MM = 0.0001


def read_solids(path):
    reader = STEPControl_Reader()
    if reader.ReadFile(str(path)) != IFSelect_RetDone or not reader.TransferRoots():
        raise ValueError(f"{path}: STEP read failed")
    solids = Compound(reader.OneShape()).solids()
    if not solids:
        raise ValueError(f"{path}: no solids")
    return solids


def common_solids(a, b):
    """Report only solid overlap. Touching a face is not a volume clash."""
    op = BRepAlgoAPI_Common(a.wrapped, b.wrapped)
    if not op.IsDone() or op.Shape().IsNull():
        raise ValueError("intersection failed")
    overlap = Compound(op.Shape())
    if not overlap.is_valid:
        raise ValueError("invalid intersection")
    solids = overlap.solids()
    if any(not isfinite(v) or v < 0 for v in (s.volume for s in solids)):
        raise ValueError("invalid intersection volume")
    return solids


def common_volume(a, b):
    return sum((s.volume for s in common_solids(a, b)), 0.0)


def substrate_face(solid):
    face = max(solid.faces(), key=lambda f: f.area)
    if (face.geom_type != GeomType.PLANE or abs(face.normal_at().Z) < 0.999999
            or abs(face.area * solid.bounding_box().size.Z - solid.volume) > VOLUME_EPS_MM3
            or not solid.is_valid or solid.volume <= 0):
        raise ValueError("expected a valid horizontal PCB substrate of constant section")
    return face


def select_body(solids, reference):
    """Identify a board in a populated assembly without aligning away datum changes."""
    ref = reference.bounding_box()
    candidates = []
    for solid in solids:
        box = solid.bounding_box(optimal=False)
        if all(abs(a - b) < max(1.0, size * 0.1)
               for a, b, size in zip(box.center(), ref.center(), ref.size)) and all(
                abs(a - b) < max(0.6, b * 0.15) for a, b in zip(box.size, ref.size)):
            candidates.append(solid)
    if len(candidates) != 1:
        raise ValueError(f"expected one substrate near the recorded datum, found {len(candidates)}")
    return candidates[0]


def compare_body(reference, actual):
    faces = [substrate_face(s) for s in (reference, actual)]
    holes = [len(face.inner_wires()) for face in faces]
    boxes = [s.bounding_box() for s in (reference, actual)]
    delta = max(abs(a - b) for corner in ('min', 'max')
                for a, b in zip(*(getattr(box, corner) for box in boxes)))
    common = common_volume(reference, actual)
    # Differences in both directions detect moved holes of equal size.
    excess = abs(actual.volume - common)
    missing = abs(reference.volume - common)
    match = (holes[0] == holes[1] and delta <= LENGTH_EPS_MM
             and excess + missing <= VOLUME_EPS_MM3)
    result = {"status": "match" if match else "mismatch"}
    for kind, box, count in zip(("layout", "model"), boxes, holes):
        result.update({f"{kind}_{axis}_mm": round(v, 6) for axis, v in zip("xyz", box.size)})
        result[f"{kind}_openings"] = count
    result.update(max_bound_delta_mm=round(delta, 7), excess_mm3=round(excess, 7),
                  missing_mm3=round(missing, 7))
    return result


def overlaps(a, b):
    return all(x1 < y2 and y1 < x2 for x1, x2, y1, y2 in zip(a.min, a.max, b.min, b.max))


def hole_pattern(shape, normal):
    """Project the four full 2 mm cylindrical holes onto the mating plane."""
    centers = []
    for face in shape.faces():
        surf = BRepAdaptor_Surface(face.wrapped)
        if surf.GetType() != GeomAbs_Cylinder:
            continue
        cylinder = surf.Cylinder()
        if (abs(cylinder.Radius() - 1) > LENGTH_EPS_MM
                or abs(cylinder.Axis().Direction().Coord()[normal]) < 0.999999
                or surf.LastUParameter() - surf.FirstUParameter() < tau - 1e-6):
            continue
        centers.append(tuple(v for i, v in enumerate(cylinder.Location().Coord()) if i != normal))
    if len(centers) != 4 or len(set(centers)) != 4:
        raise ValueError(f"{shape.label}: expected four distinct 2 mm holes")
    return centers


def hole_error(board, plate, site):
    normal = 2 if site == "bottom" else 0
    centers = hole_pattern(board, normal)
    target = hole_pattern(plate, normal)
    return min(max(dist(a, b) for a, b in zip(centers, order)) for order in permutations(target))


def bolt_rims(part, axis, high, *, spacer=False):
    """Select the four corner bore centers on one mating face."""
    from quiver.bores import groups
    idx = "XYZ".index(axis)
    box = part.bounding_box()
    plane = tuple(box.max if high else box.min)[idx]
    centers = []
    for group in groups(part).values():
        for bore in group:
            if bore.axis != axis or (not spacer and abs(2 * bore.radius - 3) > LENGTH_EPS_MM):
                continue
            point = tuple(bore.end if high else bore.start)
            if abs(point[idx] - plane) < LENGTH_EPS_MM:
                centers.append(point)
    if len(centers) != 4 or len(set(centers)) != 4:
        raise ValueError(f"{part.label}: expected four attachment bolt rims, found {len(centers)}")
    return centers


def bolt_error(a, b):
    """One-to-one correspondence using full 3D distances, including seating gaps."""
    if len(a) != 4 or len(b) != 4:
        raise ValueError("expected four mating rim centers")
    return min(max(dist(x, y) for x, y in zip(a, order)) for order in permutations(b))


def check_spacers():
    """Compare the spacer ends with their airframe and plate independently."""
    from quiver.airframe_structure.beams.assembly import make_assembly as beams
    from quiver.airframe_structure.plates.assembly import make_assembly as plates

    walls = [p for p in beams().children if p.label.startswith("1221")]
    left, right = sorted(walls, key=lambda p: p.bounding_box().center().X)
    bottom, = [p for p in plates().children if p.label.startswith("1113")]
    parts = mounts().children
    rows = []
    for index, (site, frame) in enumerate([("right", right), ("left", left), ("bottom", bottom)]):
        spacer, plate = parts[2 * index:2 * index + 2]
        outer = site == "right"
        axis = "Z" if site == "bottom" else "X"
        inner_rims = bolt_rims(spacer, axis, not outer, spacer=True)
        outer_rims = bolt_rims(spacer, axis, outer, spacer=True)
        inner = bolt_error(inner_rims, bolt_rims(frame, axis, outer))
        external = bolt_error(outer_rims, bolt_rims(plate, axis, not outer))
        rows.append(dict(site=site, spacer=spacer.label, frame=frame.label,
                         frame_error_mm=round(inner, 7), plate_error_mm=round(external, 7),
                         misaligned=max(inner, external) > LENGTH_EPS_MM))
    return rows


def check_mounts():
    """Check all three populated boards against every spacer and plate."""
    support = mounts()
    boards = list(attachment_boards())
    if not support or len(support.children) != 6 or len(boards) != 3:
        raise ValueError("missing interface geometry")
    parts = []
    for part in support.children:
        if not part.is_valid or not part.solids():
            raise ValueError(f"invalid interface geometry: {part.label}")
        parts.append((part, [(s, s.bounding_box()) for s in part.solids()]))
    rows = []
    # The interface assembly creates a spacer and a plate at each site, in order.
    for site, board in boards:
        if not board.is_valid or len(board.solids()) < 2:
            raise ValueError(f"expected a populated 3331 at {site}")
        components = [(s, s.bounding_box()) for s in board.solids()]
        for number, (part, solids) in enumerate(parts, 1):
            pairs = [common_volume(a, b) for a, box_a in components for b, box_b in solids
                     if overlaps(box_a, box_b)]
            total = sum(pairs, 0.0)
            error = None
            if number == {"right": 2, "left": 4, "bottom": 6}[site]:
                if part.label != "2112_attach_plate":
                    raise ValueError(f"missing plate for {site}")
                error = hole_error(board, part, site)
            rows.append(dict(site=site, support_index=number, support=part.label,
                             board_solids=len(components), candidate_pairs=len(pairs),
                             max_hole_offset_mm=round(error, 7) if error is not None else "",
                             misaligned=error is not None and error > LENGTH_EPS_MM,
                             overlap_sum_mm3=round(total, 7),
                             status="overlap" if total > VOLUME_EPS_MM3 else "clear"))
    return rows


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def review(cli: str, output: Path, bom, design, catalog, model_dir):
    output.mkdir()
    items = bom.by_id()
    if set(catalog) != {item.id for item in bom.items() if item.sourcing == "pcb-assembly"}:
        raise ValueError("PCB catalog and BOM disagree")
    models = {}
    rows = []
    for key, entry in catalog.items():
        layout = REPO_ROOT / items[key].design_ref / entry["layout"]
        step = output / f"{key}.step"
        export = subprocess.run([cli, "pcb", "export", "step", "--board-only", "-o",
                                 str(step), str(layout)], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, errors="replace")
        if export.returncode or not step.is_file():
            raise ValueError(f"{key}: KiCad STEP export failed\n{export.stdout[-1500:]}")
        (output / f"{key}.log").write_text(export.stdout, encoding="utf-8")
        bodies = read_solids(step)
        if len(bodies) != 1:
            raise ValueError(f"{key}: expected one KiCad substrate")
        reference = bodies[0].translate(tuple(entry["layout_to_step_mm"]))
        base = model_dir / catalog[entry.get("embedded_in", key)]["model"]
        model = design.steps.get(base, base)
        if model not in models:
            models[model] = read_solids(model)
        body = select_body(models[model], reference)
        result = compare_body(reference, body)
        rows.append(dict(id=key, model=model.name, **result))
        print(f"PCB {key} substrate: {result['status']}", flush=True)
    write_csv(output / "substrates.csv", rows)
    with use_design(design):
        checks = check_mounts()
        spacers = check_spacers()
    write_csv(output / "spacers.csv", spacers)
    for row in spacers:
        print(f"Spacer {row['site']} rim offsets: {row['frame_error_mm']}, {row['plate_error_mm']} mm")
    write_csv(output / "mounts.csv", checks)
    hits = [row for row in checks if row["status"] == "overlap"]
    offsets = [row for row in checks if row["misaligned"]]
    for row in hits:
        print(f"3331 {row['site']} overlaps {row['support']} by {row['overlap_sum_mm3']} mm³")
    for row in offsets:
        print(f"3331 {row['site']} hole offset {row['max_hole_offset_mm']} mm")
    return int(bool(hits or offsets) or any(row["misaligned"] for row in spacers)
               or any(row["status"] != "match" for row in rows))
