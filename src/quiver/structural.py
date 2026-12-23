"""Compare PT3 frame and battery-bay fixtures using unit mechanical and thermal loads."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np

from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT, load_bom
from quiver.structural_frame import Frame
from quiver.structural_parts import component

DEFAULT = REPO_ROOT / "profiles/structural.json"
LEVELS = [(16, 3, 10), (10, 2, 12), (7, 1.4, 14)]


def validate(data):
    def positive(x):
        return type(x) in (float, int) and np.isfinite(x) and x > 0

    materials = {"plate", "print", "board", "tube"}
    scalar = {"tube_wall_mm", "joint_n_mm", "contact_w_k"}
    if (
        not isinstance(data, dict)
        or set(data) != materials | scalar | {"ratios"}
        or not all(positive(data[k]) for k in scalar)
        or data["tube_wall_mm"] >= 15
    ):
        raise ValueError("check joint and tube settings")
    for key in materials:
        m = data[key]
        if (
            not isinstance(m, dict)
            or set(m) != {"young_mpa", "density_kg_m3", "nu", "w_mk"}
            or not all(map(positive, m.values()))
            or m["nu"] >= 0.5
        ):
            raise ValueError(f"check material {key}")
    ratios = data["ratios"]
    if (
        not isinstance(ratios, list)
        or not all(map(positive, ratios))
        or 1 not in ratios
        or sorted(set(ratios)) != ratios
    ):
        raise ValueError("supply increasing positive ratios including 1")
    return data


def modes(k, m):
    """Eliminate massless connector rotations before the generalized eigensolve."""
    from scipy.linalg import eigh

    active = np.where(m.diagonal() > 0)[0]
    other = np.where(m.diagonal() == 0)[0]
    t = np.eye(len(m))[:, active]
    t[other] = -np.linalg.solve(k[np.ix_(other, other)], k[np.ix_(other, active)])
    vals, v = eigh(t.T @ k @ t, t.T @ m @ t, driver="gvd")
    v = t @ v[:, :3]
    values = vals[:3]
    res = np.linalg.norm(k @ v - (m @ v) * values, axis=0) / np.linalg.norm(
        k @ v, axis=0
    )
    if not (min(values) > 0 and max(res) < 1e-4):
        raise ValueError(f"modal residual {res}, eigenvalues {values}")
    return np.sqrt(values) / (2 * np.pi), max(res)


def solve(frame, scale, thermal=False):
    coefficient = scale * frame.settings["contact_w_k" if thermal else "joint_n_mm"]
    links = frame.contacts if thermal else frame.joints
    matrix = frame.h if thermal else frame.k
    k = matrix + coefficient * (links.T @ links)
    mask = k.diagonal() > 0
    if not thermal and not mask.all():
        raise ValueError("unconnected degree of freedom")
    forces = frame.matrix(frame.loads.values()).T
    fields = np.zeros_like(forces)
    reduced = k[np.ix_(mask, mask)]
    np.linalg.cholesky(reduced)
    fields[mask] = np.linalg.solve(reduced, forces[mask])
    transfers = coefficient * links @ fields
    supported = [j for j, (_, r) in enumerate(frame.links) if len(r) == 1]
    response = forces.T @ fields
    imbalance = abs(transfers[supported].sum(axis=0) - 1)
    if (
        len(supported) != 4
        or not np.isfinite(fields).all()
        or imbalance.max() > 1e-4
        or not np.allclose(k @ fields, forces, atol=1e-6)
        or not np.allclose(response, response.T, atol=1e-7)
        or not np.allclose(response, fields.T @ k @ fields, atol=1e-7)
    ):
        raise ValueError(f"failed equilibrium or energy check {imbalance}")
    return fields, transfers, imbalance, response.diagonal()


def evaluate(frame, identifier, rows):
    for scale in frame.settings["ratios"]:
        info = dict(**identifier, ratio=scale)
        k = frame.k + scale * frame.settings["joint_n_mm"] * (
            frame.joints.T @ frame.joints
        )
        hz, res = modes(k, frame.m)
        rows["modes"].append(
            dict(**info, hz1=hz[0], hz2=hz[1], hz3=hz[2], residual=res)
        )
        u, force, err, disp = solve(frame, scale)
        _, flow, heat_err, temp = solve(frame, scale, True)
        for j, load in enumerate(frame.loads):
            case = dict(**info, load=load)
            rows["response"].append(
                dict(
                    **case,
                    mm_per_n=disp[j],
                    k_per_w=temp[j],
                    peak_transfer_n=max(abs(force[:, j])),
                    peak_transfer_w=max(abs(flow[:, j])),
                    force_error=err[j],
                    heat_error=heat_err[j],
                )
            )
            if scale == 1:
                for i, (_, r) in enumerate(frame.links):
                    a, *b = r
                    rows["links"].append(
                        dict(
                            **case,
                            first=frame.names[a],
                            second=frame.names[b[0]] if b else "ground",
                            transfer_n=force[i, j],
                            transfer_w=flow[i, j],
                        )
                    )
                for part in frame.parts:
                    stresses = part.stresses(u[frame.indices[part.key], j])
                    rows["stress"].append(dict(**case, part=part.key, **stresses))
                for label in sorted({s for s, _ in frame.bending}):
                    peak = max(
                        abs(a @ u[:, j]).max()
                        for name, a in frame.bending
                        if name == label
                    )
                    rows["members"].append(
                        dict(**case, member=label, peak_normal_mpa=peak)
                    )


def run(reference, assembly, board, profile, out, levels=LEVELS, reinforced=None):
    data = validate(json.loads(profile.read_text()))
    sources = {}
    for key in ("1111", "1112", "1113"):
        sources[key, "frame"] = REPO_ROOT / load_bom().by_id()[key].design_ref
    for key, name in [("2312", "mount"), ("2313", "cover")]:
        sources[key, "original"] = reference / "models" / f"{key}_bc_pcb_{name}.brep"
        sources[key, "trial"] = assembly / "models" / f"{key}-trial.brep"
        if reinforced:
            sources[key, "reinforced"] = reinforced / "models" / f"{key}-trial.brep"
    for version in ("original", "trial"):
        sources["3320", version] = board / (version + ".step")
    manifest = {
        "status": "HOLD",
        "settings": data,
        "inputs": {
            f"{version}/{p.name}": sha256(p.read_bytes()).hexdigest()
            for (_, version), p in sources.items()
        },
        "axes_sha256": sha256(
            (REPO_ROOT / "verification/offline/axes.csv").read_bytes()
        ).hexdigest(),
        "levels": levels,
    }
    out.mkdir(parents=True)
    (out / "inputs.json").write_text(json.dumps(manifest, indent=2) + "\n")
    rows = {
        k: [] for k in ("meshes", "response", "modes", "stress", "members", "links")
    }
    for level, (size, local, segments) in enumerate(levels, 1):
        parts = {}
        for (key, version), path in sources.items():
            print(level, key, version, flush=True)
            kind = {"1": "plate", "2": "print", "3": "board"}[key[0]]
            part = component(
                key, path, data[kind], size if kind == "plate" else local, segments
            )
            parts[key, version] = part
            rows["meshes"].append(
                {
                    "level": level,
                    "part": key,
                    "version": version,
                    "nodes": part.basis.mesh.nvertices,
                    "elements": part.basis.mesh.nelements,
                    "dof": part.basis.N,
                    "ports": len(part.names),
                    "relative_volume_error": part.measure_error,
                }
            )
        for version in ["original", "bay", "trial"] + (
            ["reinforced"] if reinforced else []
        ):
            prints = version if version in ("original", "reinforced") else "trial"
            selected = [parts[k, "frame"] for k in ("1111", "1112", "1113")]
            selected.extend(parts[k, prints] for k in ("2312", "2313"))
            selected.append(
                parts[
                    "3320",
                    "trial" if version in ("trial", "reinforced") else "original",
                ]
            )
            frame = Frame(selected, data)
            evaluate(frame, {"level": level, "version": version}, rows)
        for key, records in rows.items():
            write_csv(out / (key + ".csv"), records)
    return rows


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reference", type=Path)
    cli.add_argument("assembly", type=Path)
    cli.add_argument("board", type=Path)
    cli.add_argument("--profile", type=Path, default=DEFAULT)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--reinforced", type=Path)
    args = cli.parse_args()
    run(
        args.reference,
        args.assembly,
        args.board,
        args.profile,
        args.output,
        reinforced=args.reinforced,
    )
    print("HOLD. Unit-load fixtures only.")
