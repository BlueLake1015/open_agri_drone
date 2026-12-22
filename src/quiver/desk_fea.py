"""Transverse compliance and transient heat diffusion on the three isolated PT3 plates."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from quiver.bom import REPO_ROOT, load_bom
from quiver.plate_fea import grip_nodes, mesh_face, plate


def bend(mesh, thickness, young=69000., poisson=0.33):
    """Kirchhoff plate, Morley triangles, unit distributed force and two clamped X edges."""
    from skfem import Basis, BilinearForm, ElementTriMorley, asm, condense, solve
    from skfem.helpers import dd, ddot, trace
    from skfem.models.poisson import unit_load

    if (not np.isfinite([thickness, young, poisson]).all() or min(thickness, young) <= 0
            or not -1 < poisson < 0.5):
        raise ValueError("invalid plate properties")

    @BilinearForm
    def energy(u, v, w):
        return (1-poisson)*ddot(dd(u), dd(v)) + poisson*trace(dd(u))*trace(dd(v))

    basis = Basis(mesh, ElementTriMorley(), intorder=2)
    rigidity = young*thickness**3/(12*(1-poisson**2))
    stiffness = asm(energy, basis)*rigidity
    load = asm(unit_load, basis)/basis.dx.sum()
    left, right = grip_nodes(mesh)
    sides = mesh.boundary_facets()
    clamp = np.concatenate([sides[np.isin(mesh.facets[:, sides], nodes).all(axis=0)]
                            for nodes in (left, right)])
    fixed = basis.get_dofs(facets=clamp).all()
    u = solve(*condense(stiffness, load, D=fixed))
    nodes = basis.nodal_dofs[0]
    reactions = (stiffness@u-load)[nodes]
    residual = abs(float(reactions.sum())+1)
    if (not np.isfinite(u).all() or residual > 0.001 or load@u <= 0
            or not np.isclose(u@stiffness.dot(u), load@u, rtol=0.0005)):
        raise ValueError(f"unbalanced plate solution {residual}")
    return dict(average_mm_per_n=float(load@u), max_nodal_mm_per_n=float(np.abs(u[nodes]).max()),
                force_residual_n=residual, dofs=int(basis.N))


def diffusion(mesh, steps):
    """Unit temperature step at right, left zero. Time scaled by width²/diffusivity."""
    from scipy.sparse.linalg import factorized
    from skfem import Basis, ElementTriP1, asm
    from skfem.models.poisson import laplace, mass

    if type(steps) is not int or steps < 4 or steps % 4:
        raise ValueError("expected a positive multiple of four time steps")
    b = Basis(mesh, ElementTriP1())
    left, right = grip_nodes(mesh)
    free = np.setdiff1d(np.arange(b.N), np.r_[left, right])
    m = asm(mass, b)
    k = asm(laplace, b)
    dt = np.ptp(mesh.p[0])**2*0.25/steps
    lhs = (m+dt*k)[free]
    solve = factorized(lhs[:, free].tocsc())
    forcing = lhs[:, right].sum(axis=1).A1
    state = np.zeros(b.N)
    area = m.sum()
    samples = []
    error = 0.
    for i in range(steps):
        old = state.copy()
        state[free] = solve((m@old)[free]-forcing)
        state[right] = 1
        change = m@(state-old)
        balance = change+dt*(k@state)
        error = max(error, abs(balance[np.r_[left, right]].sum()-change.sum())/area)
        if (i+1) % (steps//4) == 0:
            samples.append(float((m@state).sum()/area))
    if (not np.isfinite(samples).all() or not all(0 < x < 1 for x in samples)
            or np.any(np.diff(samples) < 0) or error > 1e-8):
        raise ValueError("invalid temperature or heat balance")
    return dict(steps=steps, means=samples, max_balance_error=float(error))


def study(key):
    source = REPO_ROOT/load_bom().by_id()[key].design_ref
    face, thickness = plate(source)
    runs = []
    with TemporaryDirectory() as work:
        for size, circles in [(14, 10), (8, 14), (5, 18)]:
            mesh = mesh_face(face, size, Path(work)/"plate.msh", circle_points=circles)
            row = dict(size_mm=size, circle_points=circles, nodes=int(mesh.nvertices),
                       bending=bend(mesh, thickness), thermal=[diffusion(mesh, n) for n in (16, 32)])
            print(key, row, flush=True)
            runs.append(row)
    a, b = runs[-2:]
    return dict(part=key, sha256=sha256(source.read_bytes()).hexdigest(), thickness_mm=thickness,
                young_mpa=69000, poisson=0.33, meshes=runs, scope="Isolated X grips. No assembly loads.",
                last_compliance_change=abs(a["bending"]["average_mm_per_n"]/b["bending"]["average_mm_per_n"]-1),
                last_thermal_change=abs(a["thermal"][-1]["means"][-1]-b["thermal"][-1]["means"][-1]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("key", choices=("1111","1112","1113"))
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    result = study(opt.key)
    with opt.output.open("x") as f:
        f.write(json.dumps(result, indent=2, allow_nan=False)+"\n")
