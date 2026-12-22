"""Generate and validate offline traceability, service, quote and application records."""
import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path

from quiver.bom import REPO_ROOT
from quiver.desk_cost import quotes, evaluate
from quiver.inspection_review import write
from quiver.network_review import read
from quiver.review_package import read_run

DESK = REPO_ROOT/"verification/desk"
EVENT_FIELDS = ["date","serial","id","event","slot","lot","reviewer","evidence","next_review","notes"]
TRANSITIONS = {
    "receive": {None:"received"},
    "inspect": {"received":"inspected", "removed":"inspected", "inspected":"inspected"},
    "install": {"inspected":"installed"},
    "service": {"installed":"installed","inspected":"inspected"},
    "remove": {"installed":"removed"},
    "quarantine": {"received":"quarantined","inspected":"quarantined","removed":"quarantined"},
    "retire": {"received":"retired","removed":"retired","quarantined":"retired","inspected":"retired"},
}


def fingerprint(run):
    read_run(run)
    return sha256(b"".join((run/name).read_bytes() for name in
                           ("profile.yaml","design.json","bom.csv","mass/groups.yaml"))).hexdigest()


def trace(events, items, slots, as_of):
    states,occupied = {},{}
    for r in events:
        if set(r)!=set(EVENT_FIELDS) or any(v is None or v != v.strip() for v in r.values()):
            raise ValueError("incomplete or padded event record")
        serial, key, action, slot = (r[f] for f in ("serial","id","event","slot"))
        if not serial or not r["reviewer"] or not r["evidence"] or key not in items:
            raise ValueError("missing serial, evidence or part identity")
        prior = states.get(serial,{})
        when = date.fromisoformat(r["date"])
        if (when > as_of or when < prior.get("last",date.min) or key != prior.get("id",key)
                or prior.get("state") not in TRANSITIONS.get(action,{})):
            raise ValueError(f"{serial}: invalid event order or part identity")
        dest = TRANSITIONS[action][prior.get("state")]
        if action=="receive" and not r["lot"]:
            raise ValueError("receipt requires source lot")
        if action!="receive" and r["lot"] and r["lot"] != prior.get("lot"):
            raise ValueError("lot changed")
        if action=="install":
            if slot in occupied or slots.get(slot)!=key:
                raise ValueError("occupied or incorrect installation slot")
            occupied[slot] = serial
        elif action=="remove":
            if not slot or occupied.pop(slot,None)!=serial:
                raise ValueError("wrong removal location")
        elif slot != prior.get("slot",""):
            raise ValueError("unexpected service location")
        due = prior.get("due","")
        if r["next_review"]:
            if action not in ("inspect","service") or date.fromisoformat(r["next_review"]) <= when:
                raise ValueError("unexpected service date")
            due = r["next_review"]
        states[serial] = dict(serial=serial,id=key,state=dest,lot=prior.get("lot",r["lot"]),
                              slot=slot if dest=="installed" else "",last=when,due=due)
    for r in states.values():
        due = r["due"]
        review = "closed" if r["state"]=="retired" else "quarantine" if r["state"]=="quarantined" else (
            "interval unknown" if not due else "due" if date.fromisoformat(due)<=as_of else "scheduled")
        yield dict(**r,review=review)


def application():
    return [dict(**r,disposition="",evidence="",reviewer="",date="",expires="") for r in read(DESK/"application.csv")]


def assess(rows, as_of):
    results = []
    for expected,r in zip(application(),rows,strict=True):
        if (expected.keys()!=r.keys() or any(v is None for v in r.values())
                or any(r[k]!=v for k,v in expected.items() if k not in {"disposition","reviewer","date","evidence","expires"})):
            raise ValueError("application questions or order changed")
        state = "pending"
        if r["disposition"]:
            if (r["disposition"] not in ("submitted","not applicable","blocked")
                    or not all(r[k].strip() for k in ("reviewer","date","evidence"))):
                raise ValueError("unsupported disposition or missing evidence")
            when = date.fromisoformat(r["date"])
            expiry = date.fromisoformat(r["expires"]) if r["expires"] else date.max
            if when > as_of or expiry < when:
                raise ValueError("invalid application dates")
            state = "expired" if expiry < as_of else r["disposition"]
        results.append(dict(id=r["id"],state=state,status="HOLD"))
    return results


def setup(run, output):
    import csv
    name, items = read_run(run)
    output.mkdir(parents=True)
    (output/"revision.json").write_text(json.dumps(dict(profile=name,revision=fingerprint(run)),indent=2)+"\n")
    with (output/"events.csv").open("x",newline="") as stream:
        csv.writer(stream,lineterminator="\n").writerow(EVENT_FIELDS)
    write(output/"quotes.csv",list(quotes(items)))
    write(output/"application.csv",application())
    write(output/"slots.csv",[dict(slot=r["instance"],id=r["instance"][:4],type="CAD instance")
                              for r in read(run/"mass/instances.csv")])


def review(run, source, output, as_of):
    name,items = read_run(run)
    if json.loads((source/"revision.json").read_text()) != dict(profile=name,revision=fingerprint(run)):
        raise ValueError("records do not belong to this configuration")
    slots = {r["instance"]:r["instance"][:4] for r in read(run/"mass/instances.csv")}
    if read(source/"slots.csv") != [dict(slot=k,id=v,type="CAD instance") for k,v in slots.items()]:
        raise ValueError("slot catalog changed")
    if (source/"events.csv").read_text().splitlines()[:1] != [",".join(EVENT_FIELDS)]:
        raise ValueError("incorrect event log header")
    state = list(trace(read(source/"events.csv"),items,slots,as_of))
    offers = list(evaluate(items,read(source/"quotes.csv"),as_of))
    if {r["id"] for r in offers}!={r["id"] for r in quotes(items)}:
        raise ValueError("missing RFQ lines")
    assessment = assess(read(source/"application.csv"),as_of)
    output.mkdir(parents=True)
    if state:
        write(output/"service.csv",state)
    write(output/"pricing.csv",offers)
    write(output/"application.csv",assessment)
    summary = dict(status="HOLD",as_of=as_of.isoformat(),revision=fingerprint(run),assets=len(state),
                   installed=sum(r["state"]=="installed" for r in state),slots=len(slots),
                   pending=sum(r["state"]=="pending" for r in assessment),
                   comparable_offers=sum(r["status"]=="comparison only" for r in offers))
    (output/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("run",type=Path)
    cli.add_argument("--output",type=Path,required=True)
    cli.add_argument("--returned",type=Path)
    cli.add_argument("--as-of",type=date.fromisoformat,default=date.today())
    opt=cli.parse_args()
    if opt.returned:
        print(review(opt.run,opt.returned,opt.output,opt.as_of))
    else:
        setup(opt.run,opt.output)
