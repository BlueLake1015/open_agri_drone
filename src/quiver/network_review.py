"""Static connectivity and nominal isolated-circuit checks on fresh PT3 KiCad netlists."""
from __future__ import annotations

import argparse
import csv
from itertools import product
from math import isclose, isfinite
from pathlib import Path
import re
import subprocess
from xml.etree import ElementTree

from quiver.board_fit import write_csv
from quiver.circuit_review import rail


def read(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def schematic(path):
    root = ElementTree.parse(path)
    parts = {c.get("ref"): c.findtext("value") for c in root.findall("./components/comp")}
    pins = {}
    for net in root.findall("./nets/net"):
        for node in net.findall("node"):
            key = node.get("ref"), node.get("pin")
            if key in pins:
                raise ValueError(f"{key}: ambiguous pin")
            pins[key] = net.get("name")
    if not parts or not pins:
        raise ValueError("empty schematic")
    return parts, pins


def bridges(boards, rows):
    """Treat the two selected zero-ohm parts as open or ideal shorts, independently."""
    selected = {r["wire"]: r for r in rows if r["id"] == "HAR-0003"}
    links = []
    for board, ref, field in (("battery_pcb", "R2", "source_net"), ("main_pcb", "R33", "destination_net")):
        values, pins = boards[board]
        nets = [selected[key][field] for key in ("W2", "W3")]
        if values[ref] != "0R" or len(set(nets)) != 2 or set(nets) != {pins[ref, "1"], pins[ref, "2"]}:
            raise ValueError("changed zero-ohm link")
        links.append(nets)
    for a, b in product((False, True), repeat=2):
        yield dict(battery_R2=a, main_R33=b, distinct_ideal_paths=1 if a or b else 2,
                   parallel_loop=a and b, source_nets=" | ".join(links[0]), peer_nets=" | ".join(links[1]))


def sdo(boards):
    for board, resistor, jumper in (("main_pcb", "R8", "JP5"), ("battery_pcb", "R10", "JP7")):
        parts, pins = boards[board]
        first, second = pins[resistor, "1"], pins[resistor, "2"]
        if (parts["IC1"] != "TSYS01" or parts[jumper] != "SolderJumper_2_Open"
                or pins["IC1", "5"] != second or pins[jumper, "2"] != first or pins[jumper, "1"] != "GND"
                or any(list(pins.values()).count(n) != 2 for n in (first, second))):
            raise ValueError("changed SDO branch, review the entire circuit")
        yield dict(board=board, sensor=parts["IC1"], pin=5, resistor=resistor,
                   value=parts[resistor], jumper=jumper, connection="ground through open jumper",
                   disposition="check R8 part code" if board == "main_pcb" else "comparison only")


def ohms(value):
    match = re.fullmatch(r"(\d+)(?:K(\d*)|R)?", value.upper())
    if not match:
        raise ValueError(f"unknown resistance {value}")
    return int(match[1]) if match[2] is None else float(match[1]+"."+match[2])*1000


def branches(boards, candidates):
    for row in candidates:
        if row["scenario"] != "grounded LED anode W / catalogue W":
            continue
        board, ref = row["board"], row["ref"]
        values, pins = boards[board]
        a, b = pins[ref, "1"], pins[ref, "2"]
        power, anode = (a, b) if rail(a) else (b, a)
        match = re.fullmatch(r"Net-\((LED\d+)-A\)", anode)
        if (not match or pins[match[1], "2"] != anode or pins[match[1], "1"] != "GND"
                or list(pins.values()).count(anode) != 2 or rail(power) != float(row["nominal_v"])):
            raise ValueError(f"{ref}: changed branch or rail")
        yield board, ref, match[1], rail(power), ohms(values[ref]), float(row["ratio"])


def simulate(boards, candidates, output, simulator):
    """Independent grounded-return branches, with the LED replaced by a voltage fixture."""
    lines = ["* PT3 isolated indicator branches, assumed forward drops or short"]
    cases = []
    for board, ref, led, v, r, ratio in branches(boards, candidates):
        for drop, scale in product((0, 1.8, 2.8), (0.99, 1.01)):
            i = len(cases)
            current = (v-drop)/(r*scale)
            power = current**2*r*scale
            if drop == 0 and scale == 0.99 and abs(power/0.125-ratio) > 1e-6:
                raise ValueError("catalogue screen and schematic differ")
            lines.extend([f"Vs{i} a{i} 0 {v}", f"R{i} a{i} b{i} {r*scale}", f"Vf{i} b{i} 0 {drop}"])
            cases.append(dict(board=board, ref=ref, indicator=led, rail_v=v, resistance_ohm=r,
                              factor=scale, assumed_drop_v=drop, analytic_ma=current*1000,
                              resistor_mw=round(power*1000, 6)))
    if not cases:
        raise ValueError("no branches")
    lines += [".control", "op", "set numdgt=12", "set wr_singlescale",
              "wrdata result.txt " + " ".join(f"i(Vf{i})" for i in range(len(cases))),
              "quit", ".endc", ".end"]
    (output / "indicators.cir").write_text("\n".join(lines)+"\n")
    subprocess.run([simulator, "-n", "-b", "indicators.cir"], cwd=output, check=True, stdout=subprocess.DEVNULL)
    values = (output / "result.txt").read_text().split()[1:]
    for row, raw in zip(cases, values, strict=True):
        ma = float(raw)*1000
        if not isfinite(ma) or not isclose(ma, row["analytic_ma"], rel_tol=1e-8):
            raise ValueError("SPICE and branch calculation disagree")
        row["analytic_ma"] = round(row["analytic_ma"], 8)
        row["simulated_ma"] = round(ma, 8)
    return cases


def run(directory, simulator, output):
    boards = {n: schematic(directory/f"{n}.xml") for n in ("battery_pcb","main_pcb","fc_pcb","attach_pcb")}
    output.mkdir(parents=True)
    links = read(directory/"harness-pins.csv")
    write_csv(output/"sdo.csv", list(sdo(boards)))
    write_csv(output/"links.csv", list(bridges(boards, links)))
    sites = []
    for r in links:
        if not r["destination_net"]:
            continue
        dest, ref = r["destination"].split()[:2]
        peer = {"Main_PCB": "main_pcb", "ATT_INT": "attach_pcb"}[dest]
        if (boards[r["board"]][1][r["ref"], r["pin"]] != r["source_net"]
                or boards[peer][1][ref, r["contact"]] != r["destination_net"]):
            raise ValueError("pin record is stale")
        status = "both ends recorded"
        if r["source_net"].startswith("unconnected-") and r["destination_net"] == "12VSW":
            status = "unused source reaches switched rail"
        sites.append(dict(id=r["id"], wire=r["wire"], source=r["source_net"], destination=r["destination_net"],
                          destination_pin=r["contact"], status=status))
    if len(sites) != 46:
        raise ValueError("expected 46 interboard conductors")
    write_csv(output/"interboard.csv", sites)
    rows = simulate(boards, read(directory/"circuits.csv"), output, simulator)
    write_csv(output/"indicators.csv", rows)
    print(f"{len(sites)} paths, {len(rows)} simulated points. Component and wiring holds remain.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("boards", type=Path)
    cli.add_argument("--ngspice", default="ngspice")
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    tool = Path(args.ngspice)
    run(args.boards, str(tool.resolve()) if tool.is_file() else args.ngspice, args.output)
