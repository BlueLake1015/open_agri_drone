"""Enumerate opens and swapped conductors on each archived PT3 harness net graph."""

from collections import defaultdict
from itertools import combinations, product

from quiver.bom import REPO_ROOT
from quiver.network_review import read

ROOT = REPO_ROOT / "verification"


def partition(edges):
    groups = {}
    for a, b in edges:
        group = groups.get(a, {a}) | groups.get(b, {b})
        for key in group:
            groups[key] = group
    return frozenset(frozenset(v) for v in groups.values())


def screen(pins, links=()):
    if not pins or any(
        not r["source_net"] or r["contact"] in ("", "Unverified") for r in pins
    ):
        return {
            "opens": 0,
            "hidden_opens": 0,
            "swaps": 0,
            "hidden_swaps": 0,
            "merged_sources": "unresolved",
        }
    edges = [
        (
            "A " + r["source_net"],
            "B " + (r["destination_net"] or r["destination"] + " " + r["contact"]),
        )
        for r in pins
    ]
    fixed = [(edges[a][side], edges[b][side]) for a, b, side in links]
    baseline = partition(edges + fixed)
    masked = sum(
        partition(edges[:i] + edges[i + 1 :] + fixed) == baseline
        for i in range(len(edges))
    )
    swaps = hidden = 0
    for i, j in combinations(range(len(edges)), 2):
        test = edges.copy()
        test[i] = (edges[i][0], edges[j][1])
        test[j] = (edges[j][0], edges[i][1])
        swaps += 1
        hidden += partition(test + fixed) == baseline
    merged = [
        " & ".join(sorted(x[2:] for x in group if x.startswith("A ")))
        for group in baseline
        if sum(x.startswith("A ") for x in group) > 1
    ]
    return {
        "opens": len(edges),
        "hidden_opens": masked,
        "swaps": swaps,
        "hidden_swaps": hidden,
        "merged_sources": " | ".join(sorted(merged)),
    }


def trials():
    wires = defaultdict(list)
    for pin in read(ROOT / "harness-pins.csv"):
        wires[pin["id"]].append(pin)
    for row in read(ROOT / "clearance-study/harnesses.csv"):
        key = row["id"]
        pins = wires.pop(key, [])
        if int(row["pin_rows"]) != len(pins):
            raise ValueError("pin inventory changed")
        trials = [(False, False)]
        if key == "HAR-0003":
            if [r["wire"] for r in pins][1:3] != ["W2", "W3"]:
                raise ValueError("R2/R33 mapping changed")
            trials = product((False, True), repeat=2)
        for a, b in trials:
            links = [(1, 2, j) for j, state in enumerate((a, b)) if state]
            yield dict(
                id=key,
                links=" + ".join(s for s, on in zip(("R2", "R33"), (a, b)) if on)
                or "none",
                **screen(pins, links),
                gauge=row["gauge"],
                stock=row["stock"],
                status="HOLD",
            )
    if wires:
        raise ValueError("unrecognized wiring")
