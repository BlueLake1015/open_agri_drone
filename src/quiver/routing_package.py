"""Bundle two editable board trials and the read-only local comparison."""

import argparse
import json
import shutil
import zipfile
from pathlib import Path

from quiver.battery_edge import SOURCE
from quiver.board_review import count_findings
from quiver.combined_package import digest, sha256_stream
from quiver.combined_review import load, require
from quiver.network_review import read
from quiver.routing_review import DATA, PROFILE, ROOT, VARIANTS, measured, verify


def viewer(boards, output):
    data = {name: read(DATA / (name + ".csv")) for name in ("corners", "signals")}
    data["holes"] = read(DATA / "openings.csv")
    data["prev"] = read(ROOT / "installed/returns.csv")
    data["transitions"] = read(DATA / "inset/vias.csv")
    data["recipe"] = load(PROFILE)
    data["contacts"] = [
        r for r in read(DATA / "contacts.csv") if r["pitch_mm"] == "0.0625"
    ]
    for key in VARIANTS:
        data[key] = {
            "power": load(DATA / key / "power.json"),
            "display": load(boards / key / "display.json"),
        }
    html = PROFILE.with_name("routing.html.in").read_text()
    output.write_text(
        html.replace(
            "__DATA__", json.dumps(data, allow_nan=False).replace("<", "\\u003c")
        )
    )


def bundle(boards, fit, out):
    verify()
    out.mkdir(parents=True)
    require(load(boards / "recipe.json") == load(PROFILE), "changed trial recipe")
    for key in VARIANTS:
        folder = boards / key
        layout = folder / "battery_pcb" / SOURCE.name
        require(layout.read_text() == measured(key), "unexpected layout")
        for suffix in (".kicad_pro", ".kicad_sch"):
            require(
                digest(layout.with_suffix(suffix))
                == digest(SOURCE.with_suffix(suffix)),
                "project changed",
            )
        for check in ("erc", "drc"):
            require(
                not count_findings(load(folder / (check + ".json")), check),
                "new KiCad issues",
            )
        for item in ("power.json", "ground.csv", "zones.csv", "vias.csv", "board.json"):
            require(
                digest(folder / item) == digest(DATA / key / item),
                "revision of " + item,
            )
        require(
            digest(folder / "openings.csv") == digest(DATA / "openings.csv"),
            "drill changes",
        )
        require(
            digest(folder / "display.json") == load(DATA / "display-sha256.json")[key],
            "viewer artwork differs",
        )
        shutil.copytree(folder, out / key)
    for name in ("corners.csv", "external.csv", "geometry.json"):
        require(digest(fit / name) == digest(DATA / name), "geometry changed")
    shutil.copytree(fit, out / "fit")
    shutil.copytree(DATA, out / "routing")
    shutil.copyfile(PROFILE, out / PROFILE.name)
    shutil.copyfile(ROOT / "ROUTING.md", out / "README.md")
    shutil.copyfile(ROOT.parent / "LICENSE", out / "LICENSE")
    viewer(boards, out / "index.html")
    files = {
        str(f.relative_to(out)): digest(f)
        for f in sorted(out.rglob("*"))
        if f.is_file()
    }
    manifest = out / "SHA256SUMS"
    manifest.write_text("".join(f"{h}  {p}\n" for p, h in files.items()))
    archive = out.with_suffix(".zip")
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for path in [*files, manifest.name]:
            z.write(out / path, path)
    with zipfile.ZipFile(archive) as z:
        for path, h in files.items():
            with z.open(path) as f:
                require(sha256_stream(f) == h, "archive differs")
    print("Verified", len(files), "files", archive)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("boards", "fit", "out"):
        cli.add_argument(key, type=Path)
    bundle(**vars(cli.parse_args()))
