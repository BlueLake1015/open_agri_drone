"""Partial, profile-specific CAD mass estimates in grams and millimetres."""
from __future__ import annotations

import csv
import json
from math import isfinite

import numpy as np
import yaml

from quiver.bom import REPO_ROOT
from quiver.placement import centroid
from quiver.variant import ProfileLoader


def materials():
    path = REPO_ROOT / "bom/materials.yaml"
    data = yaml.load(path.read_text(encoding="utf-8"), Loader=ProfileLoader)
    for name, row in data.items():
        value = row["density_g_cm3"]
        if not row["source"] or (value is not None and
                (type(value) not in (int, float) or not isfinite(value) or value <= 0)):
            raise ValueError(f"{name}: invalid material record")
    return data


def contribution(part, mass, density):
    """Use only the placed geometry. Mixed bodies need an explicit per-instance mass."""
    if mass is None and density is None:
        return "missing mass or density", None, None
    solids = part.solids()
    if not solids or (len(solids) > 1 and mass is None):
        return "requires unit mass", None, None
    if not all(s.is_valid and isfinite(s.volume) and s.volume > 0 for s in solids):
        return "invalid solid", None, None
    point = centroid(part)
    if mass is None:
        mass = solids[0].volume * density / 1000
        method = "uniform density"
    else:
        method = "unit mass at geometric centroid"
    if not isfinite(mass) or mass <= 0 or not all(isfinite(x) for x in point):
        raise ValueError("invalid mass or centroid")
    return method, mass, point


def shift_tensor(mass, offset):
    """Parallel-axis term in g mm² for displacement in mm."""
    delta = np.asarray(offset, dtype=float)
    return mass * ((delta @ delta) * np.eye(3) - np.outer(delta, delta))


def inertia(part, mass, center):
    """Distribute the assigned mass uniformly across the modeled solids."""
    solids = part.solids()
    total_volume = sum(s.volume for s in solids)
    matrix = np.zeros((3, 3))
    for solid in solids:
        offset = np.asarray(tuple(solid.center())) - center
        matrix += np.asarray(solid.matrix_of_inertia) + shift_tensor(solid.volume, offset)
    matrix *= mass / total_volume
    if not np.all(np.isfinite(matrix)) or np.linalg.eigvalsh(matrix).min() < -1e-6:
        raise ValueError("invalid inertia tensor")
    return matrix


def estimate(parts, variant, output):
    output.mkdir()
    items = variant.bom.by_id()
    missing = variant.masses.keys() - {name[:4] for name in parts}
    if missing:
        raise ValueError(f"no separate CAD instance for unit mass: {sorted(missing)}")
    catalog = materials()
    for material, density in variant.density.items():
        catalog[material] = dict(density_g_cm3=density, source="profile override")
    (output / "materials.json").write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    moments = [0.0, 0.0, 0.0]
    tensors = []
    total = 0.0
    count = 0
    with (output / "instances.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["instance", "material", "density_g_cm3", "method", "mass_g",
                         "x_mm", "y_mm", "z_mm"])
        for name, part in sorted(parts.items()):
            item = items[name[:4]]
            density = catalog.get(item.material, {}).get("density_g_cm3")
            unit = variant.masses.get(item.id)
            method, mass, point = contribution(part, unit, density)
            if mass is None:
                writer.writerow([name, item.material, density, method, None, None, None, None])
                continue
            tensors.append((mass, np.array(point), inertia(part, mass, point)))
            count += 1
            total += mass
            for i, coordinate in enumerate(point):
                moments[i] += mass * coordinate
            writer.writerow([name, item.material, density if unit is None else None, method,
                             round(mass, 6), *(round(c, 6) for c in point)])
    center = np.asarray(moments) / total if total else None
    tensor = None
    if total:
        tensor = sum(matrix + shift_tensor(m, position - center)
                     for m, position, matrix in tensors) * 1e-9
    summary = dict(subset_inertia_kg_m2=tensor.round(10).tolist() if total else None,
                   principal_moments_kg_m2=np.linalg.eigvalsh(tensor).round(10).tolist() if total else None,
                   scope="covered CAD instances only", included=count, instances=len(parts),
                   subtotal_g=round(total, 4), subset_centroid_mm=[
                       round(m / total, 5) for m in moments] if total else None,
                   without_separate_geometry=sorted(items.keys() - {name[:4] for name in parts}))
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n",
                                         encoding="utf-8")
    print(f"Partial mass {total:.3f} g for {count}/{len(parts)} instances", flush=True)
    return summary


def grouped_budget(rows, groups):
    """Add catalog masses as indivisible groups, without inventing their internal distribution."""
    from collections import Counter

    if not rows or len({r["instance"] for r in rows}) != len(rows):
        raise ValueError("empty or duplicate mass inventory")
    counts = Counter(r["instance"][:4] for r in rows)
    covered = [r for r in rows if r["mass_g"]]
    amounts = [float(r["mass_g"]) for r in covered]
    if not all(isfinite(x) and x > 0 for x in amounts):
        raise ValueError("invalid instance mass")
    used = {r["instance"][:4] for r in covered}
    records = []
    for group in groups:
        members = group["members"]
        if not members or not group["source"] or not group["label"]:
            raise ValueError("expected documented group members")
        for key, n in members.items():
            if key in used or type(n) is not int or n <= 0 or counts[key] != n:
                raise ValueError(f"{key}: grouped mass overlaps another input or differs from CAD quantity")
        used.update(members)
        n, mass = group["sets"], group["per_set_g"]
        tolerance = group.get("tolerance_g", 0)
        if (type(n) is not int or not 1 <= n <= sum(members.values())
                or not all(type(v) in (float, int) and isfinite(v) for v in (mass, tolerance))
                or not 0 <= tolerance < mass):
            raise ValueError("invalid catalog set count, mass or tolerance")
        records.append(dict(**group, group_g=n*mass))
    missing = [r["instance"] for r in rows if not r["mass_g"] and r["instance"][:4] not in used]
    return dict(scope="subtotal only, no additional inertia or center estimates", groups=records,
                original_g=round(sum(amounts), 4), included=len(rows)-len(missing),
                subtotal_g=round(sum(amounts)+sum(g["group_g"] for g in records), 4),
                missing=missing)


def budget_file(directory, source):
    groups = yaml.load(source.read_text(encoding="utf-8"), Loader=ProfileLoader)
    with (directory / "instances.csv").open(newline="", encoding="utf-8") as stream:
        result = grouped_budget(list(csv.DictReader(stream)), groups)
    (directory / "groups.yaml").write_bytes(source.read_bytes())
    (directory / "budget.json").write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    return result
