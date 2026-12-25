"""Static reduction of PT3 print solids with linear or quadratic tetrahedral displacements."""

import numpy as np

from quiver.bores import groups
from quiver.structural_parts import ring

# The same underside rectangles as the 13 by 5 probes in the whole-frame study.
RECTANGLES = {"2312": (-146, 60, 6), "2313": (-160.25, 24, 2.5)}


def interfaces(key, body):
    """Identify the three mount supports and four shared cover screws."""
    sites = {}
    for group, bores in groups(body).items():
        for b in bores:
            if key == "2312" and group == "Z/4/6":
                # The deeper board insert trial also has 6 mm pockets.
                # Those open on a different face and do not support the lid.
                if abs(b.end.Z + 12.797) < 1e-5 and any(
                    abs(b.end.X - x) < 1e-5 and abs(b.end.Y - y) < 1e-5
                    for x, y in ((-68, -119.4), (0, -63.9), (68, -119.4))
                ):
                    continue
                base = abs(b.start.Z + 20) < 1e-5
                name = "base" if base else "lid"
                p = b.start if base else b.end
            elif key == "2313" and group in ("Z/4/3", "Z/4/4"):
                name, p = "lid", b.start
            else:
                continue
            site = name + str(round(p.X))
            if site in sites:
                raise ValueError(f"{key} ambiguous fastener at {site}")
            sites[site] = (b, p.Z)
    expected = {"lid-91", "lid-49", "lid49", "lid91"}
    if key == "2312":
        expected |= {"base-91", "base0", "base91"}
    if set(sites) != expected:
        raise ValueError(f"{key} fastener pattern changed")
    return sites


def clip(triangle, lo, hi):
    """Clip a planar triangle to an axis-aligned rectangle."""
    points = list(triangle)
    for axis in (0, 1):
        for limit, sign in ((lo[axis], 1), (hi[axis], -1)):
            if not points:
                return []
            result = []
            previous = points[-1]
            for p in points:
                a = sign * (previous[axis] - limit)
                b = sign * (p[axis] - limit)
                if (a < 0) != (b < 0):
                    result.append(previous + (p - previous) * (a / (a - b)))
                if b >= 0:
                    result.append(p)
                previous = p
            points = result
    return points


def integrate_triangle(xy, lo, hi):
    """Exact degree-two integration in parent barycentric coordinates."""
    poly = clip(xy, lo, hi)
    moment = np.zeros((3, 3))
    if len(poly) < 3:
        return moment
    bary = np.linalg.solve(
        np.vstack((xy.T, np.ones(3))), np.vstack((np.array(poly).T, np.ones(len(poly))))
    )
    for j in range(1, len(poly) - 1):
        a, b = poly[j] - poly[0], poly[j + 1] - poly[0]
        area = abs(a[0] * b[1] - a[1] * b[0]) / 2
        t = bary[:, [0, j, j + 1]]
        moment += area / 12 * t @ (np.eye(3) + 1) @ t.T
    return moment


def pressure(mesh, key, z, order):
    """Uniform upward pressure normalized to 1 N over a fixed rectangle."""
    y, w, d = RECTANGLES[key]
    lo, hi = np.array([-w / 2, y - d / 2]), np.array([w / 2, y + d / 2])
    ids = mesh.boundary_facets()
    vertices = mesh.facets[:, ids]
    xyz = mesh.p[:, vertices]
    mask = (
        (abs(xyz[2] - z) < 1e-5).all(axis=0)
        & (xyz[:2].min(axis=1).T < hi).all(axis=1)
        & (xyz[:2].max(axis=1).T > lo).all(axis=1)
    )
    row = np.zeros(mesh.nvertices + (mesh.nedges if order == 2 else 0))
    for f in ids[mask]:
        nodes = mesh.facets[:, f]
        moment = integrate_triangle(mesh.p[:2, nodes].T, lo, hi)
        p = moment.sum(axis=1)
        if order == 1:
            row[nodes] += p
        else:
            row[nodes] += 2 * np.diag(moment) - p
            for edge in mesh.f2e[:, f]:
                i, j = np.searchsorted(nodes, mesh.edges[:, edge])
                row[mesh.nvertices + edge] += 4 * moment[i, j]
    if not np.isclose(row.sum(), w * d, atol=1e-7, rtol=1e-8):
        raise ValueError(f"incomplete {key} pressure patch {row.sum()}")
    return row / (w * d)


def fastener(mesh, bore, z, order, contact):
    """Either rim line average or cylindrical wall area average."""
    x, y, _ = bore.start
    r = bore.radius
    if contact == "rim":
        row = ring(mesh, x, y, r, z)
        if order == 1:
            return row
        edges = mesh.boundary_edges()
        edges = edges[(row[mesh.edges[:, edges]] > 0).all(axis=0)]
        a, b = mesh.edges[:, edges]
        length = np.linalg.norm(mesh.p[:, a] - mesh.p[:, b], axis=0)
        if len(edges) != np.count_nonzero(row):
            raise ValueError("unexpected rim connectivity")
        # Simpson weights on every straight edge, retaining midside DOFs.
        result = np.zeros(mesh.nvertices + mesh.nedges)
        result[: mesh.nvertices] = row / 3
        result[mesh.nvertices + edges] = (2 / 3) * length / length.sum()
        return result
    if contact != "wall":
        raise ValueError("unknown contact model")
    radius = np.hypot(mesh.p[0] - x, mesh.p[1] - y)
    correct = (
        (abs(radius - r) < 1e-5)
        & (mesh.p[2] >= bore.start.Z - 1e-5)
        & (mesh.p[2] <= bore.end.Z + 1e-5)
    )
    ids = mesh.boundary_facets()
    ids = ids[correct[mesh.facets[:, ids]].all(axis=0)]
    a, b, c = mesh.p[:, mesh.facets[:, ids]].transpose(1, 2, 0)
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
    if not 0.95 < area.sum() / (2 * np.pi * r * bore.length) < 1.001:
        raise ValueError("incomplete bore wall")
    # Integrals of the three quadratic vertex functions vanish on a full triangle.
    nodes = mesh.facets[:, ids] if order == 1 else mesh.nvertices + mesh.f2e[:, ids]
    count = mesh.nvertices + (mesh.nedges if order == 2 else 0)
    return np.bincount(nodes.ravel(), np.tile(area, 3), minlength=count) / (
        3 * area.sum()
    )


