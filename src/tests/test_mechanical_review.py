"""Static profile checks using small solids and the original enclosure cap."""
import csv
import json

import pytest
import yaml
from build123d import Box, Compound, Pos, import_step

from quiver import mass, variant
from quiver.fit import interference
from quiver.design import use_design
from quiver.supporting_structure.cockpit_enclosure.assembly import make_assembly as enclosure


def test_repair_applies_to_review_and_placed_model(tmp_path):
    study = variant.resolve(variant.profile_path("mechanical-review"))
    design, resized = variant.build_models(study, tmp_path)
    cap, _ = resized["2412"]
    assert cap in design.steps.values()
    assert study.bom.by_id()["2412"].unit_cost_usd is None
    assert import_step(cap).is_valid
    with use_design(design):
        actual, = [p for p in enclosure().children if p.label.startswith("2412")]
        solid, = actual.solids()
        assert actual.is_valid and solid.volume == pytest.approx(import_step(cap).volume)
    assert not variant.resolve(variant.profile_path("devkit")).repair_cap


@pytest.mark.parametrize("data", [
    {"repair_cap": "yes"}, {"density_g_cm3": {"Aluminum": -1}},
    {"density_g_cm3": {"PETG-CF": False}}, {"unit_mass_g": {"1111": float("inf")}},
    {"unit_mass_g": {1111: 1}}, {"unit_mass_g": {"2333": 2}},
    {"density_g_cm3": {"not a material": 1}},
])
def test_bad_inputs(tmp_path, data):
    (tmp_path / "profile.yaml").write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        variant.resolve(tmp_path)


def test_no_cap_repair_over_a_fork(tmp_path):
    (tmp_path / "profile.yaml").write_text("repair_cap: true\n")
    variant.fork(tmp_path, ["2412"])
    with pytest.raises(ValueError, match="original 2412"):
        variant.resolve(tmp_path)


def test_partial_centroid_and_unit_override(tmp_path):
    (tmp_path / "profile.yaml").write_text(
        "unit_mass_g: {'1111': 3}\ndensity_g_cm3: {Aluminum: 1}\n")
    profile = variant.resolve(tmp_path)
    parts = {"1111-test": Pos(2, 0, 0) * Box(10, 10, 10),
             "1112-test": Pos(-2, 4, 0) * Box(10, 10, 10),
             "2411-test": Box(30, 30, 30)}
    result = mass.estimate(parts, profile, tmp_path / "result")
    assert result["included"] == 2 and result["instances"] == 3
    assert result["subtotal_g"] == 4
    assert result["subset_centroid_mm"] == pytest.approx([1, 1, 0])
    assert "2411" not in result["without_separate_geometry"]
    assert "3330" in result["without_separate_geometry"]
    with pytest.raises(ValueError, match="no separate CAD"):
        mass.estimate({}, profile, tmp_path / "bad")


def test_unknown_densities_and_mixed_solids_are_excluded(tmp_path):
    profile = variant.resolve(variant.profile_path("devkit"))
    assert set(mass.materials()) == {p.material for p in profile.bom.items() if p.material}
    shapes = Compound(children=[Box(1, 1, 1), Pos(2, 0, 0) * Box(1, 1, 1)])
    result = mass.estimate({"2112-mixed": shapes, "2411-unknown": Box(2, 2, 2)},
                           profile, tmp_path / "no-data")
    assert result["included"] == 0 and result["subset_centroid_mm"] is None
    assert mass.contribution(shapes, 10, None)[2] == pytest.approx((1, 0, 0))


def test_interference_and_failed_intersection_are_distinct(tmp_path, monkeypatch):
    shapes = {"a": Box(2, 2, 2), "b": Pos(1, 0, 0) * Box(2, 2, 2),
              "c": Pos(5, 0, 0) * Box(2, 2, 2)}
    assert interference.scan(shapes, tmp_path / "clash") == 1
    counts = json.loads((tmp_path / "clash/summary.json").read_text())
    assert counts == dict(instances=3, instance_pairs=3, separated=2, candidates=1,
                          overlaps=1, incomplete=0)
    with (tmp_path / "clash/pairs.csv").open() as stream:
        row, = csv.DictReader(stream)
    assert float(row["overlap_sum_mm3"]) == pytest.approx(4)

    def fail(*_):
        raise ValueError("invalid intersection")

    monkeypatch.setattr(interference, "common_solids", fail)
    assert interference.scan(shapes, tmp_path / "error") == 1
    counts = json.loads((tmp_path / "error/summary.json").read_text())
    assert counts["overlaps"] == 0 and counts["incomplete"] == 1
    shapes.pop("b")
    assert interference.scan(shapes, tmp_path / "separated") == 0


def test_incomplete_assembly_rejected():
    with pytest.raises(ValueError, match="all expected"):
        interference.instances(Compound(children=[Box(2, 2, 2)]), None)


def test_portable_report_escapes_text_and_rejects_missing_results(tmp_path):
    output = tmp_path / "interference"
    interference.scan({"a": Box(2, 2, 2), "b": Box(1, 1, 1)}, output)
    interference.render(output, "</script><b>test</b>")
    html = (output / "review.html").read_text()
    assert "__SCAN_DATA__" not in html and "</script><b>" not in html
    assert '"overlap": "True"' in html
    (output / "pairs.csv").write_text("left,right\n")
    with pytest.raises(ValueError, match="incomplete"):
        interference.render(output, "example")


def test_variant_publishes_all_reports_from_one_model(tmp_path, monkeypatch):
    from quiver import assembly
    monkeypatch.setattr(variant, "OUTPUT", tmp_path)
    components = {"1111-plate": Box(20, 20, 1), "1112-plate": Box(10, 10, 1)}
    model = Compound(children=list(components.values()))
    builds = []

    def make(primary_gps):
        builds.append(primary_gps)
        return model

    def placed(actual, bom):
        assert actual is model
        return components

    monkeypatch.setattr(assembly, "make_assembly", make)
    monkeypatch.setattr(interference, "instances", placed)
    profile = variant.resolve(variant.profile_path("devkit"))
    status, directory = variant.run(profile, mass=True, interference=True, assembly=True)
    assert status == 1 and builds == ["holybro-f9p"]
    assert len(import_step(directory / "assembly.step").solids()) == 2
    assert (directory / "interference/review.html").is_file()
    assert (directory / "mass/instances.csv").is_file()
    report = (directory / "review.md").read_text()
    assert "Open findings" in report and "| 1 | 0 |" in report
    assert "1.35 g" in report
