"""Pad comparison must distinguish exact equality, coordinate drift and changed fields."""
import csv
from collections import Counter

import pytest

from quiver.bom import REPO_ROOT
from quiver.review.footprint import compare, library_path, pads


def pad(x="0", number="1", drill="1", uuid="source"):
    return (f'\t(pad "{number}" thru_hole circle\n\t\t(at {x} 2 90)\n'
            f'\t\t(size 2 2)\n\t\t(drill {drill})\n\t\t(layers "*.Cu" "*.Mask")\n'
            f'\t\t(uuid "{uuid}")\n\t)\n')


def footprint(*items):
    return '(footprint "Example"\n' + "".join(items) + ')\n'


def test_compare_handles_reordering_and_repeated_pad_numbers():
    a = footprint(pad("1"), pad("2"))
    b = footprint(pad("2", uuid="other"), pad("1", uuid="another"))
    assert compare(a, b) == ("identical pad blocks", 0)
    assert compare(a, footprint(pad("2"), pad("1.000001"))) == ("pad coordinates differ", 1)
    assert compare(a, footprint(pad("3"), pad("4"))) == ("ambiguous pad correspondence", None)
    assert compare(a, footprint(pad("1"))) == ("different pad definitions", None)


@pytest.mark.parametrize("changed", [
    pad(drill="0.9"), pad(number="2"), pad().replace("90)", "45)"),
    pad().replace(' "*.Mask"', ''), pad().replace("(size 2 2)", "(size 1 2)"),
])
def test_pad_fields_remain_significant(changed):
    assert compare(footprint(pad()), footprint(changed)) == ("different pad definitions", None)


def test_incomplete_block_rejected():
    with pytest.raises(ValueError):
        pads(footprint(pad() + '\t(pad "2" smd rect\n'))


def test_snapshot_covers_every_flagged_footprint():
    with (REPO_ROOT / "verification/baselines/findings.csv").open(newline="") as stream:
        issues = Counter((row["board"], row["affected_items"].removeprefix("Footprint "))
                         for row in csv.DictReader(stream) if row["rule"] == "lib_footprint_mismatch")
    with (REPO_ROOT / "verification/baselines/pads.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert issues == Counter((r["board"], r["ref"]) for r in rows)
    for row in rows:
        path = library_path(REPO_ROOT / "src/pcb" / row["board"], row["library"])
        assert path.is_file() or (path / (row["footprint"] + ".kicad_mod")).is_file()
