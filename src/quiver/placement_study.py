"""Evaluate the seven spacing-trial positions using the archived 3310 and a linked diode STEP."""
from __future__ import annotations

import argparse
import csv
from hashlib import sha256
from math import cos, dist, radians, sin
from pathlib import Path
import tempfile
from urllib.request import urlopen

from build123d import Axis

from quiver.board_fit import read_solids, write_csv
from quiver.board_spacing import LAYOUT, MOVES, SOURCE
from quiver.lead_fit import BOARD_HASH
from quiver.populated_review import bounds, GROUPS, nearest_neighbor
from quiver.variant import BOARD_MODELS, compatibility

DIODE = "https://modules.easyeda.com/qAxj6KHrDKw4blvCG8QJPs7Y/892cc756ed79448ab4afad0e5bfcdfa6"
DIODE_SHA256 = "13f6ad2be2c193e3ba865decb34a42bce916512ee138fb01e2e34669f0f26ad9"
HEADER_IDS = {"J8": 358, "J39": 366, "J50": 108, "J53": 393}
FUSES = {"F1": 347, "F2": 259, "F3": 294, "F4": 47, "F7": 308}


def center(box):
    return tuple((box[i]+box[i+3])/2 for i in range(2))


def location(row):
    if row["Side"] != "top":
        raise ValueError("unexpected placement side")
    return float(row["PosX"])-200, float(row["PosY"])+150


def infer(rows, boxes):
    """Resolve placement origins using all four top-side 1814935 housings."""
    report = []
    for ref, i in HEADER_IDS.items():
        row = rows[ref]
        x, y = location(row)
        theta = radians(float(row["Rot"]))
        expected = x+4.18*sin(theta), y-4.18*cos(theta)
        found = [j for j in HEADER_IDS.values() if dist(center(boxes[j]), expected) < 0.0001]
        if row["Val"] != "1814935" or found != [i]:
            raise ValueError(f"{ref}: inconsistent connector datum")
        report.append(dict(ref=ref, start=i, count=1, model="1814935", value=row["Val"],
                           datum_error_mm=round(dist(expected, center(boxes[i])), 7)))
    for ref, i in FUSES.items():
        err = dist(location(rows[ref]), center(boxes[i]))
        if err > 0.0001:
            raise ValueError(f"{ref}: check fuse occurrence")
        report.append(dict(ref=ref, start=i, count=10, model="0154001.DR", value=rows[ref]["Val"],
                           datum_error_mm=round(err, 7)))
    return report


def population(placements, diode):
    entry = compatibility()["board_models"]["3310"]
    source = BOARD_MODELS/entry["model"]
    layout = SOURCE/entry["layout"]
    if (sha256(source.read_bytes()).hexdigest() != BOARD_HASH or sha256(layout.read_bytes()).hexdigest() != LAYOUT
            or sha256(diode.read_bytes()).hexdigest() != DIODE_SHA256):
        raise ValueError("unexpected PCB or supplier revision")
    with placements.open(newline="") as stream:
        positions = list(csv.DictReader(stream))
    from quiver.board_proofs import check_positions
    check_positions(layout.read_text(), positions)
    rows = {r["Ref"]: r for r in positions}
    solids = list(read_solids(source))
    if len(solids) != 1607:
        raise ValueError("unexpected assembly enumeration")
    boxes = list(map(bounds, solids))
    mapping = infer(rows, boxes)
    # F4 and F5 use the same linked supplier filename and angle. Retain the
    # local Y offset in F5's KiCad model, rotated to the common board frame.
    angle = float(rows["F5"]["Rot"])
    if angle != 135 or float(rows["F4"]["Rot"]) != angle or float(rows["D6"]["Rot"]) != -135:
        raise ValueError("recheck model orientation")
    x, y = location(rows["F5"])
    u, v = location(rows["F4"])
    shift = (x-u-0.02*sin(radians(angle)), y-v+0.02*cos(radians(angle)), 0)
    start = len(solids)
    solids.extend([s.translate(shift) for s in solids[47:57]])
    part, = read_solids(diode)
    if not part.is_valid:
        raise ValueError("invalid diode model")
    # Assume the same 0.085 mm body standoff above the substrate as the
    # neighboring fuse terminals. The downloaded model extends below Z=0.
    z = 35.595 - part.bounding_box().min.Z
    solids.append(part.rotate(Axis.Z, -135).translate((*location(rows["D6"]), z)))
    groups = GROUPS | {"F5": list(range(start, start+10)), "D6": [start+10], "J53": [393]}
    if groups.keys() != MOVES.keys():
        raise ValueError("incomplete set of trial components")
    return solids, groups, mapping, positions


def run(placements, diode, output):
    solids, groups, mapping, _ = population(placements, diode)
    output.mkdir(parents=True)
    write_csv(output/"origins.csv", mapping)
    result = []
    for name in ("source", "spacing"):
        revised = solids.copy()
        if name == "spacing":
            for ref, (dx, dy) in MOVES.items():
                for index in groups[ref]:
                    revised[index] = solids[index].translate((dx, -dy, 0))
        limits = list(map(bounds, revised))
        for ref, ids in sorted(groups.items()):
            near, gap, volume = nearest_neighbor(ids, revised, limits)
            result.append(dict(layout=name, ref=ref, first=ids[0], count=len(ids), nearest=near,
                               gap_mm=gap, overlap_mm3=volume,
                               basis={"F5": "translated F4 package", "D6": "C266556, assumed Z",
                                      "J53": "shared header datum"}.get(ref, "assembly occurrence")))
            print(result[-1], flush=True)
    write_csv(output/"separation.csv", result)
    return int(any(row["overlap_mm3"] for row in result))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("placements", type=Path)
    cli.add_argument("--diode", type=Path, help="local EasyEDA STEP, otherwise download the pinned file")
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as work:
        path = args.diode or Path(work)/"D6.step"
        if not args.diode:
            with urlopen(DIODE, timeout=30) as data:
                path.write_bytes(data.read())
        raise SystemExit(run(args.placements, path, args.output))
