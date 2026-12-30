"""Generate an isolated 3320 KiCad corner study. Never write into the original board."""

import argparse
import json
import re
import shutil
import subprocess
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid5

from quiver.board_proofs import proof
from quiver.board_review import connectivity, count_findings
from quiver.board_spacing import merge_zones
from quiver.bom import REPO_ROOT
from quiver.drill_history import BOARD, locations
from quiver.native_trial import drill_commands
from quiver.variant import compatibility

META = compatibility()["board_models"]["3320"]
SOURCE = BOARD / META["layout"]
CUT = (4.26, 4.03)
FRONT = "2e0fc81f-beb7-447a-8a55-69763ab5fba9"
SIDES = ("69183194-b2a2-4466-a6cf-02588596e57d", "b743768d-6616-4121-abf8-2a7dae90ab4a")
LINES = re.compile(r"^\t\(gr_line\n.*?^\t\)$", re.MULTILINE | re.DOTALL)


def chamfer(raw, width, depth):
    if sha256(raw).hexdigest() != META["layout_sha256"]:
        raise ValueError("review the changed 3320 layout before modifying its outline")
    for v in (width, depth):
        if (
            type(v) not in (int, float)
            or not 3.5 <= v <= 4.6
            or Decimal(str(v)).as_tuple().exponent < -3
        ):
            raise ValueError(
                "use a 3.5 to 4.6 mm cut with at most three decimal places"
            )
    return _outline(raw, [(width, depth)] * 2)


def _outline(raw, cuts):
    text = raw.decode()

    def line(key):
        (item,) = [b for b in LINES.findall(text) if key in b]
        if '(layer "Edge.Cuts")' not in item:
            raise ValueError("unexpected layer")
        return item

    front = line(FRONT)
    old = ("108.25 150.75", "191.75 150.75")
    new = front
    extra = []
    for i, sign in enumerate((-1, 1)):
        width, depth = cuts[i]
        sx = 150 + sign * 41.75
        a = f"{sx - sign * width:.3f} 150.75"
        b = f"{sx} {150.75 - depth:.3f}"
        side = line(SIDES[i])
        text = text.replace(side, side.replace(old[i], b))
        new = new.replace(old[i], a)
        chord = front.replace(old[0], b).replace(old[1], a)
        extra.append(chord.replace(FRONT, str(uuid5(UUID(FRONT), SIDES[i]))))
    return text.replace(front, "\n".join([new, *extra]))


def prepare(cli, out, width, depth):
    return refill(cli, out, chamfer(SOURCE.read_bytes(), width, depth))


def refill(cli, out, text):
    """Create an independent inspection project and regenerate only its fills."""
    import pcbnew

    version = subprocess.check_output([cli, "version"], text=True).strip()
    if not version.startswith("9.") or not pcbnew.GetBuildVersion().startswith(version):
        raise ValueError("matching KiCad 9 CLI and pcbnew bindings required")
    if out.resolve().is_relative_to(BOARD.resolve()):
        raise ValueError("use an output directory outside the source project")
    out.mkdir(parents=True)
    project = out / "battery_pcb"
    shutil.copytree(
        BOARD,
        project,
        ignore=shutil.ignore_patterns(
            "production",
            "*.step",
            "*.kicad_prl",
            "readme.md",
            "*-backups",
            "*.lck",
            "~*",
        ),
    )
    (project / "REVIEW_ONLY.md").write_text(
        "# HOLD for engineering review\n\nExperimental PCB outline. The battery, guide and connector interface remains unresolved. Do not fabricate or assemble.\n"
    )
    layout = project / SOURCE.name
    layout.write_text(text)
    board = pcbnew.LoadBoard(str(layout))
    board.BuildListOfNets()
    if not pcbnew.ZONE_FILLER(board).Fill(board.Zones()) or not pcbnew.SaveBoard(
        str(layout), board, True
    ):
        raise ValueError("could not regenerate copper zones")
    layout.write_text(merge_zones(text, layout.read_text()))
    if locations(layout.read_text()) != locations(SOURCE.read_text()):
        raise ValueError("contact drill pattern changed")
    return layout, version