def reduction(rows, xy):
    """Work-conjugate loads orthogonal to the three free vertical rigid motions."""
    rigid = np.column_stack((np.ones(len(rows)), (xy - xy.mean(axis=0)) / 100))
    if np.linalg.matrix_rank(rigid) != 3:
        raise ValueError("collinear ports")
    q = np.linalg.qr(rigid, mode="complete")[0][:, 3:]
    return q, q.T @ rows


def solve_free(k, loads, mesh):
    """Remove six rigid modes using three widely separated vertices.

    Loads are self-equilibrated, so all six omitted equations must also hold.
    """
    from cvxopt import cholmod, matrix, spmatrix
    from scipy.sparse import tril

    a, b = np.argmin(mesh.p[0]), np.argmax(mesh.p[0])
    line = mesh.p[:2, b] - mesh.p[:2, a]
    c = np.argmax(
        abs(line[0] * (mesh.p[1] - mesh.p[1, a]) - line[1] * (mesh.p[0] - mesh.p[0, a]))
    )
    fixed = [3 * a, 3 * a + 1, 3 * a + 2, 3 * b + 1, 3 * b + 2, 3 * c + 2]
    free = np.setdiff1d(np.arange(k.shape[0]), fixed)
    lower = tril(k[free][:, free], format="coo")
    sparse = spmatrix(
        lower.data,
        lower.row.astype("int64"),
        lower.col.astype("int64"),
        size=lower.shape,
    )
    del lower
    f = cholmod.symbolic(sparse)
    cholmod.numeric(sparse, f)
    del sparse
    u = np.zeros_like(loads)
    residual = loads
    for _ in range(2):
        rhs = matrix(residual[free])
        cholmod.solve(f, rhs)
        u[free] += np.asarray(rhs)
        residual = loads - k @ u
    error = np.max(abs(residual))
    if not error < 1e-6:
        raise ValueError(f"unbalanced solid, residual {error}")
    return u, error


def reduce_print(key, body, mesh, order, young, nu):
    from skfem import Basis, ElementTetP1, ElementTetP2, ElementVector, asm
    from skfem.models.elasticity import lame_parameters, linear_elasticity

    if order not in (1, 2):
        raise ValueError("expected order 1 or 2")
    basis = Basis(
        mesh,
        ElementVector(ElementTetP1() if order == 1 else ElementTetP2()),
        intorder=2,
    )
    if not np.array_equal(basis.nodal_dofs[2], np.arange(mesh.nvertices) * 3 + 2) or (
        order == 2
        and not np.array_equal(
            basis.edge_dofs[2], 3 * (mesh.nvertices + np.arange(mesh.nedges)) + 2
        )
    ):
        raise ValueError("unexpected displacement indexing")
    drift = basis.dx.sum() / body.volume - 1
    if not abs(drift) < 0.005:
        raise ValueError("mesh volume mismatch")
    sites = interfaces(key, body)
    names = sorted(sites) + ["floor" if key == "2312" else "tab"]
    z = (
        -20
        if key == "2312"
        else min(
            f.center().Z
            for f in body.faces()
            if f.bounding_box().size.Z < 1e-5
            and f.bounding_box().min.Y < -161.5
            and f.bounding_box().max.Y > -159
            and f.bounding_box().min.X < 0 < f.bounding_box().max.X
            and f.center().Z > 13
        )
    )
    patch = pressure(mesh, key, z, order)
    blocks = {}
    for contact in ["rim", "wall"]:
        rows = np.array(
            [fastener(mesh, *sites[k], order, contact) for k in names[:-1]] + [patch]
        )
        xy = rows @ basis.doflocs[:2, 2::3].T
        if not np.allclose(xy[-1], [0, RECTANGLES[key][0]], atol=1e-7):
            raise ValueError("pressure resultant moved")
        q, forces = reduction(rows, xy)
        blocks[contact] = (q, forces, xy)
    loads = np.zeros((basis.N, 2 * q.shape[1]))
    loads[2::3] = np.vstack([v[1] for v in blocks.values()]).T
    k = asm(linear_elasticity(*lame_parameters(young, nu)), basis)
    u, error = solve_free(k, loads, mesh)
    c = loads.T @ u
    work = u.T @ (k @ u)
    if not np.allclose(c, c.T, atol=1e-7, rtol=1e-6) or not np.allclose(
        c, work, atol=1e-7, rtol=1e-6
    ):
        raise ValueError("lost reciprocity or work balance")
    result = {}
    for j, (contact, (q, forces, xy)) in enumerate(blocks.items()):
        s = slice(j * q.shape[1], (j + 1) * q.shape[1])
        block = (c[s, s] + c[s, s].T) / 2
        np.linalg.cholesky(block)
        stiffness = q @ np.linalg.solve(block, q.T)
        result[contact] = {"stiffness": stiffness.tolist(), "xy": xy.tolist()}
    return {
        "part": key,
        "order": order,
        "nodes": int(basis.N // 3),
        "elements": int(mesh.nelements),
        "volume_error": float(drift),
        "residual_n": float(error),
        "names": names,
        "contacts": result,
    }
