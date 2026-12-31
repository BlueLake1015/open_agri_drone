"""Locate static intersections between the pack, its two supports and the battery board."""
import csv

from build123d import Compound, export_step

from quiver.fit.board import common_solids, overlaps, VOLUME_EPS_MM3, write_csv
from quiver.common import load_step
from quiver.equipment.battery.assembly import make_assembly
from quiver.equipment.pcb.assembly import battery_board
from quiver.fit.interference import Body
from quiver.supporting_structure.equipment_mount import assembly as mounts


def bodies(part):
    if not part or not part.solids():
        raise ValueError("battery review requires four solid models")
    return [Body(s) for s in part.solids()]


def intersections(left, right):
    """Keep distinct pieces from the same solid pair. All indices are zero-based."""
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            if not overlaps(a.box, b.box):
                continue
            if not a.valid or not b.valid:
                raise ValueError(f"invalid battery review geometry at solid pair {i}, {j}")
            for piece in common_solids(a.solid, b.solid):
                if piece.volume > 0:
                    yield i, j, piece


def pack_envelope(battery):
    """Report each solid separately to retain protrusions absent from a case drawing."""
    boxes = [body.box for body in battery]
    for index, box in enumerate([*boxes, None]):
        points = [box] if box else boxes
        low = [min(tuple(b.min)[i] for b in points) for i in range(3)]
        high = [max(tuple(b.max)[i] for b in points) for i in range(3)]
        yield dict(solid=index if box else "all",
                   **{f"{axis}_mm": round(b-a, 6) for axis, a, b in zip("xyz", low, high)},
                   **{f"{axis}min_mm": round(a, 6) for axis, a in zip("xyz", low)},
                   **{f"{axis}max_mm": round(b, 6) for axis, b in zip("xyz", high)})


def locate(parts, pack, output):
    output.mkdir()
    battery = bodies(pack)
    write_csv(output / "envelope.csv", list(pack_envelope(battery)))
    totals = []
    with (output / "contacts.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["part", "part_solid", "battery_solid", "piece", "volume_mm3",
                         "xmin_mm", "ymin_mm", "zmin_mm", "xmax_mm", "ymax_mm", "zmax_mm"])
        for key, part in parts.items():
            pieces = []
            for i, j, piece in intersections(bodies(part), battery):
                box = piece.bounding_box()
                writer.writerow([key, i, j, len(pieces), round(piece.volume, 7),
                                 *(round(x, 6) for x in (*box.min, *box.max))])
                pieces.append(piece)
            volume = sum((piece.volume for piece in pieces), 0.0)
            target = output / f"{key}_against_3410.step"
            if pieces and not export_step(Compound(pieces), target):
                raise ValueError(f"failed to export {target}")
            totals.append(dict(part=key, pieces=len(pieces), overlap_sum_mm3=round(volume, 7),
                               overlap=volume > VOLUME_EPS_MM3, file=target.name if pieces else ""))
            print(f"{key} against 3410: {len(pieces)} regions, {volume:.6f} mm³", flush=True)
    write_csv(output / "summary.csv", totals)
    return int(any(row["overlap"] for row in totals))


def review_battery(output):
    pack = make_assembly()
    if not pack:
        raise ValueError("missing battery model")
    parts = {"2312": load_step(mounts._DIR, "2312_bc_pcb_mount"),
             "2313": load_step(mounts._DIR, "2313_bc_pcb_cover"),
             "3320": battery_board()}
    return locate(parts, pack.children[0], output)
