"""Regression checks for the reference-preserving PT3 digital interface studies."""
import json
from hashlib import sha256
from math import pi

from build123d import import_brep
import numpy as np
import pytest
import yaml

from quiver import (beacon_plate, distribution, fabrication_review, fixture_review, network_review,
                    readiness, sitl_review, variant)
from quiver.airframe_structure.motor_arm.assembly import _make_arm_tube
from quiver.bom import load_bom, REPO_ROOT
from quiver.design import use_design
from quiver.network_review import read

EVIDENCE = readiness.EVIDENCE
PROFILE = variant.profile_path("interface-study")


def test_post_round_trip_and_edits(tmp_path):
    source = REPO_ROOT/load_bom().by_id()["2341"].design_ref
    original, data = beacon_plate.reference(source)
    assert data == json.loads((PROFILE/"sketches/2341.json").read_text())
    target = tmp_path/"posts.brep"
    beacon_plate.rebuild(source, data, 6, target)
    actual = import_brep(target)
    assert actual.volume == pytest.approx(original.volume, abs=0.005)
    assert actual.area == pytest.approx(original.area, abs=0.005)
    sites = data["-Z"]["holes"]
    sites[0][0] += 0.1
    sites[0][2] = 3.4
    beacon_plate.rebuild(source, data, 6.25, target)
    assert import_brep(target).volume > actual.volume
    sites[0] = sites[1]
    with pytest.raises(ValueError, match="envelope"):
        beacon_plate.rebuild(source, data, 6, target)
    data["-Z"]["outline"].pop()
    with pytest.raises(ValueError, match="outline"):
        beacon_plate.rebuild(source, data, 6, target)


@pytest.mark.parametrize("data", [{"post_height_mm":{"2341":6}}, {"arm_edge_mm":-1},
                                 {"arm_edge_mm":True}, {"arm_edge_mm":1}, {"arm_edge_mm":float("nan")}])
def test_bad_options(data, tmp_path):
    (tmp_path/"profile.yaml").write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        variant.resolve(tmp_path)


def test_tube_profile_is_scoped():
    ref = _make_arm_tube()
    with use_design(variant.resolve(PROFILE).design):
        trial = _make_arm_tube()
    assert ref.volume == pytest.approx(pi*29*360)
    assert 0 < ref.volume-trial.volume < 6
    assert _make_arm_tube().volume == pytest.approx(ref.volume)
    assert all(float(r["overlap_mm3"]) == 0 for r in read(EVIDENCE/"arms.csv"))


def test_distributed_mass_and_symmetry():
    a, b = np.array([1.,0,0]), np.zeros((3,3))
    result = distribution.combine([(1000,a,b), (1000,-a,b)])
    assert result["centroid_mm"] == [0,0,0]
    assert result["principal_kg_m2"] == pytest.approx([0,2e-6,2e-6])
    saved = json.loads((EVIDENCE/"distribution.json").read_text())
    assert len(saved["missing"]) + saved["included"] == 81
    assert len(saved["trials"]) == 9
    for row in saved["trials"]:
        assert min(row["principal_kg_m2"]) > 0
    assert len({r["subtotal_g"] for r in saved["trials"]}) == 3


def test_coupled_fixture_and_margins():
    rows = list(fixture_review.plates())
    assert rows[0]["lower_reaction_fraction"] == rows[0]["lower_heat_fraction"] == 0
    assert rows[-1]["upper_compliance_mm_per_n"] < rows[0]["upper_compliance_mm_per_n"]
    with pytest.raises(ValueError):
        fixture_review.coupled([1,1,1], [1,-1,1], 0)
    margins = list(fixture_review.sweep([0.05,0.25]))
    assert len(margins) == 34
    assert all(r["lower_mm"] <= r["nominal_mm"] <= r["upper_mm"] for r in margins)


def test_connectors_and_fasteners():
    rows = read(EVIDENCE/"battery-contacts.csv")
    assert len(rows) == 25
    assert sum("0464379306" in str(r) for r in rows) == 8
    assert sum("0464379206" in str(r) for r in rows) == 11
    assert len(read(EVIDENCE/"step12.csv")) == 8
    assert not json.loads((EVIDENCE/"guide-ids.json").read_text())["same_identifier"]


