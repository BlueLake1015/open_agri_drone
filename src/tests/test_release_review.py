"""Regression cases for PT3 digital review, independent of KiCad and Arm GCC."""
import csv
from hashlib import sha256
import json

import pytest

from quiver import board_inventory, board_spacing, harness_review, variant
from quiver.bom import REPO_ROOT
from quiver.design import use_design
from quiver.firmware_compare import REFERENCE, compare

RECORDS = REPO_ROOT / "verification"


def test_reproduction_record_and_newline(tmp_path):
    inventory = json.loads((RECORDS / "firmware.json").read_text())
    folder = RECORDS / "firmware-build"
    result = json.loads((folder / "result.json").read_text())
    assert inventory["reproduced_from_source"]
    assert set(result["recipe_sha256"]) == {"archives.sha256", "rebuild.sh", "quiver.hwdef", "requirements.txt"}
    for name, digest in result["recipe_sha256"].items():
        assert sha256((folder / name).read_bytes()).hexdigest() == digest
    raw = tmp_path / "arducopter.apj"
    raw.write_bytes(REFERENCE.read_bytes().removesuffix(b"\n"))
    assert compare(raw) == result["raw_apj"]
    assert result["raw_apj"]["same_image"] and not result["raw_apj"]["exact_package"]
    assert result["apj_with_final_lf_sha256"] == inventory["files"][REFERENCE.name]
    assert result["abin_sha256"] == inventory["files"][REFERENCE.with_suffix(".abin").name]
    assert result["bin_sha256"] == inventory["image_sha256"]


def test_seated_leg_contacts():
    from quiver.airframe_structure.landing_gear.assembly import make_assembly
    from quiver.board_fit import common_volume
    with use_design(variant.resolve(variant.profile_path("fit-review")).design):
        gear = make_assembly().children
    for i in range(4):
        adapter, tube, joint = gear[3*i:3*i+3]
        assert common_volume(adapter, tube) == pytest.approx(0, abs=1e-8)
        assert common_volume(joint, tube) == pytest.approx(0, abs=1e-8)
        assert common_volume(joint, gear[12 + i % 2]) == pytest.approx(0, abs=1e-8)


def test_seat_rejects_replaced_joint(tmp_path):
    (tmp_path / "profile.yaml").write_text("seat_adapters: true\n")
    (tmp_path / "local/1340").mkdir(parents=True)
    with pytest.raises(ValueError):
        variant.resolve(tmp_path)


def test_main_spacing_record():
    layout, = board_spacing.SOURCE.glob("*.kicad_pcb")
    result = json.loads((RECORDS / "main-spacing.json").read_text())
    assert sha256(layout.read_bytes()).hexdigest() == result["source_sha256"] == board_spacing.LAYOUT
    assert {k: list(v) for k, v in board_spacing.MOVES.items()} == result["offsets_mm"]
    assert result["errors"] == result["unconnected"] == result["parity"] == 0
    assert result["warnings"] == len(result["findings"]) == 3
    assert result["original_vs_candidate"]["status"] == "match"
    assert result["changed_holes"] == [] and result["drilled_pads"] == 118
    assert "C12" not in board_spacing.MOVES
    assert result["rerouted"] == ["R23 to LED3"]
    with pytest.raises(ValueError, match="revision"):
        board_spacing.place_trial(b"unreviewed", None)


def test_zone_merge_preserves_all_other_text():
    zone = '\t(zone\n\t\t(uuid "a")\n\t\t(net 3)\n\t\t(filled_polygon old)\n\t)'
    updated = zone.replace("old", "new")
    original = "original pad layers\n" + zone
    assert board_spacing.merge_zones(original, "rewritten layers\n" + updated) == original.replace("old", "new")
    for bad in (updated.replace("net 3", "net 4"), updated.replace('"a"', '"b"'),
                updated + "\n" + updated, ""):
        with pytest.raises(ValueError):
            board_spacing.merge_zones(original, bad)


