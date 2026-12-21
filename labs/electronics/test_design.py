"""Test the lesson's independent connectivity and BOM checks."""
from xml.etree import ElementTree as ET

import pytest

from .check_design import check_netlist


@pytest.fixture
def position_export(tmp_path):
    """Minimal equivalent of the KiCad XML export, with independent pin mapping."""
    root = ET.Element("export")
    parts = ET.SubElement(root, "components")
    for ref, value, footprint in [
        ("J1", "PROBES", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical"),
        ("RV1", "10k", "Potentiometer_THT:Potentiometer_Bourns_3296W_Vertical"),
    ]:
        comp = ET.SubElement(parts, "comp", ref=ref)
        ET.SubElement(comp, "value").text = value
        ET.SubElement(comp, "footprint").text = footprint
    nets = ET.SubElement(root, "nets")
    for number, name in enumerate(("A", "W", "B"), 1):
        net = ET.SubElement(nets, "net", name=f"/{name}")
        for ref in ("J1", "RV1"):
            ET.SubElement(net, "node", ref=ref, pin=str(number))
    xml = tmp_path / "example.xml"
    ET.ElementTree(root).write(xml)
    return xml


def test_known_good(position_export):
    check_netlist("position", position_export)


def test_wrong_wiper_pin(position_export):
    doc = ET.parse(position_export)
    doc.find("./nets/net[@name='/W']/node[@ref='RV1']").set("pin", "3")
    doc.write(position_export)
    with pytest.raises(ValueError, match="connections"):
        check_netlist("position", position_export)


def test_wrong_value(position_export):
    doc = ET.parse(position_export)
    doc.find("./components/comp[@ref='RV1']/value").text = "100k"
    doc.write(position_export)
    with pytest.raises(ValueError, match="bom.csv"):
        check_netlist("position", position_export)
