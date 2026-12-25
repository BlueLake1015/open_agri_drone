"""Condense elastic bay prints with all 37 joint directions, then allow seat separation."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy import sparse

from quiver.bay_nonlinear import factor, geometry, joint


def elasticity(mesh, body, material, order):
    from skfem import Basis, ElementTetP1, ElementTetP2, ElementVector, asm
    from skfem.models.elasticity import lame_parameters, linear_elasticity

    basis = Basis(
        mesh, ElementVector({1: ElementTetP1, 2: ElementTetP2}[order]()), intorder=2
    )
    if (
        abs(basis.dx.sum() / body.volume - 1) > 0.005
        or not np.array_equal(basis.nodal_dofs[2], np.arange(mesh.nvertices) * 3 + 2)
        or (
            order == 2
            and not np.array_equal(
                basis.edge_dofs[2], 3 * (mesh.nvertices + np.arange(mesh.nedges)) + 2
            )
        )
    ):
        raise ValueError("check mesh and displacement indexing")
    return asm(
        linear_elasticity(*lame_parameters(material["young_mpa"], material["nu"])),
        basis,
    )


def condense(k, links, loads):
    # All springs closed is a nonsingular reference. Removing a spring adds its
    # fictitious reaction back to the RHS, which only needs 39 influence vectors.
    t = joint(np.zeros(37), 1)[1]
    ref = k + links.T @ sparse.diags(t) @ links
    rhs = np.vstack([links.toarray(), loads]).T.copy()
    solve = factor(ref)
    u = solve(rhs)
    err = float(np.max(abs(ref @ u - rhs)))
    c = rhs.T @ u
    if err > 1e-7 or not np.allclose(c, c.T, atol=1e-9):
        raise ValueError(f"unbalanced reduction {err}")
    return (c + c.T) / 2, err


def solve_contact(c, preload, force):
    p, k = joint(np.zeros(37), preload)
    t = k
    for _ in range(32):
        rhs = np.r_[-p * (t > 0), force]
        correction = np.r_[k - t, 0, 0]
        u = np.linalg.solve(np.eye(39) - c * correction, c @ rhs)
        f, updated = joint(u[:37], preload)
        if np.array_equal(t, updated):
            err = max(abs(u - c @ np.r_[k * u[:37] - f, force]))
            if (
                err > 1e-9
                or abs(f[2:9:3].sum() - sum(force)) > 1e-6
                or abs(f[9:].reshape(4, 7)[:, 2:].sum() - force[1]) > 1e-6
            ):
                raise ValueError("lost equilibrium")
            return u[-2:], f[9:].reshape(4, 7)
        t = updated
    raise ValueError("active set did not converge")


def replay(c):
    rows = []
    for preload in (0.1, 1, 5):
        base, _ = solve_contact(c, preload, [0, 0])
        for i, name in enumerate(("floor", "tab")):
            for n in (0.05, 0.25, 0.5, 1.0):
                x, f = solve_contact(c, preload, np.eye(2)[i] * n)
                rows.append(
                    {
                        "preload_n": preload,
                        "load": name,
                        "force_n": n,
                        "travel_mm": float(x[i] - base[i]),
                        "open_points": int((f[:, 3:] == 0).sum()),
                        "max_bolt_n": float(max(f[:, 2])),
                    }
                )
    return rows


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("level", choices=["coarse", "medium", "fine"])
    cli.add_argument("order", type=int, choices=[1, 2])
    cli.add_argument("output", type=Path)
    a = cli.parse_args()
    k, links, loads = geometry(a.folder, a.level, elastic_order=a.order)
    print("DOFs", k.shape[0], flush=True)
    c, err = condense(k, links, loads)
    data = {
        "level": a.level,
        "order": a.order,
        "dofs": k.shape[0],
        "error_n": err,
        "compliance": c.tolist(),
        "rows": replay(c),
        "status": "HOLD",
    }
    with a.output.open("x") as stream:
        json.dump(data, stream, allow_nan=False)
        stream.write("\n")
