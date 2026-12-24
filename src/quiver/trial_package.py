"""Bundle reviewed PT3 design trials locally with exchange checks and a file manifest."""

import argparse
import shutil
from hashlib import sha256
from pathlib import Path

from quiver.bom import REPO_ROOT
from quiver.desk import package
from quiver.digital_review import DATA, load, read, require, verify
from quiver.digital_sheets import generate
from quiver.trial_profile import guide


def bundle(bridge, bay, board, out, archive):
    verify()
    for folder in (bay, bridge, board):
        if out.resolve().is_relative_to(folder.resolve()) or any(
            p.is_symlink() for p in folder.rglob("*")
        ):
            raise ValueError("unexpected link or nested output")
    require(
        load(bridge / "bridge.json")["profile"]
        == load(DATA / "bridge.json")["profile"],
        "different GNSS profile",
    )
    require(
        load(bay / "rib.json") == load(DATA / "seven-comparison.json")["rib"],
        "different rib",
    )
    (layout,) = board.glob("*.kicad_pcb")
    require(
        sha256(layout.read_bytes()).hexdigest()
        == load(DATA / "landing.json")["layout_sha256"],
        "different 3310 artwork",
    )
    require(
        sha256(layout.with_suffix(".kicad_sch").read_bytes()).hexdigest()
        == load(DATA.parent / "clearance-study/candidate.json")["schematic_sha256"],
        "different 3310 schematic",
    )
    folder = out / "models"
    folder.mkdir(parents=True)
    records = {r["part"]: r for r in read(bay / "models.csv") if r["model"] == "trial"}
    records["2331"] = load(bridge / "bridge.json")["model"]
    reference = {
        r["part"]: r for r in read(DATA / "seven-models.csv") if r["model"] == "trial"
    }
    reference["2331"] = load(DATA / "bridge.json")["model"]
    for key in ("2312", "2313", "2331"):
        require(
            records[key]["brep_sha256"] == reference[key]["brep_sha256"],
            "geometry changed",
        )
        for ext in ("step", "brep"):
            src = (
                bridge / ("2331." + ext)
                if key == "2331"
                else bay / "models" / (key + "-trial." + ext)
            )
            require(
                sha256(src.read_bytes()).hexdigest() == records[key][ext + "_sha256"],
                "exchange mismatch",
            )
            shutil.copyfile(src, folder / (key + "." + ext))
    generate(bridge, bay, out / "sheets")
    shutil.copytree(
        board,
        out / "main_pcb",
        ignore=shutil.ignore_patterns("*.lck", "*.kicad_prl", "*-backups", "~*"),
    )
    shutil.copytree(DATA, out / "digital")
    for profile in (
        "battery-stiffness",
        "battery-rib-7",
        "gnss-bridge",
        "mass-intervals",
    ):
        shutil.copyfile(
            REPO_ROOT / "profiles" / (profile + ".json"),
            out / "digital" / (profile + ".json"),
        )
    shutil.copyfile(REPO_ROOT / "LICENSE", out / "LICENSE")
    guide(out / "README.md")
    files = sorted(p for p in out.rglob("*") if p.is_file())
    (out / "SHA256SUMS").write_text(
        "".join(
            f"{sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}\n"
            for p in files
        )
    )
    package(out, archive)
    print(len(files), "files verified. HOLD.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("bridge", "bay", "board", "output", "archive"):
        cli.add_argument(key, type=Path)
    opt = cli.parse_args()
    bundle(opt.bridge, opt.bay, opt.board, opt.output, opt.archive)
