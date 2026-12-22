"""Offline regression fixtures for the PT3 engineering desk."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from math import pi
from zipfile import ZipFile

import numpy as np
import pytest
from build123d import Box

from quiver import (desk, desk_cost, desk_drawings, desk_electronics, desk_fea, desk_interfaces,
                    desk_mass, desk_provenance, desk_records, surface_pads, variant)
from quiver.bom import REPO_ROOT
from quiver.network_review import read

DATA = desk_records.DESK
TODAY = date(2026,12,22)


def test_stock_price_review():
    import csv
    from io import StringIO
    study = variant.resolve(variant.profile_path("clearance-study"))
    rows = csv.DictReader(StringIO(variant.render_csv(study.bom,design_fields=True)))
    items = {r["id"]:r for r in rows}
    assert len(list(desk_cost.quotes(items))) == 140
    alternatives = list(desk_cost.samples(items))
    assert len(alternatives)==10
    assert sum(r["sample_usd"] or 0 for r in alternatives)==Decimal("162.95")
    assert [r["id"] for r in alternatives if r["sample_usd"] is None]==["HSUP-012"]
    items["3260"]["supplier_part_number"]="other"
    with pytest.raises(ValueError):
        list(desk_cost.samples(items))


def test_quote_boundaries():
    parts = {"A":dict(name="Test",qty_order="5",supplier_part_number="widget")}
    row, = desk_cost.quotes(parts)
    assert list(desk_cost.evaluate(parts,[row],TODAY))[0]["quoted_qty"] is None
    row.update(vendor="A", part_number="widget", issued="2026-01-01",expires="2026-12-22",
               unit_usd="1.25",extra_usd="3.90",min_qty="7",pack_qty="3",reviewer="qa",evidence="quote")
    offer, = desk_cost.evaluate(parts,[row],TODAY)
    assert offer["quoted_qty"] == 9 and offer["extended_usd"] == Decimal("15.15")
    assert list(desk_cost.evaluate(parts,[row],date(2026,12,23)))[0]["extended_usd"] is None
    for changes in (dict(pack_qty="0"),dict(unit_usd="NaN"),dict(min_qty="-1"),dict(demand="6")):
        with pytest.raises(ValueError):
            list(desk_cost.evaluate(parts,[row|changes],TODAY))


def log(action,serial="serial",**kw):
    return dict.fromkeys(desk_records.EVENT_FIELDS,"") | dict(date="2026-12-21",serial=serial,id="A",
        event=action,lot="abc",reviewer="reviewer",evidence="source") | kw


def replay(events):
    return list(desk_records.trace(events,{"A":1},{"a":"A"},TODAY))


def test_service_lifecycle():
    history=[log("receive"),log("inspect",next_review="2026-12-22"),log("install",slot="a")]
    assert replay(history)[0]["review"]=="due"
    history += [log("service",slot="a",next_review="2026-12-31")]
    assert replay(history)[0]["review"]=="scheduled"
    with pytest.raises(ValueError):
        replay(history+[log("receive","second"),log("inspect","second"),log("install","second",slot="a")])
    history += [log("remove",slot="a"),log("quarantine"),log("retire")]
    assert replay(history)[0]["state"]=="retired"
    with pytest.raises(ValueError):
        replay(history+[log("inspect")])


@pytest.mark.parametrize("event", [log("receive"),log("install",slot="a"),log("inspect",lot="bad"),
                                   log("inspect",date="2026-12-23"),log("inspect",evidence="")])
def test_bad_event(event):
    with pytest.raises(ValueError):
        replay([log("receive"),event])


def test_assessment_is_not_approval():
    forms = desk_records.application()
    rows = desk_records.assess(forms,TODAY)
    assert len(rows)==15 and all(r["status"]=="HOLD" and r["state"]=="pending" for r in rows)
    forms[0].update(disposition="submitted",date="2026-11-30",expires="2026-12-01",reviewer="X",evidence="document")
    assert desk_records.assess(forms,TODAY)[0]["state"]=="expired"
    forms[0]["disposition"]="approved"
    with pytest.raises(ValueError):
        desk_records.assess(forms,TODAY)


def test_inventory_coverage():
    j=json.loads((DATA/"sitl.json").read_text())
    matrix=desk_interfaces.parameter_matrix(j)
    assert len(matrix)==16 and matrix[0]["answered"]==245 and matrix[-1]["answered"]==269
    assert not any(row["type_flags"] for row in matrix)
    assert j["visible"]["missing"]==j["unhidden"]["missing"] and len(j["visible"]["missing"])==11
    for k in ("trial","visible","unhidden"):
        bad=deepcopy(j)
        bad[k]["armed"]=True
        with pytest.raises(ValueError):
            desk_interfaces.parameter_matrix(bad)
    j["unhidden"]["missing"].pop()
    with pytest.raises(ValueError):
        desk_interfaces.parameter_matrix(j)


def test_cad_pads():
    box=Box(20,20,2)
    for size,volume in (([4,1],4*pi),([4,3,1],12)):
        out,added=surface_pads.add(box,dict(axis="+Z",center=[0,0,1],size=size))
        assert out.volume == pytest.approx(800+volume)
        assert added == pytest.approx(volume)
    assert len(read(DATA/"surface-pads.csv"))==7
    profile=variant.resolve(variant.profile_path("surface-example"))
    assert set(profile.pads)==variant.RELIEF_PARTS-{"2333"}


@pytest.mark.parametrize("settings", [dict(axis="-Z"),dict(axis="Z"),dict(center=[9,9,1]),
                                      dict(size=[0,1]),dict(size=[float("nan"),1]),dict(bad=True)])
def test_bad_base(settings):
    with pytest.raises(ValueError):
        surface_pads.add(Box(20,20,2),dict(axis="+Z",center=[0,0,1],size=[4,1])|settings)


def test_mass_uncertainty():
    units=read(DATA/"units.csv")
    grid=desk_mass.analyze(units)
    assert grid==json.loads((DATA/"mass-grid.json").read_text())
    assert len(grid["cases"])==108 and len(grid["missing"])==16
    name=grid["missing"][0]
    trial=desk_mass.calculate(list(desk_mass.inventory(units)),.2,.2,748,11400,{name:100})
    assert trial["included"]==66 and trial["subtotal_g"]==pytest.approx(19013.2013,abs=.001)
    with pytest.raises(ValueError):
        desk_mass.calculate(list(desk_mass.inventory(units)),.2,.2,748,11400,{"3410_battery-1":1})


def test_margins_and_assembly():
    gaps=read(DATA/"gaps.csv")
    assert len(gaps)==21 and sum(r["positive"]=="True" for r in gaps)==4
    for r in gaps:
        assert float(r["nominal_gap_mm"])-2*float(r["assumed_each_mm"])==pytest.approx(float(r["residual_mm"]))
    steps=list(desk_drawings.steps(desk_drawings.GUIDE.read_text()))
    assert steps==read(DATA/"assembly-steps.csv") and len(steps)==22
    assert "3100" not in steps[11]["listed_ids"].split()
    assert len(read(DATA/"bores.csv"))==112 and len(read(DATA/"beam-circles.csv"))==65
    assert len(read(DATA/"contacts.csv"))==30


def test_transverse_plate_patch():
    fem=pytest.importorskip("skfem")
    mesh=fem.MeshTri.init_tensor(np.linspace(0,20,13),np.linspace(0,10,7))
    a=desk_fea.bend(mesh,1)
    b=desk_fea.bend(mesh,2)
    assert a["average_mm_per_n"]==pytest.approx(b["average_mm_per_n"]*8)
    means=desk_fea.diffusion(mesh,32)["means"]
    assert 0<means[0]<means[-1]<.5
    with pytest.raises(ValueError):
        desk_fea.diffusion(mesh,5)
    for key in ["1111","1112","1113"]:
        evidence=json.loads((DATA/f"{key}.json").read_text())
        assert len(evidence["meshes"])==3 and evidence["last_compliance_change"]<.005


def test_passive_corners():
    rows=read(DATA/"ac.csv")
    assert sum(not r["hz"] for r in rows)==14 and len(rows)==644
    for row in rows:
        if row["hz"]:
            assert float(row["spice_ohm"])==pytest.approx(float(row["analytic_ohm"]),rel=1e-6)
    assert desk_electronics.capacitance("100nF")==pytest.approx(1e-7)
    f=1/(2*pi*np.sqrt(1e-9*1e-6))
    assert desk_electronics.impedance(f,[1e-6],.02,1e-9)==pytest.approx(.02)


def test_source_index():
    assert len(read(DATA/"firmware-sources.csv"))==22
    rows=read(DATA/"packages.csv")
    assert len(rows)==105 and len({(r["environment"],r["name"]) for r in rows})==105
    assert desk_provenance.normalize("Example_foo.BAR")=="example-foo-bar"
    for r in read(DATA/"assets.csv"):
        assert sha256((REPO_ROOT/r["path"]).read_bytes()).hexdigest()==r["sha256"]


def test_review_bundle_checksum(tmp_path):
    root=tmp_path/"files"
    root.mkdir()
    (root/"evidence").write_bytes(b"test")
    (root/"SHA256SUMS").write_text(sha256(b"test").hexdigest()+"  evidence\n")
    desk.package(root,tmp_path/"sample.zip")
    with ZipFile(tmp_path/"sample.zip") as z:
        assert z.read("evidence")==b"test"
    (root/"evidence").write_text("changed")
    with pytest.raises(ValueError):
        desk.package(root,tmp_path/"altered.zip")
