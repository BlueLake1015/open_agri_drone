"""Analytic bending, contact integration and PT3 comparison regressions."""

import json
from itertools import product
from math import dist

import numpy as np
import pytest
from build123d import Plane, Solid

from quiver.bay_comparison import DATA, VERSIONS, calculate, verify
from quiver.bay_elements import (
    fastener,
    integrate_triangle,
    pressure,
    reduction,
    solve_free,
)
from quiver.bay_rib import blank, nearest
from quiver.bom import REPO_ROOT
from quiver.bores import Bore
from quiver.network_review import read


def test_clipped_triangle_quadrature():
    tri = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]])
    whole = integrate_triangle(tri, [-1, -1], [2, 2])
    assert np.allclose(whole, (np.eye(3) + 1) / 24)
    assert not integrate_triangle(tri, [1, 1], [2, 2]).any()
    assert integrate_triangle(tri, [0, 0], [0.5, 0.5]).sum() == pytest.approx(0.25)


def test_quadratic_patch_moments():
    sk = pytest.importorskip("skfem")
    mesh = sk.MeshTet.init_tensor(
        [-31.0, -13.0, 4.0, 34.0], [-152.0, -145.0, -140.0], [-20.0, -18.0]
    )
    weights = pressure(mesh, "2312", -20, 2)
    x, y, z = sk.Basis(mesh, sk.ElementTetP2()).doflocs
    assert weights.sum() == pytest.approx(1)
    assert weights @ x == pytest.approx(0, abs=1e-10)
    assert weights @ y == pytest.approx(-146)
    assert weights @ z == pytest.approx(-20)
    assert weights @ (x * x) == pytest.approx(300)
    assert weights @ ((y + 146) ** 2) == pytest.approx(3)
    with pytest.raises(ValueError, match="incomplete"):
        pressure(mesh, "2313", -20, 2)


def test_quadratic_bending_patch():
    sk = pytest.importorskip("skfem")
    pytest.importorskip("cvxopt.cholmod")
    from skfem.models.elasticity import lame_parameters, linear_elasticity

    # Pure bending on [-1,1]^3. Sigma_xx = -E*z. All other stresses vanish.
    mesh = sk.MeshTet.init_tensor(*[[-1.0, 0.0, 1.0]] * 3)
    element = sk.ElementVector(sk.ElementTetP2())
    basis = sk.Basis(mesh, element, intorder=2)
    young, nu = 2000, 0.35
    k = sk.asm(linear_elasticity(*lame_parameters(young, nu)), basis)

    @sk.LinearForm
    def traction(v, w):
        return -young * w.x[2] * w.n[0] * v[0]

    force = sk.asm(traction, sk.FacetBasis(mesh, element, intorder=4))
    u, residual = solve_free(k, force[:, None], mesh)
    assert residual < 1e-8
    assert force @ u[:, 0] == pytest.approx(8 * young / 3, rel=1e-9)
    grad = basis.interpolate(u[:, 0]).grad
    strain = (grad + grad.swapaxes(0, 1)) / 2
    exact = np.diag([-1, nu, nu])[:, :, None, None] * basis.global_coordinates()[2]
    assert np.allclose(strain, exact, atol=1e-9)
    force[0] += 1
    with pytest.raises(ValueError, match="unbalanced"):
        solve_free(k, force[:, None], mesh)


def test_cylinder_weights(tmp_path):
    sk = pytest.importorskip("skfem")
    pytest.importorskip("gmsh")
    from build123d import Vector, export_brep

    from quiver.structural_parts import tetra

    solid = Solid.make_cylinder(4, 3).cut(Solid.make_cylinder(2, 3))
    path = tmp_path / "tube.brep"
    assert export_brep(solid, path)
    mesh = tetra(path, 1, 16)
    bore = Bore(Vector(0, 0, 0), Vector(0, 0, 3), 2, "Z")
    for order, element in [(1, sk.ElementTetP1()), (2, sk.ElementTetP2())]:
        z = sk.Basis(mesh, element).doflocs[2]
        rim = fastener(mesh, bore, 3, order, "rim")
        wall = fastener(mesh, bore, 3, order, "wall")
        assert rim.sum() == pytest.approx(1)
        assert wall.sum() == pytest.approx(1)
        assert rim @ z == pytest.approx(3)
        assert wall @ z == pytest.approx(1.5, abs=0.01)


