"""Reduced three-plate fixture and incremental mass studies for the reviewed CAD configuration."""

import argparse
import json
from itertools import product
from pathlib import Path

import numpy as np

from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT
from quiver.desk_mass import calculate, inventory
from quiver.distribution import combine
from quiver.network_review import read

DATA = REPO_ROOT / "verification"
UNITS = DATA / "desk/units.csv"


def plates():
    """Ground springs from force-averaged test compliance, one generalized coordinate per plate."""
    mass = read(DATA / "clearance-study/instances.csv")
    raw = [json.loads((DATA / f"desk/111{i}.json").read_text()) for i in (1, 2, 3)]
    masses = (
        np.array([float(r["mass_g"]) for r in mass if r["instance"].startswith("111")])
        / 1000
    )
    k = np.array([1000 / p["meshes"][-1]["bending"]["average_mm_per_n"] for p in raw])
    if len(masses) != 3 or min(masses) <= 0 or min(k) <= 0:
        raise ValueError("unexpected plate inventory")
    # Equivalent intervening beams / walls. Split mass between adjacent coordinates.
    link = (
        np.array(
            [
                sum(float(r["mass_g"]) for r in mass if r["instance"].startswith(key))
                for key in ("121", "122")
            ]
        )
        / 1000
    )
    diff = np.array([[1.0, -1.0, 0.0], [0.0, 1.0, -1.0]])
    m = masses + abs(diff.T) @ link / 2
    for elastic, upper, lower in product(
        (0.9, 1.0, 1.1), (0.0, 0.1, 1.0, 10.0), (0.0, 0.1, 1.0, 10.0)
    ):
        joints = np.array([upper, lower]) * np.minimum(k[:-1], k[1:])
        stiffness = np.diag(elastic * k) + diff.T @ np.diag(joints) @ diff
        flexibility = np.linalg.inv(stiffness)
        frequencies = np.sqrt(
            np.linalg.eigvalsh(stiffness / np.sqrt(np.outer(m, m)))
        ) / (2 * np.pi)
        # Separate thermal analogy. No physical time or conductivity inferred.
        capacity = np.diag(m / m.sum())
        conduction = np.eye(3) + diff.T @ np.diag([upper, lower]) @ diff
        for load in range(3):
            f = np.eye(3)[load]
            u = flexibility @ f
            reaction = elastic * k * u
            temp = np.zeros(3)
            dt = 1 / 80
            for _ in range(20):
                last = temp
                temp = np.linalg.solve(
                    capacity / dt + conduction, f + capacity @ last / dt
                )
                if abs(sum(capacity @ (temp - last)) / dt + temp.sum() - 1) > 1e-10:
                    raise ValueError("heat balance failed")
            if (
                abs(reaction.sum() - 1) > 1e-9
                or min(frequencies) <= 0
                or not np.allclose(stiffness @ u, f)
                or not np.allclose(flexibility, flexibility.T)
            ):
                raise ValueError("invalid force balance or reciprocity")
            yield dict(
                loaded=1111 + load,
                elastic_scale=elastic,
                upper_ratio=upper,
                lower_ratio=lower,
                **{
                    f"{name}_{i + 1}": round(float(v), 10)
                    for name, vec in (
                        ("deflection_mm", u * 1000),
                        ("reaction_n", reaction),
                        ("mode_hz", frequencies),
                        ("temperature_normalized", temp),
                    )
                    for i, v in enumerate(vec)
                },
            )


def ledger(items, units):
    """Cover every vehicle row and require explicit treatment of nested assemblies."""
    missing = set(json.loads((DATA / "desk/mass-grid.json").read_text())["missing"])
    nested = {
        "3251": "3310",
        "3312": "3310",
        "3313": "3310",
        "3330": "3310",
        "3332": "3310",
        "3324": "3320",
    }
    for key, part in items.items():
        instances = [
            r["instance"]
            for r in units
            if r["instance"].startswith(key + "_")
            or r["instance"].startswith(key + "-")
        ]
        if key in nested:
            state = "reconcile with populated board"
        elif key in ("3501", "3510") or key.startswith(("TOOL-", "CONS-", "HSUP-")):
            state = "external or bulk supply, reconcile installed portion separately"
        elif not instances:
            state = "unplaced or embedded, prevent duplicate counts"
        elif any(k in missing for k in instances):
            state = "CAD with unknown mass"
        else:
            state = "included in partial study"
        yield {
            "id": key,
            "item": part["name"],
            "qty": part["qty_vehicle"],
            "instances": " | ".join(instances),
            "state": state,
            "parent": nested.get(key, ""),
            "mass_g": "",
            "source": "",
            "disposition": "",
        }
    yield {
        "id": "2311-internals",
        "item": "Embedded mount hardware",
        "qty": "33",
        "instances": "",
        "state": "unplaced or embedded, prevent duplicate counts",
        "parent": "2311",
        "mass_g": "",
        "source": "",
        "disposition": "",
    }


