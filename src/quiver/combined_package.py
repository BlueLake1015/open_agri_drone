"""Bundle the reviewed combined candidate with the exact source recipes and evidence."""

import argparse
import json
import shutil
import zipfile
from hashlib import sha256
from math import isclose
from pathlib import Path

from quiver.board_fit import write_csv
from quiver.board_review import count_findings
from quiver.bom import REPO_ROOT
from quiver.combined_review import DATA, ROOT, load, require, verify
from quiver.desk_cost import quotes
from quiver.network_review import read


def digest(path):
    with path.open("rb") as stream:
        return sha256_stream(stream)


def sha256_stream(stream):
    h = sha256()
    for block in iter(lambda: stream.read(1 << 20), b""):
        h.update(block)
    return h.hexdigest()


def viewer(folder, output):
    html = (folder / "assembly.html").read_text()
    panel = (REPO_ROOT / "profiles/combined-panel.html.in").read_text()
    script = (REPO_ROOT / "profiles/combined-script.js.in").read_text()
    rows = {
        key: read(DATA / (key + ".csv"))
        for key in ("contacts", "margins", "cables", "charge", "endpoints")
    }
    for name in ("plugs", "battery", "returns", "pockets", "cap"):
        rows[name] = read(ROOT / "installed" / (name + ".csv"))
    rows["paths"] = [
        dict(row, depth_mm=str(depth))
        for depth in (3, 5, 7)
        for row in read(ROOT / "installed" / f"depth-{depth}" / "paths.csv")
    ]
    script = script.replace(
        "__TRIAL_RESULTS__", json.dumps(rows, allow_nan=False).replace("<", "\\u003c")
    )
    html = html.replace(
        ' $("state").textContent=shown.length',
        ' window.renderProbe?.();\n $("state").textContent=shown.length',
    )
    html = html.replace("<aside>", "<aside>" + panel).replace(
        "</script></body>", "\n" + script + "\n</script></body>"
    )
    html = html.replace("DESIGN REVIEW", "HOLD · REVIEW ONLY").replace(
        '$("profile").textContent=profileName;',
        '$("profile").textContent="Combined trial";',
    )
    html = html.replace("Download profile", "Download base mass overrides").replace(
        "Save as profile.yaml alongside the original sketches and local files. Rebuild to validate the overrides and recompute inertia.",
        "This exports the base profile only. The combined build also needs the separate input recipes and board trials.",
    )
    require(
        'id="study"' in html and "Ambiguous trial" in html, "viewer template changed"
    )
    output.write_text(html)


def procurement(bom, out):
    items = {r["id"]: r for r in read(bom)}
    missing = {k: v for k, v in items.items() if not v["order_cost_usd"]}
    requests = list(quotes(missing))
    require(len(requests) == 93, "unexpected quote inventory")
    write_csv(out / "quote-requests.csv", requests)
    sites = {(r["board"], r["ref"]): r for r in read(ROOT / "circuits.csv")}
    review = []
    for r in read(ROOT / "sourcing.csv"):
        if r["status"] not in ("candidate", "hold"):
            continue
        proof = sites[r["board"], r["ref"]]
        require(proof["candidate_mpn"] == r["candidate_mpn"], "site MPN mismatch")
        review.append(
            dict(
                **r,
                pad_review=proof["pad_review"],
                electrical_review=proof["scenario"],
                evidence="",
                reviewer="",
                decision="HOLD",
            )
        )
    require(len(review) == 90, "unreviewed sites changed")
    write_csv(out / "component-review.csv", review)


def model_check(meta, ref, prefix):
    # STEP headers include export time. Verify the per-run file hash and
    # compare the BREP and exchange measurements with the review record.
    for suffix in ("brep", "step"):
        require(
            digest(prefix.with_suffix("." + suffix)) == meta[suffix + "_sha256"],
            "model digest mismatch",
        )
    require(
        {**meta, "step_sha256": None} == {**ref, "step_sha256": None},
        "model revision changed",
    )


def compare_rows(rows, reference):
    # A binary BREP round trip can change integration of the same guide by
    # a few hundred-thousandths of a cubic mm. Keep identifiers and boxes exact.
    for a, b in zip(rows, reference, strict=True):
        require(a.keys() == b.keys(), "changed columns")
        for key, v in a.items():
            w = b[key]
            if key.endswith("_mm3"):
                require(
                    isclose(float(v), float(w), abs_tol=5e-5, rel_tol=0),
                    "volume changed",
                )
            else:
                require(v == w, "interference identity changed")


def check_records(assembly, report, tray):
    previous = load(DATA / "comparison.json")
    for key, part in (("bridge", "2331"), ("sensor", "2321")):
        model_check(report[key], previous[key], assembly / "models" / part)
    for key in ("bridge", "sensor"):
        previous[key] = report[key]
    compare_rows(report["pairs"], previous["pairs"])
    require(
        {**report, "pairs": []} == {**previous, "pairs": []},
        "use the reviewed assembly",
    )
    for path, digest_value in load(DATA / "model-hashes.json").items():
        require(digest(assembly / path) == digest_value, "review model changed")
    require(
        load(assembly / "inputs/combined.json") == report["profile"],
        "combined settings changed",
    )
    for key, filename in report["profile"].items():
        if key != "board_cut_mm":
            require(
                load(assembly / "inputs" / filename) == report["inputs"][key],
                "input changed after assembly",
            )
    for row in read(assembly / "models.csv"):
        for ext in ("step", "brep"):
            path = assembly / "models" / (row["part"] + "-" + row["model"] + "." + ext)
            require(digest(path) == row[ext + "_sha256"], "bay model mismatch")
    record = load(tray / "tray.json")
    prior = load(DATA / "tray.json")
    model_check(record["model"], prior["model"], tray / "tray")
    require(record == {**prior, "model": record["model"]}, "tray mismatch")


