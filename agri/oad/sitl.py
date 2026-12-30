"""Drive ArduPilot SITL through a complete spray mission with pymavlink.

This is the honest half of the validation: real ArduCopter firmware, real EKF,
real mission state machine, real AC_Sprayer, real failsafes - only the physics
and sensors are simulated. Everything here is exactly what you would do against
the aircraft over a telemetry link, except that we also read the simulator's
own sprayer state.

Usage
-----
    scripts/fetch_sitl.sh                       # one-off: get a binary
    python scripts/run_mission.py --field fields/demo_40x24.yaml --out out/demo
    python scripts/run_mission.py --field fields/demo_40x24.yaml --failure radio_loss

What it records
---------------
Position, speed, throttle, the pump demand, the permit relay, the main battery
and the tank, at the rate SITL emits them, into a CSV plus the status messages
and a list of what happened when. `oad.logs` turns that into an as-applied map
and the tracking metrics; `FlightRecord.failure_response` says how long the
pump kept running after a failure.
"""
from __future__ import annotations

import csv
import json
import math
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from pymavlink import mavutil

from .config import REPO_ROOT

DEFAULT_SITL_BIN = REPO_ROOT / "third_party" / "ardupilot_sitl" / "arducopter"


class SitlError(RuntimeError):
    pass


class RcSource:
    """A simulated transmitter: UDP frames of 16 channels at 50 Hz.

    SITL listens on 5501 + 10 * instance. Without this the aircraft has no
    radio at all, so the spray switch cannot be turned on and "what happens
    when the radio fails" has no before state to compare with. Stopping the
    stream is exactly what a radio failure looks like to the autopilot.
    """

    def __init__(self, instance: int = 0, channels: list[int] | None = None):
        self.port = 5501 + 10 * instance
        # sticks centred with the throttle down, which is how a pilot arms:
        # ArduPilot refuses to arm while the throttle stick is off its stop
        self.channels = channels or ([1500, 1500, 1000, 1500] + [1000] * 12)
        self.sending = False
        self._thread: threading.Thread | None = None

    def set(self, channel: int, value: int) -> None:
        """Set one 1-based channel."""
        self.channels[channel - 1] = value

    def _run(self) -> None:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        while self.sending:
            s.sendto(struct.pack("<16H", *self.channels), ("127.0.0.1", self.port))
            time.sleep(0.02)
        s.close()

    def start(self) -> "RcSource":
        self.sending = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self.sending = False
        if self._thread:
            self._thread.join(timeout=2)


@dataclass
class SitlProcess:
    """A running `arducopter` SITL instance."""
    binary: Path
    workdir: Path
    home: tuple[float, float, float, float]
    model: str = "quad"
    speedup: int = 10
    instance: int = 0
    defaults: list[Path] = field(default_factory=list)
    proc: subprocess.Popen | None = None

    @property
    def port(self) -> int:
        return 5760 + 10 * self.instance

    def check_alive(self) -> None:
        if self.proc is not None and self.proc.poll() is not None:
            tail = (self.workdir / "sitl.out").read_text().strip().splitlines()[-6:]
            raise SitlError("SITL exited early:\n  " + "\n  ".join(tail))

    def start(self) -> "SitlProcess":
        self.workdir.mkdir(parents=True, exist_ok=True)
        for f in ("eeprom.bin",):   # fresh parameter storage every run
            (self.workdir / f).unlink(missing_ok=True)
        cmd = [str(self.binary), "--model", self.model, "--speedup", str(self.speedup),
               "-I", str(self.instance),
               "--home", ",".join(str(v) for v in self.home)]
        if self.defaults:
            cmd += ["--defaults", ",".join(str(Path(d).resolve()) for d in self.defaults)]
        log = open(self.workdir / "sitl.out", "w")
        self.proc = subprocess.Popen(cmd, cwd=self.workdir, stdout=log, stderr=subprocess.STDOUT,
                                     start_new_session=True)
        return self

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()


