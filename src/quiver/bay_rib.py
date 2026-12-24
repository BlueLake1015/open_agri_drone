"""Optional cross-rib for the printed 2312 floor behind the connector guides."""

from math import isfinite

from quiver.bores import expected_rims, groups, verify_rims
from quiver.clearance import tool
from quiver.part_review import single_body


def blank(data):
    limits = {
        "front_y_mm": (-140, -139),
        "back_y_mm": (-138, -136),
        "center_top_z_mm": (-16.5, -15),
        "outer_top_z_mm": (-15, -13),
        "shoulder_x_mm": (43, 46),
        "toe_y_mm": (-141.5, -140.5),
        "inner_toe_x_mm": (46, 52),
        "outer_toe_x_mm": (86, 91),
    }
    if not isinstance(data, dict) or data.keys() != limits.keys():
        raise ValueError("expected complete rib dimensions")
    for key, (low, high) in limits.items():
        values = data[key] if "toe_x" in key else [data[key]]
        if (
            not isinstance(values, list)
            or len(values) != (2 if "toe_x" in key else 1)
            or any(
                type(v) not in (int, float) or not isfinite(v) or not low <= v <= high
                for v in values
            )
            or (len(values) == 2 and values[1] - values[0] < 1)
        ):
            raise ValueError(f"invalid rib dimension {key}")
    front, back = data["front_y_mm"], data["back_y_mm"]
    outer, inner = data["outer_toe_x_mm"], data["inner_toe_x_mm"]
    half = outer[1]
    if data["outer_top_z_mm"] <= data["center_top_z_mm"]:
        raise ValueError("outer rib must be higher than the center")
    bars = [tool([-half, front, -18.5, half, back, data["center_top_z_mm"]])]
    for sign in (-1, 1):
        for (start, end), y in (
            (inner, data["toe_y_mm"]),
            (outer, data["toe_y_mm"]),
            ((data["shoulder_x_mm"], half), front),
        ):
            lo, hi = sorted([sign * start, sign * end])
            bars.append(tool([lo, y, -18.5, hi, back, data["outer_top_z_mm"]]))
    return single_body(bars[0].fuse(*bars[1:]).clean())


def add_rib(body, data):
    rims = expected_rims(groups(body), {})
    if len(rims) != 10:
        raise ValueError("expected ten 2312 mounting bores")
    rib = blank(data)
    updated = single_body(body.fuse(rib).clean())
    if not 0 < updated.volume - body.volume < rib.volume:
        raise ValueError("rib did not merge into the floor")
    verify_rims(updated, rims)
    return updated


def nearest(rib, solids):
    """Check all solids whose bounding boxes could improve the current minimum."""
    from math import dist, inf

    box = rib.bounding_box()

    def lower(s):
        other = s.bounding_box()
        return dist(
            [
                max(0, a - d, c - b)
                for a, b, c, d in zip(box.min, box.max, other.min, other.max)
            ],
            [0, 0, 0],
        )

    bounds = sorted((lower(s), i) for i, s in enumerate(solids))
    best = inf
    hit = None
    for limit, i in bounds:
        if limit > best + 1e-6:
            break
        gap, a, b = rib.distance_to_with_closest_points(solids[i])
        if not (isfinite(gap) and gap >= 0 and abs((a - b).length - gap) < 1e-5):
            raise ValueError("invalid rib proximity")
        if gap < best:
            best = gap
            hit = {
                "solid": i,
                "gap_mm": gap,
                "rib_mm": list(a),
                "other_mm": list(b),
                "solids": len(solids),
            }
    return hit


def clearances(folder, pack):
    import json

    from build123d import import_brep

    from quiver.common import read_binary
    from quiver.equipment.pcb.assembly import _BC_PCB_DZ

    rib = blank(json.loads((folder / "rib.json").read_text()))
    root = folder / "models"
    board = read_binary(root / "3320.binbrep").translate((0, 0, _BC_PCB_DZ))
    cover = import_brep(root / "2313-trial.brep")
    battery = read_binary(pack)
    if [len(s.solids()) for s in (board, cover, battery)] != [173, 1, 21]:
        raise ValueError("review the changed component set")
    return {
        key: nearest(rib, s.solids())
        for key, s in (("3320", board), ("2313", cover), ("3410", battery))
    }


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("pack", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    gaps = clearances(opt.folder, opt.pack)
    with opt.output.open("x") as stream:
        stream.write(json.dumps(gaps, indent=2, allow_nan=False) + "\n")
