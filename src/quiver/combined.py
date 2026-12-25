"""Rebuild a combined F9P trial from independent recipes and checked 3320 artwork."""

import argparse
import csv
import json
import shutil
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

from build123d import Compound, export_brep, import_brep

from quiver import (
    adapter_recipe,
    assembly_view,
    battery_bay,
    gnss_bridge,
    main_install,
    sensor_frame,
)
from quiver.assembly import export_model, make_assembly
from quiver.battery_edge_fit import populated
from quiver.bom import REPO_ROOT
from quiver.design import use_design
from quiver.interference import instances
from quiver.mass import estimate
from quiver.part_review import single_body
from quiver.stock_assembly import reference, scan_placed

DEFAULT = REPO_ROOT / "profiles/combined.json"


def recipes(profile):
    config = json.loads(profile.read_text())
    names = ("adapter", "bay", "rib", "bridge", "sensor")
    if set(config) != set(names) | {"board_cut_mm"}:
        raise ValueError("unexpected combined configuration")
    paths = {}
    for name in names:
        filename = config[name]
        if Path(filename).name != filename or not filename.endswith(".json"):
            raise ValueError("use adjacent JSON files")
        paths[name] = profile.with_name(filename)
    return config, paths


def build(folder, board, layout, placements, diode, out, jobs, profile=DEFAULT):
    config, paths = recipes(profile)
    data = {name: json.loads(path.read_text()) for name, path in paths.items()}
    edge = json.loads((board / "board.json").read_text())
    if edge["cut_mm"] != config["board_cut_mm"]:
        raise ValueError("3320 cut differs from configuration")
    keys = ["2311", "2312", "2313", "2331", "2321"]
    variant, items, steps = reference(folder, keys, jobs)
    sources = {k: REPO_ROOT / items[k]["design_ref"] for k in keys}
    spec = data["adapter"]
    if spec["source_sha256"] != sha256(sources["2311"].read_bytes()).hexdigest():
        raise ValueError("adapter revision mismatch")
    bay = battery_bay.validate(data["bay"])
    battery_bay.generate(
        {k: steps[sources[k]] for k in ("2312", "2313")}, bay, out, rib=data["rib"]
    )
    models = out / "models"
    for k in ("2312", "2313"):
        steps[sources[k]] = models / (k + "-trial.brep")
    adapter = adapter_recipe.generate(paths["adapter"], out / "adapter")
    installed = list(import_brep(steps[sources["2311"]]).solids())
    (index,) = [
        i
        for i, s in enumerate(installed)
        if abs(s.volume - spec["source_volume_mm3"]) < 1
    ]
    installed[index] = single_body(import_brep(out / "adapter/2311.brep"))
    target = models / "2311-installed.brep"
    if (
        len(installed) != 34
        or not export_brep(Compound(installed), target)
        or not import_brep(target).is_valid
    ):
        raise ValueError("adapter installation failed")
    steps[sources["2311"]] = target
    bridge = battery_bay.export(gnss_bridge.model(data["bridge"]), models / "2331")
    steps[sources["2331"]] = models / "2331.brep"
    sensor = battery_bay.export(sensor_frame.model(data["sensor"]), models / "2321")
    steps[sources["2321"]] = models / "2321.brep"
    src, checks = populated(board, models / "3320.binbrep")
    steps[src] = models / "3320.binbrep"
    sources["3320"] = src
    shutil.copyfile(folder / "profile.yaml", out / "profile.yaml")
    inputs = out / "inputs"
    inputs.mkdir()
    for path in [profile, *paths.values()]:
        shutil.copyfile(path, inputs / path.name)
    with use_design(replace(variant.design, steps=steps)):
        original = make_assembly(primary_gps=variant.gps)
    placed = instances(original, variant.bom)
    name = "3310_main_pcb-1"
    placed[name], main = main_install.install(placed[name], layout, placements, diode)
    if not export_brep(placed[name], models / "3310-placed.brep"):
        raise ValueError("main assembly export failed")
    sources["3310"] = layout
    steps[layout] = models / "3310-placed.brep"
    fields = list(next(iter(items.values())))
    with (out / "bom.csv").open("x", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for key, row in items.items():
            if key in sources:
                row = dict(
                    row,
                    design_ref=str(steps[sources[key]].relative_to(out)),
                    name=row["name"] + " (trial)",
                    notes="HOLD. Trial geometry. Requote and review.",
                )
                row.update(unit_cost_usd="", order_cost_usd="")
            writer.writerow(row)
    evidence = {
        "sensor": sensor,
        "main": main,
        "profile": config,
        "adapter": adapter,
        "bridge": bridge,
        "substrate": checks,
        "layout": edge["layout_sha256"],
        "inputs": data,
    }
    print("Combined installation ready", flush=True)
    status = scan_placed(placed, out, jobs, "Combined F9P trial", evidence)
    estimate(placed, variant, out / "mass")
    model = Compound(children=list(placed.values()), label="PT3 combined trial HOLD")
    export_model(model, out / "assembly.step")
    assembly_view.render(
        out, {k: assembly_view.mesh(v) for k, v in placed.items()}, out / "profile.yaml"
    )
    return status


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reference", type=Path)
    cli.add_argument("board", type=Path)
    cli.add_argument("layout", type=Path)
    cli.add_argument("placements", type=Path)
    cli.add_argument("diode", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--profile", type=Path, default=DEFAULT)
    cli.add_argument("--jobs", type=int, default=4)
    args = cli.parse_args()
    raise SystemExit(
        build(
            args.reference,
            args.board,
            args.layout,
            args.placements,
            args.diode,
            args.output,
            args.jobs,
            args.profile,
        )
    )
