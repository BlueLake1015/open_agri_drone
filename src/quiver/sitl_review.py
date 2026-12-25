"""Build the pinned desktop simulator and compare local, disarmed parameter readbacks."""
from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.util
import json
from math import isclose
import os
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
import time

from quiver.firmware_source import RECORDS, SOURCE, verify, git
from quiver.parameter_review import PARAMS, BASE, fragment


def selection(*, expanded=False):
    """Only the previously reviewed fields. No IO, network or script configuration."""
    original = json.loads((RECORDS / "seating-review/parameters.json").read_text())
    firmware = json.loads((RECORDS / "firmware.json").read_text())
    if original["revision"] != firmware["reported_revision"]:
        raise ValueError("firmware revision has changed")
    fields = {}
    for filename, digest in original["file_sha256"].items():
        path = PARAMS / filename
        if sha256(path.read_bytes()).hexdigest() != digest or firmware["files"]["parameters/"+filename] != digest:
            raise ValueError("parameter archive changed")
        fields[filename] = fragment(path.read_text())
    selected = {name: value for name, value in fields[BASE].items()
                if name.startswith("ATC_RAT_") or name == "FRAME_CLASS"}
    if expanded:
        selected.update({name: value for name, value in fields[BASE].items()
                         if name.startswith(("ATC_", "AHRS_", "EK3_"))})
    for row in original["review"]:
        name = row["parameter"]
        selected[name] = fields[row["file"]][name]
    return {k: float(v) for k, v in sorted(selected.items())}


def run_host(binary, dialect, values, directory, instance, *, expanded=False, inventory=False, visible=False,
             model="quad", loss_trial=False, eeprom=None):
    """Send only parameter read requests to the local child. Never arm or set parameters."""
    if model not in ("quad", "x") or (loss_trial and not inventory):
        raise ValueError("unsupported simulator trial")
    directory.mkdir()
    if eeprom is not None:
        if not inventory or not eeprom.is_file() or not eeprom.stat().st_size:
            raise ValueError("expected a previous simulator storage image")
        shutil.copyfile(eeprom, directory / "eeprom.bin")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(0.5)
        argv = [binary, "-I", str(instance), "--model", model, "--speedup", "3",
                "--serial0", f"udpclient:127.0.0.1:{sock.getsockname()[1]}",
                "--serial1", "none", "--serial2", "none", "--unhide-groups"]
        if visible:
            argv.remove("--unhide-groups")
        if values:
            (directory / "trial.parm").write_text("".join(f"{k} {int(v)}\n" if v.is_integer()
                                                         else f"{k} {v}\n" for k, v in values.items()))
            argv += ["--defaults", "trial.parm"]
        parser = dialect.MAVLink(None, srcSystem=255, srcComponent=190)
        parser.robust_parsing = True  # SITL emits a text preamble.
        seen, states = {}, set()
        keys = selection(expanded=expanded)
        if inventory:
            keys = {k: None for p in PARAMS.glob("*.param") for k in fragment(p.read_text())}
        if loss_trial:
            keys.update({"SIM_GPS1_ENABLE": None, "SIM_GPS2_ENABLE": None})
        dropped = set()
        attempts = dict.fromkeys(keys, 0)
        types = {}
        standby = 0
        with (directory / "host.log").open("w") as log:
            proc = subprocess.Popen(argv, cwd=directory, stdout=log, stderr=subprocess.STDOUT)
            try:
                until = time.monotonic() + (90 if inventory else 40)
                while time.monotonic() < until and proc.poll() is None:
                    try:
                        packet, peer = sock.recvfrom(65535)
                    except TimeoutError:
                        continue
                    if peer[0] != "127.0.0.1":
                        raise ValueError("unexpected simulator endpoint")
                    for msg in parser.parse_buffer(packet) or []:
                        if msg.get_srcComponent() != 1:
                            continue
                        if msg.get_type() == "HEARTBEAT":
                            if msg.base_mode & dialect.MAV_MODE_FLAG_SAFETY_ARMED:
                                raise ValueError("unexpected armed simulator")
                            states.add(msg.system_status)
                            if msg.system_status == dialect.MAV_STATE_STANDBY:
                                standby += 1
                                pending = sorted(keys.keys()-seen.keys(), key=lambda k: (attempts[k], k))
                                if inventory and standby >= 5 and all(attempts[k] >= 3 for k in pending):
                                    if len(seen) < len(keys)//2:
                                        raise ValueError("insufficient inventory responses")
                                    return dict(armed=False, standby_confirmed=True, received=dict(sorted(seen.items())),
                                                types=dict(sorted(types.items())), missing=sorted(pending),
                                                **({"dropped": sorted(dropped)} if loss_trial else {}))
                                for key in pending[:10]:
                                    attempts[key] += 1
                                    request = parser.param_request_read_encode(msg.get_srcSystem(), 1, key.encode(), -1)
                                    sock.sendto(request.pack(parser), peer)
                                    parser.seq = (parser.seq+1) % 256
                        elif msg.get_type() == "PARAM_VALUE" and msg.param_id in keys and standby:
                            # Ignore one response per key, continuing to monitor every heartbeat.
                            if loss_trial and msg.param_id not in dropped:
                                dropped.add(msg.param_id)
                                continue
                            seen[msg.param_id] = msg.param_value
                            types[msg.param_id] = msg.param_type
                    if not inventory and standby >= 5 and seen.keys() == keys.keys():
                        return dict(states=sorted(states), standby_confirmed=True, armed=False,
                                    received=dict(sorted(seen.items())))
                raise ValueError(f"SITL incomplete, states {states}, missing {sorted(keys.keys()-seen.keys())}")
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()


