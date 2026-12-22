"""Regression checks for the PT3 sourcing, harness and region evidence."""
from collections import Counter
import csv
import json
from pathlib import Path

from build123d import Box, Compound, Pos
import pytest

from quiver import footprint_review, interference, pcb_sourcing
from quiver.bom import REPO_ROOT, load_bom

RECORDS = REPO_ROOT / "verification"


def read(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def test_source_fields_and_candidates_remain_separate():
    raw = read(RECORDS / "components.csv")
    catalog = read(pcb_sourcing.CATALOG)
    result = list(pcb_sourcing.sourcing(raw, catalog))
    assert result == read(RECORDS / "sourcing.csv")
    assert Counter(row["status"] for row in result) == {
        "candidate": 89, "source field": 207, "hold": 1, "board feature": 27}
    missing = [row for row in result if not row["source_mpn"]]
    assert len(missing) == 106
    assert Counter(row["review"] for row in missing if row["status"] == "board feature") == {
        "solder jumper": 7, "test pad": 10}
    assert all(r["reference"].startswith("https://") for r in result if r["candidate_mpn"])
    hold, = [r for r in result if r["status"] == "hold"]
    assert (hold["board"], hold["ref"], hold["value"]) == ("main_pcb", "R8", "100k")
    assert hold["source_mpn"] == "RC0805FR-0710KL"
    assert hold["candidate_mpn"] == "RC0805FR-07100KL"
    with pytest.raises(ValueError, match="duplicate"):
        list(pcb_sourcing.sourcing(raw, catalog * 2))


def test_candidate_totals_exclude_held_and_spare_parts():
    counts = {Path(b.design_ref).name: b.qty for b in load_bom().items() if b.sourcing == "pcb-assembly"}
    rows = read(RECORDS / "sourcing.csv")
    totals = list(pcb_sourcing.candidate_totals(rows, counts))
    assert len(totals) == 24 and sum(t["placements"] for t in totals) == 91
    assert [t | {"placements": str(t["placements"])} for t in totals] == read(RECORDS / "candidate-totals.csv")
    assert all("main_pcb R8 " not in t["references"] for t in totals)
    assert next(t["placements"] for t in totals if t["candidate_mpn"] == "2077601281") == 3
    with pytest.raises(ValueError):
        list(pcb_sourcing.candidate_totals(rows, counts | {"attach_pcb": "AR"}))


def test_unknown_requirements_do_not_inherit_candidates():
    row, = [r for r in read(RECORDS / "components.csv") if r["board"] == "fc_pcb" and r["ref"] == "C10"]
    catalog = read(pcb_sourcing.CATALOG)
    for change in (dict(value="10uF, 25V, 0805"), dict(footprint="other:0805"), dict(ref="R10")):
        entry, = pcb_sourcing.sourcing([row | change], catalog)
        assert not entry["candidate_mpn"] and entry["status"] == "unresolved"


def test_drill_review_distinguishes_diameter_and_population():
    layout, = (REPO_ROOT / "src/pcb/battery_pcb").glob("*.kicad_pcb")
    source = layout.read_text()
    rows = sorted(pcb_sourcing.battery_drills(source), key=lambda r: r["ref"])
    assert [{k: str(v) for k, v in r.items()} for r in rows] == read(RECORDS / "battery-drills.csv")
    assert all(r["nominal_outside_tin"] == 60 and r["ten_per_contact"] for r in rows)
    assert all(r["nominal_grid_match"] and r["max_grid_error_mm"] < 0.00001 for r in rows)
    # Duplicate a hole at another valid grid position. Counts alone would pass.
    duplicate = source.replace("(at -0.000006 -12.2 90)", "(at -0.000006 -9.7 90)")
    assert all(r["ten_per_contact"] and not r["nominal_grid_match"]
               for r in pcb_sourcing.battery_drills(duplicate))
    trial = source.replace("(drill 1.2)", "(drill 1.07)").replace('(pad "P1" thru_hole circle',
                                                                  '(pad "P2" thru_hole circle')
    assert all(not r["nominal_outside_tin"] and not r["ten_per_contact"]
               for r in pcb_sourcing.battery_drills(trial))
    with pytest.raises(ValueError):
        list(pcb_sourcing.battery_drills(source.replace("464379206", "other")))


def test_attachment_contact_coverage():
    contacts = read(RECORDS / "harness-pins.csv")
    for key in ("HAR-0012", "HAR-0013", "HAR-0014"):
        rows = [r for r in contacts if r["id"] == key]
        assert Counter(int(r["contact"]) for r in rows) == Counter(range(1, 13))
        assert all(r["destination_net"] for r in rows)
        switches = [r for r in rows if r["contact"] in ("2", "4")]
        assert all(r["destination_net"] == "12VSW" for r in switches)
        expected = "same label" if key == "HAR-0014" else "label differs"
        assert all(r["destination_review"] == expected for r in switches)


def test_regions_reconcile_multiple_solids_and_reject_missing_evidence(tmp_path):
    parts = {"A": Compound(children=[Pos(x, 0, 0) * Box(1, 1, 1) for x in (-2, 2)]),
             "B": Box(6, 2, 2)}
    output = tmp_path / "scan"
    assert interference.scan(parts, output) == 1
    interference.render(output, "example")
    path = output / "regions.csv"
    pieces = read(path)
    assert [p["left_solid"] for p in pieces] == ["0", "1"]
    assert all(float(p["volume_mm3"]) == 1 for p in pieces)
    path.write_text("\n".join(path.read_text().splitlines()[:-1]))
    with pytest.raises(ValueError, match="inconsistent"):
        interference.render(output, "truncated")


def test_reviewed_pairs_and_nearest_drills():
    folder = RECORDS / "fit-review"
    pairs = read(folder / "pairs.csv")
    interference.attach_regions(pairs, folder / "regions.csv")
    hits = [p for p in pairs if p["overlap"] == "True"]
    assert len(hits) == json.loads((folder / "summary.json").read_text())["overlaps"]
    assert all(row["interface"] != "Other" and row["regions"] for row in hits)
    mount, = [p for p in hits if p["interface"] == "Main board stack"]
    drills = read(folder / "mount-drills.csv")
    assert len(drills) == len(mount["regions"]) == 7
    for drill, piece in zip(drills, mount["regions"]):
        assert drill["region"] == piece["region"] and drill["board_solid"] == piece["right_solid"]
        assert float(drill["distance_mm"]) < 0.001 < float(drill["second_distance_mm"])
    assert Counter(r["nearest_ref"] for r in drills) == {"PS2": 3, "U4": 4}


def test_nearest_drill_keeps_the_runner_up():
    piece = dict(left="2311_main_pcb_mount-1", right="3310_main_pcb-1", region="1", right_solid="5",
                 xmin_mm="0", xmax_mm="2", ymin_mm="1", ymax_mm="3")
    result, = footprint_review.nearby_drills([piece], [(5, 5, "U2", "2"), (1, 2, "U1", "3")])
    assert result == ["1", "5", 1, 2, "U1", "3", 0, 5]
