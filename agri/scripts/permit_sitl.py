"""Fly the spray permit script in ArduPilot's simulator and break things.

    python -m scripts.permit_sitl path/to/arducopter

Each case flies a short AUTO mission with the sprayer on, causes one failure
and measures how long the permit signal and the pump command survive it. The
"without script" case shows ArduPilot's own behaviour after a radio loss.
SPDX-License-Identifier: GPL-3.0-or-later
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ.setdefault("MAVLINK20", "1")
from pymavlink import mavutil  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
M = mavutil.mavlink
SPEEDUP = 4
CASES = {
    "radio loss": True, "spray switch off": True, "pilot takes over": True, "main battery low": True,
    "too high": True, "script stops": True, "radio loss, without script": False,
}
BASE = """
FRAME_CLASS,1
FRAME_TYPE,1
FENCE_ENABLE,0
ARMING_SKIPCHK,-1
ARMING_CHECK,0
FS_THR_ENABLE,1
FS_GCS_ENABLE,0
RTL_ALT_M,10
RNGFND1_TYPE,100
RNGFND1_ORIENT,25
RNGFND1_MIN,0.2
RNGFND1_MAX,50
BATT_LOW_VOLT,10.8
BATT_FS_LOW_ACT,2
AUTO_OPTIONS,3
RC11_OPTION,300
"""


class Sim:
    def __init__(self, binary, index, script):
        self.dir = Path(tempfile.mkdtemp(prefix="permit-"))
        spray = (ROOT / "firmware/ardupilot/params/quiver-spray.param").read_text()
        # The simulator has no CAN tank and uses its own pin numbers.
        lines = [x for x in spray.splitlines() if x and x[0] != "#" and not x.startswith(("BATT", "RELAY2_PIN"))]
        (self.dir / "p.parm").write_text(BASE + "\n".join(lines) + "\nRELAY2_PIN,1\n")
        (self.dir / "scripts").mkdir()
        if script:
            shutil.copy(ROOT / "firmware/ardupilot/scripts/spray_permit.lua", self.dir / "scripts")
        self.rc = [1500, 1500, 1000, 1500] + [1000] * 12
        self.on = True
        self.proc = subprocess.Popen(
            [str(binary), "--model", "quad", "--speedup", str(SPEEDUP), "-I", str(index), "--defaults", "p.parm"],
            cwd=self.dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        threading.Thread(target=self._radio, args=(5501 + 10 * index,), daemon=True).start()
        self.m = mavutil.mavlink_connection(f"tcp:127.0.0.1:{5760 + 10 * index}", retries=30, source_system=255)
        self.edges, self.relay, self.pump, self.mode, self.now = [], None, [], None, 0.0
        self.height, self.text = [], []

    def _radio(self, port):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        while self.on:
            s.sendto(struct.pack("<16H", *self.rc), ("127.0.0.1", port))
            time.sleep(0.02)

    def pump_messages(self, until, limit=120.0):
        """Read messages until the condition holds. Times are simulated seconds."""
        stop = time.time() + limit / SPEEDUP + 5
        while time.time() < stop:
            msg = self.m.recv_match(blocking=True, timeout=1)
            if msg is None:
                continue
            kind = msg.get_type()
            if hasattr(msg, "time_boot_ms"):
                self.now = msg.time_boot_ms / 1000
            if kind == "RELAY_STATUS":
                level = bool(msg.on & 2)
                if self.relay is not None and level != self.relay:
                    self.edges.append(self.now)
                self.relay = level
            elif kind == "SERVO_OUTPUT_RAW" and msg.port == 0:
                self.pump.append((msg.time_usec / 1e6, msg.servo9_raw))
            elif kind == "HEARTBEAT" and msg.get_srcComponent() == 1:
                self.mode = msg.custom_mode
            elif kind == "GLOBAL_POSITION_INT":
                self.height.append((self.now, msg.relative_alt / 1000))
            elif kind == "STATUSTEXT":
                self.text.append((round(self.now, 1), msg.text))
            if until():
                return True
        return False

    def wait(self, seconds):
        end = self.now + seconds
        self.pump_messages(lambda: self.now >= end, seconds + 20)

    def command(self, cmd, *p):
        self.m.mav.command_long_send(1, 1, cmd, 0, *(list(p) + [0] * (7 - len(p))))

    def set(self, name, value):
        self.m.mav.param_set_send(1, 1, name.encode(), value, M.MAV_PARAM_TYPE_REAL32)

    def upload(self, high):
        lat, lon = -35.363262, 149.165237
        g, r = M.MAV_FRAME_GLOBAL_RELATIVE_ALT, 0
        far = lat + 400 / 111320
        items = [(g, M.MAV_CMD_NAV_WAYPOINT, r, 0, lat, lon, 0), (g, M.MAV_CMD_NAV_TAKEOFF, 0, 0, 0, 0, 3),
                 (g, M.MAV_CMD_DO_CHANGE_SPEED, 1, 4, 0, 0, 0), (g, M.MAV_CMD_DO_SPRAYER, 1, 0, 0, 0, 0),
                 (g, M.MAV_CMD_NAV_WAYPOINT, 0, 0, lat + (60 if high else 200) / 111320, lon, 3),
                 (g, M.MAV_CMD_NAV_WAYPOINT, 0, 0, far, lon, 12 if high else 3),
                 (g, M.MAV_CMD_NAV_RETURN_TO_LAUNCH, 0, 0, 0, 0, 0)]
        self.m.mav.mission_count_send(1, 1, len(items))
        while True:
            q = self.m.recv_match(type=["MISSION_REQUEST", "MISSION_REQUEST_INT", "MISSION_ACK"], blocking=True, timeout=10)
            if q is None or q.get_type() == "MISSION_ACK":
                return q is not None and q.type == 0
            f, cmd, p1, p2, x, y, z = items[q.seq]
            self.m.mav.mission_item_int_send(1, 1, q.seq, f, cmd, 0, 1, p1, p2, 0, 0, int(x * 1e7), int(y * 1e7), z)

    def close(self):
        self.on = False
        self.proc.kill()
        self.proc.wait()
        shutil.rmtree(self.dir, ignore_errors=True)


def fly(binary, index, name):
    sim = Sim(binary, index, CASES[name])
    try:
        sim.m.wait_heartbeat(timeout=30)
        for mid, hz in ((M.MAVLINK_MSG_ID_RELAY_STATUS, 100), (M.MAVLINK_MSG_ID_SERVO_OUTPUT_RAW, 50),
                        (M.MAVLINK_MSG_ID_GLOBAL_POSITION_INT, 10), (M.MAVLINK_MSG_ID_EKF_STATUS_REPORT, 5)):
            sim.command(M.MAV_CMD_SET_MESSAGE_INTERVAL, mid, 1e6 / hz)
        ready = {"n": 0}

        def ekf():
            e = sim.m.messages.get("EKF_STATUS_REPORT")
            ready["n"] = ready["n"] + 1 if e is not None and e.flags & 0x10 and e.flags & 0x02 else 0
            return ready["n"] > 200
        if not sim.pump_messages(ekf, 120):
            return {"error": "position estimate never became ready"}
        if not sim.upload(name == "too high"):
            return {"error": "mission rejected"}
        sim.rc[2] = 1500
        sim.m.set_mode(3)
        sim.pump_messages(lambda: sim.mode == 3, 10)
        for _ in range(5):
            sim.command(M.MAV_CMD_COMPONENT_ARM_DISARM, 1, 21196)
            if sim.pump_messages(lambda: sim.m.motors_armed(), 10):
                break
        sim.rc[10] = 2000                       # spray switch on, after being seen off
        if not sim.pump_messages(lambda: len(sim.pump) > 50 and min(p for _, p in sim.pump[-50:]) > 1300, 60):
            return {"error": "sprayer never started", "text": sim.text[-8:]}
        sim.wait(3)
        start = sim.now
        before = [t for t in sim.edges if t > start - 2]
        if name.startswith("radio loss"):
            sim.set("SIM_RC_FAIL", 1)
        elif name == "spray switch off":
            sim.rc[10] = 1000
        elif name == "pilot takes over":
            sim.m.set_mode(5)
        elif name == "main battery low":
            sim.set("SIM_BATT_VOLTAGE", 10.0)
        elif name == "script stops":
            sim.command(M.MAV_CMD_SCRIPTING, M.SCRIPTING_CMD_STOP)
        elif name == "too high":
            sim.pump_messages(lambda: sim.height and sim.height[-1][1] > 5.0, 60)
            start = sim.now
        sim.wait(25)
        last = max([t for t in sim.edges if t >= start - 0.3], default=start)
        running = [t for t, p in sim.pump if t > start and p > 1050]
        return {"permit_hz_before": round(len(before) / 4, 1), "permit_stops_after_s": round(max(0, last - start), 2),
                "pump_command_stops_after_s": round(max(running, default=start) - start, 2),
                "watched_s": round(sim.now - start, 1), "mode_after": sim.mode,
                "messages": [t for s, t in sim.text if s >= start - 0.5 and "pray" in t][:3]}
    finally:
        sim.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("binary", type=Path)
    ap.add_argument("--only")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    names = [n for n in CASES if not args.only or args.only in n]
    with ThreadPoolExecutor(len(names)) as pool:
        jobs = {n: pool.submit(fly, args.binary.resolve(), 20 + i, n) for i, n in enumerate(names)}
        results = {n: j.result() for n, j in jobs.items()}
    for n, r in results.items():
        print(f"{n:28s} {json.dumps(r)}")
    if args.out:
        args.out.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
