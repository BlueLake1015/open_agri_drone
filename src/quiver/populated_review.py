"""Local comparisons for the main PCB trial against the full, revision-locked 3310 STEP."""
import argparse
from hashlib import sha256
import json
from math import dist, hypot, isfinite
from pathlib import Path

from build123d import Compound, export_step
from OCP.BRepBndLib import BRepBndLib
from OCP.Bnd import Bnd_Box

from quiver.board_fit import common_volume, read_solids, write_csv
from quiver.board_spacing import LAYOUT, MOVES, SOURCE
from quiver.bom import REPO_ROOT
from quiver.lead_fit import BOARD_HASH
from quiver.variant import BOARD_MODELS, compatibility

# Zero-based solid groups inferred from the STEP and original footprint centers.
# No assembly occurrence map was supplied. Leave off-center bodies unassigned.
GROUPS = {"C19": [154], "Z1": [88, 89, 90], "F7": list(range(308, 318)),
          "LED3": [329, 330, 331, 332]}
SUBSTRATE = 181


def bounds(solid):
    box = Bnd_Box()
    BRepBndLib.Add_s(solid.wrapped, box, False)
    return box.Get()


def separation(a, b):
    """Lower bound on Euclidean distance between two enclosed shapes."""
    return hypot(*(max(0, a[i] - b[i+3], b[i] - a[i+3]) for i in range(3)))


def nearest_neighbor(ids, solids, boxes):
    """Use bounding boxes only to reject candidates that cannot be nearer."""
    pairs = sorted((separation(boxes[i], box), i, j) for i in ids
                   for j, box in enumerate(boxes) if j not in ids and j != SUBSTRATE)
    nearest, other, overlap = float("inf"), None, 0.0
    for lower, i, j in pairs:
        if lower > nearest + 1e-6:
            break
        if not solids[i].is_valid or not solids[j].is_valid:
            raise ValueError(f"invalid candidate solid {i} or {j}")
        distance = solids[i].distance_to(solids[j])
        if not isfinite(distance) or distance < 0:
            raise ValueError("invalid distance")
        if lower == 0:
            overlap += common_volume(solids[i], solids[j])
        if distance < nearest:
            nearest, other = distance, j
    if other is None:
        raise ValueError("no other solid")
    return other, round(nearest, 6), round(overlap, 7)


def review(output):
    entry = compatibility()["board_models"]["3310"]
    source = BOARD_MODELS / entry["model"]
    report = json.loads((REPO_ROOT / "verification/main-spacing.json").read_text())
    if (sha256(source.read_bytes()).hexdigest() != BOARD_HASH or report["source_sha256"] != LAYOUT
            or sha256((SOURCE / entry["layout"]).read_bytes()).hexdigest() != LAYOUT
            or report["offsets_mm"] != {k: list(v) for k, v in MOVES.items()}
            or entry["layout_to_step_mm"] != [-200, 150, 34]):
        raise ValueError("unreviewed model, layout or placement revision")
    solids = list(read_solids(source))
    boxes = list(map(bounds, solids))
    if len(solids) != 1607 or abs(boxes[SUBSTRATE][5]-35.51) > 0.001:
        raise ValueError("unexpected substrate or STEP enumeration")
    output.mkdir(exist_ok=False, parents=True)
    records = []
    moved = solids.copy()
    for ref, (x, y) in sorted(report["positions_mm"].items()):
        dx, dy = MOVES[ref]
        origin = x-dx-200, 150-y+dy
        distance, idx = min((dist(origin, ((b[0]+b[3])/2, (b[1]+b[4])/2)), i)
                            for i, b in enumerate(boxes) if b[2] >= 35.509)
        ids = GROUPS.get(ref, [])
        if ids and (idx not in ids or distance > 0.05):
            raise ValueError(f"{ref}: center association changed")
        for i in ids:
            moved[i] = solids[i].translate((dx, -dy, 0))
        records.append(dict(ref=ref, original_x=round(origin[0], 6), original_y=round(origin[1], 6),
                            nearest_top_solid=idx, xy_center_distance_mm=round(distance, 6),
                            group=" ".join(map(str, ids)), status="inferred" if ids else "unresolved"))
    write_csv(output / "centers.csv", records)
    rows = []
    for name, parts in [("original", solids), ("trial", moved)]:
        limits = list(map(bounds, parts))
        for ref, ids in GROUPS.items():
            neighbor, gap, volume = nearest_neighbor(ids, parts, limits)
            rows.append(dict(model=name, ref=ref, other_solid=neighbor, gap_mm=gap, overlap_mm3=volume))
        target = output / f"{name}-groups.step"
        group = [parts[i] for ids in GROUPS.values() for i in ids]
        if not export_step(Compound(group), target) or len(read_solids(target)) != len(group):
            raise ValueError("incomplete group export")
    write_csv(output / "neighbors.csv", rows)
    print("Inferred groups only. Unresolved:", sorted(set(MOVES)-GROUPS.keys()))
    return int(any(r["overlap_mm3"] for r in rows) or GROUPS.keys() != MOVES.keys())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    raise SystemExit(review(parser.parse_args().output))
