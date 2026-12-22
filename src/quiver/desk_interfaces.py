"""Reconcile schematic contact families and the read-only SITL name inventory."""
from collections import defaultdict
import argparse
import json
from math import isclose, isfinite
from pathlib import Path

from quiver.board_fit import write_csv
from quiver.network_review import read, schematic
from quiver.parameter_review import BASE, PARAMS, fragment, overlay_report
from quiver.sitl_review import RECORDS, selection

WIDTH = {2:8, 4:16, 6:32}


def parameter_matrix(result):
    fields = selection(expanded=True)
    records = {p.name:fragment(p.read_text()) for p in PARAMS.glob("*.param")}
    names = set().union(*(r.keys() for r in records.values()))
    if (result["revision"] != json.loads((RECORDS/"firmware.json").read_text())["reported_revision"]
            or result["requested"] != fields or result["mismatched"]):
        raise ValueError("firmware snapshot changed")
    for mode in ("baseline","trial","visible","unhidden"):
        data = result[mode]
        values = data["received"]
        if (data["armed"] is not False or data["standby_confirmed"] is not True
                or not all(isfinite(x) for x in values.values())):
            raise ValueError("invalid disarmed inventory")
        if mode in ("baseline","trial"):
            if set(values) != fields.keys() or (mode == "trial" and any(
                    not isclose(v,values[k],rel_tol=1e-6,abs_tol=1e-9) for k,v in fields.items())):
                raise ValueError("changed selected trials")
        elif (set(values) != data["types"].keys() or set(values) - names
              or sorted(names-values.keys()) != data["missing"]):
            raise ValueError("incomplete name accounting")
    rows = []
    for mode in ("visible","unhidden"):
        for combination in overlay_report(records):
            if combination["conflicts"]:
                raise ValueError("ambiguous archive")
            selected = records[BASE].copy()
            for extra in combination["overlays"]:
                selected.update(records[extra])
            types = result[mode]["types"]
            bad = []
            for name in sorted(selected.keys() & types.keys()):
                value, code = selected[name], types[name]
                if code in WIDTH:
                    limit = 2**(WIDTH[code]-1)
                    if value != value.to_integral_value() or not -limit <= value < limit:
                        bad.append(name)
                elif code != 9 or not abs(value) <= 3.40282346e38:
                    bad.append(name)
            missing = sorted(selected.keys()-types.keys())
            rows.append(dict(mode=mode,extras=" + ".join(combination["overlays"]) or "base only",
                             unique_names=len(selected),answered=len(selected)-len(missing),
                             unanswered=" ".join(missing),type_flags=" ".join(bad),
                             review="static overlays against simulator defaults only"))
    return rows


def contact_families(folder):
    """Match both U features for each distinct J1 net, independently for each harness."""
    _, attach = schematic(folder/"attach_pcb.xml")
    _, main = schematic(folder/"main_pcb.xml")
    groups = defaultdict(list)
    for (ref,pin), net in attach.items():
        groups[net].append((ref,pin))
    if len(groups) != 10:
        raise ValueError("attachment interface changed")
    rows = read(folder/"harness-pins.csv")
    for key in ["HAR-0012","HAR-0013","HAR-0014"]:
        wires = [r for r in rows if r["id"] == key]
        if sorted(int(r["contact"]) for r in wires) != list(range(1,13)):
            raise ValueError("incorrect attachment harness contacts")
        for net, members in sorted(groups.items()):
            features = sorted(int(r[1:]) for r,p in members if r.startswith("U") and p=="1")
            if len(features)!=2 or features[1]-features[0]!=10:
                raise ValueError("unmatched spring and target features")
            pins = {p for r,p in members if r=="J1"}
            selected = [r for r in wires if r["contact"] in pins]
            if not selected or any(main[r["ref"],r["pin"]] != r["source_net"] or r["destination_net"] != net
                                   for r in selected):
                raise ValueError("stale net or cable assignment")
            source = {r["source_net"] for r in selected}
            flag = "review both ends"
            if len(source)>1:
                flag = "distinct source nets reach one peer net"
            elif any(s.startswith("unconnected-") for s in source):
                flag = "unused source reaches named peer rail"
            elif len(selected)>1:
                flag = "shared peer net, check termination"
            yield dict(id=key,attachment_net=net,source=" | ".join(sorted(source)),
                       j1_count=len(pins),terminal="U"+str(features[0]),target="U"+str(features[1]),finding=flag)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("boards",type=Path)
    cli.add_argument("sitl",type=Path)
    cli.add_argument("--output",type=Path,required=True)
    args = cli.parse_args()
    args.output.mkdir(parents=True)
    write_csv(args.output/"contacts.csv",list(contact_families(args.boards)))
    write_csv(args.output/"configurations.csv",parameter_matrix(json.loads(args.sitl.read_text())))
