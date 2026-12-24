"""Install the trial substrate in the existing filtered 3320 model and rescan the bay."""

import argparse
import json
import shutil
from hashlib import sha256
from math import isclose
from pathlib import Path

from build123d import Compound, Face, Solid, Wire, import_step
from OCP.BinTools import BinTools

from quiver.battery_bay import DEFAULT, generate
from quiver.battery_edge import META, SOURCE, chamfer
from quiver.board_fit import compare_body, read_solids
from quiver.board_spacing import merge_zones
from quiver.bom import REPO_ROOT
from quiver.common import _flatten_solids, read_binary
from quiver.part_review import single_body
from quiver.stock_assembly import reference, rescan
from quiver.variant import BOARD_MODELS


def wedge(sign, width, depth, z):
    # The outer two sides extend well past the rectangular corner.
    def point(t):
        return (sign * (41.75 - width + t * width), -151.75 + t * depth, z - 1)

    edge = Wire.make_polygon(
        [point(-1), point(2), (sign * 50, -160, z - 1)], close=True
    )
    return Solid.extrude(Face(edge), (0, 0, 4))


def verify_shape(original, trial, width, depth):
    z = original.bounding_box().min.Z
    revised = single_body(original.cut(*(wedge(i, width, depth, z) for i in (-1, 1))))
    check = compare_body(revised, trial)
    removed = original.volume - trial.volume
    if check["status"] != "match" or not isclose(
        removed, width * depth * 1.51, abs_tol=1e-4
    ):
        raise ValueError("the exported substrate differs from the two requested cuts")
    return {"exchange": check, "removed_mm3": round(removed, 7)}


def populated(board, output):
    data = json.loads((board / "board.json").read_text())
    width, depth = data["cut_mm"]
    outline = chamfer(SOURCE.read_bytes(), width, depth)
    layout = board / "battery_pcb" / SOURCE.name
    src = BOARD_MODELS / META["model"]
    if (
        data["source_sha256"] != META["layout_sha256"]
        or sha256(layout.read_bytes()).hexdigest() != data["layout_sha256"]
        or merge_zones(outline, layout.read_text()) != layout.read_text()
        or sha256(src.read_bytes()).hexdigest() != META["model_sha256"]
    ):
        raise ValueError("3320 inputs changed")
    bodies = []
    for name in ("original", "trial"):
        (body,) = read_solids(board / (name + ".step"))
        bodies.append(body.translate(tuple(META["layout_to_step_mm"])))
    original, trial = bodies
    checks = verify_shape(original, trial, width, depth)
    parts = list(_flatten_solids(import_step(src), min_volume=1.0).solids())
    if len(parts) != 173 or compare_body(original, parts[82])["status"] != "match":
        raise ValueError("unexpected populated model")
    parts[82] = trial
    if not BinTools.Write_s(Compound(parts).wrapped, str(output)):
        raise ValueError("failed populated board export")
    restored = read_binary(output).solids()
    if len(restored) != 173 or any(
        not isclose(a.volume, b.volume, abs_tol=1e-6) for a, b in zip(parts, restored)
    ):
        raise ValueError("board export changed components")
    return src, checks


def run(folder, board, out, jobs, recipe_path=DEFAULT, rib_path=None):
    keys = ["2312", "2313"]
    variant, items, steps = reference(folder, keys, jobs)
    sources = {k: REPO_ROOT / items[k]["design_ref"] for k in keys}
    recipe = json.loads(recipe_path.read_text())
    rib = json.loads(rib_path.read_text()) if rib_path else None
    generate({k: steps[src] for k, src in sources.items()}, recipe, out, rib=rib)
    shutil.copyfile(folder / "profile.yaml", out / "profile.yaml")
    for key, src in sources.items():
        steps[src] = out / "models" / (key + "-trial.brep")
    target = out / "models/3320.binbrep"
    src, checks = populated(board, target)
    steps[src] = target
    data = json.loads((board / "board.json").read_text())
    (out / "substrate.json").write_text(json.dumps(checks, indent=2) + "\n")
    print("Substrate checked", checks, flush=True)
    return rescan(
        variant,
        steps,
        out,
        jobs,
        "3320 corner trial",
        {
            "battery_bay": recipe,
            "edge": data,
            "substrate": checks,
            **({"rib": rib} if rib is not None else {}),
        },
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reference", type=Path)
    cli.add_argument("board", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--jobs", type=int, default=4)
    cli.add_argument("--recipe", type=Path, default=DEFAULT)
    cli.add_argument("--rib", type=Path)
    opt = cli.parse_args()
    raise SystemExit(
        run(opt.reference, opt.board, opt.output, opt.jobs, opt.recipe, opt.rib)
    )