# ---------------------------------------------------------------------------
class Vehicle:
    """Thin, explicit MAVLink client - no magic, so it doubles as a tutorial."""

    def __init__(self, url: str, timeout: float = 60.0):
        self.m = mavutil.mavlink_connection(url, source_system=250)
        if not self.m.wait_heartbeat(timeout=timeout):
            raise SitlError(f"no heartbeat on {url}")
        self.target = (self.m.target_system, self.m.target_component)

    # -- parameters -------------------------------------------------------
    def set_param(self, name: str, value: float, timeout: float = 5.0, retries: int = 3) -> float:
        for _ in range(retries):
            self.m.mav.param_set_send(*self.target, name.encode(), float(value),
                                      mavutil.mavlink.MAV_PARAM_TYPE_REAL32)
            t0 = time.time()
            while time.time() - t0 < timeout:
                msg = self.m.recv_match(type="PARAM_VALUE", blocking=True, timeout=timeout)
                if msg and msg.param_id == name:
                    if abs(msg.param_value - float(value)) < max(1e-4, abs(value) * 1e-4):
                        return msg.param_value
                    break
        raise SitlError(f"failed to set {name}={value}")

    def get_param(self, name: str, timeout: float = 5.0) -> float:
        self.m.mav.param_request_read_send(*self.target, name.encode(), -1)
        t0 = time.time()
        while time.time() - t0 < timeout:
            msg = self.m.recv_match(type="PARAM_VALUE", blocking=True, timeout=timeout)
            if msg and msg.param_id == name:
                return msg.param_value
        raise SitlError(f"no value for {name}")

    def set_params(self, params: dict[str, float]) -> None:
        for k, v in params.items():
            self.set_param(k, v)

    # -- mission ----------------------------------------------------------
    def upload_mission(self, items: Iterable, timeout: float = 30.0) -> int:
        items = list(items)
        self.m.mav.mission_count_send(*self.target, len(items),
                                      mavutil.mavlink.MAV_MISSION_TYPE_MISSION)
        sent = set()
        t0 = time.time()
        while time.time() - t0 < timeout:
            msg = self.m.recv_match(type=["MISSION_REQUEST", "MISSION_REQUEST_INT", "MISSION_ACK"],
                                    blocking=True, timeout=timeout)
            if msg is None:
                continue
            if msg.get_type() == "MISSION_ACK":
                if msg.type != 0:
                    raise SitlError(f"mission rejected: {msg.type}")
                return len(items)
            it = items[msg.seq]
            self.m.mav.mission_item_int_send(
                *self.target, it.seq, it.frame, it.command, it.current, it.autocontinue,
                it.p1, it.p2, it.p3, it.p4,
                int(round(it.x * 1e7)), int(round(it.y * 1e7)), it.z,
                mavutil.mavlink.MAV_MISSION_TYPE_MISSION)
            sent.add(msg.seq)
        raise SitlError("mission upload timed out")

    # -- commands ---------------------------------------------------------
    def wait_ready_to_arm(self, timeout: float = 240.0) -> None:
        """Wait until prearm checks pass, collecting the reasons if they do not."""
        t0 = time.time()
        reasons: dict[str, float] = {}
        while time.time() - t0 < timeout:
            msg = self.m.recv_match(blocking=True, timeout=5)
            if msg is None:
                continue
            typ = msg.get_type()
            if typ == "STATUSTEXT" and msg.text.startswith(("PreArm", "Arm:")):
                reasons[msg.text] = time.time() - t0
            elif typ == "HEARTBEAT":
                if msg.system_status == mavutil.mavlink.MAV_STATE_STANDBY and time.time() - t0 > 10:
                    # STANDBY means prearm checks pass (ArduPilot sets it only then)
                    return
        raise SitlError("vehicle never became ready to arm; last prearm messages:\n  " +
                        "\n  ".join(sorted(reasons, key=reasons.get)[-6:]))

    def command_long(self, command: int, *params: float, timeout: float = 10.0) -> int:
        p = list(params) + [0.0] * (7 - len(params))
        self.m.mav.command_long_send(*self.target, command, 0, *p)
        t0 = time.time()
        while time.time() - t0 < timeout:
            ack = self.m.recv_match(type="COMMAND_ACK", blocking=True, timeout=timeout)
            if ack and ack.command == command:
                return ack.result
        raise SitlError(f"no ack for command {command}")

    def set_mode(self, mode: str, timeout: float = 10.0) -> None:
        mid = self.m.mode_mapping()[mode]
        self.m.set_mode(mid)
        t0 = time.time()
        while time.time() - t0 < timeout:
            hb = self.m.recv_match(type="HEARTBEAT", blocking=True, timeout=timeout)
            if hb and self.m.flightmode == mode:
                return
        raise SitlError(f"mode {mode} not accepted (still {self.m.flightmode})")

    def arm(self, force: bool = False, timeout: float = 20.0) -> None:
        r = self.command_long(mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM, 1,
                              21196 if force else 0, timeout=timeout)
        if r != 0:
            texts = []
            t0 = time.time()
            while time.time() - t0 < 3:
                msg = self.m.recv_match(type="STATUSTEXT", blocking=True, timeout=1)
                if msg and msg.text.startswith(("PreArm", "Arm:")):
                    texts.append(msg.text)
            raise SitlError(f"arm rejected (result {r}): " + "; ".join(dict.fromkeys(texts)))

    def disarm(self, force: bool = True) -> None:
        self.command_long(mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM, 0, 21196 if force else 0)

    def takeoff(self, alt_m: float) -> None:
        r = self.command_long(mavutil.mavlink.MAV_CMD_NAV_TAKEOFF, 0, 0, 0, 0, 0, 0, alt_m)
        if r != 0:
            raise SitlError(f"takeoff rejected: {r}")

    def request_streams(self, rate_hz: int = 10) -> None:
        for sid in (mavutil.mavlink.MAV_DATA_STREAM_ALL,):
            self.m.mav.request_data_stream_send(*self.target, sid, rate_hz, 1)
        for mid, hz in ((mavutil.mavlink.MAVLINK_MSG_ID_SERVO_OUTPUT_RAW, 10),
                        (mavutil.mavlink.MAVLINK_MSG_ID_GLOBAL_POSITION_INT, 10),
                        (mavutil.mavlink.MAVLINK_MSG_ID_VFR_HUD, 10),
                        (mavutil.mavlink.MAVLINK_MSG_ID_MISSION_CURRENT, 2)):
            self.m.mav.command_long_send(*self.target,
                                         mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL, 0,
                                         mid, int(1e6 / hz), 0, 0, 0, 0, 0)


