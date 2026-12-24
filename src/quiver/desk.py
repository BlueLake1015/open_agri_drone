"""Build the portable PT3 engineering desk and its offline review folder."""
import argparse
import base64
import gzip
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

import yaml

from quiver.bom import REPO_ROOT
from quiver import fit_budget, offline
from quiver.handover import EVIDENCE, materialize
from quiver.desk_records import DESK, fingerprint, setup
from quiver.desk_cost import samples, unpriced
from quiver.desk_interfaces import parameter_matrix
from quiver.desk_mass import analyze
from quiver.inspection_review import template, write
from quiver.network_review import read
from quiver.review_package import read_run
from quiver.variant import create_sketches, editor, profile_path, resolve


def encoded(path):
    return base64.b64encode(gzip.compress(path.read_bytes(), compresslevel=5, mtime=0)).decode("ascii")


def check_inputs(run, drawings):
    profile, items = read_run(run)
    base = DESK.parent/"clearance-study"
    if profile!="clearance-study" or (run/"profile.yaml").read_bytes() != (profile_path(profile)/"profile.yaml").read_bytes():
        raise ValueError("use the reviewed clearance profile")
    for path in ("mass/instances.csv","interference/regions.csv","interference/summary.json",
                 "mass/distribution.json","printing.json","reliefs.csv"):
        if (run/path).read_bytes() != (base/Path(path).name).read_bytes():
            raise ValueError(f"{path}: reviewed evidence differs")
    if len(list(drawings.glob("*.svg")))!=31 or len(list((drawings/"beam-faces").glob("*.dxf")))!=12:
        raise ValueError("incomplete set of drawings")
    for path in ("bores.csv","beam-circles.csv","assembly-steps.csv"):
        if (drawings/path).read_bytes() != (DESK/path).read_bytes():
            raise ValueError(f"{path}: changed drawing register")
    for row in read(DESK/"assets.csv"):
        if sha256((REPO_ROOT/row["path"]).read_bytes()).hexdigest()!=row["sha256"]:
            raise ValueError("asset inventory changed")
    if not (run/"assembly.html").is_file() or any(p.is_symlink() for p in drawings.rglob("*")):
        raise ValueError("missing viewer or unexpected link")
    for filename, rows in (("pricing.csv", samples(items)),
                           ("configurations.csv", parameter_matrix(json.loads((DESK/"sitl.json").read_text())))):
        if [{k: "" if v is None else str(v) for k,v in row.items()} for row in rows] != read(DESK/filename):
            raise ValueError(f"{filename}: changed price or parameter evidence")
    if analyze(read(DESK/"units.csv")) != json.loads((DESK/"mass-grid.json").read_text()):
        raise ValueError("mass evidence changed")
    if (run/"mass/groups.yaml").read_bytes() != (profile_path(profile)/"mass-groups.yaml").read_bytes():
        raise ValueError("supplier sets changed")
    return items


def make_editor(out):
    with TemporaryDirectory() as work:
        path = Path(work)/"workbench"
        path.mkdir()
        (path/"profile.yaml").write_text("primary_gps: holybro-f9p\n")
        create_sketches(path,["all"])
        editor(resolve(path), destination=out)


