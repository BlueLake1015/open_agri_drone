"""Convergence and fastener sensitivity of the local PT3 battery print fixture."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np
from build123d import import_brep

from quiver.bay_elements import interfaces, reduce_print
from quiver.part_review import single_body
from quiver.structural import DEFAULT, validate
from quiver.structural_parts import tetra

LEVELS = {
    "coarse": (3, 10, None),
    "medium": (2, 12, None),
    "fine": (1.4, 14, None),
    "holes": (2, 12, 0.65),
}
PARTS = {"2312": "mount", "2313": "cover"}


def solids(directory, version):
    for key, part in PARTS.items():
        name = (
            f"{key}_bc_pcb_{part}.brep"
            if version == "original"
            else f"{key}-trial.brep"
        )
        yield key, directory / "models" / name


def run(directory, version, level, profile, out):
    settings = validate(json.loads(profile.read_text()))
    m = settings["print"]
    size, segments, bore_size = LEVELS[level]
    out.mkdir(parents=True)
    for key, path in solids(directory, version):
        body = single_body(import_brep(path))
        targets = []
        if bore_size:
            for bore, _ in interfaces(key, body).values():
                mid = (bore.start + bore.end) * 0.5
                targets.append((*mid, 4.0, bore_size))
        mesh = tetra(path, size, segments, refine_at=targets)
        for order in (1, 2):
            print(version, level, key, order, mesh.nelements, flush=True)
            data = reduce_print(key, body, mesh, order, m["young_mpa"], m["nu"])
            data.update(
                version=version,
                level=level,
                sha256=sha256(path.read_bytes()).hexdigest(),
                settings=settings,
                mesh=LEVELS[level],
            )
            (out / f"{key}-p{order}.json").write_text(
                json.dumps(data, indent=2, allow_nan=False) + "\n"
            )
        del mesh
    print("HOLD. Static local fixture only.")


def fixture(mount, cover, contact, ratio, foundation=None):
    """Attach the three base means to a rigid foundation through vertical springs."""
    from scipy.linalg import block_diag

    if (
        mount["part"] != "2312"
        or cover["part"] != "2313"
        or any(mount[k] != cover[k] for k in ("settings", "version", "level", "order"))
    ):
        raise ValueError("incompatible parts")
    names = mount["names"] + cover["names"]
    split = len(mount["names"])
    eye = np.eye(len(names))
    ground = [eye[i] for i, name in enumerate(names) if name.startswith("base")]
    tie = [
        eye[mount["names"].index(name)] - eye[split + j]
        for j, name in enumerate(cover["names"])
        if name.startswith("lid")
    ]
    if len(ground) != 3 or len(tie) != 4:
        raise ValueError("incomplete joint set")
    a, b = (np.array(p["contacts"][contact]["stiffness"]) for p in (mount, cover))
    k = block_diag(a, b)
    spring = ratio * mount["settings"]["joint_n_mm"]
    links = np.array(ground + tie)
    k += spring * links.T @ links
    load = eye[[names.index("floor"), names.index("tab")]].T
    np.linalg.cholesky(k)
    u = np.linalg.solve(k, load)
    work = load.T @ u
    reactions = spring * links @ u
    if not (
        np.allclose(work, work.T, atol=1e-8)
        and np.allclose(k @ u, load, atol=1e-8)
        and np.allclose(reactions[:3].sum(axis=0), 1, atol=1e-8, rtol=0)
    ):
        raise ValueError("fixture equilibrium failed")
    for j, name in enumerate(("floor", "tab")):
        x, y = u[:split, j], u[split:, j]
        contributions = [
            x @ a @ x,
            y @ b @ y,
            reactions[:, j] @ reactions[:, j] / spring,
        ]
        if min(contributions) < -1e-8 or not np.isclose(
            sum(contributions), work[j, j], rtol=1e-7
        ):
            raise ValueError("strain energy mismatch")
        # Three noncollinear supports admit any three base displacements
        # through a rigid plane. Their forces are consequently unchanged.
        extra = 0.0
        if foundation is not None:
            base = [names.index(name) for name in ("base-91", "base0", "base91")]
            ports = eye[base]
            c = np.asarray(foundation)
            base_k = np.linalg.inv(c + np.eye(3) / spring)
            coupled = k + ports.T @ (base_k - spring * np.eye(3)) @ ports
            global_u = np.linalg.solve(coupled, load[:, j])
            reaction = base_k @ global_u[base]
            extra = reaction @ c @ reaction
            if not np.allclose(reaction, reactions[:3, j], atol=1e-7) or not np.isclose(
                load[:, j] @ global_u, work[j, j] + extra, atol=1e-7, rtol=1e-7
            ):
                raise ValueError("support reduction mismatch")
        yield {
            "version": mount["version"],
            "level": mount["level"],
            "order": mount["order"],
            "contact": contact,
            "ratio": ratio,
            "load": name,
            "mm_per_n": work[j, j],
            "total_mm_per_n": work[j, j] + extra,
            "mount_fraction": contributions[0] / work[j, j],
            "cover_fraction": contributions[1] / work[j, j],
            "spring_fraction": contributions[2] / work[j, j],
            "peak_cover_transfer_n": max(abs(reactions[3:, j])),
            "reaction_error_n": abs(reactions[:3, j].sum() - 1),
        }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("version", choices=("original", "trial", "reinforced", "ribbed"))
    cli.add_argument("level", choices=LEVELS)
    cli.add_argument("--profile", type=Path, default=DEFAULT)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    run(args.directory, args.version, args.level, args.profile, args.output)
