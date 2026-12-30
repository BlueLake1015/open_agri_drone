"""The bench fixture is optional. Its design and tests require CadQuery."""
import math

import pytest

cq = pytest.importorskip("cadquery")
from hardware.bench.position_strip import make_strip

pytestmark = pytest.mark.cad


@pytest.mark.parametrize("pitch,hole", [(20, 3.4), (25, 3.6)])
def test_strip_geometry(tmp_path, pitch, hole):
    plate = make_strip(pitch, hole)
    assert plate.solids().size() == 1
    assert plate.val().isValid()
    box = plate.val().BoundingBox()
    length = 4 * pitch + 24
    assert (box.xlen, box.ylen, box.zlen) == pytest.approx((length, 30, 3))
    # Rectangle minus the clipped corner and five bores, then fifteen grooves.
    volume = 3 * (length * 30 - 18 - 5 * math.pi * (hole / 2)**2) - 15 * 5 * 0.6
    assert plate.val().Volume() == pytest.approx(volume)
    bores = plate.faces("<Z").edges("%Circle").vals()
    assert sorted(e.arcCenter().x for e in bores) == pytest.approx(
        [i * pitch for i in range(-2, 3)], abs=1e-8)
    path = str(tmp_path / "strip.step")
    cq.exporters.export(plate, path)
    assert cq.importers.importStep(path).val().Volume() == pytest.approx(volume)


def test_wrong_pitch():
    with pytest.raises(ValueError):
        make_strip(pitch=0)
