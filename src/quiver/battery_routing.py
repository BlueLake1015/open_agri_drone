"""Generate a separate 3320 routing study and compare the electrical exports."""

import argparse
import itertools
import json
import re
import subprocess
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid5

from quiver.battery_edge import META, SOURCE, _outline, refill
from quiver.board_proofs import proof
from quiver.board_review import connectivity, count_findings
from quiver.bom import REPO_ROOT
from quiver.native_trial import drill_commands

PROFILE = REPO_ROOT / "profiles/battery-routing.json"
VIA = "bd5cf86d-e449-45b1-ae34-d383186bbcdc"
BLOCK = re.compile(r"^\t\((?:segment|via)\n.*?^\t\)$", re.MULTILINE | re.DOTALL)


def validate(spec):
    def dimension(x, lo, hi):
        return (
            type(x) in (float, int)
            and lo <= x <= hi
            and Decimal(str(x)).as_tuple().exponent >= -3
        )

    def point(v, x, y):
        return (
            type(v) == list
            and len(v) == 2
            and dimension(v[0], *x)
            and dimension(v[1], *y)
        )

    if not (
        type(spec) == dict
        and set(spec)
        == {
            "left_cut_mm",
            "right_cut_mm",
            "left_inset_mm",
            "control_via_mm",
            "inner_track_y_mm",
            "ground_vias_mm",
        }
        and all(
            point(spec[k + "_cut_mm"], (4, 4.85), (4, 4.6)) for k in ("left", "right")
        )
        and dimension(spec["left_inset_mm"], 0, 0.3)
        and point(spec["control_via_mm"], (190.5, 190.95), (145.2, 146.35))
        and dimension(spec["inner_track_y_mm"], 149.8, 150.1)
        and type(spec["ground_vias_mm"]) == list
        and len(spec["ground_vias_mm"]) <= 4
        and all(point(v, (162, 175), (64, 82)) for v in spec["ground_vias_mm"])
        and len({tuple(v) for v in spec["ground_vias_mm"]})
        == len(spec["ground_vias_mm"])
    ):
        raise ValueError("outside the routing study range")


def coords(x, y):
    return " ".join(f"{n:.6f}".rstrip("0").rstrip(".") for n in (x, y))


def artwork(raw, spec, *, link=False):
    validate(spec)
    if sha256(raw).hexdigest() != META["layout_sha256"]:
        raise ValueError("unrecognized 3320 layout")
    text = _outline(raw, [spec["left_cut_mm"], spec["right_cut_mm"]])
    x, y = spec["control_via_mm"]
    f = spec["inner_track_y_mm"]
    inset = spec["left_inset_mm"]
    # Preserve the 45 degree turns and the original segment widths.
    endpoints = {
        "190.95 146.35": (28, 3, (x, y)),
        "191 146.3": (28, 2, (191, y - (191 - x))),
        "187.2 150.1": (28, 2, (x + y - f, f)),
        "113 150.1": (28, 2, (113 + inset + f - 150.1, f)),
        "109.152548 146.252548": (28, 2, (109.152548, 146.252548 - inset)),
        "109 146.1": (4, 2, (109, 146.1 - inset)),
        "112.9 150": (4, 2, (112.9 + inset, 150)),
    }
    hits = Counter()

    def change(m):
        block = m[0]
        if VIA in block:
            if (
                "(net 6)" not in block
                or "(drill 0.3)" not in block
                or "(free yes)" not in block
            ):
                raise ValueError("invalid via template")
            hits["template"] += 1
            added = []
            for pos in spec["ground_vias_mm"]:
                point = coords(*pos)
                added.append(
                    block.replace(VIA, str(uuid5(UUID(VIA), point))).replace(
                        "184.3 98.25", point
                    )
                )
            return "\n".join([block, *added])
        for old, (net, _, pos) in endpoints.items():
            token = " " + old + ")"
            if token in block:
                if f"(net {net})" not in block:
                    raise ValueError("net identity changed")
                hits[old] += 1
                block = block.replace(token, " " + coords(*pos) + ")")
        return block

    result = BLOCK.sub(change, text)
    if hits != {k: v[1] for k, v in endpoints.items()} | {"template": 1}:
        raise ValueError("unrecognized control or CAN routing")
    if link:
        seed = "7daed4d0-13b2-48b0-8690-44bce4e3cca4"
        (template,) = [v for v in BLOCK.findall(result) if seed in v]
        points = [(107.5, 137.7), (109.05, 139.25), (109.05, 141.5)]
        tracks = [template]
        for n, (a, b) in enumerate(itertools.pairwise(points)):
            item = re.sub(r"\(start [^)]+\)", f"(start {coords(*a)})", template)
            item = re.sub(r"\(end [^)]+\)", f"(end {coords(*b)})", item)
            tracks.append(
                item.replace(seed, str(uuid5(UUID(seed), str(n))))
                .replace("In2.Cu", "In1.Cu")
                .replace("(net 28)", "(net 6)")
            )
        result = result.replace(template, "\n".join(tracks))
    return result


