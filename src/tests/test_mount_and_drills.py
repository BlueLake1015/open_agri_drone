"""Regression cases for the lead trial, plated drill history and HM30 port review."""
import csv
from decimal import Decimal
from hashlib import sha256
from zipfile import ZipFile

from build123d import Plane, Solid
import pytest

from quiver import board_spacing, drill_history, endpoint_review, lead_fit, variant
from quiver.bom import REPO_ROOT, load_bom

RECORDS = REPO_ROOT / "verification"


def read(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


@pytest.mark.parametrize("value", [True, ".nan", ".inf", "null", 0, -1, 2.405, 20])
def test_bad_protrusion_rejected(tmp_path, value):
    (tmp_path / "profile.yaml").write_text(f"converter_tail_mm: {value}\n")
    with pytest.raises(ValueError, match="converter_tail_mm"):
        variant.resolve(tmp_path)


def test_lead_geometry_and_revision_guard(tmp_path):
    trial = variant.resolve(variant.profile_path("lead-fit"))
    assert trial.design.converter_tail_mm == 0.5
    assert variant.resolve(variant.profile_path("devkit")).design.converter_tail_mm is None
    rod = Solid.make_cylinder(0.5, 6, Plane((0, 0, 23.465)))
    changed, offcut = lead_fit.shorten(rod, 0, 0, "PS2", 26.6, 0.5)
    assert changed.bounding_box().min.Z == pytest.approx(26.1)
    assert changed.volume + offcut.volume == pytest.approx(rod.volume)
    with pytest.raises(ValueError, match="unexpected lead section"):
        lead_fit.shorten(rod, 0.6, 0, "PS2", 26.6, 0.5)
    source = tmp_path / "3310.step"
    source.write_text("changed")
    with pytest.raises(ValueError, match="changed 3310"):
        lead_fit.trial(None, 0.5, source)


def test_lead_trial_records_only_the_rechecked_pair():
    assert sha256(lead_fit.AXES.read_bytes()).hexdigest() == lead_fit.AXES_HASH
    assert sha256((variant.BOARD_MODELS / "3310_main_pcb.step").read_bytes()).hexdigest() == lead_fit.BOARD_HASH
    base = RECORDS / "lead-fit"
    old, = read(base / "reference.csv")
    new, = read(base / "trial.csv")
    assert old in read(RECORDS / "fit-review/pairs.csv")
    assert old["overlap"] == "True" and new == old | {"overlap": "False", "overlap_sum_mm3": "0.0"}
    leads = read(base / "leads.csv")
    assert [(r["ref"], r["pad"]) for r in leads] == [
        (r["nearest_ref"], r["nearest_pad"]) for r in read(lead_fit.AXES)]
    assert all(float(r["mount_gap_mm"]) >= 0.5 and float(r["trial_mm"]) == 0.5 for r in leads)


def test_plated_drill_archives_and_board():
    layout = (drill_history.BOARD / "Front_PCB.kicad_pcb").read_text()
    archives = {}
    records = read(RECORDS / "drill-history.csv")
    for version in ("V1.2", "V1.3"):
        path = drill_history.BOARD / "production" / f"Front_PCB_{version}.zip"
        with ZipFile(path) as archive:
            archives[version] = drill_history.parse_pth(archive.read(drill_history.PTH).decode("ascii"))
        assert {r["archive_sha256"] for r in records if r["version"] == version} == {sha256(path.read_bytes()).hexdigest()}
    current = archives["V1.3"]
    expected = drill_history.compare(layout, current, archives)
    assert len(records) == len(expected) == 4
    for recorded, check in zip(records, expected):
        assert all(recorded[k] == str(v) for k, v in check.items())
        assert check["same_position"] == 60
        assert check["changed_diameters"] == (60 if check["version"] == "V1.2" else 0)
    xy = next(iter(drill_history.locations(layout)))
    with pytest.raises(ValueError, match="active layout"):
        drill_history.compare(layout, current | {xy: Decimal("1.0")}, archives)


@pytest.mark.parametrize("bad", [("G90", "G91"), ("M30", ""), ("T5C1.200", "T5C0.000"),
                                 ("T5C1.200", "T4C1.200"), ("M30", "X1.0Y2.0\nX1.0Y2.0\nM30")])
def test_unsupported_drill_input_rejected(bad):
    with ZipFile(drill_history.BOARD / "production/Front_PCB_V1.3.zip") as archive:
        text = archive.read(drill_history.PTH).decode("ascii")
    with pytest.raises(ValueError):
        drill_history.parse_pth(text.replace(*bad))


def test_hm30_views_never_clear_a_harness():
    items = load_bom().by_id()
    for key, size in [(19, 4), (20, 3)]:
        rows = [r for r in read(RECORDS / "harness-pins.csv") if r["id"] == f"HAR-{key:04}"]
        data, issues = endpoint_review.compare_hm30(key, rows, items["3280"], {})
        assert len(data) == 2 * size and issues == ["connector view unresolved"]
        assert any(r[-2] == "role differs" for r in data[:size])
        assert all(r[-2] != "role differs" for r in data[size:])
        assert not endpoint_review.compare_hm30(key, rows[:-1], items["3280"], {})[0]
        assert not endpoint_review.compare_hm30(key, rows, items["3250"], {})[0]
    power = [r for r in read(RECORDS / "harness-pins.csv") if r["id"] == "HAR-0018"]
    assert {(r["pin"], r["source_net"]) for r in power} == {("P", "+12V"), ("N", "GND")}
    assert all(r["contact"] == "Unverified" for r in power)


def test_led_route_guard():
    path, = board_spacing.SOURCE.glob("*.kicad_pcb")
    source = path.read_text()
    changed = board_spacing.route_led(source)
    assert "(end 292.228249 135.478249)" in changed
    with pytest.raises(ValueError, match="unexpected LED3 route"):
        board_spacing.route_led(changed)


def test_resistor_field_disagreement_is_independent_of_catalog(tmp_path):
    from quiver.board_inventory import resistor_values

    fixture = tmp_path / "example.xml"
    fixture.write_text("""<export><components>
      <comp ref="R1"><value>120R</value><fields><field name="ALTIUM_VALUE">120</field></fields></comp>
      <comp ref="R2"><value>100k</value><fields><field name="ALTIUM_VALUE">10K</field></fields></comp>
    </components><nets><net name="A"><node ref="R2" pin="2"/></net></nets></export>""")
    first, second = resistor_values(fixture)
    assert first[-1] == "same nominal text"
    assert second[-2:] == ["A", "review"]
    flagged, = [r for r in read(RECORDS / "resistor-values.csv") if r["comparison"] == "review"]
    assert (flagged["board"], flagged["ref"], flagged["value"], flagged["altium_value"]) == (
        "main_pcb", "R8", "100k", "10K")
