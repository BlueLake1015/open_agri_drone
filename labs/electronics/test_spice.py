from pathlib import Path

import pytest

from labs.electronics.spice import deck, resistance


def test_position_deck(tmp_path: Path):
    xml = tmp_path / "position.xml"
    xml.write_text('<export><components><comp ref="RV1"><value>10k</value></comp></components><nets>'
                   + "".join(f'<net name="/{name}"><node ref="RV1" pin="{i}"/></net>'
                             for i, name in enumerate("AWB", 1)) + '</nets></export>')
    lines, taps, values = deck(xml, "position", 0.25)
    assert "RA A W 2500" in lines and "RB W B 7500" in lines
    assert taps == ["W", "B"] and values == [2500, 10000]
    with pytest.raises(ValueError):
        deck(xml, "position", 1)


@pytest.mark.parametrize("value", ["0", "10k\n.end", "-2K", "NaN"])
def test_resistor_input(value):
    with pytest.raises(ValueError):
        resistance(value)
