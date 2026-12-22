"""Partial tensor sensitivity to printed fill and assumed catalog-set mass distribution."""
from __future__ import annotations

import csv
import json
from math import isclose, isfinite
import numpy as np

from quiver.mass import inertia, shift_tensor
from quiver.placement import centroid


def combine(terms):
    if not terms or any(not isfinite(m) or m <= 0 for m, _, _ in terms):
        raise ValueError("positive mass required")
    total = sum(m for m, _, _ in terms)
    center = sum(m*p for m, p, _ in terms)/total
    matrix = sum(local + shift_tensor(m, p-center) for m, p, local in terms)*1e-9
    if not np.isfinite(matrix).all() or not np.allclose(matrix, matrix.T) or np.linalg.eigvalsh(matrix).min() < -1e-8:
        raise ValueError("invalid combined tensor")
    return dict(subtotal_g=round(total, 4), centroid_mm=center.round(5).tolist(),
                tensor_kg_m2=matrix.round(9).tolist(),
                principal_kg_m2=np.linalg.eigvalsh(matrix).round(9).tolist())


def study(placed, output):
    folder = output / "mass"
    base = json.loads((folder/"summary.json").read_text())
    budget = json.loads((folder/"budget.json").read_text())
    prints = json.loads((output/"printing.json").read_text())
    with (folder/"instances.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != len(placed) or set(placed) != {r["instance"] for r in rows}:
        raise ValueError("instance inventory mismatch")
    used = {r["instance"] for r in rows if r["mass_g"]}
    if len(used) != base["included"] or base["subtotal_g"] != budget["original_g"]:
        raise ValueError("inconsistent mass baseline")
    first = (base["subtotal_g"], np.asarray(base["subset_centroid_mm"]),
             np.asarray(base["subset_inertia_kg_m2"])*1e9)
    motor, = [g for g in budget["groups"] if g["members"] == {"3111": 4, "3112": 2, "3122": 2}]
    lidar, = [g for g in budget["groups"] if g["members"] == {"3210": 1}]
    if len(budget["groups"]) != 2 or motor["sets"] != 4 or lidar["sets"] != 1:
        raise ValueError("expected four motor sets and one lidar")
    printed = {p["id"]: p for p in prints["prints"]}
    if len(printed) != len(prints["prints"]):
        raise ValueError("duplicate print records")
    inventory = []
    for key, n in (motor["members"] | lidar["members"] | {k: v["qty"] for k, v in printed.items()}).items():
        names = sorted(name for name in placed if name[:4] == key)
        if len(names) != n or used.intersection(names):
            raise ValueError(f"{key}: count mismatch or overlapping mass sources")
        used.update(names)
        for name in names:
            part = placed[name]
            if key in printed:
                # Match only the polymer in the multi-body main PCB mount.
                volume = printed[key]["volume_mm3"]
                part, = [s for s in part.solids() if isclose(s.volume, volume, rel_tol=0.00005)]
            center = np.array(centroid(part))
            inventory.append((key, center, inertia(part, 1, center)))
    trials = []
    for fill in (0, prints["core_fill"], 1):
        for fraction in (0.1, 0.2, 0.3):
            terms = [first]
            for key, center, unit in inventory:
                if key in printed:
                    p = printed[key]
                    mass = p["solid_g"] * (1-(1-fill)*p["grids"][-1]["core_fraction"])
                elif key == "3210":
                    mass = lidar["per_set_g"]
                else:
                    mass = motor["per_set_g"]*(1-fraction if key == "3111" else fraction)
                terms.append((mass, center, unit*mass))
            result = combine(terms)
            if fill == prints["core_fill"] and abs(result["subtotal_g"] - budget["subtotal_g"] - prints["subtotal_g"]) > 0.01:
                raise ValueError("overlapping or missing mass inputs")
            trials.append(dict(fill=fill, propeller_share=fraction, **result))
    result = dict(scope="Scenario only. Uniform distribution inside each included part, no unmodeled hardware.",
                  included=len(used), missing=sorted(placed.keys()-used), trials=trials)
    (folder/"distribution.json").write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    return result
