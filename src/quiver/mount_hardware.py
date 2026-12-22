"""Identify the embedded hardware in the reference 2311 assembly and check beam contacts."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
from math import hypot, isclose
from pathlib import Path

from build123d import Compound, Edge, export_step, import_step

from quiver.airframe_structure.beams import assembly as beams
from quiver.airframe_structure.plates import assembly as plates
from quiver.board_fit import common_solids, read_solids, write_csv, VOLUME_EPS_MM3
from quiver.bom import REPO_ROOT, load_bom
from quiver.bores import groups
from quiver.common import place
from quiver.part_review import single_body
from quiver.supporting_structure.equipment_mount import assembly as mounts

MOUNT = "7097971b07dcc59764bb075b5e84221a45012953c35fa1b4d0c090551b628ec3"


def classify(label, screw_code):
    if label == "SOLID":
        return "adapter"
    if label.startswith("ruthex_RX-M3"):
        return "insert"
    if label.startswith(screw_code + "_"):
        return "screw"
    if label.startswith("Rubber_Spacer_"):
        return "spacer"
    raise ValueError(f"unrecognized mount component {label}")


def match(bore, boxes):
    """Match the hardware by envelope center. Knurling offsets insert bounds slightly."""
    def coincident(center):
        return hypot(center.X - bore.start.X, center.Y - bore.start.Y) < 0.005

    return [i for i, box in boxes.items() if coincident(box.center())]


def axial_span(a, b):
    """Intersection of Z extents only. No thread or preload inference."""
    return max(0, min(a.max.Z, b.max.Z) - max(a.min.Z, b.min.Z))


def inventory(mount, screw_code):
    items, rows, boxes = {}, [], {}
    for i, child in enumerate(mount.children):
        role = classify(child.label, screw_code)
        solid = single_body(child)
        place(solid, (0, 0, mounts._MAIN_PCB_MOUNT_DZ))
        items[i] = solid
        box = solid.bounding_box()
        if role != "adapter":
            boxes[i] = box
        rows.append(dict(solid=i, role=role, step_label=child.label,
                         x_center_mm=round(box.center().X, 6), y_center_mm=round(box.center().Y, 6),
                         zmin_mm=round(box.min.Z, 6), zmax_mm=round(box.max.Z, 6),
                         volume_mm3=round(solid.volume, 6)))
    if Counter(r["role"] for r in rows) != dict(adapter=1, insert=16, screw=12, spacer=5):
        raise ValueError("unexpected adapter or embedded hardware count")
    adapter, = set(items) - boxes.keys()
    holes = groups(items[adapter])
    if {k: len(v) for k, v in holes.items()} != {"Z/4/4": 5, "Z/4/5": 11}:
        raise ValueError("unexpected adapter hole pattern")
    stacks = []
    remaining = boxes.copy()
    for key in sorted(holes):
        for bore in holes[key]:
            ids = match(bore, remaining)
            index = {rows[i]["role"]: i for i in ids}
            lower = key == "Z/4/4"
            if (len(ids) != len(index) or "insert" not in index or ("spacer" in index) != lower
                    or (lower and "screw" not in index)):
                raise ValueError("ambiguous or missing mount hardware")
            for i in ids:
                remaining.pop(i)
            insert = boxes[index["insert"]]
            span = axial_span(insert, boxes[index["screw"]]) if "screw" in index else None
            stacks.append(dict(side="lower" if lower else "upper",
                               x_mm=round(bore.start.X, 7), y_mm=round(bore.start.Y, 7),
                               bore_depth_mm=round(bore.length, 6), insert=index["insert"],
                               insert_height_mm=round(insert.size.Z, 6),
                               spacer=index.get("spacer"), screw=index.get("screw"),
                               axial_intersection_mm=round(span, 6) if span is not None else None))
    if remaining:
        raise ValueError("unmatched embedded parts")
    return items, rows, stacks


def inspect(stacks, solids, upper, rails):
    plate_holes = groups(upper)["Z/4/1"]
    rows, pieces = [], []
    for row in stacks:
        if row["side"] != "lower":
            continue
        x, y = row["x_mm"], row["y_mm"]
        error, = [hypot(b.start.X-x, b.start.Y-y) for b in plate_holes
                  if hypot(b.start.X-x, b.start.Y-y) < 0.0001]
        screw = solids[row["screw"]]
        box = screw.bounding_box()
        seat = solids[row["spacer"]].bounding_box().min.Z
        line = Edge.make_line((x, y, box.min.Z), (x, y, seat))
        for name, rail in rails.items():
            contacts = [s for s in common_solids(screw, rail) if s.volume > 0]
            if any(s.bounding_box().max.Z > seat + 1e-5 for s in contacts):
                raise ValueError("unexpected overlap above flange")
            pieces.extend(contacts)
            volume = sum((s.volume for s in contacts), 0.0)
            rows.append(dict(screw=row["screw"], beam=name, plate_offset_mm=round(error, 8),
                             head_diameter_mm=round(box.size.X, 6),
                             axis_to_beam_mm=round(line.distance_to(rail), 6),
                             overlap_mm3=round(volume, 9), regions=len(contacts),
                             overlap=volume > VOLUME_EPS_MM3))
    return rows, pieces


def review(output):
    bom = load_bom().by_id()
    source = REPO_ROOT / bom["2311"].design_ref
    if sha256(source.read_bytes()).hexdigest() != MOUNT:
        raise ValueError("review the changed mount before interpreting its child labels")
    parts, rows, stacks = inventory(import_step(source), bom["FAST-014"].suppliers[0].part_number)
    upper = single_body(plates.make_assembly().children[0])
    rails = {}
    counts = Counter()
    for part in beams.make_assembly().children:
        if part.label[:4] in ("1211", "1212"):
            counts[part.label] += 1
            rails[f"{part.label}-{counts[part.label]}"] = single_body(part)
    if len(rails) != 3:
        raise ValueError("expected three cockpit beams")
    contacts, pieces = inspect(stacks, parts, upper, rails)
    output.mkdir(parents=True)
    if pieces:
        target = output / "flange-contacts.step"
        if not export_step(Compound(pieces), target):
            raise ValueError("could not write contact regions")
        saved = read_solids(target)
        if len(saved) != len(pieces) or not all(s.is_valid and isclose(s.volume, p.volume, abs_tol=1e-6)
                                               for s, p in zip(saved, pieces)):
            raise ValueError("contact geometry changed on STEP export")
    write_csv(output / "hardware.csv", rows)
    write_csv(output / "stacks.csv", stacks)
    write_csv(output / "beams.csv", contacts)
    print(f"{len(stacks)} axes, {len(contacts)} screw/beam comparisons, {len(pieces)} contact regions")
    return int(any(r["overlap"] for r in contacts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    raise SystemExit(review(parser.parse_args().output))
