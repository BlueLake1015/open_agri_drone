"""Inventory local license evidence for the design, build environments and pinned firmware checkout."""
import argparse
from hashlib import sha256
from importlib.metadata import distributions
import json
from pathlib import Path
import re

from quiver.bom import REPO_ROOT
from quiver.board_fit import write_csv
from quiver.firmware_source import RECORDS, SOURCE, verify, git

HEADER = {"CrashCatcher":"Core/src/CrashCatcher.c", "CppUTest":"src/CppUTest/CommandLineArguments.cpp",
          "avr-can-lib":"can.h"}


def normalize(name):
    return re.sub("[-_.]+","-",name.lower())


def label(metadata):
    expr = metadata.get("License-Expression")
    classifiers = [v.split(" :: ")[-1] for v in metadata.get_all("Classifier", [])
                   if v.startswith("License :: ") and v != "License :: OSI Approved"]
    value = metadata.get("License","").strip()
    if expr:
        return expr
    if classifiers:
        return " | ".join(sorted(set(classifiers)))
    if value and value != "UNKNOWN":
        return value.splitlines()[0][:130]
    return "NOASSERTION"


def python_evidence(group, lock, paths):
    ds = list(distributions(path=paths)) if paths else list(distributions())
    for line in lock:
        if not line or line.lstrip().startswith("#"):
            continue
        name,version = line.strip().split("==")
        found = [d for d in ds if normalize(d.name) == normalize(name) and d.version == version]
        if len(found) != 1:
            raise ValueError(f"{group} {line}: need one matching distribution or wheel")
        dist, = found
        files = [p for p in (dist.files or []) if (".dist-info/" in str(p) or str(p)=="cadquery_ocp/LICENSE") and
                 re.match(r"^(?:LICENSE|LICENCE|COPYING|NOTICE|COPYRIGHT)(?:$|[.-])", p.name, re.I)]
        texts = sorted((p.name,sha256(p.read_binary()).hexdigest()) for p in files)
        declared = label(dist.metadata)
        if name=="gmsh" and not texts:
            local = Path(paths[0])/"share/doc/gmsh/LICENSE.txt"
            if local.is_file():
                texts = [("share/doc/gmsh/LICENSE.txt",sha256(local.read_bytes()).hexdigest())]
        if name in ("empy","pyserial") and group=="Waf":
            filename, marker, declared = {
                "empy":("em.py", "__license__ = 'LGPL'", "LGPL (module header, version unspecified)"),
                "pyserial":("serial/__init__.py", "SPDX-License-Identifier:    BSD-3-Clause", "BSD-3-Clause (module header)")
            }[name]
            content = (Path(paths[0])/filename).read_bytes()
            if marker.encode() not in content:
                raise ValueError(f"{name}: module header changed")
            texts.append((filename, sha256(content).hexdigest()))
        if name in ("ocpsvg","cadquery-ocp") and declared=="NOASSERTION":
            documents = [p for p in files if b"Apache License" in p.read_binary()[:120]
                         and b"Version 2.0" in p.read_binary()[:160]]
            if documents:
                declared = "Apache-2.0 (distribution license file)"
        yield dict(environment=group,name=name,version=version,declared=declared,
                   evidence=" | ".join(n+":"+h for n,h in texts) or "metadata only",
                   metadata_sha256=sha256(dist.read_text("METADATA").encode()).hexdigest())


def firmware_evidence():
    firmware = json.loads((RECORDS/"firmware.json").read_text())
    lock = json.loads((RECORDS/"firmware-source.json").read_text())
    verify(SOURCE,firmware,lock)
    projects = {"":firmware["reported_revision"]} | lock["submodules"] | lock["nested"]
    for folder,rev in projects.items():
        path = SOURCE/folder
        candidates = sorted(p for p in path.iterdir() if p.is_file() and p.suffix.lower() != ".pdf"
                            and re.match("^(copying|licen[cs]e)([.]|$)",p.name,re.I))
        document = candidates[0] if candidates else path/HEADER[path.name]
        raw = document.read_bytes()
        line = " ".join(raw.decode(errors="replace").split())[:100]
        yield dict(component=folder or "ArduPilot",revision=rev,document=document.relative_to(path).as_posix(),
                   scope="top-level document" if candidates else "sample file header only", first_line_excerpt=line,
                   sha256=sha256(raw).hexdigest())


def assets():
    tracked = git(REPO_ROOT,"ls-files","-z","src","docs/Operations/firmware","labs","LICENSE")
    for filename in tracked.strip("\0").split("\0"):
        p = REPO_ROOT/filename
        if not p.is_file():
            raise ValueError(f"missing tracked source {filename}")
        if p.name == "LICENSE":
            group = "license text"
        elif "/vendor/" in filename or p.suffix.lower() in (".step",".stp"):
            group = "CAD source"
        elif "/recovered/" in filename or p.suffix in (".elibz",".kicad_sym",".kicad_mod"):
            group = "library or cached geometry"
        elif filename.startswith("docs/Operations/firmware/"):
            group = "firmware archive"
        elif p.suffix == ".zip":
            group = "fabrication archive"
        else:
            continue
        yield dict(path=filename,scope=group,sha256=sha256(p.read_bytes()).hexdigest(),
                   review="preserve text" if group=="license text" else "check origin, terms and redistribution")


def run(folder, waf_site, fea_site, wheel):
    folder.mkdir(parents=True)
    cad = (REPO_ROOT/"src/constraints.txt").read_text().splitlines()
    waf = (RECORDS/"firmware-build/requirements.txt").read_text().splitlines()
    packages = list(python_evidence("CAD and dev", [l for l in cad if not l.startswith("appnope==")], None))
    packages.extend(python_evidence("platform-only wheel", [l for l in cad if l.startswith("appnope==")], [str(wheel)]))
    packages.extend(python_evidence("FEA extension", ["gmsh==4.13.1","scikit-fem==11.0.0"], [str(fea_site)]))
    packages.extend(python_evidence("Waf",waf,[str(waf_site)]))
    write_csv(folder/"packages.csv",packages)
    write_csv(folder/"firmware-sources.csv",list(firmware_evidence()))
    write_csv(folder/"assets.csv",list(assets()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("output","waf-site","fea-site","wheel"):
        cli.add_argument("--"+key,type=Path,required=True)
    opt = cli.parse_args()
    run(opt.output,opt.waf_site,opt.fea_site,opt.wheel)
