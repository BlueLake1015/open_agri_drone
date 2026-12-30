"""Drive ArduPilot SITL through a complete spray mission with pymavlink.

This is the honest half of the validation: real ArduCopter firmware, real EKF,
real mission state machine, real AC_Sprayer, real failsafes - only the physics
and sensors are simulated. Everything here is exactly what you would do against
the aircraft over a telemetry link, except that we also read the simulator's
own sprayer state.

Usage
-----
    scripts/fetch_sitl.sh                       # one-off: download the binary
    python -m oad.sitl --mission out/mission.waypoints --field out/field.json

What it records
---------------
GLOBAL_POSITION_INT, VFR_HUD, SERVO_OUTPUT_RAW (pump channel), MISSION_CURRENT,
SYS_STATUS and STATUSTEXT, at the rate SITL emits them, into a CSV + a JSON
summary. `oad.logs` then turns that into an as-applied map and the tracking
metrics.
"""
from __future__ import annotations

import csv
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from pymavlink import mavutil

from .config import REPO_ROOT

DEFAULT_SITL_BIN = REPO_ROOT / "third_party" / "ardupilot_sitl" / "arducopter"


class SitlError(RuntimeError):
    pass


@dataclass
class SitlProcess:
    """A running `arducopter` SITL instance."""
    binary: Path
    workdir: Path
    home: tuple[float, float, float, float]
    model: str = "hexa"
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


def run_mission(items, *, home: tuple[float, float, float, float], params: dict[str, float],
                workdir: str | Path, binary: str | Path | None = None, speedup: int = 10,
                alt_m: float = 2.5, timeout_s: float = 1800.0, frame: str = "hexax",
                model_json: str | Path | None = None,
                base_defaults: Iterable[str | Path] = (),
                runtime_params: dict[str, float] | None = None) -> FlightRecord:
    """Start SITL, upload the mission, fly it in AUTO and record the flight.

    `params` are written to a defaults file and loaded at boot. `runtime_params`
    (wind, sensor failures, ...) are set over MAVLink once the vehicle is up.
    """
    binary = Path(binary or os.environ.get("OAD_SITL_BIN", DEFAULT_SITL_BIN))
    if not binary.exists():
        raise SitlError(f"SITL binary not found at {binary}; run scripts/fetch_sitl.sh")
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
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
                       defaults=defaults)
    rec = FlightRecord()
    with sitl:
        time.sleep(5)
        sitl.check_alive()
        v = Vehicle(f"tcp:127.0.0.1:{sitl.port}")
        for k, val in (runtime_params or {}).items():
            v.set_param(k, val)
        v.request_streams()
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
                 "groundspeed": 0.0, "throttle": 0.0, "pump_pwm": 0, "spinner_pwm": 0,
                 "mission_seq": 0, "voltage": 0.0, "current": 0.0, "mode": ""}
        pump_ch = int(params.get("SIM_SPR_PUMP", 9))
        spin_ch = int(params.get("SIM_SPR_SPIN", 10))
        start = time.time()
        in_auto = False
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
            elif typ == "SERVO_OUTPUT_RAW":
                state["pump_pwm"] = getattr(msg, f"servo{pump_ch}_raw", 0)
                state["spinner_pwm"] = getattr(msg, f"servo{spin_ch}_raw", 0)
            elif typ == "MISSION_CURRENT":
                state["mission_seq"] = msg.seq
            elif typ == "SYS_STATUS":
                state.update(voltage=msg.voltage_battery / 1000.0,
                             current=msg.current_battery / 100.0)
            elif typ == "STATUSTEXT":
                rec.texts.append((round(t, 3), msg.text))
            elif typ == "HEARTBEAT":
                state["mode"] = v.m.flightmode
                in_auto = in_auto or v.m.flightmode == "AUTO"
                armed = bool(msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
                # the mission ends with RTL; stop once it has landed and disarmed
                if in_auto and not armed and sim_t > 10:
                    break
        v.disarm()
    return rec
