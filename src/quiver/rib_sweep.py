"""Rebuild cross-rib candidates and compare them on a common quadratic fixture."""

import argparse
import json
from hashlib import sha256
from itertools import product
from pathlib import Path

import numpy as np
from build123d import export_brep, import_brep

from quiver.bay_comparison import DATA
from quiver.bay_elements import reduce_print
from quiver.bay_refinement import LEVELS, fixture
from quiver.bay_rib import add_rib, blank, nearest
from quiver.bom import REPO_ROOT
from quiver.common import read_binary
from quiver.equipment.pcb.assembly import _BC_PCB_DZ
from quiver.part_review import single_body
from quiver.structural_parts import tetra


def recipes():
    ref = json.loads((REPO_ROOT / "profiles/battery-rib.json").read_text())
    yield ref
    for back, center, outer in product((-138, -137, -136), (-16, -15), (-14, -13.6)):
        yield dict(ref, back_y_mm=back, center_top_z_mm=center, outer_top_z_mm=outer)


def run(assembly, pack, index, level, target):
    data = json.loads((DATA / "matrices.json").read_text())
    (cover,) = [
        p
        for p in data["parts"]
        if (p["version"], p["part"], p["level"], p["order"])
        == ("reinforced", "2313", level, 2)
    ]
    settings = cover["settings"]["print"]
    root = assembly / "models"
    for part in ("2312", "2313"):
        (expected,) = [
            r["sha256"]
            for r in data["parts"]
            if (r["version"], r["part"], r["level"], r["order"])
            == ("reinforced", part, level, 2)
        ]
        if sha256((root / (part + "-trial.brep")).read_bytes()).hexdigest() != expected:
            raise ValueError(f"{part} does not match the stored quadratic comparison")
    base = single_body(import_brep(root / "2312-trial.brep"))
    recipe = list(recipes())[index]
    rib = blank(recipe)
    body = add_rib(base, recipe)
    gaps = {}
    for key, part, n in (
        ("pcb", read_binary(root / "3320.binbrep").translate((0, 0, _BC_PCB_DZ)), 173),
        ("cover", import_brep(root / "2313-trial.brep"), 1),
        ("pack", read_binary(pack), 21),
    ):
        if len(part.solids()) != n:
            raise ValueError("unexpected solid count")
        gaps[key] = nearest(rib, part.solids())["gap_mm"]
    target.mkdir(parents=True)
    path = target / "mount.brep"
    if not export_brep(body, path):
        raise ValueError("could not write candidate")
    mesh = tetra(path, *LEVELS[level][:2])
    mount = reduce_print("2312", body, mesh, 2, settings["young_mpa"], settings["nu"])
    mount.update({k: cover[k] for k in ("settings", "version", "level")})
    foundation = data["frame"]["response"]["1"]["compliance_mm_n"]
    row = dict(
        candidate=index,
        level=level,
        added_g=(body.volume - base.volume) * settings["density_kg_m3"] * 1e-6,
        **{k + "_gap_mm": v for k, v in gaps.items()},
        elements=mount["elements"],
        residual_n=mount["residual_n"],
    )
    for mode in ("rim", "wall"):
        for result in fixture(mount, cover, mode, 1, np.array(foundation)):
            row[mode + "_" + result["load"] + "_mm_n"] = result["total_mm_per_n"]
    (target / "rib.json").write_text(json.dumps(recipe, indent=2) + "\n")
    (target / "result.json").write_text(
        json.dumps(row, indent=2, allow_nan=False) + "\n"
    )
    print(row)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("assembly", type=Path)
    cli.add_argument("pack", type=Path)
    cli.add_argument("index", type=int, choices=range(13))
    cli.add_argument("level", choices=("coarse", "medium", "fine"))
    cli.add_argument("output", type=Path)
    opt = cli.parse_args()
    run(opt.assembly, opt.pack, opt.index, opt.level, opt.output)
