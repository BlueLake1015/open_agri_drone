"""Recompute print geometry and mass sensitivities for the combined F9P trial."""

from hashlib import sha256
from itertools import product

import numpy as np

from quiver.desk_geometry import measure
from quiver.desk_mass import calculate, inventory
from quiver.exit_paths import ROOT
from quiver.network_review import read
from quiver.part_review import check_stl
from quiver.print_budget import estimate

CHANGED = ("2311", "2312", "2313", "2321", "2331")


def extract(parts, sheets):
    records = []
    for name, part in sorted(parts.items()):
        key = name[:4]
        if key not in CHANGED:
            continue
        volume = max(s.volume for s in part.solids())
        properties = measure(name, part, {key: volume})
        path = sheets / (key + ".stl")
        count = check_stl(path, volume)
        grids = [
            estimate(path, volume, pitch, 2.4, 0.8, 0.2, 1.25) for pitch in (0.2, 0.1)
        ]
        records.append(
            {
                "id": key,
                "unit": properties,
                "mesh_sha256": sha256(path.read_bytes()).hexdigest(),
                "triangles": count,
                "grids": grids,
            }
        )
        print(key, grids, flush=True)
    return records


def study(records):
    if [r["id"] for r in records] != list(CHANGED):
        raise ValueError("unexpected revision list")
    units = read(ROOT / "desk/units.csv")
    old = list(inventory(units))
    replacements = {r["unit"]["instance"]: r for r in records}
    revised = []
    for row in units:
        r = replacements.get(row["instance"])
        revised.append(row if r is None else r["unit"])
    parts = list(inventory(revised))
    for j, (name, mass, point, tensor, core) in enumerate(parts):
        if name not in replacements:
            continue
        r = replacements[name]
        volume = r["unit"]["volume_mm3"]
        for grid, pitch in zip(r["grids"], (0.2, 0.1), strict=True):
            fraction = grid["core_fraction"]
            if not (
                0 <= fraction <= 1
                and abs(grid["volume_error"]) < 0.05
                and grid["pitch_mm"] == pitch
                and abs(grid["mass_g"] - volume * 0.00125 * (1 - 0.8 * fraction))
                < 0.001
            ):
                raise ValueError("invalid print sampling")
        parts[j] = (name, volume * 0.00125, point, tensor, fraction)
    if len(replacements) != 5 or not set(replacements) <= {p[0] for p in parts}:
        raise ValueError("missing trial instance")
    for fill, fraction in product((0, 0.2, 1), (0.1, 0.2, 0.3)):
        before, after = [
            calculate(group, fill, fraction, 748, 11400) for group in (old, parts)
        ]
        if before["missing"] != after["missing"] or after["included"] != 65:
            raise ValueError("inventory mismatch")
        yield dict(
            fill=fill,
            propeller_share=fraction,
            delta_g=round(after["subtotal_g"] - before["subtotal_g"], 4),
            delta_center_mm=(np.array(after["centroid_mm"]) - before["centroid_mm"])
            .round(5)
            .tolist(),
            **after,
        )
