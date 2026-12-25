"""Rebuild both review layouts from their original KiCad projects and verify the exports."""

import argparse
from pathlib import Path

from quiver import battery_edge, j53_trial, native_trial
from quiver.board_proofs import proof
from quiver.board_spacing import SOURCE
from quiver.combined import DEFAULT, recipes
from quiver.combined_pcb import extract


def run(cli, profile, out):
    config, _ = recipes(profile)
    out.mkdir(parents=True)
    native_trial.run(cli, out / "native", recorded=True)
    j53_trial.run(out / "native/main_pcb", cli, out / "landing", recorded=True)
    (main,) = (out / "landing/main_pcb").glob("*.kicad_pcb")
    proof(cli, SOURCE / main.name, out / "reference")
    battery_edge.generate(cli, out / "edge", *config["board_cut_mm"])
    (battery,) = (out / "edge/battery_pcb").glob("*.kicad_pcb")
    extract(main, battery, out / "measurements", battery_record=out / "edge/board.json")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kicad", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--profile", default=DEFAULT, type=Path)
    args = cli.parse_args()
    run(args.kicad.resolve(), args.profile, args.output)
