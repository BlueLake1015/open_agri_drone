"""Condense perforated plates and solid prints onto vertical and thermal interfaces."""

from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from build123d import import_brep, import_step

from quiver.bom import REPO_ROOT
from quiver.bores import groups
from quiver.network_review import read
from quiver.part_review import single_body
from quiver.plate_fea import mesh_face, plate


@dataclass
class Component:
    key: str
    names: list
    xy: np.ndarray
    stiffness: np.ndarray
    inertia: np.ndarray
    heat: np.ndarray
    basis: object
    shapes: np.ndarray
    material: dict
    thickness: float
    measure_error: float

    def stresses(self, values):
        """Element equivalent stress at the plate face or within linear tetrahedra."""
        u = self.basis.interpolate(self.shapes @ values)
        young, nu = self.material["young_mpa"], self.material["nu"]
        if self.thickness:
            curv = u.hess[..., 0]
            c = young * self.thickness / (2 * (1 - nu**2))
            x, y = curv[0, 0], curv[1, 1]
            a, b = c * (x + nu * y), c * (y + nu * x)
            shear = c * (1 - nu) * curv[0, 1]
            sq = a * a + b * b - a * b + 3 * shear**2
        else:
            grad = u.grad[..., 0]
            strain = (grad + grad.swapaxes(0, 1)) / 2
            dev = strain - np.eye(3)[:, :, None] * np.trace(strain) / 3
            sq = 1.5 * (young / (1 + nu)) ** 2 * (dev**2).sum(axis=(0, 1))
        weights = self.basis.dx.sum(axis=1)
        # Compare power means for a proportional zero-to-unit cycle. The
        # exponents only vary the weight of high stresses, with no life law.
        return {
            "rms_mpa": np.sqrt(np.average(sq, weights=weights)),
            "peak_mpa": np.sqrt(sq.max()),
            "p3_mpa": np.average(sq**1.5, weights=weights) ** (1 / 3),
            "p5_mpa": np.average(sq**2.5, weights=weights) ** (1 / 5),
        }


def condense(k, rows):
    """Minimum energy for each prescribed unit interface average. No edge clamps."""
    from scipy.sparse import bmat, csr_matrix
    from scipy.sparse.linalg import splu

    a = csr_matrix(np.asarray(rows))
    n = len(rows)
    saddle = bmat([[k, a.T], [a, None]], format="csc")
    rhs = np.zeros((saddle.shape[0], n))
    rhs[-n:] = np.eye(n)
    factor = splu(saddle)
    sol = factor.solve(rhs)
    sol += factor.solve(rhs - saddle @ sol)
    shapes, reduced = sol[:-n], -sol[-n:]
    if (
        not np.allclose(a @ shapes, np.eye(n), atol=1e-7)
        or not np.allclose(reduced, reduced.T, atol=1e-6, rtol=1e-6)
        or not np.allclose(shapes.T @ (k @ shapes), reduced, atol=1e-6, rtol=1e-6)
    ):
        raise ValueError(
            f"constraint, reciprocity or energy mismatch {np.max(abs(a @ shapes - np.eye(n)))}, {np.max(abs(reduced - reduced.T))}, {np.max(abs(shapes.T @ (k @ shapes) - reduced))}"
        )
    return shapes, (reduced + reduced.T) / 2


def tetra(path, size, segments, *, refine_at=()):
    import gmsh
    from skfem import MeshTet

    if gmsh.isInitialized():
        raise RuntimeError("run outside any active Gmsh session")
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.add("print")
        gmsh.model.occ.importShapes(str(path))
        gmsh.model.occ.synchronize()
        if len(gmsh.model.getEntities(3)) != 1:
            raise ValueError("expected one volume")
        gmsh.option.setNumber("Mesh.MeshSizeMax", size)
        gmsh.option.setNumber("Mesh.MinimumCirclePoints", segments)
        if refine_at:
            field = gmsh.model.mesh.field
            balls = []
            for x, y, z, radius, target in refine_at:
                ball = field.add("Ball")
                for name, value in (
                    ("XCenter", x),
                    ("YCenter", y),
                    ("ZCenter", z),
                    ("Radius", radius),
                    ("Thickness", radius),
                    ("VIn", target),
                    ("VOut", size),
                ):
                    field.setNumber(ball, name, value)
                balls.append(ball)
            combined = field.add("Min")
            field.setNumbers(combined, "FieldsList", balls)
            field.setAsBackgroundMesh(combined)
        gmsh.model.mesh.generate(3)
        tags, xyz, _ = gmsh.model.mesh.getNodes()
        kinds, _, cells = gmsh.model.mesh.getElements(3)
        if list(kinds) != [4]:
            raise ValueError("expected linear tetrahedra")
        order = np.argsort(tags)
        idx = order[np.searchsorted(tags[order], cells[0])]
        if not np.array_equal(tags[idx], cells[0]) or len(np.unique(idx)) != len(tags):
            raise ValueError("incomplete solid mesh")
        return MeshTet(xyz.reshape(-1, 3).T.copy(), idx.reshape(-1, 4).T.copy())
    finally:
        gmsh.finalize()


