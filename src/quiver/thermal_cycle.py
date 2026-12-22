"""Restrained thermal strain on an isolated plate. No fatigue-life or service load inference."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from quiver.bom import load_bom, REPO_ROOT
from quiver.plate_fea import grip_nodes, mesh_face, plate


def cycle(mesh, thickness, *, young=69000, poisson=0.33, strain=23e-6, uniform=False):
    """Solve conduction then plane stress, using two X grips and one Y datum."""
    from skfem import Basis, ElementTriP1, ElementVector, LinearForm, asm, condense, solve
    from skfem.helpers import div
    from skfem.models.elasticity import linear_elasticity
    from skfem.models.poisson import laplace

    if (not np.isfinite([thickness, young, poisson, strain]).all()
            or min(thickness, young, strain) <= 0 or not -1 < poisson < 0.5):
        raise ValueError("invalid thermal fixture")
    scalar = Basis(mesh, ElementTriP1())
    left, right = grip_nodes(mesh)
    temperature = np.zeros(scalar.N)
    temperature[left] = int(uniform)
    temperature[right] = 1
    heat = asm(laplace, scalar)
    field = solve(*condense(heat, np.zeros(scalar.N), x=temperature, D=np.r_[left, right]))
    flux = heat @ field
    if not np.isclose(flux[left].sum(), -flux[right].sum(), atol=1e-8):
        raise ValueError("unbalanced heat transfer")
    pressure = young * strain / (1 - poisson)

    @LinearForm
    def load(v, w):
        return div(v) * w.temperature * pressure

    vector = Basis(mesh, ElementVector(ElementTriP1()))
    lam, mu = young * poisson / (1 - poisson**2), young / (2*(1 + poisson))
    matrix = asm(linear_elasticity(lam, mu), vector)
    temp = scalar.interpolate(field)
    f = asm(load, vector, temperature=temp)
    a, b = vector.nodal_dofs[0, left], vector.nodal_dofs[0, right]
    fixed = np.r_[a, b, vector.nodal_dofs[1, left[0]]]
    u = solve(*condense(matrix, f, D=fixed))
    reactions = (matrix @ u - f)*thickness
    force = reactions[a].sum()
    if (not np.isclose(force, -reactions[b].sum(), atol=1e-7)
            or not np.isclose(u @ f, u @ (matrix @ u), rtol=1e-7) or force <= 0):
        raise ValueError("unbalanced mechanical response")
    grad = vector.interpolate(u).grad.mean(axis=-1)
    common = lam*(grad[0, 0] + grad[1, 1]) - pressure*temp.mean(axis=-1)
    sx, sy = common + 2*mu*grad[0, 0], common + 2*mu*grad[1, 1]
    shear = mu*(grad[0, 1] + grad[1, 0])
    # Proportional cycle from zero to the imposed gradient and back.
    equivalent = np.sqrt(sx*sx + sy*sy - sx*sy + 3*shear*shear)
    area = abs(mesh.mapping().detA)/2
    rms = np.sqrt(np.average(equivalent**2, weights=area))
    return dict(reaction_n=float(force), area_rms_range_mpa=float(rms),
                peak_range_mpa=float(equivalent.max()), nodes=int(scalar.N))


def study(key):
    source = REPO_ROOT/load_bom().by_id()[key].design_ref
    face, thickness = plate(source)
    rows = []
    with TemporaryDirectory() as work:
        for size, points in [(12, 12), (6, 18), (3, 24)]:
            mesh = mesh_face(face, size, Path(work)/"plate.msh", circle_points=points)
            rows.append(dict(size_mm=size, circle_points=points, **cycle(mesh, thickness)))
    return dict(id=key, sha256=sha256(source.read_bytes()).hexdigest(), thickness_mm=thickness,
                meshes=rows, last_relative_change={
                    name: abs(rows[-2][name]/rows[-1][name]-1)
                    for name in ("reaction_n", "area_rms_range_mpa", "peak_range_mpa")})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    data = dict(scope="X restrained, linear 0 to 1 K differential cycle. Illustrative properties only.",
                young_mpa=69000, poisson=0.33, expansion_per_k=23e-6,
                plates=[study(key) for key in ("1111", "1112", "1113")])
    with args.output.open("x") as stream:
        stream.write(json.dumps(data, indent=2, allow_nan=False)+"\n")
