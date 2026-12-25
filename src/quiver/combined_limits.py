"""Reproducible screens for artwork registration, clearance budgets and wiring ambiguity."""

from itertools import product
from math import cos, radians, sin, sqrt

import numpy as np

from quiver.bay_elements import clip
from quiver.bom import REPO_ROOT
from quiver.harness_faults import screen
from quiver.network_review import read

ROOT = REPO_ROOT / "verification"
DATA = ROOT / "combined"


def overlap(row, x, y, yaw):
    """Fraction of rectangular copper covered by a shifted 1:1 aperture, yaw about package origin."""

    def rotate(angle):
        a = radians(angle)
        return np.array([[cos(a), -sin(a)], [sin(a), cos(a)]])

    axes = rotate(float(row["angle_deg"]))
    center = np.array([float(row["x_mm"]), float(row["y_mm"])])
    half = np.array([float(row["width_mm"]), float(row["height_mm"])]) / 2
    corners = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * half
    moved = (corners @ axes.T + center) @ rotate(yaw).T + [x, y]
    poly = clip((moved - center) @ axes, -half, half)
    if len(poly) < 3:
        return 0.0
    a, b = np.array(poly).T
    return float(abs(a @ np.roll(b, 1) - b @ np.roll(a, 1)) / (8 * np.prod(half)))


def registration():
    pads = read(DATA / "pads.csv")
    for ref in sorted({p["ref"] for p in pads}):
        rows = [p for p in pads if p["ref"] == ref]
        for offset, yaw in product((0, 0.05, 0.1), (0, 0.5, 1.0)):
            worst = min(
                (
                    overlap(p, i * offset, j * offset, k * yaw),
                    p["number"] or "anchor",
                    i,
                    j,
                    k,
                )
                for p in rows
                for i, j, k in product((-1, 1), repeat=3)
            )
            val, num, i, j, k = worst
            yield {
                "ref": ref,
                "offset_mm": offset,
                "yaw_deg": yaw,
                "minimum_pct": round(100 * val, 5),
                "pad": num,
                "x_mm": i * offset,
                "y_mm": j * offset,
                "angle_deg": k * yaw,
            }


def margins():
    # Bound rigid motion of the substrate about its assembly origin by the
    # chord at its furthest bounding-box corner. Translation is a norm bound.
    radius = sqrt(86.1**2 + 151.75**2)
    for r in read(ROOT / "battery-edge/sweep.csv"):
        if (r["width_mm"], r["depth_mm"]) != ("4.26", "4.03"):
            continue
        for offset, angle, edge, registration in product(
            (0, 0.025, 0.05), (0, 0.01, 0.025), (0, 0.025, 0.05), (0, 0.025)
        ):
            displacement = offset + 2 * radius * sin(radians(angle) / 2)
            yield {
                "side": r["side"],
                "translation_mm": offset,
                "yaw_deg": angle,
                "edge_mm": edge,
                "registration_mm": registration,
                "pack_bound_mm": round(
                    float(r["face_to_pack_mm"]) - displacement - edge, 7
                ),
                "copper_bound_mm": round(
                    float(r["above_rule_mm"]) - edge - registration, 7
                ),
            }


def skew():
    for row in read(DATA / "signals.csv"):
        if row["scope"] != "planar copper":
            continue
        for er in (2.8, 4.2):
            yield {
                "pair": row["plus"][:-1],
                "effective_er": er,
                "delta_mm": row["delta_mm"],
                "delay_difference_ps": round(
                    float(row["delta_mm"]) * sqrt(er) / 0.299792458, 4
                ),
            }


def strap():
    for ohms, closed, leak in product((10000, 100000), (False, True), (1, 5, 10)):
        yield {
            "r8_ohm": ohms,
            "jp5": "closed" if closed else "open",
            "leakage_ua": leak,
            "drop_v": leak * ohms / 1e6 if closed else "",
            "at_3v3_ua": 3.3e6 / ohms if closed else 0,
            "status": "HOLD",
        }


def conflicts():
    pins = read(ROOT / "harness-pins.csv")
    for index in range(8, 14):
        key = f"HAR-{index:04d}"
        group = [r for r in pins if r["id"] == key]
        for omit in ((), ("W4",), ("W5",)) if index <= 11 else ((), ("W7", "W8")):
            subset = [r for r in group if r["wire"] not in omit]
            unused = sum(
                r["review"] == "marked unused" and r["destination_net"] == "12VSW"
                for r in subset
            )
            yield dict(
                id=key,
                omitted=" ".join(omit) or "none",
                unused_to_switched=unused,
                **screen(subset),
                status="HOLD",
            )