# ---------------------------------------------------------------------------
@dataclass
class FlightRecord:
    rows: list[dict] = field(default_factory=list)
    texts: list[tuple[float, str]] = field(default_factory=list)
    events: list[tuple[float, str]] = field(default_factory=list)
    relay_edges: list[float] = field(default_factory=list)
    modes: list[tuple[float, str]] = field(default_factory=list)

    def event_time(self, prefix: str) -> float | None:
        return next((t for t, k in self.events if k.startswith(prefix)), None)

    def failure_response(self) -> dict[str, float | str | None]:
        """How the aircraft reacted to the injected failure.

        Measured the same way as on the bench rig in `scripts/permit_sitl.py`:
        when the permit stopped alternating, when the pump demand last sat
        above idle, and what mode the aircraft ended up in.
        """
        t0 = self.event_time("failure:")
        if t0 is None:
            return {}
        kind = next(k for t, k in self.events if t == t0 and k.startswith("failure:"))
        pump = [r["t"] for r in self.rows if r["t"] >= t0 and r.get("pump_pwm", 0) > 1050]
        edges = [t for t in self.relay_edges if t >= t0 - 0.3]
        after = [m for t, m in self.modes if t >= t0]
        return {
            "failure": kind.split(":", 1)[1],
            "at_s": round(t0, 1),
            "permit_stops_after_s": round(max(0.0, max(edges, default=t0) - t0), 2),
            "pump_demand_stops_after_s": round(max(0.0, max(pump, default=t0) - t0), 2),
            "landed": self.event_time("disarmed") is not None,
            "modes_after": list(dict.fromkeys(after)),
        }

    def write_csv(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        if not self.rows:
            p.write_text("")
            return p
        keys = list(self.rows[0].keys())
        with open(p, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(self.rows)
        return p


def write_param_file(path: str | Path, params: dict[str, float]) -> Path:
    """SITL `--defaults` file. Boot-critical parameters (FRAME_CLASS, FRAME_TYPE,
    BATT_MONITOR, RPM1_TYPE, SCR_ENABLE ...) MUST be applied this way: setting
    FRAME_CLASS over MAVLink on a running SITL hangs the simulator because the
    firmware tries to re-initialise the motors mid-flight-loop."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(f"{k} {v:g}" if isinstance(v, float) else f"{k} {v}"
                           for k, v in params.items()) + "\n")
    return p


FAILURES = {
    "none": "nothing is broken",
    "radio_loss": "the transmitter stops sending",
    "battery_low": "the main pack reads below its low threshold",
    "pilot_takeover": "the pilot switches out of AUTO",
    "script_stops": "the permit script is stopped",
}


def run_mission(items, *, home: tuple[float, float, float, float], params: dict[str, float],
                workdir: str | Path, binary: str | Path | None = None, speedup: int = 10,
                alt_m: float = 2.5, timeout_s: float = 1800.0, max_sim_s: float = 1200.0,
                frame: str = "quad",
                model_json: str | Path | None = None,
                base_defaults: Iterable[str | Path] = (),
                runtime_params: dict[str, float] | None = None,
                scripts: Iterable[str | Path] = (),
                spray_switch_ch: int = 11,
                failure: str = "none",
                failure_after_s: float = 45.0,
                instance: int = 0) -> FlightRecord:
    """Start SITL, upload the mission, fly it in AUTO and record the flight.

    `params` are written to a defaults file and loaded at boot. `runtime_params`
    (wind, sensor failures, ...) are set over MAVLink once the vehicle is up.
    `scripts` are Lua files copied into the simulated APM/scripts directory.

    A simulated transmitter runs throughout: the spray switch starts off (the
    permit script insists on seeing it off before it will allow anything) and
    is turned on once the mission is under way. `failure` then breaks one thing
    `failure_after_s` simulated seconds after spraying starts.

    The flight ends when the aircraft disarms, after `max_sim_s` SIMULATED
    seconds, or after `timeout_s` real ones. The simulated limit is the one
    that matters: an aircraft that lands but never disarms, or hovers waiting
    for a condition that will not come, otherwise runs until the wall clock
    gives up, and at 20x speed that is hours of simulated flight.
    """
    if failure not in FAILURES:
        raise ValueError(f"unknown failure {failure!r}; pick one of {sorted(FAILURES)}")
    binary = Path(binary or os.environ.get("OAD_SITL_BIN", DEFAULT_SITL_BIN))
    if not binary.exists():
        raise SitlError(f"SITL binary not found at {binary}; run scripts/fetch_sitl.sh")
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    script_dir = workdir / "scripts"
    if scripts:
        script_dir.mkdir(exist_ok=True)
        for s in scripts:
            shutil.copyfile(s, script_dir / Path(s).name)
    defaults = [Path(d).resolve() for d in base_defaults]
    defaults.append(write_param_file(workdir / "run.parm", params).resolve())
    model = frame
    if model_json is not None:
        # SITL's filesystem layer strips the leading "/" of any path the firmware
        # opens (AP_Filesystem_posix.cpp map_filename), so an absolute path to the
        # frame model panics with "failed to load". Copy it next to the running
        # binary's working directory and pass a relative name.
        local = workdir / "frame_model.json"
        shutil.copyfile(model_json, local)
        model = f"{frame}:{local.name}"
    sitl = SitlProcess(binary=binary, workdir=workdir, home=home, speedup=speedup, model=model,
                       defaults=defaults, instance=instance)
    rec = FlightRecord()
    rc = RcSource(instance).start()
    try:
        with sitl:
            time.sleep(5)
            sitl.check_alive()
            v = Vehicle(f"tcp:127.0.0.1:{sitl.port}")
            for k, val in (runtime_params or {}).items():
                v.set_param(k, val)
            v.request_streams()
            for mid, hz in ((mavutil.mavlink.MAVLINK_MSG_ID_RELAY_STATUS, 50),
                            (mavutil.mavlink.MAVLINK_MSG_ID_BATTERY_STATUS, 4)):
                v.m.mav.command_long_send(*v.target, mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL,
                                          0, mid, int(1e6 / hz), 0, 0, 0, 0, 0)
            v.wait_ready_to_arm()
            v.upload_mission(items)
            v.set_mode("GUIDED")
            v.arm()
            v.takeoff(alt_m)
            t0 = time.time()
            while time.time() - t0 < 120:
                msg = v.m.recv_match(type="GLOBAL_POSITION_INT", blocking=True, timeout=5)
                if msg and msg.relative_alt / 1000.0 > alt_m * 0.9:
                    break
            v.set_mode("AUTO")

            state = {"lat": 0.0, "lon": 0.0, "alt": 0.0, "vx": 0.0, "vy": 0.0, "vz": 0.0,
                     "groundspeed": 0.0, "throttle": 0.0, "pump_pwm": 0, "mission_seq": 0,
                     "voltage": 0.0, "current": 0.0, "consumed_mah": 0.0,
                     "tank_l": 0.0, "mode": ""}
            # the pump sits on whichever output carries function 22, k_sprayer_pump
            pump_ch = next((int(k[5:-9]) for k, val in params.items()
                            if k.startswith("SERVO") and k.endswith("_FUNCTION") and val == 22), 9)
            tank_capacity_l = float(params.get("BATT3_CAPACITY", 0)) / 1000.0
            start = time.time()
            in_auto = False
            relay_level: bool | None = None
            on_ground_since: float | None = None
            switch_on_t: float | None = None
            failed = False
            sim_t0: float | None = None
            sim_t = 0.0
            while time.time() - start < timeout_s:
                msg = v.m.recv_match(blocking=True, timeout=5)
                if msg is None:
                    continue
                # Record SIMULATED time, not wall-clock: with --speedup 20 one wall
                # second is twenty simulated seconds, and every rate (L/min, m/s)
                # computed from wall time would be wrong by that factor.
                if hasattr(msg, "time_boot_ms"):
                    if sim_t0 is None:
                        sim_t0 = msg.time_boot_ms / 1000.0
                    sim_t = msg.time_boot_ms / 1000.0 - sim_t0
                t = sim_t
                typ = msg.get_type()
                if typ == "GLOBAL_POSITION_INT":
                    state.update(lat=msg.lat / 1e7, lon=msg.lon / 1e7, alt=msg.relative_alt / 1000.0,
                                 vx=msg.vx / 100.0, vy=msg.vy / 100.0, vz=msg.vz / 100.0)
                    rec.rows.append({"t": round(t, 3), **state})
                elif typ == "VFR_HUD":
                    state.update(groundspeed=msg.groundspeed, throttle=msg.throttle)
                elif typ == "SERVO_OUTPUT_RAW" and msg.port == 0:
                    # port 1 carries outputs 17-32 in the same servoN_raw
                    # fields, so without this filter the pump reads as zero
                    state["pump_pwm"] = getattr(msg, f"servo{pump_ch}_raw", 0)
                elif typ == "MISSION_CURRENT":
                    state["mission_seq"] = msg.seq
                elif typ == "SYS_STATUS":
                    state.update(voltage=msg.voltage_battery / 1000.0,
                                 current=msg.current_battery / 100.0)
                elif typ == "BATTERY_STATUS":
                    if msg.id == 0:
                        state["consumed_mah"] = msg.current_consumed
                    elif msg.id == 2 and tank_capacity_l:      # battery 3 is the tank
                        state["tank_l"] = round(tank_capacity_l - msg.current_consumed / 1000.0, 4)
                elif typ == "RELAY_STATUS":
                    level = bool(msg.on & 2)                   # relay 2 feeds 12VSW
                    if relay_level is not None and level != relay_level:
                        rec.relay_edges.append(t)
                    relay_level = level
                elif typ == "STATUSTEXT":
                    rec.texts.append((round(t, 3), msg.text))
                elif typ == "HEARTBEAT":
                    if v.m.flightmode != state["mode"]:
                        rec.modes.append((round(t, 3), v.m.flightmode))
                    state["mode"] = v.m.flightmode
                    in_auto = in_auto or v.m.flightmode == "AUTO"
                    armed = bool(msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
                    # the mission ends with RTL; stop once it has landed and disarmed
                    if in_auto and not armed and sim_t > 10:
                        rec.events.append((round(t, 3), "disarmed"))
                        break
                # an aircraft that is down and staying down has finished, one
                # way or another: without this a simulated engine failure runs
                # until the time limit with the motors still turning
                if state["alt"] < 0.3 and in_auto:
                    on_ground_since = on_ground_since or t
                    if t - on_ground_since > 15:
                        rec.events.append((round(t, 3), "on the ground"))
                        break
                else:
                    on_ground_since = None
                if sim_t > max_sim_s:
                    rec.events.append((round(t, 3), "simulated time limit"))
                    break

                # the permit script wants to see the switch go off then on
                if in_auto and switch_on_t is None:
                    rc.set(spray_switch_ch, 2000)
                    switch_on_t = t
                    rec.events.append((round(t, 3), "spray switch on"))
                elif (not failed and failure != "none" and switch_on_t is not None
                      and t - switch_on_t > failure_after_s):
                    failed = True
                    rec.events.append((round(t, 3), f"failure:{failure}"))
                    if failure == "radio_loss":
                        rc.sending = False          # transmitter stops
                        v.m.mav.param_set_send(*v.target, b"SIM_RC_FAIL", 1,
                                               mavutil.mavlink.MAV_PARAM_TYPE_REAL32)
                    elif failure == "battery_low":
                        v.m.mav.param_set_send(*v.target, b"SIM_BATT_VOLTAGE", 44.0,
                                               mavutil.mavlink.MAV_PARAM_TYPE_REAL32)
                    elif failure == "pilot_takeover":
                        v.m.set_mode(v.m.mode_mapping()["LOITER"])
                    elif failure == "script_stops":
                        v.m.mav.command_long_send(*v.target, mavutil.mavlink.MAV_CMD_SCRIPTING, 0,
                                                  mavutil.mavlink.SCRIPTING_CMD_STOP, 0, 0, 0, 0, 0, 0)
            v.disarm()
    finally:
        rc.stop()
    return rec
