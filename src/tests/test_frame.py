"""Frame solid regression and independent review-file checks."""
import json

import numpy as np
import pytest
from build123d import CenterOf, import_step

from quiver.bom import REPO_ROOT, load_bom
from quiver.design import FRAME_BEAMS, FRAME_PLATES
from quiver.frame import export_model, extract, face_drawings, rebuild
from quiver.variant import create_sketches, resolve

PROFILE = REPO_ROOT / "profiles/frame"


def measurements(body):
    return np.array([[*face.center(CenterOf.MASS), face.area] for face in body.faces()])


@pytest.mark.parametrize("key, thickness", list((FRAME_BEAMS | FRAME_PLATES).items()))
def test_frame_matches_reference_after_reimport(key, thickness, tmp_path):
    source = REPO_ROOT / load_bom().by_id()[key].design_ref
    sketches = json.loads((PROFILE / "sketches" / f"{key}.json").read_text())
    target = tmp_path / source.name
    export_model(key, sketches, thickness, target)
    actual, expected = import_step(target), import_step(source)
    assert actual.volume == pytest.approx(expected.volume, rel=1e-8)
    assert actual.area == pytest.approx(expected.area, rel=1e-8)
    a, b = measurements(actual), measurements(expected)
    assert a.shape == b.shape
    # Match each face to exactly one original by area and centre of mass.
    nearest = np.array([np.max(abs(row - b), axis=1) for row in a])
    assert len(set(nearest.argmin(axis=1))) == len(b)
    assert nearest.min(axis=1).max() < 1e-5
    if key in FRAME_BEAMS:
        face_drawings(tmp_path, key, sketches)
        assert len(list(tmp_path.glob("*.dxf"))) == 4


def test_changed_wall_and_open_loop(tmp_path):
    key = "1212"
    source = REPO_ROOT / load_bom().by_id()[key].design_ref
    sketches = extract(key, source)
    thicker = rebuild(key, sketches, 1.1)
    assert thicker.volume > import_step(source).volume
    with pytest.raises(ValueError, match="bore"):
        rebuild(key, sketches, 20)
    sketches["-X"]["outline"].pop()
    with pytest.raises(ValueError, match="loop"):
        rebuild(key, sketches, 1)


def test_sketch_never_overwrites_or_silently_supersedes_local_design(tmp_path):
    (tmp_path / "profile.yaml").write_text("{}")
    create_sketches(tmp_path, ["1111"])
    profile = resolve(tmp_path)
    assert profile.plates == {"1111": 1}
    with pytest.raises(ValueError, match="existing"):
        create_sketches(tmp_path, ["1111"])
    (tmp_path / "local/1111").mkdir(parents=True)
    with pytest.raises(ValueError, match="choose"):
        resolve(tmp_path)


def test_offline_editor_includes_sketches_and_settings(tmp_path, monkeypatch):
    from quiver import variant
    monkeypatch.setattr(variant, "OUTPUT", tmp_path)
    page = variant.editor(resolve(PROFILE)).read_text(encoding="utf-8")
    payload = json.loads(page.split('id="data">', 1)[1].split('</script>', 1)[0])
    assert len(payload["parts"]) == 6
    assert payload["parts"]["1111"]["sketch"]["-Z"]["holes"]
    assert payload["parts"]["1221"]["thickness"] == 2
    assert payload["profile"]["primary_gps"] == "holybro-f9p"
