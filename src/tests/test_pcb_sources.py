"""Check that each Dev-Kit board has editable sources in this checkout.

These are file consistency tests. Electrical and design rules require KiCad.
"""

import csv
import json
import re
from pathlib import Path

import pytest

from quiver.bom import REPO_ROOT, SPRAY_UNIT_FILES, load_bom


@pytest.fixture(scope="module")
def boards():
    return [item for item in load_bom().items() if item.sourcing == "pcb-assembly"]


def test_board_projects_match_bom(boards):
    expected = {p.parent for p in (REPO_ROOT / "src/pcb").glob("*/*.kicad_pro")}
    assert len(boards) == 4  # PT3 Dev-Kit board types
    assert all(item.design_ref for item in boards)
    aircraft = {REPO_ROOT / item.design_ref for item in boards}
    assert len(aircraft) == len(boards)
    spray = {REPO_ROOT / item.design_ref for item in load_bom(files=SPRAY_UNIT_FILES).items()
             if item.sourcing == "pcb-assembly"}
    # Every KiCad project belongs to one of the two parts lists, and none is missing.
    assert spray - aircraft == {REPO_ROOT / "src/pcb/spray_pcb"}
    assert aircraft | spray == expected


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
    with (REPO_ROOT / "verification/baselines/recovered.csv").open(newline="") as stream:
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


def test_battery_switch_courtyards():
    folder = REPO_ROOT / "src/pcb/battery_pcb"
    project, = folder.glob("*.kicad_pcb")
    module, = (folder / "recovered/EasyEDA_Lib.pretty").glob("POWERPAK*.kicad_mod")
    placed = re.findall(r'^\t\(footprint "EasyEDA_Lib:POWERPAK-.*?^\t\)$',
                        project.read_text(), re.M | re.S)
    assert sorted(re.search(r'\(property "Reference" "(\w+)"', p)[1] for p in placed) == ["Q1", "Q9"]
    for side, fp in [("F", module.read_text()), *(("B", p) for p in placed)]:
        rect, = re.findall(r'\(fp_rect\n.*?\(layer "([^"]+)"\)', fp, re.S)
        assert rect == f"{side}.CrtYd"
        assert "(start -2.9 -3.75)" in fp and "(end 2.9 3.75)" in fp


@pytest.mark.parametrize("board,count", [("main_pcb", 13), ("battery_pcb", 3)])
def test_phoenix_hole_layer_sets_and_positions(board, count):
    # FootprintSave can silently expand the original front/back layer mask.
    folder = REPO_ROOT / "src/pcb" / board
    layout, = folder.glob("*.kicad_pcb")
    placed = re.findall(r'^\t\(footprint "Samacsys:17787.*?^\t\)$', layout.read_text(), re.M | re.S)
    assert len(placed) == count
    for name, contacts in [("1778719", 4), ("1778735", 6)]:
        module = folder / f"recovered/Samacsys.pretty/{name}.kicad_mod"
        span = 2.5 * (contacts - 1)
        for fp in [module.read_text(), *(s for s in placed if f"Samacsys:{name}" in s)]:
            holes = re.findall(r'\(pad "" np_thru_hole circle\s+\(at ([-.\d]+) [^)]*\)\s+'
                               r'\(size 1 1\)\s+\(drill 1\)\s+\(layers "F&B.Cu" "\*.Mask"\)', fp)
            assert sorted(map(float, holes)) == pytest.approx([-(span + 2.8)/2, (span + 2.8)/2])
            xs = sorted(map(float, re.findall(r'\(pad "\d+" smd rect\s+\(at ([-.\d]+) ', fp)))
            assert xs == pytest.approx([2.5 * i - span/2 for i in range(contacts)])


def test_c19_native_library_matches_cache():
    folder = REPO_ROOT / "src/pcb/main_pcb"
    name = "EEFCX1E220R"
    lib = (folder / "EasyEDA_Lib/EasyEDA_Lib.kicad_sym").read_text()
    sch = (folder / "Power_control.kicad_sch").read_text()
    symbol = re.search(r'^\t\(symbol "' + name + r'".*?^\t\)$', lib, re.S | re.M)[0]
    embedded = re.search(r'^\t\t\(symbol "EasyEDA_Lib:' + name + r'".*?^\t\t\)$', sch, re.S | re.M)[0]
    assert "\n".join(line[1:] for line in embedded.splitlines()).replace("EasyEDA_Lib:" + name, name) == symbol