def holes(text):
    """KiCad metric absolute drill hits, preserving multiplicity and tool diameter."""
    tools = {}
    active = None
    for line in text.splitlines():
        if m := re.fullmatch(r"(T\d+)C([.\d]+)", line):
            tools[m[1]] = float(m[2])
        elif line in tools:
            active = tools[line]
        elif m := re.fullmatch(r"X(-?[.\d]+)Y(-?[.\d]+)", line):
            if active is None:
                raise ValueError("unassigned drill")
            yield active, float(m[1]), float(m[2])
        elif line.startswith(("X", "G00")):
            raise ValueError("unexpected routed hole")


def export_drills(cli, layout, folder):
    folder.mkdir()
    report = drill_commands(cli, layout, folder, layers=4)
    result = []
    for kind in ("PTH", "NPTH"):
        (file,) = folder.glob(f"*-{kind}.drl")
        points = list(holes(file.read_text()))
        if len(points) != report[kind]["hits"]:
            raise ValueError("unexpected drill count")
        result.extend((kind, *v) for v in points)
    return report, Counter(result)


def check_changes(a, b, spec):
    old = Counter([("PTH", 0.3, 190.95, -146.35)])
    new = Counter(
        ("PTH", 0.3, x, -y)
        for x, y in [spec["control_via_mm"], *spec["ground_vias_mm"]]
    )
    if a - b != old - new or b - a != new - old:
        raise ValueError("drill edits differ from requested via changes")


def zone_measurements(path, spec):
    import pcbnew as p

    board = p.LoadBoard(str(path))
    zones = []
    for layer in (p.F_Cu, p.In1_Cu, p.In2_Cu, p.B_Cu):
        for z in board.Zones():
            if z.IsOnLayer(layer) and z.GetNetname():
                filled = z.GetFilledPolysList(layer)
                if z.GetNetname() == "GND" and not all(
                    filled.Contains(p.VECTOR2I(round(x * 1e6), round(y * 1e6)))
                    for x, y in spec["ground_vias_mm"]
                ):
                    raise ValueError("ground via center outside filled copper")
                zones.append(
                    {
                        "layer": board.GetLayerName(layer),
                        "net": z.GetNetname(),
                        "area_mm2": round(filled.Area() / 1e12, 7),
                    }
                )
    edges = []
    for d in board.GetDrawings():
        if d.GetLayer() == p.Edge_Cuts and d.GetShape() == p.SHAPE_T_CIRCLE:
            x, y = d.GetCenter()
            edges.append(("edge", 2 * d.GetRadius() / 1e6, x / 1e6, -y / 1e6))
    if len(edges) != 7:
        raise ValueError("unexpected edge circles")
    return zones, edges


