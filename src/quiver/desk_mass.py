"""Partial mass and inertia intervals from the archived CAD unit tensors, no airworthiness inference."""
import argparse
from itertools import product
import json
from pathlib import Path
import numpy as np

from quiver.bom import REPO_ROOT
from quiver.distribution import combine
from quiver.network_review import read

BASE = REPO_ROOT/"verification/clearance-study"


def inventory(units):
    rows = read(BASE/"instances.csv")
    if len(units)!=len(rows) or [r["instance"] for r in units]!=[r["instance"] for r in rows]:
        raise ValueError("unexpected assembly inventory")
    printing = json.loads((BASE/"printing.json").read_text())
    prints = {p["id"]:p for p in printing["prints"]}
    for row,unit in zip(rows,units,strict=True):
        key = row["instance"][:4]
        point = np.array([float(unit[f"{k}_center_mm"]) for k in "xyz"])
        tensor = np.array([[float(unit["unit_I"+"xyz"[min(i,j)]+"xyz"[max(i,j)]+"_mm2"])
                            for i in range(3)] for j in range(3)])
        if (not np.isfinite(point).all() or not np.isfinite(tensor).all()
                or np.linalg.eigvalsh(tensor).min() < -1e-6):
            raise ValueError("invalid unit properties")
        mass = float(row["mass_g"]) if row["mass_g"] else None
        if key in prints:
            mass = prints[key]["solid_g"]
        yield row["instance"],mass,point,tensor,prints[key]["grids"][-1]["core_fraction"] if key in prints else None


def mass_terms(parts, fill, fraction, motor, battery, extra=None):
    if (not np.isfinite([fill,fraction,motor,battery]).all() or not 0<=fill<=1
            or not 0<fraction<1 or min(motor,battery)<=0):
        raise ValueError("invalid mass assumptions")
    overrides = dict(extra or {})
    terms, missing = [],[]
    for name,mass,point,unit,core in parts:
        key = name[:4]
        if core is not None:
            mass *= 1-(1-fill)*core
        elif key in ("3111","3112","3122"):
            mass = motor*(1-fraction if key=="3111" else fraction)
        elif key=="3210":
            mass = 190
        elif key=="3410":
            mass = battery
        if mass is None:
            mass = overrides.pop(name,None)
        if mass is None:
            missing.append(name)
        else:
            terms.append((mass,point,unit*mass))
    if overrides:
        raise ValueError("unknown or already accounted instance")
    return terms, missing


def calculate(parts, fill, fraction, motor, battery, extra=None):
    terms, missing = mass_terms(parts, fill, fraction, motor, battery, extra)
    return dict(included=len(terms),missing=missing,**combine(terms))


def analyze(units, extra=None):
    parts = list(inventory(units))
    baseline = json.loads((BASE/"distribution.json").read_text())
    for trial in baseline["trials"]:
        result = calculate(parts,trial["fill"],trial["propeller_share"],748,11400)
        if (result["missing"] != baseline["missing"]
                or abs(result["subtotal_g"]-trial["subtotal_g"]) > .001
                or not np.allclose(result["centroid_mm"],trial["centroid_mm"],atol=.00002)
                or not np.allclose(result["tensor_kg_m2"],trial["tensor_kg_m2"],atol=1e-7)):
            raise ValueError("one-gram reconstruction differs from archived distribution")
    cases=[]
    for fill,fraction,motor,battery in product((0,.2,1),(.1,.2,.3),(738,748,758),(11300,11400,11500,11700)):
        row = calculate(parts,fill,fraction,motor,battery,extra)
        cases.append(dict(fill=fill,propeller_share=fraction,motor_set_g=motor,battery_g=battery,
                          subtotal_g=row["subtotal_g"],centroid_mm=row["centroid_mm"],principal_kg_m2=row["principal_kg_m2"]))
    bounds = {}
    for key in ("subtotal_g","centroid_mm","principal_kg_m2"):
        values = np.asarray([c[key] for c in cases])
        bounds[key] = dict(low=values.min(axis=0).tolist(),high=values.max(axis=0).tolist())
    return dict(scope="Sensitivity grid for partial CAD inventory. No complete mass or payload inference.",
                cases=cases, included=row["included"], missing=row["missing"], bounds=bounds)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("units",type=Path)
    cli.add_argument("--overrides",type=Path)
    cli.add_argument("--output",type=Path,required=True)
    opt = cli.parse_args()
    extra = {}
    if opt.overrides:
        for r in read(opt.overrides):
            if not r["mass_g"].strip() and not r["source"].strip():
                continue
            if r["instance"] in extra or not r["source"].strip():
                raise ValueError("duplicate or undocumented override")
            extra[r["instance"]] = float(r["mass_g"])
    result = analyze(read(opt.units),extra)
    if opt.overrides:
        result["inputs"] = read(opt.overrides)
    with opt.output.open("x") as f:
        f.write(json.dumps(result, indent=2, allow_nan=False)+"\n")
    print(result["bounds"])
