"""Reduced three-plate fixture and worst-case clearance sensitivity for the documented trials."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import numpy as np

from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT, load_bom
from quiver.network_review import read

REPORT = REPO_ROOT / "verification"


def coupled(stiffness, mass, coupling):
    """Fixed left edges, spring-linked right edges, unit force applied at the upper edge."""
    k, m = np.asarray(stiffness, dtype=float), np.asarray(mass, dtype=float)
    if (k.shape != (3,) or m.shape != (3,) or not np.isfinite([*k, *m, coupling]).all()
            or min(k) <= 0 or min(m) <= 0 or coupling < 0):
        raise ValueError("invalid plate or joint inputs")
    connections = np.diff(np.eye(3), axis=0)
    matrix = np.diag(k) + coupling*(connections.T @ connections)
    delta = np.linalg.solve(matrix, [1, 0, 0])
    if abs(k @ delta - 1) > 1e-8:
        raise ValueError("unbalanced fixture reaction")
    # Stiffness is N/mm and mass is kg. Symmetric mass normalization.
    modes = np.linalg.eigvalsh(1000*matrix/np.sqrt(np.outer(m, m)))
    return delta, np.sqrt(modes)/(2*np.pi)


def coefficients():
    items = load_bom().by_id()
    masses = {r["instance"][:4]: float(r["mass_g"])/1000 for r in read(REPORT/"seating-review/instances.csv")
              if r["instance"].startswith("111")}
    k, m, conductance = [], [], []
    for key in ("1111", "1112", "1113"):
        data, modes = [json.loads((REPORT/folder/f"{key}.json").read_text()) for folder in ("plates","plate-modes")]
        digest = sha256((REPO_ROOT/items[key].design_ref).read_bytes()).hexdigest()
        if data["sha256"] != digest or modes["sha256"] != digest:
            raise ValueError("plate source differs from fixture records")
        k.append(data["meshes"][-1]["reaction_n"]/data["extension_mm"])
        m.append(masses[key])
        conductance.append(modes["meshes"][-1]["conductance_over_k_m"])
    return k, m, conductance


def plates():
    k, m, conductance = coefficients()
    for ratio in (0, 0.01, 0.1, 1, 10):
        delta, frequencies = coupled(k, m, ratio*min(k))
        # Same network topology for normalized steady conduction with a unit
        # input at the upper edge. Thermal coupling is independent of stiffness.
        thermal, _ = coupled(conductance, [1, 1, 1], ratio*min(conductance))
        yield dict(coupling_ratio=ratio, link_n_per_mm=round(ratio*min(k), 4),
                   upper_compliance_mm_per_n=round(delta[0], 10),
                   lower_reaction_fraction=round(delta[2]*k[2], 8),
                   **{f"mode_{i+1}_hz":round(x, 4) for i, x in enumerate(frequencies)},
                   lower_heat_fraction=round(thermal[2]*conductance[2], 8))


def margins():
    for r in read(REPORT/"detail-review/beams.csv"):
        if r["overlap"] == "True":
            yield "flange envelope", r["screw"], float(r["axis_to_beam_mm"])-float(r["head_diameter_mm"])/2
    for r in read(REPORT/"lead-fit/leads.csv"):
        yield "converter trial", r["ref"]+"-"+r["pad"], float(r["mount_gap_mm"])
    for r in read(REPORT/"seating-review/hinges.csv"):
        yield "concentric rim difference", r["hinge"]+" "+r["axis_x_mm"]+" "+r["axis_z_mm"], (
            float(r["hinge_bore_mm"])-float(r["support_bore_mm"]))/2-float(r["axis_error_mm"])


def sweep(offsets):
    for error in offsets:
        if not np.isfinite(error) or error < 0:
            raise ValueError("expected nonnegative per-side errors")
        for kind, location, margin in margins():
            yield dict(interface=kind, location=location, nominal_mm=round(margin, 8),
                       assumed_per_side_mm=error, lower_mm=round(margin-2*error, 8),
                       upper_mm=round(margin+2*error, 8))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--errors", nargs="+", type=float, default=[0.05, 0.1, 0.25])
    args = cli.parse_args()
    args.output.mkdir(parents=True)
    write_csv(args.output/"coupling.csv", list(plates()))
    write_csv(args.output/"margins.csv", list(sweep(args.errors)))