def ring(mesh, x, y, radius, z=None):
    """Length-weighted mean displacement around one circular rim."""
    if z is None:
        edges = mesh.facets[:, mesh.boundary_facets()]
    else:
        edges = mesh.edges[:, mesh.boundary_edges()]
        edges = edges[:, (abs(mesh.p[2, edges] - z) < 1e-5).all(axis=0)]
    radial = np.hypot(mesh.p[0] - x, mesh.p[1] - y)
    edges = edges[:, (abs(radial[edges] - radius) < 1e-5).all(axis=0)]
    lengths = np.linalg.norm(mesh.p[:, edges[0]] - mesh.p[:, edges[1]], axis=0)
    if (
        len(lengths) < 6
        or not np.all(np.unique(edges, return_counts=True)[1] == 2)
        or not 0.95 < lengths.sum() / (2 * np.pi * radius) < 1.001
    ):
        raise ValueError(f"incomplete ring {x, y, z, radius}")
    weights = np.bincount(edges.ravel(), np.tile(lengths, 2), minlength=mesh.nvertices)
    return weights / weights.sum()


def patch(mesh, z, y, width, depth):
    """Average a fixed grid of point probes on a planar underside using barycentric weights."""
    faces = mesh.facets[:, mesh.boundary_facets()]
    faces = faces[:, (abs(mesh.p[2, faces] - z) < 1e-5).all(axis=0)]
    xy = mesh.p[:2, faces].transpose(2, 0, 1)
    inverse = np.linalg.inv(np.concatenate([xy, np.ones((len(xy), 1, 3))], axis=1))
    row = np.zeros(mesh.nvertices)
    for x in np.linspace(-width / 2, width / 2, 13):
        for v in np.linspace(y - depth / 2, y + depth / 2, 5):
            bary = inverse @ [x, v, 1]
            hit = np.flatnonzero(bary.min(axis=1) >= -1e-7)
            if not len(hit):
                raise ValueError(f"probe outside solid {x, v, z}")
            i = hit[0]
            row[faces[:, i]] += bary[i] / 65
    return row


def ports(key, mesh, body):
    """Named interfaces, shared by conduction and out-of-plane bending."""
    bores = groups(body)
    if key.startswith("11"):
        for r in read(REPO_ROOT / "verification/offline/axes.csv"):
            if r["plate"] == key:
                x, y = float(r["x_mm"]), float(r["y_mm"])
                yield f"beam{r['occurrence']}/{x:.3f}/{y:.3f}", ring(mesh, x, y, 2.1)
        if key == "1113":
            for i, b in enumerate(bores["Z/4.3/4"]):
                yield f"foot{i}", ring(mesh, b.start.X, b.start.Y, b.radius)
        else:
            for i, b in enumerate(bores["Z/3/1"]):
                yield f"arm{i}", ring(mesh, b.start.X, b.start.Y, b.radius)
        if key == "1112":
            for b in bores["Z/4.2/1"]:
                if b.start.Y < -140 or (
                    abs(b.start.X) < 0.01 and abs(b.start.Y + 52) < 0.01
                ):
                    yield (
                        f"base{round(b.start.X)}",
                        ring(mesh, b.start.X, b.start.Y, b.radius),
                    )
    elif key == "3320":
        for name, group in [("pcb", "Z/4.2/1.51"), ("guide", "Z/4/1.51")]:
            for b in bores[group]:
                yield (
                    f"{name}{round(b.start.X)}",
                    ring(mesh, b.start.X, b.start.Y, b.radius),
                )
    else:
        for group, items in bores.items():
            for b in items:
                if key == "2312":
                    if group == "Z/4/5":
                        name, p = "pcb", b.end
                    elif abs(b.start.Z + 20) < 1e-5:
                        name, p = "base", b.start
                    else:
                        name, p = "lid", b.end
                elif group != "Z/4/6":
                    name, p = "lid", b.start
                else:
                    continue
                yield f"{name}{round(p.X)}", ring(mesh, p.X, p.Y, b.radius, p.Z)
        if key == "2312":
            yield "floor", patch(mesh, -20, -146, 60, 6)
        else:
            levels = [
                f.center().Z
                for f in body.faces()
                if f.bounding_box().size.Z < 1e-5
                and f.bounding_box().min.Y < -161.5
                and f.bounding_box().max.Y > -159
                and f.bounding_box().min.X < 0 < f.bounding_box().max.X
                and f.center().Z > 13
            ]
            yield "tab", patch(mesh, min(levels), -160.25, 24, 2.5)


