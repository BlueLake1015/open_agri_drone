"""Offline plane-stress extension study for uniform, XY-oriented STEP plates."""
from __future__ import annotations

import argparse
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from build123d import Axis, GeomType, export_step, import_step

from quiver.bom import REPO_ROOT, load_bom
from quiver.part_review import single_body


def plate(source):
    solid = single_body(import_step(source))
    face = solid.faces().sort_by(Axis.Z)[-1]
    thickness = solid.bounding_box().size.Z
    if (face.geom_type != GeomType.PLANE or face.normal_at().Z < 0.999999
            or not np.isclose(face.area * thickness, solid.volume, rtol=1e-7)):
        raise ValueError("expected an XY plate with uniform thickness")
    return face, thickness


def mesh_face(face, size, path, *, circle_points=32):
    import gmsh
    from skfem import MeshTri

    if gmsh.isInitialized():
        raise RuntimeError("run in a separate process from an active Gmsh session")
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.add("plate")
        with TemporaryDirectory() as work:
            source = Path(work) / "face.step"
            if not export_step(face, source):
                raise ValueError("face export failed")
            gmsh.model.occ.importShapes(str(source))
            gmsh.model.occ.synchronize()
        if len(gmsh.model.getEntities(2)) != 1:
            raise ValueError("expected one meshed plate surface")
        gmsh.option.setNumber("Mesh.MeshSizeMax", size)
        gmsh.option.setNumber("Mesh.MinimumCirclePoints", circle_points)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", circle_points)
        gmsh.model.mesh.generate(2)
        gmsh.write(str(path))
        tags, xyz, _ = gmsh.model.mesh.getNodes()
        kinds, _, triangles = gmsh.model.mesh.getElements(2)
        if list(kinds) != [2]:
            raise ValueError("expected linear triangular elements")
        pts = xyz.reshape(-1, 3)[:, :2]
        order = np.argsort(tags)
        idx = order[np.searchsorted(tags[order], triangles[0])]
        if not np.array_equal(tags[idx], triangles[0]) or len(np.unique(idx)) != len(tags):
            raise ValueError("incomplete mesh connectivity")
        mesh = MeshTri(pts.T.copy(), idx.reshape(-1, 3).T.copy())
        area = abs(mesh.mapping().detA).sum() / 2
        if abs(area / face.area - 1) > 0.005:
            raise ValueError("mesh area differs by over 0.5 percent")
        # Euler characteristic of one connected planar region with through holes.
        if mesh.nvertices - mesh.facets.shape[1] + mesh.nelements != 1 - len(face.inner_wires()):
            raise ValueError("mesh lost or gained a boundary loop")
        return mesh
    finally:
        gmsh.finalize()


def grip_nodes(mesh):
    x = mesh.p[0]
    rails = []
    for edge in (x.min(), x.max()):
        boundary = mesh.boundary_facets()
        segments = mesh.facets[:, boundary]
        nodes = np.unique(segments[:, np.all(np.abs(x[segments] - edge) < 1e-6, axis=0)])
        if len(nodes) < 2:
            raise ValueError("each grip needs a straight boundary edge at the X extreme")
        rails.append(nodes)
    return rails


