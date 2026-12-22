"""Audit four native netlists and solve connected passive subcircuits under single faults."""

import argparse
import math
import re
from collections import Counter
from pathlib import Path

import numpy as np

from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT
from quiver.network_review import read, schematic


def branch(ref, value):
    """Return resistance in ohms or capacitance in farads. None means omitted."""
    if re.fullmatch("C[0-9]+", ref):
        match = re.fullmatch(r"(\d+)([pnu])f(?:, 10v, 0805)?", value.lower())
        if not match:
            raise ValueError(f"{ref} capacitance {value}")
        return "C", float(match[1]) * {"p": 1e-12, "n": 1e-9, "u": 1e-6}[match[2]]
    if re.fullmatch("R[0-9]+", ref):
        if value == "PWR163S-25-33R0F":
            return "R", 33.0
        match = re.fullmatch(r"(\d+)([rk]?)(\d*)", value.lower())
        if not match:
            raise ValueError(f"{ref} resistance {value}")
        ohms = float(match[1] + "." + match[3]) * (1000 if match[2] == "k" else 1)
        return ("R", ohms) if ohms else ("link", 0.01)
    if re.fullmatch("F[0-9]+", ref):
        return "fuse proxy", 0.01
    if re.fullmatch("JP[0-9]+", ref):
        return {
            "SolderJumper_2_Open": ("open", None),
            "SolderJumper_2_Bridged": ("link", 0.01),
        }[value]
    return "excluded", None


def models(folder):
    source = {
        (r["board"], r["ref"]): r for r in read(REPO_ROOT / "verification/sourcing.csv")
    }
    for board in sorted({b for b, _ in source}):
        components, pins = schematic(folder / (board + ".xml"))
        for ref, value in sorted(components.items()):
            fields = source.pop((board, ref))
            if fields["value"] != value:
                raise ValueError(f"changed {board} {ref}")
            ends = sorted((pin, net) for (key, pin), net in pins.items() if key == ref)
            kind, number = branch(ref, value)
            if kind != "excluded" and len(ends) != 2:
                raise ValueError(f"{board} {ref} requires manual topology review")
            yield {
                "board": board,
                "ref": ref,
                "value": value,
                "model": kind,
                "ohm_or_f": number,
                "a": ends[0][1] if len(ends) == 2 else "",
                "b": ends[1][1] if len(ends) == 2 else "",
                "pin_count": len(ends),
                "mpn": fields["source_mpn"],
                "candidate": fields["candidate_mpn"],
                "review": fields["status"],
            }
    if source:
        raise ValueError("incomplete netlist")


def solve(edges, a, b, hz):
    """One ampere RMS differential normalization. Float all unrelated islands."""
    if a == b or hz <= 0:
        raise ValueError("invalid test port")
    if a in {"GND", "HV-"}:
        a, b = b, a
    nodes = {a}
    while True:
        before = len(nodes)
        for u, v, _, _ in edges:
            if u in nodes or v in nodes:
                nodes.update((u, v))
        if before == len(nodes):
            break
    if b not in nodes:
        return None
    active = [(u, v, k, x) for u, v, k, x in edges if u in nodes and u != v]
    # Remove floating dead ends before factorisation to reduce cancellation
    # when small capacitances share a node with a low-resistance fuse.
    while True:
        degree = Counter(n for u, v, _, _ in active for n in (u, v))
        leaves = {n for n in nodes - {a, b} if degree[n] <= 1}
        if not leaves:
            break
        nodes -= leaves
        active = [e for e in active if e[0] in nodes and e[1] in nodes]
    ids = {v: i for i, v in enumerate(sorted(nodes - {b}))}
    incidence = np.zeros((len(active), len(ids)))
    y = np.zeros(len(active), complex)
    for i, (u, v, k, x) in enumerate(active):
        if u != b:
            incidence[i, ids[u]] = 1
        if v != b:
            incidence[i, ids[v]] = -1
        if not math.isfinite(x) or x <= 0:
            raise ValueError("invalid passive value")
        w = 2j * math.pi * hz
        y[i] = 1 / (0.02 + w * 1e-9 + 1 / (w * x)) if k == "C" else 1 / x
    injection = np.zeros(len(ids))
    injection[ids[a]] = 1
    v = np.linalg.solve((incidence.T * y) @ incidence, injection)
    drop = incidence @ v
    currents = y * drop
    port = v[ids[a]]
    dissipated = np.sum(y.real * abs(drop) ** 2)
    if not np.allclose(
        incidence.T @ currents, injection, atol=1e-7, rtol=0
    ) or not np.isclose(dissipated, port.real, rtol=1e-6, atol=1e-8):
        raise ValueError(
            f"{a} {b} {hz} current residual {max(abs(incidence.T @ currents - injection))} power {dissipated} port {port}"
        )
    return abs(port), float(dissipated), len(active)


def measurements(rows):
    for board in sorted({r["board"] for r in rows}):
        parts = {
            r["ref"]: (r["a"], r["b"], r["model"], r["ohm_or_f"])
            for r in rows
            if r["board"] == board and r["ohm_or_f"] is not None
        }
        ports = sorted(
            {tuple(sorted((a, b))) for a, b, k, x in parts.values() if k == "C"}
        )
        for a, b in ports:
            refs = [
                ref
                for ref, (u, v, k, x) in parts.items()
                if k == "C" and {a, b} == {u, v}
            ]
            for hz in (1000, 100000):
                for ref, fault in [("", "nominal")] + [
                    (r, f) for r in refs for f in ("open", "short proxy")
                ]:
                    edges = [edge for key, edge in parts.items() if key != ref]
                    if fault == "short proxy":
                        edges.append((a, b, "R", 0.01))
                    result = solve(edges, a, b, hz)
                    z, loss, n = result if result else (None, None, 0)
                    yield {
                        "board": board,
                        "a": a,
                        "b": b,
                        "hz": hz,
                        "ref": ref,
                        "fault": fault,
                        "branches": n,
                        "impedance_ohm": z,
                        "loss_w_per_a2": loss,
                        "status": "passive model only" if result else "no modeled path",
                    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("boards", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    rows = list(models(opt.boards))
    traces = list(measurements(rows))
    opt.output.mkdir(parents=True)
    write_csv(opt.output / "models.csv", rows)
    write_csv(opt.output / "ports.csv", traces)
    print(Counter(r["model"] for r in rows), Counter(r["status"] for r in traces))
