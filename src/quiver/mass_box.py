"""Independent mass intervals on PT3 reference CAD with exact centroid extrema."""

import argparse
import json
from itertools import product
from pathlib import Path

import numpy as np

from quiver.bom import REPO_ROOT
from quiver.desk_mass import calculate, inventory, mass_terms
from quiver.distribution import combine
from quiver.load_records import harnesses
from quiver.network_review import read

UNITS = REPO_ROOT / "verification/desk/units.csv"
DEFAULT = REPO_ROOT / "profiles/mass-intervals.json"


def template():
    units = read(UNITS)
    parts = list(inventory(units))
    missing = calculate(parts, 0.2, 0.2, 748, 11400)["missing"]
    result = {}
    for row in units:
        if row["instance"] in missing:
            v = float(row["volume_mm3"]) / 1000
            result[row["instance"]] = {
                "low_g": round(v, 5),
                "high_g": round(v * 2.7, 5),
                "basis": "Synthetic 1 and 2.7 g/cm³ equivalent density",
            }
    return result


def extrema(low, high, points):
    """For each direction select high mass above a threshold, low mass below."""
    if (
        low.ndim != 1
        or low.shape != high.shape
        or points.shape != (len(low), 3)
        or np.any(low <= 0)
        or np.any(high < low)
        or not np.isfinite(np.r_[low, high, points.ravel()]).all()
    ):
        raise ValueError("invalid independent mass box")
    results = []
    for sign in (-1, 1):
        coordinates = []
        for axis in points.T:
            order = np.argsort(-sign * axis)
            delta = (high - low)[order]
            moment = low @ axis + np.r_[0, np.cumsum(delta * axis[order])]
            mass = low.sum() + np.r_[0, np.cumsum(delta)]
            coordinates.append(float(sign * np.max(sign * moment / mass)))
        results.append(coordinates)
    return results


def bounds(profile, wires=()):
    parts = list(inventory(read(UNITS)))
    expected = calculate(parts, 0.2, 0.2, 748, 11400)["missing"]
    if set(profile) != set(expected):
        raise ValueError("supply exactly the missing reference instances")
    for item in profile.values():
        if (
            set(item) != {"low_g", "high_g", "basis"}
            or not item["basis"].strip()
            or any(type(item[k]) not in (int, float) for k in ("low_g", "high_g"))
            or not 0 < item["low_g"] <= item["high_g"] < np.inf
        ):
            raise ValueError("invalid mass assumption")
    wire_terms, _ = harnesses(wires)
    rows = []
    for fill, fraction, motor, battery in product(
        (0, 0.2, 1), (0.1, 0.2, 0.3), (738, 748, 758), (11300, 11400, 11500, 11700)
    ):
        terms = []
        for field in ("low_g", "high_g"):
            overrides = {name: row[field] for name, row in profile.items()}
            t, missing = mass_terms(parts, fill, fraction, motor, battery, overrides)
            if missing:
                raise ValueError("unaccounted instances")
            terms.append(t)
        low, high = [t + wire_terms for t in terms]
        centers = extrema(
            np.array([t[0] for t in low]),
            np.array([t[0] for t in high]),
            np.array([t[1] for t in low]),
        )
        # Adding any part adds a PSD tensor and a PSD parallel-axis correction.
        a, b = combine(low), combine(high)
        rows.append(
            {
                "fill": fill,
                "propeller_share": fraction,
                "motor_g": motor,
                "battery_g": battery,
                "mass_g": [a["subtotal_g"], b["subtotal_g"]],
                "centroid_mm": np.round(centers, 6).tolist(),
                "principal_kg_m2": [a["principal_kg_m2"], b["principal_kg_m2"]],
            }
        )
    envelope = {}
    for k in ("mass_g", "centroid_mm", "principal_kg_m2"):
        values = np.array([r[k] for r in rows])
        envelope[k] = [
            values[:, 0].min(axis=0).tolist(),
            values[:, 1].max(axis=0).tolist(),
        ]
    return {
        "status": "HOLD",
        "reference_instances": len(parts),
        "assumed": profile,
        "wire_segments": len(wires),
        "envelope": envelope,
        "cases": rows,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--profile", type=Path, default=DEFAULT)
    cli.add_argument("--segments", type=Path)
    args = cli.parse_args()
    result = bounds(
        json.loads(args.profile.read_text()),
        read(args.segments) if args.segments else (),
    )
    with args.output.open("x") as stream:
        stream.write(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(result["envelope"])