def solve_plate(mesh, thickness, young, poisson, extension):
    from skfem import Basis, ElementTriP1, ElementVector, asm, condense, solve
    from skfem.models.elasticity import linear_elasticity

    if (not np.isfinite([thickness, young, poisson, extension]).all() or
            min(thickness, young, extension) <= 0 or not -1 < poisson < 0.5):
        raise ValueError("invalid plate or load parameters")
    basis = Basis(mesh, ElementVector(ElementTriP1()))
    lam = young * poisson / (1 - poisson ** 2)
    mu = young / (2 * (1 + poisson))
    matrix = thickness * asm(linear_elasticity(lam, mu), basis)
    rails = grip_nodes(mesh)
    left, right = (basis.nodal_dofs[0, nodes] for nodes in rails)
    fixed = np.r_[left, right, basis.nodal_dofs[1, rails[0][0]]]
    u0 = np.zeros(basis.N)
    u0[right] = extension
    u = solve(*condense(matrix, np.zeros(basis.N), x=u0, D=fixed))
    reactions = matrix @ u
    force = reactions[right].sum()
    energy = 0.5 * (u @ reactions)
    if (not np.isfinite(u).all() or force <= 0 or
            not np.isclose(force, -reactions[left].sum(), rtol=1e-6) or
            not np.isclose(2 * energy, force * extension, rtol=1e-6)):
        raise ValueError("unbalanced reactions or strain energy")
    grad = basis.interpolate(u).grad.mean(axis=-1)
    pressure = lam * (grad[0, 0] + grad[1, 1])
    sx, sy = pressure + 2 * mu * grad[0, 0], pressure + 2 * mu * grad[1, 1]
    shear = mu * (grad[0, 1] + grad[1, 0])
    vm = np.sqrt(sx*sx + sy*sy - sx*sy + 3*shear*shear)
    summary = dict(nodes=int(mesh.nvertices), triangles=int(mesh.nelements),
                   reaction_n=float(force), strain_energy_n_mm=float(energy),
                   peak_element_mpa=float(vm.max()))
    return summary, u[basis.nodal_dofs], vm


def study(source, directory, sizes, young, poisson, extension):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    if not all(np.isfinite(s) and s > 0 for s in sizes) or not sizes[0] > sizes[1]:
        raise ValueError("supply two positive mesh sizes in decreasing order")
    face, thickness = plate(source)
    directory.mkdir(parents=True, exist_ok=False)
    report = dict(source=source.name, sha256=sha256(source.read_bytes()).hexdigest(),
                  model="plane stress, X edge extension, one transverse anchor",
                  thickness_mm=thickness, assumed_young_mpa=young, assumed_poisson=poisson,
                  extension_mm=extension, meshes=[])
    for name, size in zip(("coarse", "fine"), sizes, strict=True):
        mesh = mesh_face(face, size, directory / f"{name}.msh")
        summary, u, vm = solve_plate(mesh, thickness, young, poisson, extension)
        report["meshes"].append(dict(max_edge_target_mm=size, **summary))
        np.savez_compressed(directory / f"{name}.npz", xy_mm=mesh.p, triangles=mesh.t,
                            displacement_mm=u, von_mises_mpa=vm)
    coarse, fine = report["meshes"]
    if fine["triangles"] <= coarse["triangles"]:
        raise ValueError("requested refinement did not increase the element count")
    report["relative_reaction_change"] = abs(coarse["reaction_n"] / fine["reaction_n"] - 1)
    fig, ax = plt.subplots(figsize=(9, 7), layout="constrained")
    artist = ax.tripcolor(*mesh.p, mesh.t.T, facecolors=vm, cmap="viridis")
    ax.set(aspect="equal", xlabel="X (mm)", ylabel="Y (mm)",
           title=f"{source.stem}   /   In-plane extension {extension:g} mm")
    fig.colorbar(artist, ax=ax, label="Element von Mises stress (MPa)")
    fig.suptitle("Illustrative fixture study · assumed linear elastic material")
    fig.savefig(directory / "stress.png", dpi=150)
    plt.close(fig)
    (directory / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step", type=Path, default=REPO_ROOT / load_bom().by_id()["1113"].design_ref)
    parser.add_argument("--output", type=Path, required=True, help="new directory")
    parser.add_argument("--sizes", nargs=2, type=float, default=[8, 4])
    parser.add_argument("--young-mpa", type=float, default=69000)
    parser.add_argument("--poisson", type=float, default=0.33)
    parser.add_argument("--extension-mm", type=float, default=0.01)
    args = parser.parse_args()
    with TemporaryDirectory() as work:
        result = Path(work) / "study"
        report = study(args.step, result, args.sizes, args.young_mpa, args.poisson, args.extension_mm)
        import shutil
        shutil.copytree(result, args.output)
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