def test_netlist_studies():
    assert network_review.ohms("4K7") == 4700
    assert network_review.ohms("330R") == 330
    with pytest.raises(ValueError):
        network_review.ohms("4M")
    paths = read(EVIDENCE/"interboard.csv")
    assert len(paths) == 46 and sum("unused" in r["status"] for r in paths) == 4
    assert [r["parallel_loop"] for r in read(EVIDENCE/"links.csv")] == ["False"]*3+["True"]
    rows = read(EVIDENCE/"indicators.csv")
    assert len(rows) == 78
    assert len({(r["board"],r["ref"]) for r in rows}) == 13
    for r in rows:
        ma = (float(r["rail_v"])-float(r["assumed_drop_v"]))*1000/(float(r["resistance_ohm"])*float(r["factor"]))
        assert ma == pytest.approx(float(r["simulated_ma"]), abs=1e-7)


def test_inspection_drill_and_manifest(tmp_path):
    drill = "M48\n; #@! TF.FileFunction,Plated,1,2,PTH\nMETRIC\nT1C0.3\n%\nG90\nT1\nX5Y2G85X6Y2\nM30\n"
    assert fabrication_review.check_drill(drill, "PTH", 2) == 1
    for altered in (drill.replace("T1C","T2C"), drill.replace("G90","G91"), drill.replace("M30","")):
        with pytest.raises(ValueError):
            fabrication_review.check_drill(altered, "PTH", 2)
    (tmp_path/"plot").write_bytes(b"ok")
    (tmp_path/"SHA256SUMS").write_text(sha256(b"ok").hexdigest()+"  plot\n")
    readiness.check_files(tmp_path)
    (tmp_path/"plot").write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        readiness.check_files(tmp_path)


def test_inspection_matches_layout():
    for board in json.loads((EVIDENCE/"inspection.json").read_text()):
        key = board["id"]
        assert board["status"] == "HOLD"
        assert board["plots"] == board["copper"]+7
        assert board["layout_sha256"] == variant.compatibility()["board_models"][key]["layout_sha256"]


def test_sitl_standby_and_archive():
    record = json.loads((EVIDENCE/"sitl.json").read_text())
    assert record["requested"] == sitl_review.selection()
    assert not record["mismatched"]
    assert record["trial"]["received"] == pytest.approx(record["requested"], rel=1e-6)
    for key in ("baseline","trial"):
        assert not record[key]["armed"] and record[key]["standby_confirmed"]
        assert set(record[key]["received"]) == set(record["requested"])


def test_component_placements_and_price_scope():
    from decimal import Decimal
    prices = read(EVIDENCE/"alternate-prices.csv")
    source = read(readiness.RECORDS/"sourcing.csv")
    assert readiness.price_sample(source, prices) == Decimal("30.82")
    with pytest.raises(ValueError):
        readiness.price_sample(source, prices + prices)
    origins = read(EVIDENCE/"origins.csv")
    assert len(origins) == 9
    assert max(float(r["datum_error_mm"]) for r in origins) < 1e-5
    separation = read(EVIDENCE/"separation.csv")
    assert len(separation) == 14
    for model in ("source", "spacing"):
        assert {r["ref"] for r in separation if r["layout"] == model} == {
            "F5", "F7", "D6", "C19", "Z1", "J53", "LED3"}
    assert all(float(r["gap_mm"]) > 0 and not float(r["overlap_mm3"]) for r in separation)


def test_complete_scan_removes_only_the_four_socket_pairs():
    original = read(readiness.RECORDS/"seating-review/pairs.csv")
    new = read(EVIDENCE/"pairs.csv")
    def hits(rows):
        return {(r["left"], r["right"]) for r in rows if r["overlap"] == "True"}
    assert hits(new) < hits(original)
    assert hits(original)-hits(new) == {(f"1412-Arm-{i}",f"3111_motor-{i}") for i in range(1,5)}
    report = json.loads((EVIDENCE/"summary.json").read_text())
    assert len(new) == report["candidates"] == 198
    assert len(hits(new)) == report["overlaps"] == 9
    assert report["separated"] + len(new) == report["instance_pairs"] == 3240
    assert not report["incomplete"]
    regions = read(EVIDENCE/"regions.csv")
    assert len(regions) == 30
    for r in new:
        volume = sum(float(p["volume_mm3"]) for p in regions if (p["left"],p["right"]) == (r["left"],r["right"]))
        assert float(r["overlap_sum_mm3"]) == pytest.approx(volume,abs=1e-6)