def run(cli, out, profile=PROFILE):
    from quiver.board_fit import write_csv
    from quiver.drill_history import BOARD
    from quiver.ground_review import scan

    if out.resolve().is_relative_to(BOARD.resolve()):
        raise ValueError("use a separate output directory")
    spec = json.loads(profile.read_text())
    validate(spec)
    out.mkdir(parents=True)
    (out / "recipe.json").write_text(json.dumps(spec, indent=2) + "\n")
    reference = json.loads(
        (REPO_ROOT / "verification/battery-edge/board.json").read_text()
    )
    with TemporaryDirectory(dir=out) as tmp:
        folder = Path(tmp)
        reports, base = export_drills(cli, SOURCE, folder / "reference")
        if reports != reference["drills"]:
            raise ValueError("original export mismatch")
        if proof(cli, SOURCE, folder / "original") != reference["counts"]:
            raise ValueError("source placement count")
        for label in ("inset", "linked"):
            target = out / label
            layout, version = refill(
                cli, target, artwork(SOURCE.read_bytes(), spec, link=label == "linked")
            )
            sch = layout.with_suffix(".kicad_sch")
            if any(
                layout.with_suffix(ext).read_bytes()
                != SOURCE.with_suffix(ext).read_bytes()
                for ext in (".kicad_pro", ".kicad_sch")
            ):
                raise ValueError("schematic or project changed")
            for kind, flags, path in (
                ("erc", ["sch", "erc"], sch),
                (
                    "drc",
                    ["pcb", "drc", "--all-track-errors", "--schematic-parity"],
                    layout,
                ),
            ):
                report = target / (kind + ".json")
                subprocess.run(
                    [cli, *flags, "--format", "json", "-o", report, path], check=True
                )
                if count_findings(json.loads(report.read_text()), kind):
                    raise ValueError(f"review {report}")
            xml = folder / f"{label}.xml"
            subprocess.run(
                [
                    cli,
                    "sch",
                    "export",
                    "netlist",
                    "--format",
                    "kicadxml",
                    "-o",
                    xml,
                    sch,
                ],
                check=True,
            )
            if connectivity(xml) != reference["connectivity"]:
                raise ValueError("changed connectivity")
            drills, points = export_drills(cli, layout, folder / label)
            check_changes(base, points, spec)
            counts = proof(cli, layout, target / "inspection")
            if (target / "inspection/placement-review.csv").read_bytes() != (
                folder / "original/placement-review.csv"
            ).read_bytes():
                raise ValueError("changed placement")
            for name, options in (
                ("substrate", []),
                ("drilled", ["--cut-vias-in-body"]),
            ):
                subprocess.run(
                    [
                        cli,
                        "pcb",
                        "export",
                        "step",
                        "--board-only",
                        *options,
                        "-o",
                        target / (name + ".step"),
                        layout,
                    ],
                    check=True,
                    stdout=subprocess.DEVNULL,
                )
            data = {
                "status": "HOLD",
                "version": version,
                "variant": label,
                "layout_sha256": sha256(layout.read_bytes()).hexdigest(),
                "source_sha256": META["layout_sha256"],
                "connectivity": reference["connectivity"],
                "counts": counts,
                "drills": drills,
            }
            record = target / "board.json"
            record.write_text(json.dumps(data, indent=2) + "\n")
            rows, vias = scan(layout, "3320", record.resolve())
            zone, edges = zone_measurements(layout, spec)
            write_csv(target / "ground.csv", rows)
            write_csv(target / "vias.csv", vias)
            write_csv(target / "zones.csv", zone)
            write_csv(
                target / "openings.csv",
                [
                    {"kind": kind, "diameter_mm": d, "x_mm": x, "y_mm": y}
                    for kind, d, x, y in sorted([*points.elements(), *edges])
                ],
            )
            print(data, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("executable", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--profile", type=Path, default=PROFILE)
    args = cli.parse_args()
    run(args.executable, args.output, args.profile)