def test_reduction_excludes_rigid_motion():
    xy = np.array([[0, 0], [1, 0], [1, 1], [0, 1]])
    q, forces = reduction(np.eye(4), xy)
    assert q.shape == (4, 1)
    assert np.allclose(forces @ xy, 0)
    assert np.allclose(forces.sum(), 0)
    with pytest.raises(ValueError, match="collinear"):
        reduction(np.eye(4), np.zeros((4, 2)))


def test_rib_limits_and_clearance():
    recipe = json.loads((REPO_ROOT / "profiles/battery-rib.json").read_text())
    rib = blank(recipe)
    assert rib.is_valid and rib.volume == pytest.approx(2019.14)
    block = Solid.make_box(2, 1, 2, Plane((0, -139, -13)))
    assert nearest(rib, [block])["gap_mm"] == pytest.approx(2.5)
    for key, value in (
        ("center_top_z_mm", float("nan")),
        ("toe_y_mm", True),
        ("inner_toe_x_mm", [51, 47]),
        ("back_y_mm", -120),
    ):
        with pytest.raises(ValueError):
            blank(recipe | {key: value})


def test_recorded_comparison():
    rows = verify(DATA)
    assert len(rows) == 384
    assert max(r["reaction_error_n"] for r in rows) < 1e-8
    for level, contact, load, ratio in product(
        ("coarse", "medium", "fine", "holes"),
        ("wall", "rim"),
        ("tab", "floor"),
        (0.1, 1, 10),
    ):
        selected = {
            r["version"]: r
            for r in rows
            if r["load"] == load
            and r["contact"] == contact
            and r["level"] == level
            and r["order"] == 2
            and r["ratio"] == ratio
        }
        assert set(selected) == set(VERSIONS)
        assert (
            selected["ribbed"]["total_mm_per_n"]
            < selected["reinforced"]["total_mm_per_n"]
        )
        assert selected["trial"]["mount_fraction"] > 0.9
    for row in rows:
        assert row["total_mm_per_n"] > row["mm_per_n"] > 0
        assert sum(
            row[k + "_fraction"] for k in ("mount", "cover", "spring")
        ) == pytest.approx(1, abs=1e-7)


def test_recorded_geometry():
    inputs = json.loads((DATA / "matrices.json").read_text())
    models = read(DATA / "models.csv")
    comparison = json.loads((DATA / "comparison.json").read_text())
    assert comparison["rib"] == json.loads(
        (REPO_ROOT / "profiles/battery-rib.json").read_text()
    )
    assert comparison["battery_bay"] == json.loads(
        (REPO_ROOT / "profiles/battery-stiffness.json").read_text()
    )
    assert not comparison["new"] and comparison["status"] == "HOLD"
    for r in models:
        if r["model"] == "trial":
            assert {
                p["sha256"]
                for p in inputs["parts"]
                if p["part"] == r["part"] and p["version"] == "ribbed"
            } == {r["brep_sha256"]}
    summary = json.loads((DATA / "summary.json").read_text())
    assert (summary["instance_pairs"], summary["incomplete"], summary["overlaps"]) == (
        3240,
        0,
        1,
    )
    for gap in json.loads((DATA / "gaps.json").read_text()).values():
        assert gap["gap_mm"] == pytest.approx(dist(gap["rib_mm"], gap["other_mm"]))
        assert gap["gap_mm"] > 0.66


def test_recorded_bad_reduction():
    data = json.loads((DATA / "matrices.json").read_text())
    data["parts"][0]["contacts"]["rim"]["stiffness"][0][0] += 1
    with pytest.raises(ValueError, match="stiffness"):
        calculate(data)
