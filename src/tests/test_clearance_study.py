"""Regression tests for the separate clearance study and supplier comparisons."""
from collections import Counter
from hashlib import sha256
import json
from math import isclose, pi
from xml.etree import ElementTree

from build123d import Box, import_brep
import numpy as np
import pytest
import yaml

from quiver import (clearance, inspection_review, mass_response, native_trial, response,
                    seal_review, sitl_review, supply_review, thermal_cycle, variant)
from quiver.bom import load_bom, REPO_ROOT
from quiver.network_review import read

DATA = REPO_ROOT/"verification/clearance-study"
PROFILE = variant.profile_path("clearance-study")


def saved(name):
    return json.loads((DATA/(name+".json")).read_text())


def test_complete_clearance_scan():
    old = read(DATA.parent/"interface-study/pairs.csv")
    pairs = read(DATA/"pairs.csv")
    remaining = {(r["left"], r["right"]) for r in pairs if r["overlap"] == "True"}
    previous = {(r["left"], r["right"]) for r in old if r["overlap"] == "True"}
    assert len(previous-remaining) == 6 and not remaining-previous
    assert {a[:4] for a,b in remaining if b[:4] == "3410"} == {"2312", "2313", "3320"}
    summary = saved("summary")
    assert len(pairs) == summary["candidates"] == 3240-summary["separated"]
    assert summary["overlaps"] == len(remaining) == 3 and summary["incomplete"] == 0
    regions = read(DATA/"regions.csv")
    assert len(regions) == 23
    for row in pairs:
        assert row["failed_pairs"] == row["invalid_pairs"] == "0"
        if row["overlap"] == "True":
            total = sum(float(r["volume_mm3"]) for r in regions
                        if (r["left"], r["right"]) == (row["left"], row["right"]))
            assert total == pytest.approx(float(row["overlap_sum_mm3"]), abs=1e-6)


def test_cut_and_head_replay(tmp_path):
    profile = variant.resolve(PROFILE)
    cuts = []
    for key, settings in profile.clearance.items():
        path = REPO_ROOT/profile.bom.by_id()[key].design_ref
        out = tmp_path/f"{key}.brep"
        cuts.extend(clearance.export_trial(key, path, settings, out))
        restored = import_brep(out)
        assert restored.is_valid
        if key == "2311":
            assert len(restored.solids()) == 34
            for body in restored.solids()[23:28]:
                assert tuple(body.bounding_box().size) == pytest.approx((5.7, 5.7, 7.65), abs=1e-5)
                assert body.volume == pytest.approx(pi*(2.85**2*1.65 + 1.5**2*6))
    assert [{k:str(v) for k,v in row.items()} for row in cuts] == read(DATA/"reliefs.csv")


@pytest.mark.parametrize("cfg", [
    {"lower_head_envelope_mm":[3, 1]}, {"lower_head_envelope_mm":[False, 1]},
    {"reliefs_mm":{"2313":{}}}, {"reliefs_mm":{"2313":{"a":[1, 2, 3]}}},
    {"reliefs_mm":{"2333":{"a":[1, 2, 3, 4, 5, 6]}}},
    {"reliefs_mm":{"2412":{"a":[1, 2, 3, 4, 5, 6]}}},
    {"reliefs_mm":{"2411":{"a":[1, 2, 3, 4, 5, 6]}}, "register_faces":True,"repair_cap":True},
    {"reliefs_mm":{"2312":{"a":[1, 2, 3, 4, 5, 6]}}, "bore_diameters_mm":{"2312":{"x":2}}}
])
def test_invalid_profile_combinations(cfg, tmp_path):
    (tmp_path/"profile.yaml").write_text(yaml.safe_dump(cfg))
    with pytest.raises(ValueError):
        variant.resolve(tmp_path)


def test_relief_limits():
    for values in ([0,0,0,0,1,1], [1,2,3,float("inf"),5,6], [0,0,0,1,1,1,False]):
        with pytest.raises(ValueError):
            clearance.tool(values)
    with pytest.raises(ValueError, match="no cut"):
        clearance.relief(Box(1,1,1), {"absent":[5,5,5,6,6,6]})
    with pytest.raises(ValueError):
        clearance.relief(Box(1,1,1), {"split":[-1,-1,-0.1,1,1,0.1]})


