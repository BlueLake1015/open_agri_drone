"""In-plane fixture modes and normalized heat conduction on isolated PT3 plates."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from quiver.plate_fea import grip_nodes, mesh_face, plate


def thermal(mesh, thickness):
    """Unit temperature difference between grips, insulated elsewhere. K divided by k in metres."""
    from skfem import Basis, ElementTriP1, asm, condense, solve
    from skfem.models.poisson import laplace

    if not np.isfinite(thickness) or thickness <= 0:
        raise ValueError("invalid plate thickness")
    left, right = grip_nodes(mesh)
    basis = Basis(mesh, ElementTriP1())
    matrix = thickness * 1e-3 * asm(laplace, basis)
    initial = np.zeros(basis.N)
    initial[right] = 1
    field = solve(*condense(matrix, np.zeros(basis.N), x=initial, D=np.r_[left, right]))
    flux = matrix @ field
    k = flux[right].sum()
    if (not np.isfinite(field).all() or k <= 0 or not np.isclose(k, -flux[left].sum(), atol=1e-12)
            or not np.isclose(field @ flux, k, atol=1e-12)):
        raise ValueError("heat balance failed")
    return float(k)


def modes(mesh, young, poisson, density):
    """Clamp both translations at the left grip. Constant thickness cancels from K and M."""
    from scipy.sparse.linalg import eigsh
    from skfem import Basis, ElementTriP1, ElementVector, asm, BilinearForm
    from skfem.helpers import dot
    from skfem.models.elasticity import linear_elasticity

    if (not np.isfinite([young, poisson, density]).all() or min(young, density) <= 0
            or not -1 < poisson < 0.5):
        raise ValueError("invalid material")

    @BilinearForm
    def mass(u, v, w):
        return dot(u, v)

    basis = Basis(mesh, ElementVector(ElementTriP1()))
    free = np.setdiff1d(np.arange(basis.N), basis.nodal_dofs[:, grip_nodes(mesh)[0]].ravel())
    elastic = linear_elasticity(young * poisson / (1 - poisson ** 2), young / (2 * (1 + poisson)))
    stiffness = asm(elastic, basis)[free][:, free]
    # N/mm² and mm. Convert kg/m³ to tonnes/mm³.
    inertia = density * 1e-12 * asm(mass, basis)[free][:, free]
    start = np.random.default_rng(42).standard_normal(len(free))
    values, vectors = eigsh(stiffness, k=3, M=inertia, sigma=0, which="LM", v0=start, tol=1e-9)
    lhs = stiffness @ vectors
    rhs = (inertia @ vectors) * values
    residual = np.max(np.linalg.norm(lhs - rhs, axis=0) / np.linalg.norm(rhs, axis=0))
    if (not np.isfinite(values).all() or min(values) <= 0 or not residual < 1e-5
            or not np.allclose(vectors.T @ (inertia @ vectors), np.eye(3), atol=1e-7)):
        raise ValueError(f"unverified eigenpairs, residual {residual}")
    return dict(in_plane_hz=(np.sqrt(values) / (2 * np.pi)).tolist(), max_residual=float(residual))


def study(source, directory, young=69000, poisson=0.33, density=2700, refine=False):
    face, thickness = plate(source)
    directory.mkdir(parents=True, exist_ok=False)
    rows = []
    levels = [(12, 12), (6, 18)]
    if refine:
        levels.extend([(3, 24), (1.5, 32)])
    for size, points in levels:
        mesh = mesh_face(face, size, directory / f"{size}.msh", circle_points=points)
        rows.append(dict(size_mm=size, circle_points=points, nodes=int(mesh.nvertices),
                         triangles=int(mesh.nelements), conductance_over_k_m=thermal(mesh, thickness),
                         **modes(mesh, young, poisson, density)))
    a, b = rows[-2:]
    if any(y["triangles"] <= x["triangles"] for x, y in zip(rows, rows[1:])):
        raise ValueError("mesh did not refine")
    report = dict(source=source.name, sha256=sha256(source.read_bytes()).hexdigest(),
                  model="isolated plate, in-plane clamp at X min, separate X edge conduction",
                  assumed_young_mpa=young, assumed_poisson=poisson, density_kg_m3=density,
                  thickness_mm=thickness, meshes=rows,
                  relative_frequency_change=[abs(x/y-1) for x, y in zip(a["in_plane_hz"], b["in_plane_hz"])],
                  relative_conduction_change=abs(a["conductance_over_k_m"]/b["conductance_over_k_m"]-1))
    (directory / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--young-mpa", type=float, default=69000)
    parser.add_argument("--poisson", type=float, default=0.33)
    parser.add_argument("--density", type=float, default=2700)
    parser.add_argument("--refine", action="store_true", help="add two finer meshes")
    args = parser.parse_args()
    print(study(args.step, args.output, args.young_mpa, args.poisson, args.density, args.refine))
