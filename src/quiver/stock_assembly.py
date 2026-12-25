"""Rescan edited print patterns in the F9P clearance assembly without modifying the source dataset."""

import argparse
import json
import shutil
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

from build123d import Compound, export_brep, import_brep

from quiver.assembly import make_assembly
from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT
from quiver.clearance import relief
from quiver.design import use_design
from quiver.desk_build import compare
from quiver.feature_stock import KEYS, check_cylinders, parse, rebuild
from quiver.interference import instances, render, scan
from quiver.part_review import single_body
from quiver.review_package import read_run
from quiver.seating import verify
from quiver.variant import profile_path, resolve

ACTIVE = set(KEYS) - {"2333"}


def reference(run, keys, jobs):
    profile, items = read_run(run)
    variant = resolve(profile_path("clearance-study"))
    if (
        profile != "clearance-study"
        or (run / "profile.yaml").read_bytes()
        != (variant.directory / "profile.yaml").read_bytes()
        or not keys
        or len(set(keys)) != len(keys)
        or set(keys) - ACTIVE
        or jobs < 1
    ):
        raise ValueError("use the reviewed F9P reference and unique active stock IDs")
    manifest = json.loads((run / "design.json").read_text())
    steps = dict(variant.design.steps)
    for path, model in manifest["models"].items():
        source = REPO_ROOT / path
        if model["base"] == "review":
            steps[source] = run / model["path"]
        elif sha256(steps[source].read_bytes()).hexdigest() != model["sha256"]:
            raise ValueError("changed reference")
    return variant, items, steps


def assemble(run, stock, out, keys, jobs):
    variant, items, steps = reference(run, keys, jobs)
    out.mkdir(parents=True)
    (out / "models").mkdir()
    shutil.copyfile(run / "profile.yaml", out / "profile.yaml")
    records = []
    for key in keys:
        src = REPO_ROOT / items[key]["design_ref"]
        specpath = stock / (key + ".json")
        spec = json.loads(specpath.read_text())
        if spec["source_sha256"] != sha256(src.read_bytes()).hexdigest():
            raise ValueError(f"{key} source changed")
        row = rebuild(key, stock, out / "models")
        body = single_body(import_brep(out / "models" / (key + ".brep")))
        if key in ("2312", "2313"):
            body, cuts = relief(body, variant.clearance[key])
            write_csv(out / (key + "-cuts.csv"), cuts)
            check_cylinders(body, [parse(r) for r in spec["bores"].values()])
        elif key == "2311":
            # Use the same hardware as the reference trial, including its five head proxies.
            hardware = list(import_brep(steps[src]).solids())
            (original,) = [
                i
                for i, s in enumerate(hardware)
                if abs(s.volume - spec["source_volume_mm3"]) < 1
            ]
            if len(hardware) != 34:
                raise ValueError("unexpected mounting hardware")
            hardware[original] = body
            body = Compound(hardware)
        path = out / "models" / (key + "-installed.brep")
        if not export_brep(body, path) or not import_brep(path).is_valid:
            raise ValueError(f"{key} failed export")
        steps[src] = path
        shutil.copyfile(specpath, out / "models" / specpath.name)
        records.append(
            dict(
                **row,
                inputs=sha256(specpath.read_bytes()).hexdigest(),
                installed=sha256(path.read_bytes()).hexdigest(),
            )
        )
        print("Prepared", key, flush=True)
    write_csv(out / "models.csv", records)
    return rescan(
        variant, steps, out, jobs, "independent hole patterns", {"stock": records}
    )


def rescan(variant, steps, out, jobs, title, evidence):
    with use_design(replace(variant.design, steps=steps)):
        model = make_assembly(primary_gps=variant.gps)
    placed = instances(model, variant.bom)
    return scan_placed(placed, out, jobs, title, evidence)


def scan_placed(placed, out, jobs, title, evidence):
    write_csv(out / "seating.csv", verify(placed))
    code = scan(placed, out / "interference", jobs=jobs)
    render(out / "interference", title)
    report = compare(out)
    report.update(evidence)
    (out / "comparison.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )
    return code


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reference", type=Path)
    cli.add_argument("stock", type=Path)
    cli.add_argument(
        "--parts", nargs="+", choices=sorted(ACTIVE), default=sorted(ACTIVE)
    )
    cli.add_argument("--jobs", type=int, default=4)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    raise SystemExit(
        assemble(opt.reference, opt.stock, opt.output, opt.parts, opt.jobs)
    )