def test_seal_and_profile_locks():
    assert seal_review.study() == saved("seal")
    for key in variant.RELIEF_PARTS:
        path = REPO_ROOT/load_bom().by_id()[key].design_ref
        assert clearance.source_digest(key) == sha256(path.read_bytes()).hexdigest()


def test_candidate_identity_and_r8():
    trial = saved("candidate")
    assert trial["status"] == "HOLD"
    assert trial["erc"] == trial["drc"] == "no errors or warnings"
    assert trial["connectivity"] == json.loads((DATA.parent/"connectivity.json").read_text())["main_pcb"]
    assert trial["placements"] == 157 and sum(r["hits"] for r in trial["drills"].values()) == 924
    layout, = native_trial.SOURCE.glob("*.kicad_pcb")
    for path in (layout, layout.with_suffix(".kicad_sch")):
        text = path.read_text()
        changed = native_trial.reconcile(text)
        assert changed.count("RC0805FR-07100KL") == text.count("RC0805FR-07100KL")+2
        with pytest.raises(ValueError):
            native_trial.reconcile(changed)
    assert sha256(changed.encode()).hexdigest() == trial["schematic_sha256"]


def test_replay_rejects_changes():
    import gzip
    from quiver.board_spacing import ZONES
    zones = gzip.decompress((DATA/"3310-zones.txt.gz").read_bytes()).decode()
    assert len(ZONES.findall(zones)) == 54
    with pytest.raises(ValueError, match="differs"):
        native_trial.recorded_fills("changed layout\n"+zones)


def test_independent_mass_change():
    center, a = np.array([3,5,7]), np.array([8,2,1])
    local = np.diag([1.,2.,3.])
    dc, di = mass_response.response(5, center, a, local)
    new = (5*center+a)/6
    assert dc == pytest.approx(new-center)
    expected = local.copy()
    for delta, m in [(a-new, 1), (center-new, 5)]:
        expected += m*(np.eye(3)*np.linalg.norm(delta)**2-np.outer(delta,delta))
    assert di*1e9 == pytest.approx(expected)
    rows = read(DATA/"one-gram.csv")
    data = saved("distribution")
    assert data["included"] == 65 and len(rows) == 144
    assert Counter(r["instance"] for r in rows) == {n:9 for n in data["missing"]}


@pytest.mark.parametrize("name,fn", [("candidates",supply_review.candidates),("stock",supply_review.stock_samples),
                                     ("fasteners",supply_review.fasteners),("harnesses",supply_review.harnesses)])
def test_supplier_records(name, fn):
    live = [{k: "" if v is None else str(v) for k,v in r.items()} for r in fn()]
    assert live == read(DATA/f"{name}.csv")


def test_price_breaks_and_harnesses():
    parts = read(DATA/"candidates.csv")
    assert len(parts) == 24 and sum(int(p["installed"]) for p in parts) == 91
    assert all(p["qualified"] == "no" and p["unit_price"] for p in parts)
    prices = read(REPO_ROOT/"bom/pcb-price-samples.csv")
    with pytest.raises(ValueError):
        supply_review.samples(prices+prices, {r["mpn"] for r in prices})
    report = read(DATA/"harnesses.csv")
    assert len(report) == 28 and sum(int(r["pin_rows"]) for r in report) == 127
    assert sum("no common" in r["conflicts"] for r in report) == 2
    assert sum("and GND" in r["conflicts"] for r in report) == 4


def test_thermal_patch():
    skfem = pytest.importorskip("skfem")
    mesh = skfem.MeshTri.init_tensor(np.linspace(0,20,12), np.linspace(0,10,7))
    row = thermal_cycle.cycle(mesh, 2, uniform=True)
    stress = 69000*23e-6
    assert row["area_rms_range_mpa"] == pytest.approx(stress)
    assert row["peak_range_mpa"] == pytest.approx(stress)
    assert row["reaction_n"] == pytest.approx(20*stress)
    assert thermal_cycle.cycle(mesh, 2)["reaction_n"] == pytest.approx(10*stress)


