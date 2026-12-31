"""Safety properties of the spray control board, read from the KiCad board file."""

import csv
import re
from pathlib import Path

import pytest

from quiver.bom import REPO_ROOT

BOARD = REPO_ROOT / "src/pcb/spray_pcb"
PUMP_SIDE = {"HV_IN", "HV_FUSED", "PUMP_P", "HV_RTN", "GATE", "GATE_RC", "SNS_M", "SNS_A", "PUMP_PWM", "ISO_3V3"}


def _blocks(text, start):
    """Yield balanced s-expressions that begin with the given text."""
    for match in re.finditer(re.escape(start), text):
        depth = quoted = 0
        first = text.index("(", match.start())
        for i in range(first, len(text)):
            c = text[i]
            if c == '"' and text[i - 1] != "\\":
                quoted ^= 1
            elif not quoted:
                depth += (c == "(") - (c == ")")
                if depth == 0:
                    yield text[first:i + 1]
                    break


@pytest.fixture(scope="module")
def parts():
    text = (BOARD / "spray_pcb.kicad_pcb").read_text()
    found = {}
    for block in _blocks(text, '\n\t(footprint "'):
        ref = re.search(r'\(property "Reference" "([^"]+)"', block)[1]
        pads = {}
        for pad in _blocks(block, '(pad "'):
            number, net = re.match(r'\(pad "([^"]*)"', pad)[1], re.search(r'\(net \d+ "([^"]*)"\)', pad)
            if number and net:
                pads[number] = net[1].lstrip("/")
        found[ref] = pads
    return found


def test_two_switches_in_series_control_the_pump(parts):
    # Driver LED current flows +5V, R11, U4, Q1, Q2, GND. SOT-23: 1 gate, 2 source, 3 drain.
    assert set(parts["R11"].values()) == {"+5V", "DRV_A"}
    assert (parts["U4"]["1"], parts["U4"]["2"]) == ("DRV_A", "DRV_K")
    assert parts["Q1"] == {"1": "PERMIT_HOLD", "2": "DRV_MID", "3": "DRV_K"}
    assert parts["Q2"] == {"1": "PUMP_EN", "2": "GND", "3": "DRV_MID"}
    # Nothing else may complete the path around either switch, and nothing else
    # may touch the driver's return. The red indicator used to hang off DRV_K,
    # which is why it meant "commanded" rather than "live"; it now runs from
    # the optocoupler that watches the pump instead.
    assert {r for r, p in parts.items() if "DRV_MID" in p.values()} == {"Q1", "Q2"}
    assert {r for r, p in parts.items() if "DRV_K" in p.values()} == {"U4", "Q1"}


def test_only_the_alternating_permit_can_hold_the_first_switch(parts):
    # The processor cannot reach this node, and the aircraft reaches it only through capacitor C7.
    assert {r for r, p in parts.items() if "PERMIT_HOLD" in p.values()} == {"D4", "C8", "R9", "Q1"}
    assert set(parts["C7"].values()) == {"HB_IN", "HB_AC"}
    assert {r for r, p in parts.items() if "HB_AC" in p.values()} == {"C7", "D4"}
    assert set(parts["R9"].values()) == {"PERMIT_HOLD", "GND"}
    assert set(parts["R10"].values()) == {"PUMP_EN", "GND"}


def test_pump_side_is_isolated_from_the_aircraft_side(parts):
    bridging = {r for r, p in parts.items()
                if set(p.values()) & PUMP_SIDE and {n for n in p.values() if not n.startswith("unconnected")} - PUMP_SIDE}
    assert bridging == {"U4", "U5", "U6", "PS2"}


def test_power_connector_polarity(parts):
    # KiCad's XT30PW footprints print "-" at pad 1 and "+" at pad 2 for both genders.
    assert parts["J2"] == {"1": "HV_RTN", "2": "HV_IN"}
    assert parts["J3"] == {"1": "HV_RTN", "2": "PUMP_P"}
    assert parts["J4"] == {"1": "PUMP_PWM", "2": "HV_RTN"}


def test_every_part_has_a_part_number(parts):
    with (BOARD / "production/bom.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert all(r["Manufacturer"] and r["MPN"] for r in rows)
    assert sum(int(r["Quantity"]) for r in rows) == len([r for r in parts if not r.startswith("H")])


def test_firmware_pins_match_the_board(parts):
    source = Path(REPO_ROOT / "agri/firmware/spray_node/src/main.cpp").read_text()
    module_pad = {35: "7", 34: "6", 32: "8", 33: "9", 25: "10", 26: "11", 27: "12", 4: "26", 21: "33", 22: "36"}
    expected = {"PIN_PERMIT": "PERMIT_SENSE", "PIN_DEMAND": "PWM_IN", "PIN_LIVE_N": "PUMP_LIVE_N",
                "PIN_ENABLE": "PUMP_EN", "PIN_PUMP": "PWM_OUT", "PIN_FLOW": "FLOW", "PIN_LEVEL": "LEVEL",
                "PIN_LED": "LED_STATUS", "PIN_CAN_TX": "CAN_TX", "PIN_CAN_RX": "CAN_RX"}
    for name, net in expected.items():
        gpio = int(re.search(rf"{name} = (?:GPIO_NUM_)?(\d+)", source)[1])
        assert parts["U1"][module_pad[gpio]] == net, name


def test_the_red_light_follows_the_pump_not_the_command(parts):
    """D5 says PUMP LIVE, so it has to be driven by what sees the pump.

    U5's optocoupler straddles the barrier and pulls PUMP_LIVE_N low while the
    pump has voltage on it. Q4 buffers that - the optocoupler cannot carry an
    LED on top of its 47 kOhm pull-up - and lights D5 from the 3.3 V rail.
    """
    assert parts["Q4"] == {"1": "PUMP_LIVE_N", "2": "+3V3", "3": "LIVE_SW"}
    assert set(parts["R12"].values()) == {"LIVE_SW", "LIVE_A"}
    assert set(parts["D5"].values()) == {"LIVE_A", "GND"}
    assert parts["U5"]["4"] == "PUMP_LIVE_N" and parts["U5"]["3"] == "GND"
    # and the indicator must not touch the command path at all
    indicator = set(parts["D5"].values()) | set(parts["R12"].values()) | set(parts["Q4"].values())
    assert not indicator & {"DRV_K", "DRV_A", "DRV_MID", "+5V"}
