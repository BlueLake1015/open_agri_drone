"""Generate line-level evidence for the four open firmware decisions from the pinned tree."""

import argparse
import json
import re
from pathlib import Path

from quiver.board_fit import write_csv
from quiver.firmware_source import RECORDS, SOURCE, git


def consumers():
    revision = json.loads((RECORDS / "firmware.json").read_text())["reported_revision"]
    if git(SOURCE, "rev-parse", "HEAD") != revision:
        raise ValueError("firmware revision changed")
    terms = {
        "MOT_PWM_TYPE": r"\b(?:is_(?:normal|digital|brushed)_pwm_type|_pwm_type)\b",
        "MOT_BAT_VOLT_MAX": r"\bbatt_voltage_max\b",
        "MOT_BAT_VOLT_MIN": r"\b(?:batt_voltage_min|get_battery_min_voltage)\b",
        "OA_OPTIONS": r"\b(?:OA_OPTION_\w+|oa_ptr->get_options|OA_OPTIONS_DEFAULT)\b",
    }
    files = git(
        SOURCE,
        "ls-tree",
        "-r",
        "--name-only",
        revision,
        "--",
        "ArduCopter",
        "libraries/AP_Motors",
        "libraries/AP_BLHeli",
        "libraries/AC_Avoidance",
        "libraries/AC_WPNav",
    ).splitlines()
    for path in sorted(files):
        if not path.endswith((".cpp", ".h")):
            continue
        lines = git(SOURCE, "show", revision + ":" + path).splitlines()
        for i, line in enumerate(lines, 1):
            code = line.partition("//")[0]
            for field, pattern in terms.items():
                if hit := re.search(pattern, code):
                    yield {
                        "field": field,
                        "symbol": hit[0],
                        "file": path,
                        "line": i,
                        "url": f"https://github.com/ArduPilot/ardupilot/blob/{revision}/{path}#L{i}",
                    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    opt = cli.parse_args()
    write_csv(opt.output, list(consumers()))