def test_case_codes_and_order_codes_remain_distinct():
    footprint = "R_0805_2012Metric_Pad1.20x1.40mm_HandSolder"
    assert board_inventory.footprint_review(footprint, "0805") == "same case code only"
    assert board_inventory.footprint_review(footprint, "0603") == "different"
    fields = {"Manufacturer_Name": "Example", "MP": "A", "Mouser Part Number": "D"}
    assert board_inventory.procurement(fields, "D") == [
        "Example", "A", "MP", "Mouser", "D", "D", "matches supplier text"]
    assert board_inventory.procurement(fields, "A")[-1] == "matches part text"
    assert board_inventory.procurement(fields, "B")[-1] == "unmatched"


def test_guide_reverse_order_and_split_contacts():
    sections = harness_review.sections(harness_review.GUIDE.read_text())
    for key, source in ((21, "J7"), (22, "J9"), (24, "J36"), (25, "J41")):
        ids, section = sections[key]
        rows = list(harness_review.compare_route(section, ("Main_PCB " + source, "external"), ids, key, {}))
        assert {r["ref"] for r in rows} == {source}
        assert len(rows) == {21: 4, 22: 4, 24: 5, 25: 6}[key]
        assert all(r["review"] == "missing pin" for r in rows)
    ids, section = sections[14]
    rows = list(harness_review.compare_route(section, ("Main_PCB J31, J39", "external"), ids, 14, {}))
    assert len(rows) == 12
    assert [r["contact"] for r in rows if r["wire"] == "Black"] == ["6", "8"]
    assert harness_review.pins(section) == []


def test_signal_polarity_and_connector_disagreement():
    assert harness_review.signal_review("CAN1_H", "/CAN1_L") == "label differs"
    assert harness_review.signal_review("TX", "/UART7_RX_TEL1") == "label differs"
    assert harness_review.destination_review("CAN_L", "/CAN1_L") == "generic label"
    assert harness_review.destination_review("CAN_H", "CAN1_L") == "label differs"
    with (RECORDS / "harness-pins.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 127
    for ref in ("J7", "J9"):
        data = {r["pin"]: r for r in rows if r["ref"] == ref}
        assert len(data) == 4 and all(r["review"] == "same label" for r in data.values())
        assert data["1"]["source_net"] == "+5V" and data["1"]["guide_signal"] == "5V"
        assert data["4"]["source_net"] == data["4"]["guide_signal"] == "GND"
    assert sum(bool(r["destination_net"]) for r in rows) == 46


def test_duplicate_wire_and_unmapped_ref():
    sample = """| Wire ID | Color | From: J1 | To: test | signal |
| -- | -- | -- | -- | -- |
| W1 | red | Pin 1 | 1 | a |
| W1 | blue | Pin 2 | 2 | b |
"""
    assert harness_review.pins(sample) == ["table 1 repeats wire W1"]
    with pytest.raises(ValueError, match="differs"):
        list(harness_review.compare_route(sample, ("Main_PCB J2", "test"), range(1, 2), 1, {}))


def test_guide_stays_in_sync_with_exported_contact_rows():
    # Replay the captured pin names against each current local guide section.
    # A new KiCad run is still required to check an edited schematic.
    with (RECORDS / "harness-pins.csv").open(newline="") as stream:
        snapshot = list(csv.DictReader(stream))
    nets = {}
    for row in snapshot:
        if row["source_net"]:
            nets[row["board"], row["ref"], row["pin"]] = row["source_net"]
        if row["destination_net"]:
            target, = harness_review.refs([row["destination"]])
            nets[(*target, row["contact"])] = row["destination_net"]
    replay = []
    for key, (ids, section) in harness_review.sections(harness_review.GUIDE.read_text()).items():
        routes, = [rows for header, rows in harness_review.tables(section) if header == ["FROM", "TO"]]
        replay.extend(harness_review.compare_route(section, routes[key - ids.start], ids, key, nets))
    assert replay == snapshot
