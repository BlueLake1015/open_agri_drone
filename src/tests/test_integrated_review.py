"""Regression checks for the combined review and isolated electrical and fixture studies."""
import base64
import csv
import gzip
from hashlib import sha256
import json

import numpy as np
import pytest
from build123d import Box, Compound, import_step

from quiver import assembly_view, battery_fit, circuit_review, harness_review, inspection, mass, plate_modes
from quiver.bom import REPO_ROOT, load_bom
from quiver.frame import rebuild
from quiver.populated_review import nearest_neighbor, bounds, separation
from quiver.variant import profile_path, resolve

V = REPO_ROOT / "verification"


def read(name):
    with (V / name).open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def test_fixed_spacers_and_hypothetical_lead_length():
    candidate = resolve(profile_path("integrated-review"))
    assert candidate.design.spacer_depth_mm == {}
    assert candidate.design.bottom_plate_shift_y_mm == 0.0804
    assert candidate.design.converter_tail_mm == 0.5
    assert candidate.design.stock == resolve(profile_path("devkit")).design.stock
    assert len(read("integrated-review/mounts.csv")) == 18
    rims = read("integrated-review/spacers.csv")
    assert len(rims) == 3 and all(r["misaligned"] == "False" for r in rims)


def test_heatsink_and_repaired_bore_profile(tmp_path):
    trial = resolve(profile_path("enclosure-review"))
    part = load_bom().by_id()["3324"]
    sketch = json.loads(trial.sketches["3324"].read_text())
    body = rebuild("3324", sketch, 5)
    assert body.volume == pytest.approx(import_step(REPO_ROOT / part.design_ref).volume, abs=1e-4)
    assert rebuild("3324", sketch, 6).volume == pytest.approx(body.volume*1.2)
    assert trial.repair_cap and trial.bores["2412"] == {"Z/3.3/4.65": 3.4}
    (tmp_path / "profile.yaml").write_text('bore_diameters_mm: {"2412": {"Z/3.3/4.65": 3.4}}')
    with pytest.raises(ValueError, match="repair_cap"):
        resolve(tmp_path)


def test_display_mesh_is_in_assembly_coordinates():
    record = assembly_view.mesh(Box(10, 4, 6).translate((22, 10, 0)))
    raw = gzip.decompress(base64.b64decode(record["data"]))
    points = np.frombuffer(raw, "<i2", count=3*record["vertices"]).reshape(-1, 3)/20
    triangles = np.frombuffer(raw, "<u4", offset=record["vertices"]*6)
    assert points.min(axis=0).tolist() == [17, 8, -3]
    assert points.max(axis=0).tolist() == [27, 12, 3]
    assert record["triangles"] == 12 and len(triangles) == 36 and max(triangles) == 7
    assert not record["omitted_mm2"]


def test_pack_envelope_includes_distant_piece():
    parts = Compound([Box(2, 4, 6), Box(1, 1, 1).translate((4, 0, 0))])
    data = list(battery_fit.pack_envelope(battery_fit.bodies(parts)))
    assert data[-1]["solid"] == "all"
    assert data[-1]["x_mm"] == pytest.approx(5.5)
    pack = read("battery-fit/envelope.csv")
    assert len(pack) == 22
    assert float(pack[-1]["y_mm"]) > float(pack[17]["y_mm"])


def test_indivisible_mass_and_double_count():
    rows = [{"instance": "3111_motor-1", "mass_g": ""}, {"instance": "3112_prop-1", "mass_g": ""}]
    entry = dict(label="example", members={"3111": 1, "3112": 1}, sets=1, per_set_g=10, source="fixture")
    assert mass.grouped_budget(rows, [entry])["subtotal_g"] == 10
    for invalid in [[entry, entry], [entry | {"sets": 0}], [entry | {"members": {"3111": 2}}]]:
        with pytest.raises(ValueError):
            mass.grouped_budget(rows, invalid)
    rows[0]["mass_g"] = "5"
    with pytest.raises(ValueError, match="overlap"):
        mass.grouped_budget(rows, [entry])


def test_inspection_is_per_copy_and_unapproved(tmp_path):
    (tmp_path / "parts.csv").write_text("id,file,qty,x_mm,y_mm,z_mm\n1111,x.dxf,2,1,2,3\n")
    (tmp_path / "circles.csv").write_text("id,dxf,diameter_mm,dxf_x_mm,dxf_y_mm\n1111,x.dxf,1,2,3\n")
    (tmp_path / "x.dxf").write_bytes(b"fixture")
    assert inspection.generate(tmp_path) == 8
    with (tmp_path / "inspection.csv").open(newline="") as stream:
        data = list(csv.DictReader(stream))
    assert {r["copy"] for r in data} == {"1", "2"}
    assert all(r["export_sha256"] == sha256(b"fixture").hexdigest() and r["status"] == "unreviewed"
               and not r["measured_mm"] and not r["plus_tol_mm"] for r in data)


def test_stock_is_distinct_from_wire_length():
    sections = harness_review.sections(harness_review.GUIDE.read_text())
    records = read("harness-stock.csv")
    assert len(records) == 28
    assert {r["id"] for r in records if r["review"] == "below longest cut"} == {"HAR-0003", "HAR-0017"}
    for row in records:
        _, section = sections[int(row["id"][-4:])]
        assert ["" if v is None else str(v) for v in harness_review.stock_review(section)] == list(row.values())[1:]


def test_cross_board_parallel_link_requires_both_ends():
    pins = read("harness-pins.csv")
    ties = {("battery_pcb", frozenset(["/SSR_S", "/SSR_S2"])): "R2",
            ("main_pcb", frozenset(["/IO_CH5", "/IO_CH5_Backup"])): "R33"}
    assert list(circuit_review.parallel_links(pins, ties)) == [list(read("harness-ties.csv")[0].values())]
    ties.popitem()
    assert not list(circuit_review.parallel_links(pins, ties))


