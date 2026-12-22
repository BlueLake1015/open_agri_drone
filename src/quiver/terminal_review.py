"""Cross-check guide entries against the published conductor ranges for three PTSM plugs."""
import re

BASE = "https://www.phoenixcontact.com/"
PLUGS = {
    "1704857": BASE+"en-mx/products/pcb-connector-ptsm-05-4-p-25-wh-1704857",
    "1704858": BASE+"en-pc/products/printed-circuit-board-connector-ptsm-05-5-p-25-wh-1704858",
    "1704859": BASE+"en-mx/products/pcb-connector-ptsm-05-6-p-25-wh-1704859",
}
FIELDS = ["id", "end", "plug", "kit_awg", "cut_awg", "published_awg", "strip_text",
          "published_strip_mm", "review", "source"]


def gauge(text):
    number = re.fullmatch(r"(\d+)(?:\s*AWG)?", text.strip(), re.I)
    return int(number[1]) if number else None


def review(key, tables):
    """Review both plugs on a shared cable without assuming an external pin order."""
    rows = [r for _, data in tables for r in data]
    plugs = [(r[0][-1], r[1]) for r in rows if r[0] in ("Connector A", "Connector B") and r[1] in PLUGS]
    if not plugs:
        return []
    kit = [r for r in rows if r[0] in ("Wire", "Cable")]
    if len(kit) != 1 or len({end for end, _ in plugs}) != len(plugs):
        raise ValueError(f"{key}: ambiguous kit")
    awg = re.findall(r"\b(\d+)\s*AWG\b", " ".join(kit[0]), re.I)
    kit_gauge = int(awg[0]) if len(awg) == 1 else None
    cuts = [(header, data) for header, data in tables if "Cut Length" in header]
    if len(cuts) > 1:
        raise ValueError(f"{key}: multiple cut tables")
    result = []
    for end, plug in plugs:
        gauges, strips = set(), set()
        if cuts:
            header, data = cuts[0]
            for row in data:
                gauges.add(gauge(row[header.index("Gauge")]))
                strips.add(row[header.index("Strip " + end)])
        flags = []
        if kit_gauge is None or None in gauges:
            flags.append("gauge unspecified")
        if gauges and gauges != {kit_gauge}:
            flags.append("kit and cut gauges differ")
        if any(not 20 <= n <= 24 for n in gauges | {kit_gauge} if n is not None):
            flags.append("outside published AWG range")
        if not strips or not all(re.fullmatch(r"6\s*mm", s, re.I) for s in strips):
            flags.append("strip length requires review")
        result.append([key, end, plug, kit_gauge, " / ".join(sorted(str(n) for n in gauges if n)),
                       "20-24", " / ".join(sorted(strips)), 6,
                       ", ".join(flags) or "nominal text matches only", PLUGS[plug]])
    return result
