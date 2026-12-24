"""Recompute the selected engineering desk study and export its separate rib profile."""

import argparse
import json
import re
from pathlib import Path

from quiver.digital_review import DATA, load, read, require, verify
from quiver.rib_sweep import recipes


def select(config):
    choices = {
        "rib": range(13),
        "copper_um": (18, 35, 70),
        "sink_k_w": (1, 3, 6),
        "load_pct": (25, 50, 100),
    }
    if (
        not isinstance(config, dict)
        or config.keys() != choices.keys() | {"status"}
        or config["status"] != "HOLD"
        or any(
            type(config[k]) is not int or config[k] not in allowed
            for k, allowed in choices.items()
        )
    ):
        raise ValueError("invalid design trial")
    rows = [r for r in read(DATA / "ribs.csv") if int(r["candidate"]) == config["rib"]]
    heat = [
        r
        for r in read(DATA / "heat.csv")
        if int(r["copper_um"]) == config["copper_um"]
        and int(r["sink_k_w"]) == config["sink_k_w"]
        and 100 * float(r["load_fraction"]) == config["load_pct"]
    ]
    require(len(heat) == 3 and rows, "unavailable trial")
    return {
        "selection": config,
        "rib": list(recipes())[config["rib"]],
        "mechanical": rows,
        "thermal": heat,
    }


def guide(path):
    """Keep local evidence links and identify external repository files in the portable copy."""

    def link(match):
        name, target = match.groups()
        if target.startswith(("https://", "digital/")):
            return match.group()
        if target.startswith("../profiles/"):
            return f"[{name}](digital/{target.split('/')[-1]})"
        location = target[3:] if target.startswith("../") else "verification/" + target
        return f"{name} (repository file `{location}`)"

    text = (DATA.parent / "DIGITAL_BATCH.md").read_text()
    path.write_text(re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link, text))


def attach(out):
    import shutil

    from quiver.bom import REPO_ROOT

    target = out / "digital"
    shutil.copytree(DATA, target)
    for name in ("battery-stiffness", "battery-rib-7", "gnss-bridge", "mass-intervals"):
        shutil.copyfile(
            REPO_ROOT / "profiles" / (name + ".json"), target / (name + ".json")
        )
    guide(out / "DIGITAL_BATCH.md")
    tables = {p.stem: read(p) for p in DATA.glob("*.csv")}
    tables["quadratic"] = read(DATA.parent / "quadratic/response.csv")
    tables["poses"] = read(DATA.parent / "structural/poses.csv")
    tables["assemblySteps"] = read(DATA.parent / "desk/assembly-steps.csv")
    return dict(
        tables=tables,
        mass=load(DATA / "mass.json")["envelope"],
        recipes=list(recipes()),
        bay=load(target / "battery-stiffness.json"),
        gnss=load(target / "gnss-bridge.json"),
        **verify(),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("profile", type=Path)
    cli.add_argument("output", type=Path)
    opt = cli.parse_args()
    verify()
    trial = select(load(opt.profile))
    opt.output.mkdir(parents=True)
    for k, obj in (("rib", trial["rib"]), ("result", trial)):
        (opt.output / (k + ".json")).write_text(json.dumps(obj, indent=2) + "\n")
    print("HOLD. Separate mechanical and thermal models.")
