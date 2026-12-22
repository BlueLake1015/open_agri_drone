"""Damped response of the reduced plate fixture and isolated pull-up transient review."""
import argparse
from itertools import product
from math import isclose, log, pi
from pathlib import Path
import re
import subprocess

import numpy as np

from quiver.board_fit import write_csv
from quiver.fixture_review import coefficients, coupled
from quiver.network_review import ohms, schematic


def harmonic(k, mass, link, damping, frequencies):
    """Unit harmonic force on the first fixture DOF, equal modal damping ratios."""
    static, modes = coupled(k, mass, link)
    if not 0 < damping < 1:
        raise ValueError("invalid damping ratio")
    mass = np.asarray(mass)
    edges = np.diff(np.eye(3), axis=0)
    stiffness = 1000*(np.diag(k)+link*(edges.T@edges))
    values, shapes = np.linalg.eigh(stiffness/np.sqrt(np.outer(mass, mass)))
    physical = shapes/np.sqrt(mass[:, None])
    if not np.allclose(modes, np.sqrt(values)/(2*pi)):
        raise ValueError("inconsistent natural frequencies")
    damping_matrix = (shapes*(2*damping*np.sqrt(values)))@shapes.T*np.sqrt(np.outer(mass, mass))
    for hz in frequencies:
        if not np.isfinite(hz) or hz < 0:
            raise ValueError("invalid stimulus")
        omega = 2*pi*hz
        direct = np.linalg.solve(stiffness-omega**2*np.diag(mass)+1j*omega*damping_matrix, [1, 0, 0])
        modal = physical@(physical[0]/(values-omega**2+2j*damping*np.sqrt(values)*omega))
        if (not np.allclose(direct, modal, rtol=1e-7, atol=1e-15)
                or (hz == 0 and not np.allclose(direct*1000, static, atol=1e-14))):
            raise ValueError("inconsistent direct and modal response")
        yield dict(hz=round(hz, 6), amplification=round(abs(direct[0])*1000/static[0], 6),
                   lower_mm_per_n=round(abs(direct[2])*1000, 12))


def resonance():
    k, m, _ = coefficients()
    for ratio, damping in product((0.01, 0.1, 1), (0.01, 0.03, 0.1)):
        link = ratio*min(k)
        _, modes = coupled(k, m, link)
        for i, row in enumerate(harmonic(k, m, link, damping, [0, *modes])):
            yield dict(link_ratio=ratio, damping=damping, mode_or_static=i, **row)


def pulls(xml, simulator, output):
    values, pins = schematic(xml)
    rows = []
    lines = ["* Independent PT3 pull-ups, ideal 3.3V source and assumed lumped capacitance", "V1 v 0 3.3"]
    for ref, net in [("R12", "/I2C_SCL"), ("R13", "/I2C_SDA")]:
        if (pins[ref, "1"], pins[ref, "2"]) != ("+3V3", net) or ohms(values[ref]) != 10000:
            raise ValueError("unexpected pull-up branch")
        for scale, cap in product((0.99, 1, 1.01), (20, 50, 100, 200, 400)):
            i, r = len(rows), ohms(values[ref])*scale
            lines += [f"R{i} v n{i} {r}", f"C{i} n{i} 0 {cap}p ic=0"]
            rows.append(dict(ref=ref, net=net, resistance_ohm=r, assumed_pf=cap,
                             analytic_30_70_ns=round(log(7/3)*r*cap*1e-3, 5)))
    lines += [".tran 1n 8u uic", ".control", "run"]
    for i in range(len(rows)):
        lines.append(f"meas tran rise{i} trig v(n{i}) val=0.99 rise=1 targ v(n{i}) val=2.31 rise=1")
    lines += ["quit", ".endc", ".end"]
    (output/"pulls.cir").write_text("\n".join(lines)+"\n")
    raw = subprocess.check_output([simulator, "-n", "-b", "pulls.cir"], text=True, cwd=output)
    results = re.findall(r"^rise(\d+)\s*=\s*([.e+\d-]+)", raw, re.M | re.I)
    for i, (row, (number, value)) in enumerate(zip(rows, results, strict=True)):
        if int(number) != i or not isclose(float(value)*1e9, row["analytic_30_70_ns"], rel_tol=0.0001):
            raise ValueError("transient differs from analytical value")
        row["simulated_30_70_ns"] = round(float(value)*1e9, 5)
    return rows


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("battery_xml", type=Path)
    cli.add_argument("--ngspice", type=Path, default="ngspice")
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    args.output.mkdir(parents=True)
    simulator = args.ngspice.resolve() if args.ngspice.is_file() else args.ngspice
    write_csv(args.output/"pulls.csv", pulls(args.battery_xml, simulator, args.output))
    write_csv(args.output/"harmonic.csv", list(resonance()))
