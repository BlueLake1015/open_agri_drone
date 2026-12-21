"""Regression cases for audit reporting, independent of the KiCad installation."""
from collections import Counter

import pytest

from quiver.board_review import count_findings

BOTH = ["warning", "error"]
ERROR = {"severity": "error"}
WARNING = {"severity": "warning"}


def test_erc_includes_child_sheets():
    report = {
        "included_severities": BOTH,
        "sheets": [{"violations": [WARNING]}, {"violations": [ERROR, WARNING]}],
    }
    assert count_findings(report, "erc") == Counter(error=1, warning=2)


def test_drc_includes_parity_and_unconnected_items():
    report = {
        "included_severities": BOTH,
        "violations": [WARNING],
        "unconnected_items": [ERROR],
        "schematic_parity": [ERROR],
    }
    assert count_findings(report, "drc") == Counter(error=2, warning=1)


def test_incomplete_report_is_not_a_pass():
    with pytest.raises(ValueError, match="severity"):
        count_findings({"included_severities": ["warning"]}, "drc")
    with pytest.raises(ValueError, match="sheets"):
        count_findings({"included_severities": BOTH, "sheets": []}, "erc")
    with pytest.raises(KeyError):
        count_findings({"included_severities": BOTH, "violations": []}, "drc")


def test_inventory_counts_library_references_once_per_check(tmp_path):
    import csv
    import json
    from quiver.board_review import inventory

    missing = dict(WARNING, type="lib_symbol_issues", description="Missing 'lab,custom'")
    conflict = dict(ERROR, type="power_pin_not_driven")
    erc = {"included_severities": BOTH, "sheets": [
        {"violations": [missing, conflict]}, {"violations": [missing]}
    ]}
    drc = {"included_severities": BOTH, "violations": [], "unconnected_items": [],
           "schematic_parity": [dict(ERROR, type="different_net")]}
    (tmp_path / "bench-a-erc.json").write_text(json.dumps(erc))
    (tmp_path / "bench-a-drc.json").write_text(json.dumps(drc))
    inventory(tmp_path)
    with (tmp_path / "rules.csv").open(newline="") as stream:
        rules = {row["rule"]: int(row["count"]) for row in csv.DictReader(stream)}
    assert rules == {"power_pin_not_driven": 1, "lib_symbol_issues": 2, "different_net": 1}
    with (tmp_path / "libraries.csv").open(newline="") as stream:
        assert list(csv.DictReader(stream)) == [
            {"board": "bench-a", "check": "erc", "severity": "warning",
             "rule": "lib_symbol_issues", "message": missing["description"], "count": "2"}
        ]


def test_connectivity_ignores_order_but_detects_pin_changes(tmp_path):
    from quiver.board_review import connectivity

    path = tmp_path / "example.xml"

    def digest(pins):
        nodes = "".join(f'<node ref="J1" pin="{pin}"/>' for pin in pins)
        path.write_text(f'<export><nets><net name="A">{nodes}</net></nets></export>')
        return connectivity(path)

    assert digest([1, 2]) == digest([2, 1])
    assert digest([1, 2]) != digest([1, 3])
    with pytest.raises(ValueError):
        digest([2, 2])
    with pytest.raises(ValueError):
        digest([])
