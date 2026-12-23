"""Condensed bending and conduction fixtures on the three perforated PT3 plates."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT, load_bom
from quiver.network_review import read
from quiver.plate_fea import grip_nodes, mesh_face, plate


def sites(rows):
    by_plate = []
    for key in ("1111", "1112", "1113"):
        by_plate.append(
            {
                (round(float(r["dxf_x_mm"]), 3), round(float(r["dxf_y_mm"]), 3))
                for r in rows
                if r["id"] == key and float(r["diameter_mm"]) == 4.2
            }
        )
    return [
        (i, i + 1, p) for i in (0, 1) for p in sorted(by_plate[i] & by_plate[i + 1])
    ]


def local(mesh, thickness, points, thermal):
    from scipy.sparse.linalg import splu
    from skfem import Basis, BilinearForm, ElementTriMorley, ElementTriP1, asm
    from skfem.helpers import dd, ddot, trace
    from skfem.models.poisson import laplace, mass, unit_load

    @BilinearForm
    def energy(u, v, w):
        return 0.67 * ddot(dd(u), dd(v)) + 0.33 * trace(dd(u)) * trace(dd(v))

    scalar = Basis(mesh, ElementTriP1())
    if thermal:
        basis = scalar
        stiffness = asm(laplace, basis) * thickness
    else:
        basis = Basis(mesh, ElementTriMorley(), intorder=2)
        stiffness = asm(energy, basis) * (69000 * thickness**3 / (12 * (1 - 0.33**2)))
    edges = mesh.boundary_facets()
    clamp = np.concatenate(
        [
            edges[np.isin(mesh.facets[:, edges], side).all(axis=0)]
            for side in grip_nodes(mesh)
        ]
    )
    free = np.setdiff1d(np.arange(basis.N), basis.get_dofs(facets=clamp).all())
    forces = np.zeros((basis.N, 1 + len(points)))
    forces[:, 0] = asm(unit_load, basis) / basis.dx.sum()
    nodes = basis.nodal_dofs[0]
    for j, p in enumerate(points, 1):
        radius = np.linalg.norm(mesh.p.T - np.array(p), axis=1)
        ring = mesh.facets[
            :, edges[np.all(abs(radius[mesh.facets[:, edges]] - 2.1) < 0.002, axis=0)]
        ]
        if ring.shape[1] < 6 or not np.all(np.unique(ring, return_counts=True)[1] == 2):
            raise ValueError(f"{p} incomplete ring")
        lengths = np.linalg.norm(mesh.p[:, ring[0]] - mesh.p[:, ring[1]], axis=0)
        weights = np.bincount(
            ring.ravel(), np.tile(lengths, 2), minlength=mesh.nvertices
        )
        forces[nodes, j] = weights / weights.sum()
    displacement = np.zeros_like(forces)
    solve = splu(stiffness[free][:, free].tocsc())
    for i, f in enumerate(forces.T):
        displacement[free, i] = solve.solve(f[free])
    reactions = (stiffness @ displacement - forces)[nodes].sum(axis=0)
    error = float(np.max(abs(reactions + 1)))
    c = forces.T @ displacement
    if error > 1e-4 or not np.allclose(c, c.T, atol=1e-8, rtol=1e-5):
        raise ValueError(f"unbalanced plate or lost reciprocity {error}")
    # Unit-normalized thermal capacity or mechanical mass in N s²/mm.
    density = 1.0 if thermal else 2.7e-9
    m = (
        displacement[nodes].T
        @ (asm(mass, scalar) @ displacement[nodes])
        * (density * thickness)
    )
    return (c + c.T) / 2, (m + m.T) / 2, error


def reduced(c, m, links, loads, scale, thermal):
    """Use unit-load displacement shapes as a Ritz basis. Scale each link by local series stiffness."""
    from scipy.linalg import eigh

    joint = np.diag(scale / np.diag(links @ c @ links.T))
    k = c + (links @ c).T @ joint @ (links @ c)
    eig = eigh(k, m, eigvals_only=True)
    if min(eig) <= 0:
        raise ValueError("nonpositive mode")
    outputs = []
    for j, index in enumerate(loads):
        f = c[:, index]
        q = np.linalg.solve(k, f)
        values = c @ q
        coupling = joint @ links @ values
        if not np.allclose(k @ q, f) or not np.isclose(q @ k @ q, values[index]):
            raise ValueError("unbalanced reduced solution")
        # Complex response to unit harmonic excitation at half first Ritz frequency.
        w = 0.5 * np.sqrt(eig[0])
        harmonic = np.linalg.solve(k - w * w * m + 0.02j * w * np.sqrt(eig[0]) * m, f)
        outputs.append(
            {
                "loaded": 1111 + j,
                "joint_ratio": scale,
                "compliance": values[index],
                "peak_link_transfer": max(abs(coupling)),
                "first_hz": None if thermal else np.sqrt(eig[0]) / (2 * np.pi),
                "harmonic_response": None if thermal else abs(f @ harmonic),
                "slow_time": None if not thermal else 1 / eig[0],
            }
        )
    return outputs


def study(rows, size, segments, work):
    from scipy.linalg import block_diag

    links = sites(rows)
    if len(links) != 23:
        raise ValueError(f"expected 23 shared axes, got {len(links)}")
    mats = {False: [], True: []}
    load_ids = []
    at = 0
    relative = np.zeros((len(links), 3 + len(links) * 2))
    parts = load_bom().by_id()
    for i in range(3):
        part = str(1111 + i)
        face, t = plate(REPO_ROOT / parts[part].design_ref)
        mesh = mesh_face(face, size, work / (part + ".msh"), circle_points=segments)
        load_ids.append(at)
        at += 1
        points = []
        for j, (a, b, point) in enumerate(links):
            if i in (a, b):
                points.append(point)
                relative[j, at] = 1 if i == a else -1
                at += 1
        for thermal, blocks in mats.items():
            print(part, size, mesh.nvertices, thermal, flush=True)
            blocks.append(local(mesh, t, points, thermal))
    for thermal, blocks in mats.items():
        c, m, err = zip(*blocks)
        for factor in (0, 0.1, 1, 10):
            for result in reduced(
                block_diag(*c), block_diag(*m), relative, load_ids, factor, thermal
            ):
                yield dict(
                    size_mm=size,
                    segments=segments,
                    model="thermal" if thermal else "bending",
                    max_balance_error=max(err),
                    **result,
                )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("circles", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    rows = read(opt.circles)
    with TemporaryDirectory() as d:
        result = [
            r
            for s, n in ((16, 10), (10, 12), (7, 14))
            for r in study(rows, s, n, Path(d))
        ]
    opt.output.mkdir(parents=True)
    write_csv(opt.output / "coupled.csv", result)
    write_csv(
        opt.output / "ports.csv",
        [
            {"upper": 1111 + a, "lower": 1111 + b, "x_mm": x, "y_mm": y}
            for a, b, (x, y) in sites(rows)
        ],
    )
