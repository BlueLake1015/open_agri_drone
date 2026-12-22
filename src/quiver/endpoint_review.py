"""Cross-check a limited set of documented external ports, without inferring wiring."""
import re

# Source pin numbers in supplier documentation, kept separate from board labels.
HOLYBRO = ("https://docs.holybro.com/gps-and-rtk-system/"
           "h-rtk-neo-f9p-series-rm3100-compass/neo-f9p-module-pinout")
CUBEPILOT = "https://github.com/CubePilot/cubepilot-docs/blob/master/cubenode/cubenode-eth/specifications.md"
MATEKSYS = "https://www.mateksys.com/?portfolio=m9n-g4-3100"
PHOENIX = "https://www.phoenixcontact.com/en-us/products/pcb-header-ptsm-05-5-hh0-25-smd-wh-r32-1814948"
SIYI = "https://res.siyi.biz/oss/other/2026/11/17/HM30_User_Manual_v1_8_f2c6af06.pdf#page=19"
# These are drawing positions. They are intentionally separate from numbered device contacts.
HM30_VIEWS = {19: ("J15", "UART", ("NC", "GND", "TX", "RX")),
              20: ("J17", "S.Bus", ("NC", "GND", "S.Bus"))}
CAN = ("5V", "CAN_H", "CAN_L", "GND")
# Ordered by contact number, starting at 1. No assumption of cable orientation.
PORTS = {
    21: ("J7", "3250", "NEO-F9P CAN 1", CAN, HOLYBRO),
    22: ("J9", "3251", "M9N-G4-3100", (), MATEKSYS),
    23: ("J35", "3201", "CubeNode ETH CAN", CAN, CUBEPILOT),
    24: ("J36", "3201", "CubeNode ETH Ethernet", ("RX+", "RX-", "GND", "TX+", "TX-"), CUBEPILOT),
    25: ("J41", "3201", "CubeNode ETH serial", ("5V", "TX", "RX", "CTS", "RTS", "GND"), CUBEPILOT),
}
ESC = {8: "J23", 9: "J27", 10: "J32", 11: "J40"}


def role_review(net, peer):
    """Report label relationships only. Never assign cable contacts."""
    name = net.removeprefix("/").removeprefix("+")
    if not name or not peer:
        return "unverified"
    if re.fullmatch(r"CAN\d+_[HL]", name):
        name = re.sub(r"\d+", "", name)
    serial = re.fullmatch(r"UART\d+_(TX|RX|CTS|RTS)_TEL\d+", name)
    if serial:
        other = {"TX": "RX", "RX": "TX", "CTS": "RTS", "RTS": "CTS"}
        if serial[1] == peer:
            return "same serial role"
        if other[serial[1]] == peer:
            return "complementary serial labels"
    if re.fullmatch(r"ETH\d+_\d+[AB][+-]", name) and peer in ("RX+", "RX-", "TX+", "TX-"):
        return "pair role unresolved" if name[-1] == peer[-1] else "polarity differs"
    return "same role" if name == peer else "role differs"


def compare_hm30(key, rows, item, headers):
    """Report both interpretations of the unnumbered drawing without choosing an orientation."""
    supported = any(s.name == "SIYI" and s.part_number == "HM30 Standard Combo" for s in item.suppliers)
    issues = [] if supported else ["device outside reference"]
    if key == 18:
        if headers.get("J14") != "XT30PW-F" or sorted(r["pin"] for r in rows) != ["N", "P"]:
            issues.append("J14 connector mismatch")
        if any(r["contact"] != "Unverified" for r in rows):
            issues.append("unsupported HM30 power contact assignment")
        return [], issues + ["power cable unverified"]
    ref, port, view = HM30_VIEWS[key]
    expected = sorted(str(i + 1) for i in range(len(view)))
    if (any(r["ref"] != ref or r["board"] != "main_pcb" for r in rows)
            or any(sorted(r[k] for r in rows) != expected for k in ("contact", "pin"))):
        return [], issues + ["incomplete or repeated port contacts"]
    records = []
    if supported:
        for direction, labels in (("left to right", view), ("right to left", view[::-1])):
            for row in rows:
                role = labels[int(row["contact"]) - 1]
                net = row["source_net"]
                comparison = role_review(net, role)
                if net.startswith("unconnected-") and role == "NC":
                    comparison = "both unused"
                if net == "/IO_PPM_INPUT_AND_SBUS_INPUT" and role == "S.Bus":
                    comparison = "matching signal label"
                records.append([row["id"], ref, row["pin"], net, f"HM30 {port} view {direction}",
                                row["contact"], role, comparison, SIYI])
    return records, issues + ["connector view unresolved"]


def compare_endpoint(key, rows, items, headers, from_labels):
    """Attach supplier evidence only to the supported device and board revisions."""
    if key == 18 or key in HM30_VIEWS:
        return compare_hm30(key, rows, items["3280"], headers)
    if key not in PORTS and key not in ESC:
        return [], []
    issues = []
    if key in ESC:
        ref = ESC[key]
        title, contacts, url = "ESC lead, board plug only", (), PHOENIX
        if headers.get(ref) != "1814948" or from_labels != ["1704858"]:
            issues.append("ESC connector mismatch")
    else:
        ref, part_id, title, contacts, url = PORTS[key]
        item = items[part_id]
        if key == 21:
            supported = (item.design_ref.endswith("3250_gnss_holybro_neo_f9p.step") and
                         any("SKU 12072" in (s.part_number or "") for s in item.suppliers))
        elif key == 22:
            supported = any(s.part_number == "M9N-G4-3100" for s in item.suppliers)
        else:
            supported = any("irlock.com/products/cube-node-eth?" in (s.url or "") for s in item.suppliers)
        if not supported:
            title, contacts, url = "unreviewed device selection", (), ""
            issues.append("device outside reference")
    if not rows or any(row["board"] != "main_pcb" or row["ref"] != ref for row in rows):
        return [], issues + ["endpoint reference mismatch"]
    if contacts:
        expected = sorted(str(i + 1) for i in range(len(contacts)))
        if any(sorted(row[field] for row in rows) != expected for field in ("pin", "contact")):
            issues.append("incomplete or repeated port contacts")
    records = []
    for row in rows:
        number = row["contact"]
        peer = contacts[int(number) - 1] if number.isdecimal() and 1 <= int(number) <= len(contacts) else ""
        result = role_review(row["source_net"], peer)
        records.append([row["id"], ref, row["pin"], row["source_net"], title, number, peer, result, url])
        if result not in ("same role", "complementary serial labels") and result not in issues:
            issues.append(result)
    return records, issues
