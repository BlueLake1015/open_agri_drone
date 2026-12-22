"""Linear cycle accumulation for an externally supplied stress spectrum and matched S-N curve."""
import argparse
from hashlib import sha256
import json
from math import exp, fsum, isfinite, log
from pathlib import Path

from quiver.network_review import read


def accumulate(curve, spectrum):
    """Use stress range consistently. Refuse extrapolation and mismatched condition IDs."""
    if len(curve) < 2 or not spectrum:
        raise ValueError("provide a stress-life curve and counted cycles")
    condition = curve[0]["condition"]
    if (not condition.strip() or any(r["condition"] != condition or not r["source"].strip()
                                     for r in [*curve, *spectrum])):
        raise ValueError("condition and evidence required for each record")
    points = [(float(r["range_mpa"]), float(r["cycles_to_failure"])) for r in curve]
    if (any(not isfinite(x) or x <= 0 for pair in points for x in pair)
            or any(x >= y or a <= b for (x,a),(y,b) in zip(points, points[1:]))):
        raise ValueError("expected increasing stress ranges and decreasing life")
    rows = []
    for r in spectrum:
        stress, count = float(r["range_mpa"]), float(r["cycles"])
        if not isfinite(count) or count <= 0 or not points[0][0] <= stress <= points[-1][0]:
            raise ValueError("unusable count or stress range outside curve")
        for (x,a), (y,b) in zip(points, points[1:]):
            if x <= stress <= y:
                weight = (log(stress)-log(x))/(log(y)-log(x))
                life = exp((1-weight)*log(a)+weight*log(b))
                rows.append(dict(range_mpa=stress, cycles=count, interpolated_cycles=life,
                                 fraction=count/life, source=r["source"]))
                break
    return dict(status="HOLD", condition=condition, bins=rows,
                linear_sum=fsum(r["fraction"] for r in rows),
                limitations="No sequence, environmental or mean-stress correction. No life or release decision.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("curve", type=Path)
    cli.add_argument("spectrum", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    result = accumulate(read(args.curve), read(args.spectrum))
    for name in ("curve", "spectrum"):
        result[name+"_sha256"] = sha256(getattr(args,name).read_bytes()).hexdigest()
    with args.output.open("x") as stream:
        stream.write(json.dumps(result, indent=2, allow_nan=False)+"\n")