def package(assembly, boards, sheets, tray, out):
    from build123d import Compound, export_step

    from quiver.exit_paths import geometry
    from quiver.installed_checks import verify as check_installed

    verify()
    check_installed()
    report = load(assembly / "comparison.json")
    check_records(assembly, report, tray)
    out.mkdir(parents=True)
    for name in (
        "bom.csv",
        "profile.yaml",
        "seating.csv",
        "mates.csv",
        "models.csv",
        "comparison.json",
    ):
        shutil.copyfile(assembly / name, out / name)
    for name in ("adapter", "inputs", "models", "mass", "interference"):
        shutil.copytree(assembly / name, out / name)
    require(
        load(out / "interference/summary.json") == load(DATA / "summary.json"),
        "assembly summary changed",
    )
    for name in ("pairs.csv", "regions.csv"):
        compare_rows(read(out / "interference" / name), read(DATA / name))
    for folder, expected in [
        (boards / "landing/main_pcb", report["main"]["layout_sha256"]),
        (boards / "edge/battery_pcb", report["layout"]),
    ]:
        (layout,) = folder.glob("*.kicad_pcb")
        require(digest(layout) == expected, "board mismatch")
        shutil.copytree(folder, out / folder.name)
    for name in ("paths", "signals", "endpoints", "pads"):
        require(
            digest(boards / f"measurements/{name}.csv") == digest(DATA / f"{name}.csv"),
            "extraction mismatch",
        )
    for name in ("bores", "cables", "pockets"):
        require(
            digest(sheets / f"{name}.csv") == digest(DATA / f"{name}.csv"),
            "fit results changed",
        )
    for source, target in [
        ("landing/0.json", "3310-drc.json"),
        ("native/candidate-erc.json", "3310-erc.json"),
        ("edge/drc.json", "3320-drc.json"),
        ("edge/erc.json", "3320-erc.json"),
    ]:
        report_data = load(boards / source)
        check = target[5:8]
        require(not count_findings(report_data, check), "KiCad reports changed")
        shutil.copyfile(boards / source, out / target)
    require(
        digest(out / "main_pcb/Quiver_PT3_Main_PCB-rounded.kicad_sch")
        == load(ROOT / "clearance-study/candidate.json")["schematic_sha256"],
        "main schematic changed",
    )
    require(
        digest(out / "battery_pcb/Front_PCB.kicad_sch")
        == digest(REPO_ROOT / "src/pcb/battery_pcb/Front_PCB.kicad_sch"),
        "battery schematic changed",
    )
    shutil.copytree(sheets, out / "drawings")
    shutil.copytree(tray, out / "separate-tray")
    shutil.copytree(DATA, out / "combined")
    shutil.copytree(ROOT / "installed", out / "installed")
    from quiver.plug_fit import envelope

    for depth in (3, 5, 7):
        folder = out / f"installed/depth-{depth}"
        probes = geometry(load(folder / "recipe.json"))
        boxes = [
            envelope(r)
            for r in read(out / "installed/plugs.csv")
            if int(r["depth_mm"]) == depth
        ]
        require(
            export_step(
                Compound(
                    children=boxes + [w for p, e, w in probes.values()],
                    label="Plug boxes and wire probes HOLD",
                ),
                folder / "exits.step",
            ),
            "probe export failed",
        )
    for name in (
        "COMBINED.md",
        "INSTALLED.md",
        "handover/firmware.csv",
        "offline/sources.csv",
        "battery-edge/mesh.csv",
        "digital/landing.json",
        "digital/backup.csv",
    ):
        (out / name).parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / name, out / name)
    shutil.copyfile(REPO_ROOT / "LICENSE", out / "LICENSE")
    procurement(assembly / "bom.csv", out)
    viewer(assembly, out / "index.html")
    files = sorted(p for p in out.rglob("*") if p.is_file())
    hashes = {str(p.relative_to(out)): digest(p) for p in files}
    (out / "SHA256SUMS").write_text(
        "".join(f"{h}  {name}\n" for name, h in hashes.items())
    )
    archive = out.with_suffix(".zip")
    with zipfile.ZipFile(
        archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=5
    ) as z:
        for name in [*hashes, "SHA256SUMS"]:
            z.write(out / name, name)
    with zipfile.ZipFile(archive) as z:
        for name, h in hashes.items():
            with z.open(name) as f:
                require(sha256_stream(f) == h, "archive mismatch")
    print("Verified", len(files), "files", archive)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("assembly", "boards", "sheets", "tray", "output"):
        cli.add_argument(key, type=Path)
    opt = cli.parse_args()
    package(opt.assembly, opt.boards, opt.sheets, opt.tray, opt.output)
