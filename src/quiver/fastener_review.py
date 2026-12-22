"""Reconcile PT3 guide parts lists with the FAST inventory and explicit use counts."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from pathlib import Path
import re

from quiver.bom import REPO_ROOT, load_bom

GUIDE = REPO_ROOT / "docs/Manufacturing/Manufacturing-Guide.md"
# Guide numbering starts over in each hardware family.
FAMILIES = {"Rivet": (1, 3), "Screw": (4, 17), "Insert": (21, 5), "Washer": (26, 6),
            "Nut": (32, 1), "Grommet": (34, 2)}
CODES = {f"{family} {i+1}": f"FAST-{start+i:03}"
         for family, (start, count) in FAMILIES.items() for i in range(count)}
CODES.update({"Vibration Mount": "FAST-033", "Silicone Foam Seal Strip": "FAST-036"})
LABEL = r"(?:(?:Rivet|Screw|Insert|Washer|Nut|Grommet) \d+|Vibration Mount|Silicone Foam Seal Strip)"
PART = re.compile(rf"  - ({LABEL})(?: x([1-9]\d*))?(?: \((.+)\))?")
USE = re.compile(rf"\b([1-9]\d*)x ({LABEL})\b")


def declarations(guide):
    """Report only explicit 'Nx part' counts in prose. An omission is inconclusive."""
    headings = list(re.finditer(r"^### Step (\d+)\. .+$", guide, re.M))
    if [int(m[1]) for m in headings] != list(range(1, 23)):
        raise ValueError("review the changed step inventory")
    for step, heading in enumerate(headings, 1):
        block = guide[heading.end():headings[step].start() if step < len(headings) else None]
        if block.count("- Parts needed:\n") != 1:
            raise ValueError(f"step {step}: missing or duplicate parts list")
        lines = block.split("- Parts needed:\n")[1].splitlines()
        declared = {}
        for i, line in enumerate(lines):
            if not line.startswith("  - "):
                break
            if not re.match(r"  - (?:Rivet|Screw|Insert|Washer|Nut|Grommet|Vibration Mount|Silicone Foam Seal Strip)\b", line):
                continue
            match = PART.fullmatch(line)
            if not match or match[1] not in CODES or match[1] in declared:
                raise ValueError(f"step {step}: unexpected fastener declaration {line}")
            label, quantity, description = match.groups()
            if quantity is None and label != "Silicone Foam Seal Strip":
                raise ValueError(f"step {step}: missing count for {label}")
            declared[label] = (int(quantity) if quantity else None, description)
        if not declared:
            raise ValueError(f"step {step}: no fasteners found")
        prose = "\n".join(lines[i:]).split("#### Harness Routing Notes")[0].replace("**", "")
        uses = Counter()
        for quantity, label in USE.findall(prose):
            if label not in declared:
                raise ValueError(f"step {step}: undeclared {label}")
            uses[label] += int(quantity)
        for label, (qty, description) in declared.items():
            status = "listed only"
            if qty is None:
                status = "quantity unspecified"
            elif uses[label]:
                status = ("explicit uses exceed list" if uses[label] > qty else
                          "partial explicit count" if uses[label] < qty else "same explicit count")
            yield dict(step=step, id=CODES[label], label=label, description=description,
                       listed_qty=qty, explicit_uses=uses.get(label), comparison=status)


def totals(rows, items):
    by_id = {code: item for code, item in items.items() if code.startswith("FAST-")}
    if set(by_id) != set(CODES.values()) or len(set(CODES.values())) != len(CODES):
        raise ValueError("check the guide to BOM mapping")
    for code, item in sorted(by_id.items()):
        selected = [r for r in rows if r["id"] == code]
        qty = (sum(r["listed_qty"] for r in selected)
               if selected and all(r["listed_qty"] is not None for r in selected) else None)
        status = "quantity unspecified" if qty is None else "same total" if qty == item.qty else "different total"
        if any(r["comparison"] == "explicit uses exceed list" for r in selected):
            status = "review explicit uses"
        yield dict(id=code, name=item.name, bom_qty=item.qty, listed_qty=qty,
                   steps=" ".join(str(r["step"]) for r in selected), comparison=status)


def audit(output):
    rows = list(declarations(GUIDE.read_text(encoding="utf-8")))
    summary = list(totals(rows, load_bom().by_id()))
    output.mkdir(parents=True)
    for name, data in (("fastener-steps", rows), ("fastener-totals", summary)):
        with (output / f"{name}.csv").open("x", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, list(data[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(data)
    flags = [r["id"] for r in summary if r["comparison"] != "same total"]
    print(f"{len(rows)} declarations across {len(summary)} BOM lines. Review {', '.join(flags)}")
    return int(bool(flags))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    raise SystemExit(audit(parser.parse_args().output))