def test_resonance_limit():
    hz = (1000**0.5)/(2*pi)
    rows = list(response.harmonic([1,1,1], [1,1,1], 0, 0.05, [0,hz]))
    assert [r["amplification"] for r in rows] == [1,10]
    assert all(r["lower_mm_per_n"] == 0 for r in rows)
    assert len(list(response.resonance())) == len(read(DATA/"harmonic.csv")) == 36
    with pytest.raises(ValueError):
        list(response.harmonic([1]*3, [1]*3, 0, 0, [0]))


def test_pull_transients():
    rows = read(DATA/"pulls.csv")
    assert len(rows) == 30
    assert all(isclose(float(r["simulated_30_70_ns"]),float(r["analytic_30_70_ns"]),rel_tol=0.0001)
               for r in rows)


def test_parameter_probe_and_storage():
    probe, sim = saved("branches"), saved("sitl")
    assert probe["revision"] == sim["revision"]
    assert len(sim["requested"]) == 66 and sim["requested"] == sitl_review.selection(expanded=True)
    assert sim["trial"]["received"] == pytest.approx(sim["requested"], rel=1e-6)
    assert all(not sim[k]["armed"] and sim[k]["standby_confirmed"] for k in ("trial", "baseline"))
    a,b,c,d,e,f = probe["cases"]
    assert a["reset"] and not b["reset"] and not b["raises_minimum"]
    assert b["pwm"] == sim["requested"]["MOT_PWM_TYPE"]
    assert not (b["explicit_case"] or b["normal_predicate"] or b["digital_predicate"])
    assert c["normal_predicate"] and d["digital_predicate"] and e["raises_minimum"] and f["reset"]


def test_hole_inventory_and_uncertainty():
    rows = list(inspection_review.connector_rows())
    assert len({r["feature_id"] for r in rows}) == 120
    svg = inspection_review.map_svg(rows)
    assert len(ElementTree.fromstring(svg).findall(".//{*}circle")) == 120
    assert svg == (DATA/"holes.svg").read_text()
    row = rows[0] | dict.fromkeys(inspection_review.FIELDS, "")
    row.update(measured_mm="1.07", uncertainty_mm="0.01")
    assert inspection_review.evaluate(row, None) == "finish pending"
    assert inspection_review.evaluate(row, "tin") == "boundary review"
    assert inspection_review.evaluate(row, "osp") == "traceability pending"
    row.update(instrument="fixture", date="example", reviewer="example", record="example", basis="example")
    assert inspection_review.evaluate(row, "osp") == "within recorded limits"
    assert inspection_review.evaluate(row | {"measured_mm":"1.20"}, "osp") == "outside"
    with pytest.raises(ValueError):
        inspection_review.evaluate(row | {"uncertainty_mm":"NaN"}, "tin")
    with pytest.raises(ValueError):
        inspection_review.review([row], [row | {"drawing_x_mm":"0"}], None)
    with pytest.raises(ValueError):
        inspection_review.review([row], [], None)


def test_small_cap_cut_volume(tmp_path):
    # A thin surface pocket can be smaller than whole-body integration noise.
    path = REPO_ROOT/load_bom().by_id()["2412"].design_ref
    feature = {"probe":[8.16368, -0.10431, 100.35, 8.56368, 0.29569, 100.75]}
    row, = clearance.export_trial("2412", path, feature, tmp_path/"cap.brep")
    assert row["removed_mm3"] == pytest.approx(0.032)
    assert row["complete_bores"] == 16


def test_inspection_limits():
    row = dict.fromkeys(inspection_review.FIELDS, "")
    row.update(id="1111", nominal_mm="1.25", measured_mm="1.24", uncertainty_mm="0.02")
    assert inspection_review.evaluate(row, None) == "limits pending"
    row.update(minus_tol_mm="0.025", plus_tol_mm="0.1")
    assert inspection_review.evaluate(row, None) == "boundary review"
    row.update(measured_mm="1.17")
    assert inspection_review.evaluate(row, None) == "outside"
    with pytest.raises(ValueError):
        inspection_review.evaluate(row | {"minus_tol_mm":"-0.1"}, None)
