"""Simulate the two isolated passive lab boards with ngspice."""
import argparse
import csv
from math import isclose, isfinite
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from labs.electronics.check_design import check_board


def resistance(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([kK]?)", value)
    if not match or float(match[1]) <= 0:
        raise ValueError(f"unsupported resistor value {value}")
    return float(match[1]) * (1000 if match[2] else 1)


def deck(xml, name, fraction):
    """Use a simulated 1 mA source. This is a calculation only."""
    root = ElementTree.parse(xml)
    nets = {f"{p.get('ref')}.{p.get('pin')}": n.get("name").lstrip("/")
            for n in root.findall("./nets/net") for p in n.findall("node")}
    values = {part.get("ref"): resistance(part.findtext("value"))
              for part in root.findall("./components/comp") if part.get("ref").startswith("R")}
    lines = [f"* {name} passive lab"]
    if name == "ladder":
        for ref, ohms in sorted(values.items()):
            a, b = [nets[f"{ref}.{pin}"] for pin in (1, 2)]
            lines.append(f"{ref} {a} {b} {ohms}")
        high, low, taps = "T4", "T0", ["T1", "T2", "T3", "T4"]
        expected = [sum(values[f"R{i}"] for i in range(1, k+1)) for k in range(1, 5)]
    elif name == "position" and 0 < fraction < 1:
        low, tap, high = [nets[f"RV1.{pin}"] for pin in (1, 2, 3)]
        taps = [tap, high]
        total = values["RV1"]
        lines.extend([f"RA {low} {tap} {total * fraction}", f"RB {tap} {high} {total * (1-fraction)}"])
        expected = [total * fraction, total]
    else:
        raise ValueError("unknown exercise or invalid slider position")
    probes = " ".join(f"v({n})" for n in taps)
    lines += [f"Vref {low} 0 0", f"Itest 0 {high} DC 1m", ".control", "op",
              "set numdgt=12", "set wr_singlescale", f"wrdata result.txt {probes}",
              "quit", ".endc", ".end"]
    return "\n".join(lines) + "\n", taps, expected


def run(cli, simulator, output):
    rows = []
    with TemporaryDirectory() as work:
        root = Path(work)
        for name, fractions in (("ladder", [None]), ("position", [0.1, 0.25, 0.5, 0.75, 0.9])):
            check_board(cli, name, root, False)
            for fraction in fractions:
                text, taps, expected = deck(root / f"{name}.xml", name, fraction)
                path = root / (name + (f"-{fraction}" if fraction else "") + ".cir")
                path.write_text(text)
                result = root / "result.txt"
                result.unlink(missing_ok=True)
                subprocess.run([simulator, "-n", "-b", path.name], cwd=root,
                               check=True, stdout=subprocess.DEVNULL)
                values = [float(v) * 1000 for v in result.read_text().split()[1:]]
                for tap, calculated, measured in zip(taps, expected, values, strict=True):
                    if not isfinite(measured) or not isclose(calculated, measured, rel_tol=1e-8):
                        raise ValueError(f"{path.name}: inconsistent resistance at {tap}")
                    rows.append([name, fraction, tap, calculated, measured])
        with (root / "results.csv").open("w", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["exercise", "fraction", "node", "analytic_ohm", "simulated_ohm"])
            writer.writerows(rows)
        result.unlink()
        shutil.copytree(root, output)
    return len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default="kicad-cli")
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--output", type=Path, required=True)
    opt = parser.parse_args()
    count = run(opt.cli, str(Path(opt.ngspice).resolve()) if Path(opt.ngspice).is_file()
                else opt.ngspice, opt.output)
    print(f"Verified {count} simulated values in {opt.output}.")
