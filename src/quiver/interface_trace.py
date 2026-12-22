"""Cross-reference the simplified 3320 contact IDs with the source STEP and assembly records."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from math import dist
from pathlib import Path
import re

from build123d import import_step

from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT, load_bom
from quiver.common import _flatten_solids
from quiver.network_review import read
from quiver.repair import SOURCES
from quiver.variant import BOARD_MODELS, compatibility

RECORDS = REPO_ROOT/"verification"


def labels(part):
    if not part.children:
        return [part.label] * len(part.solids())
    return [label for child in part.children for label in labels(child)]


def battery():
    meta = compatibility()["board_models"]["3320"]
    source = BOARD_MODELS/meta["model"]
    pack = REPO_ROOT/load_bom().by_id()["3410"].design_ref
    if (sha256(source.read_bytes()).hexdigest() != meta["model_sha256"]
            or sha256(pack.read_bytes()).hexdigest() != SOURCES["3410"][1]):
        raise ValueError("review changed battery or board before reusing the contact IDs")
    base = import_step(source)
    raw = _flatten_solids(base).solids()
    selected = {}
    for i, (name, body) in enumerate(zip(labels(base), raw, strict=True)):
        box = body.bounding_box().size
        if box.X * box.Y * box.Z >= 1:
            selected[len(selected)] = i, name
    if len(raw) != 229 or len(selected) != 173:
        raise ValueError("unexpected substrate or filtering")
    code, = re.findall(r"PRODUCT\('(\d+)','Molex_Connector_Adjustment v1'", source.read_text())
    guide = (REPO_ROOT/"docs/Manufacturing/PCB-Assembly-Guides/BC-PCB.md").read_text()
    donor, = re.findall(r"donor identified as `([\d-]+)`", guide)
    rows = []
    for r in read(RECORDS/"seating-review/regions.csv"):
        a, b = r["left"][:4], r["right"][:4]
        if b != "3410" and (a, b) != ("2312", "3320"):
            continue
        def identify(key, number):
            if key == "3320":
                original, name = selected[number]
                if name == "Molex_Connector_Adjustment_v1":
                    name += " ("+code+")"
                return original, name
            if key == "3410":
                # The repair drops collapsed source solid 17.
                return number + int(number >= 17), {17: "case region", 18: "connector region"}[number]
            return number, {"2312":"mount","2313":"cover"}[key]
        ai, al = identify(a, int(r["left_solid"]))
        bi, bl = identify(b, int(r["right_solid"]))
        rows.append(dict(left=a, right=b, region=r["region"], left_source_solid=ai, right_source_solid=bi,
                         left_label=al, right_label=bl, volume_mm3=r["volume_mm3"]))
    if len(rows) != 25:
        raise ValueError("incomplete battery mapping")
    return rows, dict(cad_adjustment=code, guide_donor=donor.replace("-",""),
                      same_identifier=code.lstrip("0")==donor.replace("-","").lstrip("0"),
                      unfiltered=len(raw), filtered=len(selected))


def step12(placements):
    main = {r["Ref"]:r for r in read(placements)}
    result = []
    for ref in ("U13", "U14", "U15", "U16"):
        row = main[ref]
        if row["Val"] != "SMTWEM245STR" or row["Side"] != "top":
            raise ValueError("check switch mounting hardware")
        result.append(dict(group="switch posts", board="3310", site=ref,
                           x_mm=float(row["PosX"]), y_mm=-float(row["PosY"]), opening_mm=None))
    meta = compatibility()["board_models"]["3330"]
    path = REPO_ROOT/load_bom().by_id()["3330"].design_ref/meta["layout"]
    if sha256(path.read_bytes()).hexdigest() != meta["layout_sha256"]:
        raise ValueError("carrier revision changed")
    for block in re.findall(r'^\t\(gr_circle\n.*?^\t\)$', path.read_text(), re.S | re.M):
        if '(layer "Edge.Cuts")' not in block:
            continue
        center, end = [tuple(map(float, c.split())) for c in re.findall(r"\((?:center|end) ([^)]+)\)", block)]
        if abs(dist(center, end)-1.3) < 1e-6:
            result.append(dict(group="controller pattern", board="3330", site="Edge.Cuts",
                               x_mm=center[0], y_mm=center[1], opening_mm=2.6))
    if {(r["x_mm"],r["y_mm"]) for r in result[4:]} != {
            (x,y) for x in (131.25,168.75) for y in (81.25,118.75)} or len(result)!=8:
        raise ValueError("carrier pattern differs")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("placements", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    contacts, evidence = battery()
    opt.output.mkdir(parents=True)
    write_csv(opt.output/"step12.csv", step12(opt.placements))
    write_csv(opt.output/"battery-contacts.csv", contacts)
    (opt.output/"guide-ids.json").write_text(json.dumps(evidence, indent=2)+"\n")
    print(evidence)
    raise SystemExit(int(not evidence["same_identifier"] or bool(contacts)))
