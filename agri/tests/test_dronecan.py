"""Decode the spray board's CAN frames with the reference DroneCAN library."""
import math
import shutil
import subprocess

import pytest

from oad.config import REPO_ROOT

dronecan = pytest.importorskip("dronecan")
NODE = REPO_ROOT / "firmware" / "spray_node"


@pytest.fixture(scope="module")
def frames():
    if shutil.which("make") is None:
        pytest.skip("no C++ toolchain")
    subprocess.run(["make", "-s", "tools"], cwd=NODE, check=True)
    out = subprocess.run([NODE / "build" / "can_dump"], capture_output=True, text=True, check=True).stdout
    groups = {}
    for line in out.splitlines():
        tag, can_id, data = line.split()
        groups.setdefault(tag, []).append(
            dronecan.transport.Frame(int(can_id, 16), bytes.fromhex(data), canfd=False))
    return groups


def decode(group):
    transfer = dronecan.transport.Transfer()
    transfer.from_frames(group)      # checks the CRC, toggle bits and order
    return transfer


def test_node_status(frames):
    t = decode(frames["status"])
    assert t.source_node_id == 60
    assert (t.payload.uptime_sec, t.payload.health, t.payload.mode) == (123456, 1, 0)
    assert t.payload.vendor_specific_status_code == 0x0204


def test_tank_reads_as_a_battery(frames):
    m = decode(frames["tank"]).payload
    assert m.battery_id == 60 and m.state_of_charge_pct == 42
    assert math.isclose(m.current, 80.6, abs_tol=0.1)          # litres per hour
    assert math.isclose(m.remaining_capacity_wh, 2.1, abs_tol=0.01)
    assert m.voltage == 12 and bytes(m.model_name) == b"SPRAY TANK"


def test_fault_reads_as_low_voltage(frames):
    m = decode(frames["fault"]).payload
    assert m.voltage == 2 and m.state_of_charge_pct == 0


def test_node_info_answers_only_its_own_request(frames):
    t = decode(frames["info"])
    assert t.service_not_message and not t.request_not_response
    assert (t.source_node_id, t.dest_node_id, t.transfer_id) == (60, 10, 5)
    assert bytes(t.payload.name) == b"org.openagridrone.spray"
    assert bytes(t.payload.hardware_version.unique_id) == bytes(range(1, 17))
    assert t.payload.status.uptime_sec == 99
    assert "other" not in frames
