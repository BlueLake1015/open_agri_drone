"""Conservative package envelope at the existing J11 backup GNSS location."""

import argparse
from pathlib import Path

from build123d import Plane, Solid, import_step

from quiver.board_fit import common_volume, overlaps, write_csv
from quiver.equipment.pcb.assembly import main_board
from quiver.network_review import read
from quiver.placement_study import location


def compare(placements, cap):
    (j11,) = [r for r in read(placements) if r["Ref"] == "J11"]
    x, y = location(j11)
    if (x, y) != (0.0, 85.5) or j11["Val"] != "M9N-G4-3100":
        raise ValueError("review shifted datum")
    board, _ = main_board()
    solids = board.solids()
    if len(solids) != 206:
        raise ValueError("check component filtering")
    package = solids[195].bounding_box()
    if (
        abs(package.min.Z - 36.195) > 0.001
        or abs(package.size.X - 36.5) > 0.001
        or abs(package.center().Y - y) > 0.001
    ):
        raise ValueError("unexpected module location")
    # Keep standoffs. Remove the last eleven bodies representing the installed module.
    neighbors = {str(i): s for i, s in enumerate(solids[:195])}
    neighbors["cap"] = import_step(cap)
    boxes = {k: b.bounding_box() for k, b in neighbors.items()}
    for dz in (-3, -1, 0, 1, 3, 5, 10, 15):
        z = 36.195 + dz
        for label, proxy in (
            ("M9N-G4-3100 box", Solid.make_box(36, 36, 12, Plane((x - 18, y - 18, z)))),
            ("DroneCAN M9N cylinder", Solid.make_cylinder(27, 14.5, Plane((x, y, z)))),
        ):
            box = proxy.bounding_box()
            hits = {}
            for key, body in neighbors.items():
                if overlaps(box, boxes[key]):
                    v = common_volume(proxy, body)
                    if v > 1e-6:
                        hits[key] = v
            yield {
                "envelope": label,
                "z_mm": z,
                "offset_mm": dz,
                "overlaps": len(hits),
                "bodies": " ".join(hits),
                "sum_mm3": round(sum(hits.values()), 6),
                "overhang_per_side_mm": 7 if label.startswith("DroneCAN") else 0,
                "status": "HOLD",
            }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("placements", type=Path)
    cli.add_argument("cap", type=Path)
    cli.add_argument("output", type=Path)
    opt = cli.parse_args()
    if opt.output.exists():
        cli.error("choose a new path")
    write_csv(opt.output, list(compare(opt.placements, opt.cap)))
