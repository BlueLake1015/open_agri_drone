"""Check that each Dev-Kit board has editable sources in this checkout.

These are file consistency tests. Electrical and design rules require KiCad.
"""

import csv
import json
import re
from pathlib import Path

import pytest

from quiver.bom import REPO_ROOT, load_bom


@pytest.fixture(scope="module")
def boards():
    return [item for item in load_bom().items() if item.sourcing == "pcb-assembly"]


def test_board_projects_match_bom(boards):
    expected = {p.parent for p in (REPO_ROOT / "src/pcb").glob("*/*.kicad_pro")}
    assert len(boards) == 4  # PT3 Dev-Kit board types
    assert all(item.design_ref for item in boards)
    assert len(expected) == len(boards)
    assert {REPO_ROOT / item.design_ref for item in boards} == expected


def check_sheets(root: Path):
    pending = [root]
    visited = set()
    while pending:
        path = pending.pop()
        if path in visited:
            continue
        visited.add(path)
        text = path.read_text(encoding="utf-8")
        assert text.lstrip().startswith("(kicad_sch"), path
        for name in re.findall(r'\(property\s+"Sheetfile"\s+"([^"]+)"', text, re.I):
            pending.append((path.parent / name).resolve())


def test_editable_kicad_files(boards):
    for item in boards:
        project, = (REPO_ROOT / item.design_ref).glob("*.kicad_pro")
        assert "board" in json.loads(project.read_text(encoding="utf-8")), project
        layout = project.with_suffix(".kicad_pcb")
        with layout.open(encoding="utf-8") as stream:
            assert stream.read(80).lstrip().startswith("(kicad_pcb"), layout
        check_sheets(project.with_suffix(".kicad_sch"))


def test_board_parts_lists(boards):
    for item in boards:
        path = REPO_ROOT / item.production_bom
        assert path.is_relative_to(REPO_ROOT / item.design_ref), path
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            assert {"Designator", "Footprint", "Quantity"} <= set(reader.fieldnames or ()), path
            assert next(reader, None), f"Empty board parts list: {path}"


def test_production_lists_agree(boards):
    # These are copper features absent from the position files in this revision.
    no_placement = {
        "3310": {f"TP{i}" for i in range(1, 5)},
        "3320": {f"TP{i}" for i in range(1, 7)},
        "3330": set(),
        "3331": {f"U{i}" for i in range(11, 21)},
    }
    jumpers = {"3310": {"JP1", "JP2", "JP5"}, "3320": {"JP3", "JP4", "JP7"},
               "3330": {"JP1"}, "3331": set()}
    for item in boards:
        path = REPO_ROOT / item.production_bom
        refs = set()
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                group = [s.strip() for s in row["Designator"].split(",")]
                assert len(set(group)) == len(group) == int(row["Quantity"]), row
                assert all(group) and refs.isdisjoint(group), row
                refs.update(group)
        with path.with_name("positions.csv").open(encoding="utf-8-sig", newline="") as stream:
            positions = [row["Designator"] for row in csv.DictReader(stream)]
        assert len(set(positions)) == len(positions)
        assert set(positions) == refs - no_placement[item.id]
        designators = path.with_name("designators.csv").read_text(encoding="utf-8-sig").splitlines()
        assert sorted(designators) == sorted(ref + ":1" for ref in refs | jumpers[item.id])


def test_recovered_libraries(boards):
    with (REPO_ROOT / "verification/recovered.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert {row["board"] for row in rows} == {Path(b.design_ref).name for b in boards}
    files = set()
    for row in rows:
        directory = REPO_ROOT / "src/pcb" / row["board"]
        lib, name = row["library"], row["name"]
        if row["kind"] == "symbol":
            path = directory / "recovered" / f"{lib}.kicad_sym"
            assert f'(symbol "{name}"' in path.read_text()
            assert f'(symbol "{lib}:{name}"' in (directory / row["source"]).read_text()
        else:
            assert row["kind"] == "footprint"
            path = directory / "recovered" / f"{lib}.pretty" / f"{name}.kicad_mod"
            text = path.read_text()
            assert text.startswith(f'(footprint "{name}"')
            assert "(net " not in text and '(property "Reference" "REF**"' in text
        files.add(path)
    assert files == {p for p in (REPO_ROOT / "src/pcb").glob("*/recovered/**/*.kicad_*")}
    for board in boards:
        directory = REPO_ROOT / board.design_ref
        for table in ("fp-lib-table", "sym-lib-table"):
            text = (directory / table).read_text()
            for uri in re.findall(r'\(uri "\$\{KIPRJMOD\}/([^"]+)"\)', text):
                assert (directory / uri).exists()


def test_contact_symbols_use_passive_pins():
    board = REPO_ROOT / "src/pcb/attach_pcb"
    schematic = (board / "QuiverAttachPCB.kicad_sch").read_text()
    libraries = list((board / "recovered").glob("*.kicad_sym"))
    assert len(libraries) == 2
    for data in [schematic, "".join(path.read_text() for path in libraries)]:
        assert "(pin unspecified " not in data
        assert data.count("(pin passive line") == 25
