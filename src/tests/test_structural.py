"""Numerical, geometric and evidence regressions for PT3 structural comparisons."""

import json
from hashlib import sha256
from math import pi

import numpy as np
import pytest
from scipy.sparse import csr_matrix

from quiver import structural, structural_review, substrate_study
from quiver.battery_bay import inserts
from quiver.bom import REPO_ROOT
from quiver.network_review import read
from quiver.structural_frame import beam, box, tube
from quiver.structural_parts import condense, patch, ring

DATA = structural_review.DATA


def test_cantilever_closed_form_and_rigid_body_motion():
    length, young, inertia, density = 360, 70000, tube(1)[1], 0.0001
    k, m = beam(length, young, inertia, density)
    tip, slope = np.linalg.solve(k[2:, 2:], [1, 0])
    assert tip == pytest.approx(length**3 / (3 * young * inertia))
    assert slope == pytest.approx(length**2 / (2 * young * inertia))
    rigid = np.array([1, 0, 1, 0])
    assert np.allclose(k @ rigid, 0)
    assert np.allclose(k @ [0, 1, length, 1], 0)
    assert rigid @ m @ rigid == pytest.approx(density * length)
    assert min(np.linalg.eigvalsh(m)) > 0


def test_section_dimensions():
    assert box("1211")[0] == 156
    assert box("1221")[0] == 504
    assert tube(1)[0] == pytest.approx(29 * pi)
    with pytest.raises(ValueError):
        tube(15)


def test_internal_node_condensation():
    k = csr_matrix([[2.0, -2, 0], [-2, 5, -3], [0, -3, 3]])
    shapes, reduced = condense(k, [[1.0, 0, 0], [0, 0, 1.0]])
    assert np.allclose(shapes[1], [0.4, 0.6])
    assert np.allclose(reduced, [[1.2, -1.2], [-1.2, 1.2]])
    assert np.allclose(reduced @ [1, 1], 0)


def test_massless_mode_reduction():
    k = np.diag([2.0, 4.0, 9.0, 1.0])
    k[0, 3] = k[3, 0] = -1
    hz, res = structural.modes(k, np.diag([1.0, 1.0, 1.0, 0.0]))
    assert np.allclose(2 * pi * hz, [1, 2, 3])
    assert res < 1e-10


def test_surface_grid_and_incomplete_circle():
    sk = pytest.importorskip("skfem")
    mesh = sk.MeshTet.init_tensor([-1.0, 1.0], [-1.0, 1.0], [0.0, 1.0])
    weights = patch(mesh, 0, 0, 1, 1)
    assert weights.sum() == pytest.approx(1)
    assert np.allclose(mesh.p @ weights, 0)
    with pytest.raises(ValueError, match="outside"):
        patch(mesh, 0, 0, 4, 1)
    with pytest.raises(ValueError, match="incomplete"):
        ring(mesh, 0, 0, 1, 0)


@pytest.mark.parametrize(
    "key,bad",
    [
        ("joint_n_mm", 0),
        ("contact_w_k", float("nan")),
        ("tube_wall_mm", 15),
        ("ratios", [1, 0.5]),
        ("ratios", [1, 1]),
        ("ratios", [0.1, 10]),
        ("board", {}),
    ],
)
def test_fixture_input_validation(key, bad):
    data = json.loads(structural.DEFAULT.read_text())
    structural.validate(data)
    with pytest.raises(ValueError):
        structural.validate(data | {key: bad})


def test_native_substrate():
    recipe = json.loads(substrate_study.DEFAULT.read_text())
    original = substrate_study.substrate(recipe, False)
    trial = substrate_study.substrate(recipe)
    assert original.volume - trial.volume == pytest.approx(25.923378)
    assert len(trial.solids()) == 1
    assert trial.bounding_box().size.Z == pytest.approx(1.51)
    for invalid in ({"corner_mm": [2, 4]}, {"thickness_mm": True}):
        with pytest.raises(ValueError):
            substrate_study.substrate(recipe | invalid)


def test_reinforced_centers_and_seats():
    recipe = json.loads((REPO_ROOT / "profiles/battery-stiffness.json").read_text())
    centers = inserts(recipe)
    records = read(DATA / "models.csv")
    inputs = json.loads((DATA / "inputs.json").read_text())
    for r in records:
        if r["model"] == "center":
            assert centers[r["part"]].volume == pytest.approx(float(r["volume_mm3"]))
        else:
            assert (
                inputs["inputs"][f"reinforced/{r['part']}-trial.brep"]
                == r["brep_sha256"]
            )
    assert len(read(DATA / "mates.csv")) == 8
    gaps = read(DATA / "gaps.csv")
    assert len(gaps) == 6 and min(float(r["distance_mm"]) for r in gaps) > 0.149
    scan = json.loads((DATA / "summary.json").read_text())
    assert (scan["instance_pairs"], scan["incomplete"], scan["overlaps"]) == (
        3240,
        0,
        1,
    )
    study = json.loads((DATA / "comparison.json").read_text())
    assert study["battery_bay"] == recipe and not study["new"]
    assert len(study["cleared"]) == 2 and study["status"] == "HOLD"


def test_study_and_sensitivity():
    data = structural_review.verify(DATA)
    assert len(data["response"]) == 216
    assert len(data["stress"]) == 432
    assert len(data["poses"]) == 49
    assert sum(float(r["overlap_mm3"]) > 0 for r in data["poses"]) == 6
    assert float(data["poses"][0]["plug_gap_mm"]) == pytest.approx(0.08032537)
    assert float(data["poses"][0]["max_post_offset_mm"]) == pytest.approx(0.1)
    for load in ["tab", "floor"]:
        for level in ("1", "2", "3"):
            values = {
                r["version"]: float(r["mm_per_n"])
                for r in data["response"]
                if r["ratio"] == "1" and r["level"] == level and r["load"] == load
            }
            assert values["original"] < values["reinforced"] < values["trial"]
    page = structural_review.render(DATA)
    assert "__RESULTS__" not in page and "HOLD" in page


def test_missing_or_duplicate_case():
    item = {"id": "test"}
    with pytest.raises(ValueError, match="incomplete"):
        structural_review.index([item], ["id"], [("test",), ("more",)])
    with pytest.raises(ValueError, match="duplicate"):
        structural_review.index([item, item], ["id"], [("test",)])


def test_inputs_match_frame_sources():
    manifest = json.loads((DATA / "inputs.json").read_text())
    parts = structural.load_bom().by_id()
    for part in ("1111", "1112", "1113"):
        path = REPO_ROOT / parts[part].design_ref
        assert (
            manifest["inputs"]["frame/" + path.name]
            == sha256(path.read_bytes()).hexdigest()
        )
