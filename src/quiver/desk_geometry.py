"""Reconstruct the archived clearance profile for one-gram properties and interface margins."""
import argparse
import json
from math import isclose, isfinite
from pathlib import Path
import numpy as np

from quiver.board_fit import write_csv
from quiver.mass_response import placed_study
from quiver.mass import inertia
from quiver.placement import centroid


def measure(name, part, printing):
    box = part.bounding_box()
    count = len(part.solids())
    if name[:4] in printing:
        part, = [s for s in part.solids() if isclose(s.volume, printing[name[:4]], rel_tol=5e-5)]
    point = np.asarray(centroid(part))
    tensor = inertia(part, 1, point)
    if not np.isfinite(point).all() or not np.isfinite(tensor).all():
        raise ValueError(f"{name}: invalid inertia")
    return dict(instance=name, assembly_solids=count, represented_solids=len(part.solids()),
                volume_mm3=round(sum(s.volume for s in part.solids()), 6),
                **{f"{axis}_{label}_mm": round(v, 7) for label, vec in
                   (("min",box.min), ("max",box.max), ("center",point)) for axis,v in zip("xyz",vec)},
                **{f"unit_I{a}{b}_mm2":round(tensor[i,j],8)
                   for i,a in enumerate("xyz") for j,b in enumerate("xyz") if i <= j})


def interfaces(parts):
    def get(key, index=1):
        obj, = [s for k,s in parts.items() if k.startswith(key) and k.endswith("-"+str(index))]
        return obj

    mount, cover = get("2312"), get("2313")
    hardware = get("2311").solids()
    board = get("3320").solids()
    for i, index in enumerate((26,27)):
        screw = hardware[index]
        if abs(screw.bounding_box().size.X - 5.7) > 1e-5:
            raise ValueError("unexpected head")
        yield f"2311 head {index}", ("1211-1", "1212-2")[i], screw, get(("1211","1212")[i], i+1)
    for i in (3,4):
        yield f"1411-{i}", "2313", get("1411",i), cover
    for i in (147,148):
        yield f"3320 guide {i}", "2312", board[i], mount
    yield "2313", "2411", cover, get("2411")


def gaps(parts):
    for left,right,a,b in interfaces(parts):
        dist = a.distance_to(b)
        if not isfinite(dist) or dist < 0:
            raise ValueError("invalid distance")
        print(left, right, dist, flush=True)
        for error in (0.05, 0.1, 0.25):
            yield dict(left=left, right=right, nominal_gap_mm=round(dist,8), assumed_each_mm=error,
                       residual_mm=round(dist-2*error,8), positive=bool(dist > 2*error))


def run(folder, out):
    out.mkdir(parents=True)
    parts = placed_study(folder)
    printing = {p["id"]:p["volume_mm3"] for p in json.loads((folder/"printing.json").read_text())["prints"]}
    rows = []
    for name, part in parts.items():
        print(name, flush=True)
        rows.append(measure(name, part, printing))
    write_csv(out/"units.csv", rows)
    write_csv(out/"gaps.csv", list(gaps(parts)))


def pocket_gaps(models):
    """Measure changed interfaces using the same body order and native transforms."""
    from build123d import import_brep
    from quiver.airframe_structure.motor_arm import assembly
    from quiver.equipment.pcb.assembly import battery_board
    from quiver.network_review import read
    from quiver.bom import REPO_ROOT

    arms = assembly.make_assembly().children[::2]
    board = battery_board().solids()
    before = read(REPO_ROOT/"verification/desk/gaps.csv")
    for key, ids, adjacent, prefix in [("2312",(147,148),board,"3320 guide "),
                                        ("2313",(3,4),[None,*arms],"1411-")]:
        model, = models.glob(key+"*.brep")
        body = import_brep(model)
        for i in ids:
            label = prefix+str(i)
            old, = {r["nominal_gap_mm"] for r in before if r["left"]==label and r["right"]==key}
            distance = adjacent[i].distance_to(body)
            if not isfinite(distance) or distance < 0:
                raise ValueError("invalid distance")
            yield dict(part=key,adjacent=label,before_mm=old,after_mm=round(distance,8),
                       delta_mm=round(distance-float(old),8),equal_side_limit_mm=round(distance/2,8))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("run",type=Path)
    cli.add_argument("--output",type=Path,required=True)
    cli.add_argument("--pockets",action="store_true")
    opt = cli.parse_args()
    if opt.pockets:
        from quiver.review_package import read_run
        if read_run(opt.run)[0] not in ("clearance-study","margin-study") or opt.output.exists():
            cli.error("choose a reviewed pocket study and fresh CSV output")
        write_csv(opt.output,list(pocket_gaps(opt.run/"models")))
    else:
        run(opt.run, opt.output)
