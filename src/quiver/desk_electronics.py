"""Small-signal fixture checks for nominal decoupling branches in the audited schematic."""
import argparse
from collections import defaultdict
from itertools import product
from math import isclose, pi
from pathlib import Path
import re
import subprocess

from quiver.bom import REPO_ROOT
from quiver.board_fit import write_csv
from quiver.network_review import read, schematic


def capacitance(label):
    m = re.fullmatch(r"([0-9.]+)([un])F", label)
    if not m or not float(m[1]) > 0:
        raise ValueError(f"unknown capacitance {label}")
    return float(m[1])*{"u":1e-6, "n":1e-9}[m[2]]


def networks(folder):
    specs = {r["mpn"]:r for r in read(REPO_ROOT/"bom/pcb-candidates.csv") if r["kind"] == "C"}
    nets = defaultdict(dict)
    boards = {n:schematic(folder/(n+".xml")) for n in ("battery_pcb","fc_pcb")}
    for r in read(folder/"circuits.csv"):
        if r["candidate_mpn"] not in specs:
            continue
        name, ref = r["board"], r["ref"]
        values, pins = boards[name]
        spec = specs[r["candidate_mpn"]]
        rail, = {pins[ref,"1"],pins[ref,"2"]}-{"GND"}
        if ("GND" not in (pins[ref,"1"],pins[ref,"2"]) or ref in nets[name, rail]
                or values[ref].removesuffix(", 10V, 0805").replace("uf","uF").replace("nf","nF") != spec["value"] or not r["nominal_v"]):
            raise ValueError(f"unrecognized branch at {name} {ref}")
        nets[name,rail][ref] = (capacitance(spec["value"]), float(spec["catalog_spec"].split("%")[0])/100)
    if sum(map(len,nets.values())) != 19:
        raise ValueError("update the capacitor inventory")
    return nets


def cases(nets):
    for (board, rail), parts in sorted(nets.items()):
        for loss in [None, *sorted(parts)]:
            if loss and len(parts) == 1:
                yield (board, rail, loss, 0, 1, [])
                continue
            for sign, bias in product((-1,0,1), (0.5,1.0)):
                yield board,rail,loss,sign,bias,[c*(1+sign*tol)*bias for ref,(c,tol) in parts.items() if ref != loss]


def impedance(frequency, caps, esr, esl):
    omega = 2j*pi*frequency
    return abs(1/(1e-9 + sum(1/(esr+omega*esl+1/(omega*c)) for c in caps)))


def run(folder, simulator, output):
    output.mkdir(parents=True)
    deck = ["* Independent small signal branches. No source, active loads or board parasitics."]
    rows, active = [], []
    esr, esl = 0.02, 1e-9
    for board,rail,loss,sign,bias,caps in cases(networks(folder)):
        r = dict(board=board, net=rail, open_ref=loss or "", tolerance_sign=sign, assumed_retention=bias,
                 effective_uf=round(sum(caps)*1e6,6), esr_ohm_each=esr, esl_nh_each=esl*1e9)
        if not caps:
            rows.append(dict(**r, hz="", analytic_ohm="", spice_ohm="", result="no modeled capacitor left"))
            continue
        i = len(active)
        active.append((r,caps))
        deck.append(f"I{i} 0 a{i} DC 0 AC 1")
        deck.append(f"Rdc{i} a{i} 0 1e9")  # DC reference also included in the complex check
        for j,c in enumerate(caps):
            k = f"{i}_{j}"
            deck.extend([f"R{k} a{i} r{k} {esr}", f"L{k} r{k} l{k} {esl}", f"C{k} l{k} 0 {c}"])
    deck += [".control","set wr_singlescale","set numdgt=12","ac dec 1 1k 10meg",
             "wrdata ac.txt "+" ".join(f"mag(v(a{i}))" for i in range(len(active))),"quit",".endc",".end"]
    (output/"branches.cir").write_text("\n".join(deck)+"\n")
    subprocess.run([simulator,"-n","-b","branches.cir"],cwd=output,check=True,stdout=subprocess.DEVNULL)
    lines = (output/"ac.txt").read_text().splitlines()
    for exponent, line in zip(range(3,8),lines,strict=True):
        f,*data = map(float,line.split())
        if not isclose(f,10**exponent):
            raise ValueError("unexpected sampling frequency")
        for (r,caps), z in zip(active,data,strict=True):
            expected = impedance(f,caps,esr,esl)
            if not isclose(expected,z,rel_tol=1e-7):
                raise ValueError("AC fixture and calculation disagree")
            rows.append(dict(**r,hz=int(round(f)),analytic_ohm=round(expected,9),spice_ohm=round(z,9),
                             result="isolated fixture only"))
    write_csv(output/"ac.csv",rows)
    print(len(active), "AC networks", len(rows), "observations")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("boards",type=Path)
    cli.add_argument("--ngspice",type=Path,default="ngspice")
    cli.add_argument("--output",type=Path,required=True)
    opt = cli.parse_args()
    run(opt.boards,opt.ngspice.resolve() if opt.ngspice.is_file() else opt.ngspice,opt.output)
