"""Measure sensitivity of each partial mass case to an independently added gram."""
import argparse
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import numpy as np

from quiver.assembly import make_assembly
from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT
from quiver.design import use_design
from quiver.interference import instances
from quiver.mass import inertia, shift_tensor
from quiver.placement import centroid
from quiver.review_package import read_run
from quiver.variant import profile_path, resolve


def response(mass, center, point, unit):
    """Exact change for a single gram. Tensor is about the new combined centroid."""
    if (mass <= 0 or np.shape(point) != (3,) or np.shape(center) != (3,)
            or np.shape(unit) != (3, 3) or not np.isfinite([mass, *point, *center, *np.ravel(unit)]).all()):
        raise ValueError("invalid trial mass or geometry")
    offset = np.subtract(point, center)
    return offset/(mass+1), (unit+shift_tensor(mass/(mass+1), offset))*1e-9


def study(placed, data):
    if (len(data["missing"]) + data["included"] != len(placed) or not data["trials"]
            or len(set(data["missing"])) != len(data["missing"])):
        raise ValueError("inconsistent mass scenario")
    for name in data["missing"]:
        solid = placed[name]
        point = np.asarray(centroid(solid))
        unit = inertia(solid, 1, point)
        for t in data["trials"]:
            dc, di = response(t["subtotal_g"], t["centroid_mm"], point, unit)
            yield dict(instance=name, fill=t["fill"], propeller_share=t["propeller_share"],
                       **{f"delta_{axis}_mm": round(x, 10) for axis, x in zip("xyz", dc)},
                       **{f"delta_I{a}{b}_kg_m2": round(di[i,j], 12)
                          for i, a in enumerate("xyz") for j, b in enumerate("xyz") if i <= j})


def placed_study(run):
    name, _ = read_run(run)
    variant = resolve(profile_path(name))
    if (name != "clearance-study" or (run/"profile.yaml").read_bytes() != (variant.directory/"profile.yaml").read_bytes()
            or (run/"mass/groups.yaml").read_bytes() != (variant.directory/"mass-groups.yaml").read_bytes()):
        raise ValueError("expected matching clearance study inputs")
    manifest = json.loads((run/"design.json").read_text())
    steps = dict(variant.design.steps)
    for path, model in manifest["models"].items():
        source = REPO_ROOT/path
        if model["base"] == "review":
            steps[source] = run/model["path"]
        elif sha256(steps[source].read_bytes()).hexdigest() != model["sha256"]:
            raise ValueError("changed reference model")
    with use_design(replace(variant.design, steps=steps)):
        model = make_assembly(primary_gps=variant.gps)
    return instances(model, variant.bom)


def replay(run):
    return list(study(placed_study(run), json.loads((run/"mass/distribution.json").read_text())))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("run", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    if args.output.exists():
        cli.error("choose a new output file")
    write_csv(args.output, replay(args.run))