def test_no_assumption_on_unlabeled_rails_or_conflicts():
    rows = read("circuits.csv")
    assert len(rows) == 90
    assert sum(r["ratio"] != "" for r in rows) == 32
    assert sum(r["pad_review"].startswith("0805") for r in rows) == 85
    resistor = dict(ref="R1", value="1K2", status="candidate", catalog_spec="1% 0.125 W")
    assert circuit_review.screen(resistor, ["+5V", "Net-(LED1-A)"])[2] == pytest.approx(25/(1188*.125))
    assert circuit_review.screen(resistor, ["/VDD_SERVO", "Net-(LED1-A)"])[2] is None
    assert circuit_review.screen(resistor | {"status": "hold"}, ["+5V", "Net-(LED1-A)"])[2] is None


def test_local_group_distance_and_overlap():
    solids = [Box(2, 2, 2), Box(2, 2, 2).translate((3, 0, 0)), Box(1, 1, 1).translate((8, 0, 0))]
    boxes = list(map(bounds, solids))
    assert separation(*boxes[:2]) == pytest.approx(1, abs=1e-6)
    assert nearest_neighbor([0], solids, boxes) == (1, 1.0, 0.0)
    solids[1] = solids[1].translate((-2, 0, 0))
    assert nearest_neighbor([0], solids, list(map(bounds, solids))) == (1, 0.0, 4.0)
    assert {r["ref"] for r in read("populated/centers.csv") if r["status"] == "unresolved"} == {"F5", "D6", "J53"}


def test_dual_drc_and_firmware_records():
    record = json.loads((V / "main-spacing.json").read_text())
    native = record["native_comparison"]
    assert native["same_artwork"] and native["matching_capacitor_pads"] == {"C9": 2, "C10": 2, "C12": 2}
    assert native["warnings"] == native["errors"] == 0 and record["warnings"] == 3
    assert sha256((REPO_ROOT / "src/pcb/main_pcb/EasyEDA_Lib/EasyEDA_Lib.elibz").read_bytes()).hexdigest() == native["archive_sha256"]
    runs = read("firmware-build/host-tests.csv")
    assert len(runs) == 59 and sum(int(r["cases"]) for r in runs) == 936
    assert all(r["status"] == r["failed"] == r["skipped"] == "0" for r in runs)


def test_fixture_heat_balance_and_frequency_scaling():
    fem = pytest.importorskip("skfem")
    mesh = fem.MeshTri.init_tensor(np.linspace(0, 20, 7), np.linspace(0, 10, 5))
    assert plate_modes.thermal(mesh, 2) == pytest.approx(0.001)
    first = plate_modes.modes(mesh, 69000, 0.33, 2700)
    second = plate_modes.modes(mesh, 69000, 0.33, 10800)
    assert second["in_plane_hz"] == pytest.approx(np.array(first["in_plane_hz"])/2)
    with pytest.raises(ValueError):
        plate_modes.modes(mesh, 0, 0.33, 2700)


def test_placement_export_rejects_mirror_and_rotation_errors():
    from quiver.board_proofs import check_positions
    layout = ('\t(footprint "Example"\n\t\t(layer "B.Cu")\n\t\t(at 1 4 -90)\n'
              '\t\t(property "Reference" "U1")\n\t)')
    row = dict(Ref="U1", PosX="1", PosY="-4", Rot="270", Side="bottom")
    assert check_positions(layout, [row]) == 0
    for changes in ({"PosY": "4"}, {"Rot": "90"}, {"Side": "top"}, {"Ref": "U2"}):
        with pytest.raises(ValueError):
            check_positions(layout, [row | changes])
    records = read("board-proofs.csv")
    assert len(records) == 4 and sum(int(r["positions"]) for r in records) == 297


def test_comparison_removes_only_the_assumed_lead_contact():
    before, after = [read(f"{name}/pairs.csv") for name in ("fit-review", "integrated-review")]
    assert len(before) == len(after) == 198
    changes = [(a, b) for a, b in zip(before, after) if a != b]
    (old, new), = changes
    assert old["left"].startswith("2311") and old["right"].startswith("3310")
    assert old["overlap"] == "True" and new == old | {"overlap": "False", "overlap_sum_mm3": "0.0"}
    assert len(read("integrated-review/regions.csv")) == 47
    assert sum(r["overlap"] == "True" for r in after) == 22


def test_mass_groups_reproduce_partial_budget(tmp_path):
    import shutil
    shutil.copy(V / "integrated-review/instances.csv", tmp_path)
    assert mass.budget_file(tmp_path, profile_path("integrated-review") / "mass-groups.yaml") == json.loads(
        (V / "integrated-review/budget.json").read_text())


def test_readonly_trial_preserved_constructor_table_and_images():
    record = json.loads((V / "firmware-build/linker.json").read_text())
    reference, trial = record["default"], record["readonly_trial"]
    assert reference["linker_rwx_warning"] and not trial["linker_rwx_warning"]
    assert "RWE" in reference["load_flags"] and "RWE" not in trial["load_flags"]
    assert trial["section_type"] == reference["section_type"] == "INIT_ARRAY"
    assert reference["flags"] == "WA" and trial["flags"] == "A"
    assert all(trial[k] == reference[k] for k in ("size_bytes", "address", "images"))
    expected = json.loads((V / "firmware-build/result.json").read_text())
    assert trial["images"] == {"arducopter.abin": expected["abin_sha256"],
                               "arducopter.bin": expected["bin_sha256"],
                               "archived-format.apj": expected["apj_with_final_lf_sha256"]}
