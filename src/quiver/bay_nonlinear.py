"""Finite-displacement tetrahedra with unilateral cover seats on the PT3 bay fixture."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy import sparse

from quiver.bay_elements import fastener, interfaces, pressure
from quiver.bay_refinement import LEVELS
from quiver.bom import REPO_ROOT
from quiver.structural_parts import tetra


class Solid:
    """Total Lagrangian Saint Venant-Kirchhoff solid with linear tetrahedra."""

    def __init__(self, xyz, nodes, material):
        self.nodes = nodes
        self.n = len(xyz)
        vertices = xyz[nodes]
        jac = vertices[:, 1:] - vertices[:, :1]
        self.volume = np.abs(np.linalg.det(jac)) / 6
        if not np.all(self.volume > 0):
            raise ValueError("degenerate elements")
        self.g = np.vstack((-np.ones(3), np.eye(3))) @ np.linalg.inv(jac).transpose(
            0, 2, 1
        )
        self.dofs = (3 * nodes[:, :, None] + np.arange(3)).reshape(-1, 12)
        self.mass = (
            np.repeat(np.bincount(nodes.ravel(), np.repeat(self.volume / 4, 4)), 3)
            * material["density_kg_m3"]
            * 1e-12
        )
        nu = material["nu"]
        self.mu = material["young_mpa"] / (2 * (1 + nu))
        self.lam = 2 * self.mu * nu / (1 - 2 * nu)

    def evaluate(self, u, tangent=True):
        g, mu, lam = self.g, self.mu, self.lam
        F = np.eye(3) + u.reshape(-1, 3)[self.nodes].transpose(0, 2, 1) @ g
        det = np.linalg.det(F)
        if not np.min(det) > 0:
            raise ValueError("invalid deformation")
        Ft = F.transpose(0, 2, 1)
        E = (Ft @ F - np.eye(3)) / 2
        tr = np.trace(E, axis1=1, axis2=2)[:, None, None]
        S = 2 * mu * E + lam * tr * np.eye(3)
        f = self.volume[:, None, None] * (g @ S @ Ft)
        internal = np.bincount(self.dofs.ravel(), f.ravel(), minlength=3 * self.n)
        energy = np.dot(self.volume, (E * S).sum(axis=(1, 2))) / 2
        if not tangent:
            return energy, internal, S, det.min()
        # d(F S)/du, including the initial-stress term.
        h = g @ Ft
        ab = g @ g.transpose(0, 2, 1)
        kg = g @ S @ g.transpose(0, 2, 1)
        K = lam * h[:, :, :, None, None] * h[:, None, None, :, :]
        K += (
            mu
            * h[:, None, :, :, None].transpose(0, 1, 3, 2, 4)
            * h[:, :, None, None, :]
        )
        K += mu * ab[:, :, None, :, None] * (F @ Ft)[:, None, :, None, :]
        K += kg[:, :, None, :, None] * np.eye(3)[None, None, :, None, :]
        K *= self.volume[:, None, None, None, None]
        i, j = np.tril_indices(12)
        # Scatter only the element lower triangle, then mirror in global ordering.
        a, b = self.dofs[:, i], self.dofs[:, j]
        lower = sparse.coo_matrix(
            (
                K.reshape(-1, 12, 12)[:, i, j].ravel(),
                (np.maximum(a, b).ravel(), np.minimum(a, b).ravel()),
            ),
            shape=(3 * self.n,) * 2,
        ).tocsr()
        return energy, internal, lower + sparse.tril(lower, -1).T


def seat_row(mesh, point, order=1):
    faces = mesh.facets[:, mesh.boundary_facets()]
    faces = faces[:, (abs(mesh.p[2, faces] - point[2]) < 1e-5).all(axis=0)]
    xy = mesh.p[:2, faces].transpose(2, 0, 1)
    bary = np.linalg.inv(np.concatenate((xy, np.ones((len(xy), 1, 3))), axis=1)) @ [
        *point[:2],
        1,
    ]
    i = np.argmax(bary.min(axis=1))
    if bary[i].min() < -1e-6:
        raise ValueError(f"probe outside contact face {point}")
    if order == 2:
        ids = faces[:, i]
        b = bary[i]
        row = np.zeros(mesh.nvertices + mesh.nedges)
        row[ids] = b * (2 * b - 1)
        for a, c in ((0, 1), (1, 2), (0, 2)):
            (edge,) = np.flatnonzero(
                (mesh.edges == np.sort(ids[[a, c]])[:, None]).all(axis=0)
            )
            row[mesh.nvertices + edge] = 4 * b[a] * b[c]
        return row
    row = np.zeros(mesh.nvertices)
    row[faces[:, i]] = bary[i]
    return row


def geometry(folder, level, *, elastic_order=None):
    from build123d import import_brep

    from quiver.part_review import single_body

    material = json.loads((REPO_ROOT / "profiles/structural.json").read_text())["print"]
    points, cells, ports = [], [], []
    order = 1 if elastic_order is None else elastic_order
    stiffness = []
    for key, z in (("2312", -20), ("2313", 16.25)):
        path = folder / "models" / f"{key}-trial.brep"
        body = single_body(import_brep(path))
        mesh = tetra(path, *LEVELS[level][:2])
        cells.append(mesh.t.T + sum(map(len, points)))
        points.append(mesh.p.T)
        if elastic_order is not None:
            from quiver.seat_contact import elasticity

            stiffness.append(elasticity(mesh, body, material, order))
        port = {"load": pressure(mesh, key, z, order)}
        for name, (bore, height) in sorted(interfaces(key, body).items()):
            port[name] = fastener(mesh, bore, height, order, "rim")
            if name.startswith("lid"):
                for j, (dx, dy) in enumerate(((1, 0), (-1, 0), (0, 1), (0, -1))):
                    port[name + str(j)] = seat_row(
                        mesh,
                        [bore.start.X + 2.6 * dx, bore.start.Y + 2.6 * dy, height],
                        order,
                    )
        ports.append(port)
    solid = (
        sparse.block_diag(stiffness, format="csr")
        if stiffness
        else Solid(np.vstack(points), np.vstack(cells), material)
    )
    mount, cover = ports
    links = []
    loads = []
    for j in range(2):
        loads.append(
            np.kron(
                np.hstack([p["load"] * (i == j) for i, p in enumerate(ports)]),
                [0, 0, 1],
            )
        )
    for key in ("base-91", "base0", "base91"):
        links.extend(
            np.kron(np.r_[mount[key], np.zeros_like(cover["load"])], np.eye(3))
        )
    for key in ("lid-91", "lid-49", "lid49", "lid91"):
        links.extend(np.kron(np.r_[-mount[key], cover[key]], np.eye(3)))
        for j in range(4):
            k = key + str(j)
            links.append(np.kron(np.r_[-mount[k], cover[k]], [0, 0, 1]))
    return solid, sparse.csr_matrix(links), np.array(loads)


def joint(d, preload):
    """Three supports and four groups of shear, screw tension and four seat contacts."""
    if not np.isfinite(preload) or preload < 0 or d.shape != (37,):
        raise ValueError("invalid joint state")
    k = np.r_[
        np.full(9, 1000.0),
        np.tile([1000.0, 1000.0, 400.0, 150.0, 150.0, 150.0, 150.0], 4),
    ]
    p = np.r_[np.zeros(9), np.tile([0, 0, preload, *([-preload / 4] * 4)], 4)]
    sign = np.r_[np.zeros(9), np.tile([0, 0, 1, -1, -1, -1, -1], 4)]
    force = p + k * d
    active = sign * force >= 0
    return np.where(active, force, 0), k * active


def factor(k):
    from cvxopt import cholmod, matrix, spmatrix

    l = sparse.tril(k, format="coo")
    m = spmatrix(l.data, l.row.astype("int64"), l.col.astype("int64"), size=l.shape)
    f = cholmod.symbolic(m)
    cholmod.numeric(m, f)

    def solve(rhs):
        b = matrix(rhs)
        cholmod.solve(f, b)
        return np.asarray(b).reshape(rhs.shape)

    return solve


def equilibrium(solid, links, u, load, preload):
    for iteration in range(24):
        _, internal, k = solid.evaluate(u)
        forces, t = joint(links @ u, preload)
        residual = load - internal - links.T @ forces
        error = max(abs(residual))
        tangent = k + links.T @ sparse.diags(t) @ links
        if error < 2e-8:
            if abs(forces[2:9:3].sum() - load[2::3].sum()) > 1e-6:
                raise ValueError("unbalanced reactions")
            return u, forces, tangent, iteration, error
        step = factor(tangent)(residual)
        u = u + step
    raise ValueError(f"Newton iteration did not converge {error}")


def modes(k, mass):
    from scipy.sparse.linalg import LinearOperator, eigsh

    inv = LinearOperator(k.shape, matvec=factor(k), dtype=float)
    values, v = eigsh(
        k,
        k=5,
        M=sparse.diags(mass),
        sigma=0,
        OPinv=inv,
        tol=1e-9,
        v0=np.random.default_rng(42).standard_normal(len(mass)),
    )
    rhs = mass[:, None] * v * values
    error = max(np.linalg.norm(k @ v - rhs, axis=0) / np.linalg.norm(rhs, axis=0))
    if min(values) <= 0 or not error < 1e-5:
        raise ValueError(f"invalid modes {error}")
    return (np.sqrt(values) / (2 * np.pi)).tolist(), float(error)


def study(folder, level, preload, output):
    solid, links, loads = geometry(folder, level)
    print(solid.n, len(solid.nodes), flush=True)
    zero = np.zeros_like(loads[0])
    base, _, k, _, _ = equilibrium(solid, links, zero, zero, preload)
    freq, error = modes(k, solid.mass)
    initial = solid.evaluate(base, False)[2]
    rows = []
    for name, load in zip(("floor", "tab"), loads):
        u = base
        slope = load @ factor(k)(load)
        for amplitude in (0.05, 0.25, 0.5, 1.0):
            u, forces, kt, n, err = equilibrium(
                solid, links, u, load * amplitude, preload
            )
            _, _, stress, mindet = solid.evaluate(u, False)
            change = stress - initial
            dev = (
                change
                - np.trace(change, axis1=1, axis2=2)[:, None, None] * np.eye(3) / 3
            )
            vm = np.sqrt(1.5 * (dev**2).sum(axis=(1, 2)))
            f = forces[9:].reshape(4, 7)
            row = {
                "load": name,
                "force_n": amplitude,
                "initial_mm_n": slope,
                "travel_mm": load @ (u - base),
                "min_det": mindet,
                "iterations": n,
                "residual_n": err,
                "open_points": int((f[:, 3:] == 0).sum()),
                "bolt_n": f[:, 2].tolist(),
                "seat_n": (-f[:, 3:].sum(axis=1)).tolist(),
                "p3_mpa": np.average(vm**3, weights=solid.volume) ** (1 / 3),
                "p5_mpa": np.average(vm**5, weights=solid.volume) ** (1 / 5),
            }
            print(row, flush=True)
            rows.append(row)
        row["loaded_modes_hz"], row["mode_error"] = modes(kt, solid.mass)
    with output.open("x") as stream:
        json.dump(
            {
                "level": level,
                "preload_n": preload,
                "nodes": solid.n,
                "elements": len(solid.nodes),
                "modes_hz": freq,
                "mode_error": error,
                "rows": rows,
                "status": "HOLD",
            },
            stream,
            indent=2,
            allow_nan=False,
        )
        stream.write("\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("level", choices=("coarse", "medium"))
    cli.add_argument("preload", type=float)
    cli.add_argument("output", type=Path)
    opt = cli.parse_args()
    study(opt.folder, opt.level, opt.preload, opt.output)