def screen(cli, out):
    from quiver.board_fit import write_csv
    from quiver.board_review import findings
    from quiver.edge_margins import TRIALS

    if out.resolve().is_relative_to(BOARD.resolve()):
        raise ValueError("use an output directory outside the source project")
    out.mkdir(parents=True)
    records = []
    with TemporaryDirectory(dir=out) as tmp:
        for index, (width, depth) in enumerate(TRIALS):
            layout, version = prepare(cli, Path(tmp) / str(index), width, depth)
            report = out / f"drc-{index}.json"
            subprocess.run(
                [
                    cli,
                    "pcb",
                    "drc",
                    "--schematic-parity",
                    "--all-track-errors",
                    "--format",
                    "json",
                    "-o",
                    report,
                    layout,
                ],
                check=True,
            )
            data = json.loads(report.read_text())
            counts = count_findings(data, "drc")
            records.append(
                {
                    "width_mm": width,
                    "depth_mm": depth,
                    "version": version,
                    "errors": counts["error"],
                    "warnings": counts["warning"],
                    "types": "|".join(
                        sorted({item["type"] for item in findings(data, "drc")})
                    ),
                }
            )
    write_csv(out / "checks.csv", records)


def generate(cli, out, width, depth):
    layout, version = prepare(cli, out, width, depth)
    sch = layout.with_suffix(".kicad_sch")
    result = {
        "status": "HOLD",
        "version": version,
        "source_sha256": META["layout_sha256"],
        "layout_sha256": sha256(layout.read_bytes()).hexdigest(),
        "cut_mm": [width, depth],
    }
    for check, opts, path in [
        ("erc", ["sch", "erc"], sch),
        ("drc", ["pcb", "drc", "--schematic-parity", "--all-track-errors"], layout),
    ]:
        report = out / (check + ".json")
        subprocess.run([cli, *opts, "--format", "json", "-o", report, path], check=True)
        data = json.loads(report.read_text())
        if Path(data["source"]).name != path.name or count_findings(data, check):
            raise ValueError(f"inspect {report}")
        result[check] = "no errors or warnings"
    with TemporaryDirectory(dir=out) as tmp:
        folder = Path(tmp)
        xml = folder / "3320.xml"
        subprocess.run(
            [cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", xml, sch],
            check=True,
        )
        result["connectivity"] = connectivity(xml)
        if (
            result["connectivity"]
            != json.loads((REPO_ROOT / "verification/connectivity.json").read_text())[
                "battery_pcb"
            ]
        ):
            raise ValueError("schematic changed")
        for label, path in (("original", SOURCE), ("trial", layout)):
            work = folder / label
            work.mkdir()
            drills = drill_commands(cli, path, work, layers=4)
            counts = proof(cli, path, out / label)
            if label == "original":
                result.update(drills=drills, counts=counts)
            elif (
                drills != result["drills"]
                or counts != result["counts"]
                or (out / "original/placement-review.csv").read_bytes()
                != (out / "trial/placement-review.csv").read_bytes()
            ):
                raise ValueError("drill or placement change")
            subprocess.run(
                [
                    cli,
                    "pcb",
                    "export",
                    "step",
                    "--board-only",
                    "-o",
                    out / (label + ".step"),
                    path,
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )
    for suffix in (".kicad_pro", ".kicad_sch"):
        if (
            SOURCE.with_suffix(suffix).read_bytes()
            != layout.with_suffix(suffix).read_bytes()
        ):
            raise ValueError("unexpected project or schematic change")
    if sha256(layout.read_bytes()).hexdigest() != result["layout_sha256"]:
        raise ValueError("layout changed during export")
    (out / "board.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cli", default="kicad-cli")
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument(
        "--cut", nargs=2, type=float, default=CUT, metavar=("WIDTH", "DEPTH")
    )
    cli.add_argument(
        "--screen", action="store_true", help="compare the ten preset outlines with DRC"
    )
    opt = cli.parse_args()
    if opt.screen:
        if opt.cut != CUT:
            cli.error("--screen takes no --cut override")
        screen(opt.cli, opt.output)
    else:
        print(generate(opt.cli, opt.output, *opt.cut))