def produce(run, drawings, out, *, stock=None):
    for source in (run, drawings):
        if out.resolve().is_relative_to(source.resolve()) or any(p.is_symlink() for p in source.rglob("*")):
            raise ValueError("unexpected link or nested output")
    items = check_inputs(run,drawings)
    out.mkdir(parents=True)
    records = out/"records"
    setup(run,records)
    materialize(run,records)
    studies=offline.audit()
    from quiver.adapter_recipe import recipe_editor
    recipe = REPO_ROOT/"profiles/adapter-recipe.json"
    recipe_editor(recipe,out/"adapter.html")
    shutil.copyfile(recipe,out/"adapter-recipe.json")
    offline.make_records(records,fingerprint(run))
    shutil.copytree(offline.FOLDER,out/"offline")
    shutil.copyfile(DESK.parent/"OFFLINE.md",out/"OFFLINE.md")
    if stock is not None:
        from quiver.feature_stock import KEYS,editor as stock_editor,pattern_digest
        from quiver.clearance import source_digest
        digests={r["part"]:r["pattern_sha256"] for r in offline.load(offline.FOLDER/"stock.json")}
        (out/"stock").mkdir()
        for key in KEYS:
            blank=stock/(key+".brep")
            features=stock/(key+".json")
            spec=json.loads(features.read_text())
            if (blank.is_symlink() or features.is_symlink() or pattern_digest(spec)!=digests[key] or
                    spec["source_sha256"]!=source_digest(key) or spec["stock_sha256"]!=sha256(blank.read_bytes()).hexdigest()):
                raise ValueError(f"{key} stock source changed")
            for source in (blank,features):
                shutil.copyfile(source,out/"stock"/source.name)
        stock_editor(out/"stock",out/"hole-editor.html")
    fit_budget.registers(fit_budget.dimensions(),out/"dimensions")
    shutil.copyfile(EVIDENCE/"supplement.csv",records/"supplement.csv")
    (records/"curve.csv").write_text("condition,range_mpa,cycles_to_failure,source\n")
    (records/"spectrum.csv").write_text("condition,range_mpa,cycles,source\n")
    shutil.copytree(EVIDENCE,out/"handover")
    shutil.copyfile(DESK.parent/"firmware-build/linker.json",out/"handover/linker.json")
    for name in ("reproduce.sh","HANDOVER.md"):
        shutil.copyfile(DESK.parent/name,out/name)
    for name in ("desk_build.py","handover.py","fatigue.py"):
        shutil.copyfile(REPO_ROOT/"src/quiver"/name,out/"handover"/name)
    shutil.copyfile(REPO_ROOT/"bom/fastener-comparisons.csv",out/"handover/fastener-comparisons.csv")
    write(records/"measurements.csv", template(run/"geometry"))
    write(records/"missing-mass.csv",[dict(instance=k,mass_g="",source="") for k in
                                      json.loads((DESK/"mass-grid.json").read_text())["missing"]])
    make_editor(out/"sketches.html")
    shutil.copytree(drawings,out/"drawings")
    shutil.copytree(DESK,out/"desk")
    (out/"evidence").mkdir()
    write(out/"evidence/unpriced.csv",list(unpriced(items,json.loads((run/"printing.json").read_text()))))
    shutil.copytree(DESK.parent/"clearance-study",out/"clearance-study")
    for name in ("CLEARANCE.md","VALIDATION.md","DESK.md"):
        shutil.copyfile(DESK.parent/name,out/name)
    shutil.copyfile(REPO_ROOT/"LICENSE",out/"LICENSE")
    shutil.copyfile(REPO_ROOT/"labs/LICENSE",out/"LABS-LICENSE")
    shutil.copyfile(REPO_ROOT/"src/manufacturing/tube-stock.csv",out/"drawings/tube-stock.csv")
    shutil.copyfile(run/"geometry/circles.csv",out/"drawings/plate-circles.csv")
    shutil.copytree(run,out/"reference")
    for name in ("sourcing.csv","harness-pins.csv","harness-terminals.csv","candidate-totals.csv"):
        shutil.copyfile(DESK.parent/name,out/"evidence"/name)
    for name in ("regions.csv","harnesses.csv","candidates.csv","fasteners.csv","stock.csv","holes.svg","branches.json"):
        shutil.copyfile(DESK.parent/"clearance-study"/name,out/"evidence"/name)
    for name in ("pcb-price-samples.csv","stock-price-samples.csv","desk-suppliers.csv"):
        shutil.copyfile(REPO_ROOT/"bom"/name,out/"evidence"/name)
    data = dict(revision=fingerprint(run), profile=yaml.safe_load((run/"profile.yaml").read_text()),
                massGroups=(run/"mass/groups.yaml").read_text(), sketch=(run/"sketches/2341.json").read_text(),
                bom=list(items.values()),records={p.name:p.read_text() for p in records.iterdir()},
                mass=json.loads((DESK/"mass-grid.json").read_text()), tests=json.loads((DESK/"sitl.json").read_text()),
                tables={p.stem: read(p) for directory in (out/"evidence",out/"desk") for p in directory.glob("*.csv")} | {"plate-circles":read(run/"geometry/circles.csv")},
                drawings={p.stem:encoded(p) for p in sorted(drawings.glob("*.svg"))},
                viewer=encoded(out/"reference/assembly.html"), editor=encoded(out/"sketches.html"),
                padExample=yaml.safe_load((profile_path("surface-example")/"profile.yaml").read_text()),
                fea=[json.loads((DESK/f"{k}.json").read_text()) for k in ("1111","1112","1113")])
    from quiver.trial_profile import attach
    data["digital"] = attach(out)
    data["studies"]=studies
    data["adapter"]=encoded(out/"adapter.html")
    data["trialCases"]=[{k:v for k,v in case.items() if k!="host"}
                        for case in offline.load(offline.FOLDER/"trials.json")["cases"]]
    if stock is not None:
        data["holeEditor"]=encoded(out/"hole-editor.html")
    for folder in (EVIDENCE,records,offline.FOLDER):
        for file in sorted(folder.glob("*.csv")):
            if file.stem not in data["tables"]:
                data["tables"][file.stem]=read(file)
    for key in ("groups","comparison"):
        data[key]=json.loads((EVIDENCE/f"{key}.json").read_text())
    data["drawings"].update({p.stem:encoded(p) for p in sorted((out/"dimensions").glob("*.svg"))})
    html = (REPO_ROOT/"profiles/desk.html.in").read_text()
    raw = json.dumps(data,allow_nan=False,separators=(",",":")).replace("<","\\u003c")
    (out/"index.html").write_text(html.replace("__DESK_DATA__",raw))
    (out/"README.md").write_text("# Quiver PT3 engineering desk\n\nOpen [index.html](index.html) locally. "
        "See [DIGITAL_BATCH.md](DIGITAL_BATCH.md), [OFFLINE.md](OFFLINE.md), [HANDOVER.md](HANDOVER.md) and [DESK.md](DESK.md) for reproduction, limitations and the evidence register. "
        "The 3D assembly uses the fixed clearance study. This package is on hold for manufacturing and operation.\n")
    files = sorted(p for p in out.rglob("*") if p.is_file())
    (out/"SHA256SUMS").write_text("".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}\n"
                                          for p in files))
    print(len(files),"files",out)


def package(out,target):
    from quiver.readiness import check_files
    check_files(out)
    if target.resolve().is_relative_to(out.resolve()):
        raise ValueError("archive must be outside the review folder")
    with ZipFile(target,"x",compression=ZIP_DEFLATED) as z:
        for path in sorted(p for p in out.rglob("*") if p.is_file()):
            z.write(path,path.relative_to(out).as_posix())
    with ZipFile(target) as z:
        if z.testzip() is not None:
            raise ValueError("invalid review package")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("run",type=Path)
    cli.add_argument("drawings",type=Path)
    cli.add_argument("--output",type=Path,required=True)
    cli.add_argument("--zip",type=Path)
    cli.add_argument("--stock",type=Path,help="blank bodies and matching JSON from feature_stock")
    opt=cli.parse_args()
    produce(opt.run,opt.drawings,opt.output,stock=opt.stock)
    if opt.zip:
        package(opt.output,opt.zip)