def supplement(rows, slots):
    """Additional documented, distinct mass totals, expressed about installed centroids."""
    seen = set()
    for r in rows:
        key = r["id"]
        if (
            key not in slots
            or key in seen
            or not r["source"].strip()
            or not r["reviewer"].strip()
        ):
            raise ValueError("unknown, duplicate or unreviewed mass record")
        seen.add(key)
        if (
            slots[key]["instances"]
            or r["disposition"] != "separate"
            or slots[key].get("state", "").startswith(("external", "reconcile"))
        ):
            raise ValueError("only distinct additions outside the 81 modeled slots")
        m = float(r["mass_g"])
        p = np.array([float(r[c + "_mm"]) for c in "xyz"])
        tensor = np.array(
            [
                [float(r["I" + min(a, b) + max(a, b) + "_g_mm2"]) for a in "xyz"]
                for b in "xyz"
            ]
        )
        if m <= 0 or not np.isfinite([m, *p, *tensor.flat]).all():
            raise ValueError("invalid mass properties")
        eig = np.linalg.eigvalsh(tensor)
        if eig[0] < -1e-8 or eig[2] > eig[0] + eig[1] + 1e-7:
            raise ValueError("unphysical principal moments")
        yield m, p, tensor


def scenarios(units, additions=()):
    """Synthetic density sweeps only. Never assign a material grade to a purchased assembly."""
    parts = list(inventory(units))
    grid = json.loads((DATA / "desk/mass-grid.json").read_text())
    volume = {
        r["instance"]: float(r["volume_mm3"]) / 1000
        for r in units
        if r["instance"] in grid["missing"]
    }
    if len(volume) != 16:
        raise ValueError("changed missing inventory")
    for density in (1.0, 2.7):
        for c in grid["cases"]:
            values = calculate(
                parts,
                c["fill"],
                c["propeller_share"],
                c["motor_set_g"],
                c["battery_g"],
                {n: v * density for n, v in volume.items()},
            )
            if values["included"] != 81 or values["missing"]:
                raise ValueError("incomplete hypothetical grid")
            if additions:
                base = (
                    values["subtotal_g"],
                    np.array(values["centroid_mm"]),
                    np.array(values["tensor_kg_m2"]) * 1e9,
                )
                values = combine([base, *additions])
            yield dict(
                assumed_g_cm3=density,
                **{
                    k: c[k]
                    for k in ("fill", "propeller_share", "motor_set_g", "battery_g")
                },
                subtotal_g=values["subtotal_g"],
                **{a + "_mm": v for a, v in zip("xyz", values["centroid_mm"])},
                **{
                    f"principal_{i}_kg_m2": x
                    for i, x in enumerate(values["principal_kg_m2"], 1)
                },
            )


def output(folder, items, extras=None):
    units = read(UNITS)
    rows = list(ledger(items, units))
    additions = (
        list(supplement(read(extras), {r["id"]: r for r in rows})) if extras else []
    )
    write_csv(folder / "mass-ledger.csv", rows)
    write_csv(folder / "density-trials.csv", list(scenarios(units, additions)))
    write_csv(folder / "stack.csv", list(plates()))
    fields = [
        "id",
        "mass_g",
        "x_mm",
        "y_mm",
        "z_mm",
        "Ixx_g_mm2",
        "Ixy_g_mm2",
        "Ixz_g_mm2",
        "Iyy_g_mm2",
        "Iyz_g_mm2",
        "Izz_g_mm2",
        "disposition",
        "source",
        "reviewer",
    ]
    (folder / "supplement.csv").write_text(",".join(fields) + "\n")
    if extras:
        (folder / "applied.csv").write_bytes(extras.read_bytes())


if __name__ == "__main__":
    from quiver.review_package import read_run

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("run", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--supplement", type=Path)
    opt = cli.parse_args()
    name, items = read_run(opt.run)
    if name != "clearance-study":
        cli.error("requires clearance study")
    opt.output.mkdir(parents=True)
    output(opt.output, items, opt.supplement)
