"""Generate a passive, five-station position strip for the metrology lab (mm)."""
from __future__ import annotations

import argparse
from pathlib import Path

import cadquery as cq


def make_strip(pitch: float = 20, hole: float = 3.4) -> cq.Workplane:
    """Five clearance holes, index grooves, and a clipped corner marking zero."""
    if not (16 <= pitch <= 30 and 3.0 <= hole <= 4.0):
        raise ValueError("use 16–30 mm pitch and 3–4 mm holes for the M3 fixture")
    # Keep the XY origin at the centre of the bottom face.
    half = 2 * pitch + 12
    profile = [(-half, -15), (half, -15), (half, 15), (-half + 6, 15), (-half, 9)]
    holes = [(i * pitch, 0) for i in range(-2, 3)]
    plate = cq.Workplane("XY").polyline(profile).close().extrude(3)
    plate = plate.faces(">Z").workplane().pushPoints(holes).hole(hole)
    # One to five recessed ticks under the contacts give a tactile station ID.
    ticks = [(x + (j - i / 2) * 2, -10) for i, (x, _) in enumerate(holes)
             for j in range(i + 1)]
    return plate.faces(">Z").workplane().pushPoints(ticks).rect(1, 5).cutBlind(-0.6)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("build/bench"))
    parser.add_argument("--pitch", type=float, default=20)
    parser.add_argument("--hole", type=float, default=3.4)
    args = parser.parse_args()
    model = make_strip(args.pitch, args.hole)
    args.out.mkdir(exist_ok=True, parents=True)
    for extension in ("step", "stl"):
        path = args.out / f"position_strip.{extension}"
        cq.exporters.export(model, str(path), tolerance=0.02, angularTolerance=0.1)
        print(path)