def component(key, path, material, size, segments):
    from skfem import (
        Basis,
        BilinearForm,
        ElementTetP1,
        ElementTriMorley,
        ElementTriP1,
        ElementVector,
        asm,
    )
    from skfem.helpers import dd, ddot, trace
    from skfem.models.elasticity import lame_parameters, linear_elasticity
    from skfem.models.poisson import laplace, mass

    young, nu = material["young_mpa"], material["nu"]
    body = single_body(
        import_brep(path) if path.suffix == ".brep" else import_step(path)
    )
    if key in ("2312", "2313"):
        mesh = tetra(path, size, segments)
        thickness = 0
        scalar = Basis(mesh, ElementTetP1())
        basis = Basis(mesh, ElementVector(ElementTetP1()))
        k = asm(linear_elasticity(*lame_parameters(young, nu)), basis)
    else:
        face, thickness = plate(path)
        if key == "3320":
            body = body.translate((-150, -1, -11.8))
            face = face.translate((-150, -1, -11.8))
            if len(face.inner_wires()) != 161:
                raise ValueError("expected 161 board openings")
        with TemporaryDirectory() as work:
            mesh = mesh_face(
                face, size, Path(work) / "plate.msh", circle_points=segments
            )
        scalar = Basis(mesh, ElementTriP1())
        basis = Basis(mesh, ElementTriMorley(), intorder=2)

        @BilinearForm
        def energy(u, v, w):
            return (1 - nu) * ddot(dd(u), dd(v)) + nu * trace(dd(u)) * trace(dd(v))

        k = asm(energy, basis) * (young * thickness**3 / (12 * (1 - nu**2)))
    error = scalar.dx.sum() * (thickness or 1) / body.volume - 1
    if not abs(error) < 0.005:
        raise ValueError(f"{key} mesh volume drift {error}")
    names, weights = zip(*ports(key, mesh, body))
    counts = {"1111": 37, "1112": 50, "1113": 26, "2312": 11, "2313": 5, "3320": 5}
    if len(set(names)) != counts[key] or len(names) != counts[key]:
        raise ValueError(f"{key} unexpected interfaces")
    rows = np.zeros((len(names), basis.N))
    rows[:, basis.nodal_dofs[-1]] = weights
    if not thickness:
        # Remove only the two horizontal translations and yaw. Two nodes on
        # the same horizontal rim avoid constraining either bending rotation.
        rim = np.flatnonzero(weights[0])
        a, b = rim[mesh.p[0, rim].argmin()], rim[mesh.p[0, rim].argmax()]
        fixed = basis.nodal_dofs[[0, 1, 1], [a, a, b]]
        free = np.setdiff1d(np.arange(basis.N), fixed)
        sub, stiff = condense(k[free][:, free], rows[:, free])
        shapes = np.zeros((basis.N, len(names)))
        shapes[free] = sub
    else:
        shapes, stiff = condense(k, rows)
    xy = weights @ mesh.p[:2].T
    rigid = np.column_stack((np.ones(len(names)), xy / 150))
    if np.max(abs(stiff @ rigid)) > 1e-4:
        raise ValueError(f"{key} rigid plane has nonzero resistance")
    m = asm(mass, scalar) * ((thickness or 1) * material["density_kg_m3"] * 1e-12)
    inertia = sum(shapes[d].T @ (m @ shapes[d]) for d in basis.nodal_dofs)
    conductivity = asm(laplace, scalar) * ((thickness or 1) * material["w_mk"] * 1e-3)
    _, heat = condense(conductivity, weights)
    return Component(
        key,
        list(names),
        xy,
        stiff,
        inertia,
        heat,
        basis,
        shapes,
        material,
        thickness,
        error,
    )