def study(output, python, jobs, *, expanded=False, catalog=False, groups=False):
    firmware = json.loads((RECORDS / "firmware.json").read_text())
    verify(SOURCE, firmware, json.loads((RECORDS / "firmware-source.json").read_text()))
    if git(SOURCE, "status", "--porcelain", "--ignored") or git(
            SOURCE, "submodule", "foreach", "--quiet", "--recursive", "git status --porcelain --ignored"):
        raise ValueError("unexpected build products in verified checkout")
    output.mkdir(parents=True)
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    # Waf embeds this in two SITL resource names. Preserve real source revision metadata.
    env["AP_BUILD_ROOT"] = "."
    env["PATH"] = str(python.absolute().parent) + os.pathsep + env["PATH"]
    with TemporaryDirectory(dir=SOURCE.parent) as tmp:
        host = shutil.copytree(SOURCE, Path(tmp)/"source")
        mav = host / "modules/mavlink"
        dialect_path = Path(tmp)/"dialect.py"
        with (output / "build.log").open("w") as log:
            for command in (["./waf", "configure", "--board", "sitl", "--no-submodule-update"],
                            ["./waf", "copter", f"-j{jobs}"]):
                subprocess.run(command, cwd=host, env=env, check=True, stdout=log, stderr=subprocess.STDOUT)
            subprocess.run([python.absolute(), "-B", mav/"pymavlink/tools/mavgen.py", "--lang", "Python3",
                            "--wire-protocol=2.0", "--output", dialect_path,
                            mav/"message_definitions/v1.0/ardupilotmega.xml"], env=env | {"PYTHONPATH": str(mav)},
                           cwd=host, check=True, stdout=log, stderr=subprocess.STDOUT)
        if groups:
            from quiver.group_inventory import run
            run(host/"build/sitl/bin/arducopter",dialect_path,output/"groups")
        spec = importlib.util.spec_from_file_location("sitl_dialect", dialect_path)
        dialect = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dialect)
        binary = host / "build/sitl/bin/arducopter"
        values = selection(expanded=expanded)
        baseline = run_host(binary, dialect, {}, output/"baseline", 121, expanded=expanded)
        trial = run_host(binary, dialect, values, output/"selected", 122, expanded=expanded)
        result = dict(revision=firmware["reported_revision"], model="SITL quad, disarmed, unhidden groups",
                      scope="Storage and standby only. No target IO or full PT3 parameter load.",
                      requested=values, baseline=baseline, trial=trial,
                      mismatched=[k for k, v in values.items()
                                  if not isclose(v, trial["received"][k], rel_tol=1e-6, abs_tol=1e-9)])
        if catalog:
            for label, visible, instance in [("visible", True, 123), ("unhidden", False, 124)]:
                result[label] = run_host(binary, dialect, {}, output/label, instance,
                                         inventory=True, visible=visible)
            result["scope"] += " Inventory requests use fresh default storage only."
        (output / "sitl.json").write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
        return int(bool(result["mismatched"]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--python", type=Path, required=True, help="Python in the pinned Waf environment")
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--expanded", action="store_true", help="include archived ATC, AHRS and EK3 fields")
    cli.add_argument("--catalog", action="store_true", help="query all archived names in two fresh default instances")
    cli.add_argument("--groups",action="store_true",help="also compare five sets of simulator groups")
    cli.add_argument("--jobs", type=int, default=4)
    args = cli.parse_args()
    if args.jobs < 1:
        cli.error("jobs must be positive")
    raise SystemExit(study(args.output.absolute(), args.python, args.jobs, expanded=args.expanded, catalog=args.catalog, groups=args.groups))
