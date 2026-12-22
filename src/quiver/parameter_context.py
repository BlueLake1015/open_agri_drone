"""Explain the pinned PT3 documentation results without changing the archived settings."""
from __future__ import annotations

from collections import Counter
from decimal import Decimal
import re


def annotations(text):
    """Read ranges within their own contiguous C++ annotation blocks."""
    result = {}
    lines = text.splitlines()
    for i, line in enumerate(lines):
        match = re.fullmatch(r"\s*// @Param: (RAT_\w+)\s*", line)
        if not match:
            continue
        name = "ATC_" + match[1]
        for j in range(i + 1, len(lines)):
            comment = lines[j].strip()
            if not comment.startswith("// @") or comment.startswith("// @Param:"):
                break
            if comment.startswith("// @Range:"):
                low, high = comment.removeprefix("// @Range:").split()
                if name in result or Decimal(high) < Decimal(low):
                    raise ValueError(f"{name}: ambiguous or reversed limits")
                result[name] = (dict(low=low, high=high), j + 1)
    return result


def controller_ranges(source, catalog, base):
    if base.get("FRAME_CLASS") != 1:
        raise ValueError("this source comparison assumes the archived quad frame")
    files = {}
    for kind in ("Multi", "Heli"):
        path = source / f"libraries/AC_AttitudeControl/AC_AttitudeControl_{kind}.cpp"
        files[kind] = annotations(path.read_text())
    rows = []
    for key, value in base.items():
        spec = catalog.get(key, {})
        if spec.get("path") != "AC_AttitudeControl_Heli":
            continue
        heli, hline = files["Heli"][key]
        multi, mline = files["Multi"][key]
        if spec["Range"] != heli:
            raise ValueError(f"{key}: upstream JSON no longer matches the helicopter range")
        rows.append(dict(parameter=key, archive=str(value), heli=heli, heli_line=hline,
                         multi=multi, multi_line=mline,
                         within_multi=Decimal(multi["low"]) <= value <= Decimal(multi["high"])))
    return rows


def review(source, catalog, fragments, issues, base):
    ranges = controller_ranges(source, catalog, fragments[base])
    by_key = {r["parameter"]: r for r in ranges}
    # These are reviewed source statements at the locked revision, not a C++ evaluator.
    motor = (source / "libraries/AP_Motors/AP_Motors_Class.h").read_text()
    enum, = re.findall(r"enum class PWMType : uint8_t\s*\{([^}]+)\}", motor)
    pwm = {Decimal(n) for n in re.findall(r"\w+\s*=\s*(\d+)\s*,", enum)}
    if pwm != {Decimal(k) for k in catalog["MOT_PWM_TYPE"]["Values"]}:
        raise ValueError("PWM enum and option list disagree")
    planner = (source / "libraries/AC_Avoidance/AP_OAPathPlanner.h").read_text()
    serial = (source / "libraries/AP_SerialManager/AP_SerialManager.cpp").read_text()
    mapper = serial.split("AP_SerialManager::map_baudrate(int32_t rate)", 1)[1].split("\n}", 1)[0]
    if ("OA_OPTION_WP_RESET = (1 << 0)" not in planner or "return rate*1000;" not in mapper
            or "if (rate > 2000)" not in mapper or "case 1000:" in mapper):
        raise ValueError("check the pinned option and serial definitions")
    examples = {"ATC_ACC_P_MAX", "ATC_ACC_R_MAX", "ATC_ACC_Y_MAX", "ATC_RATE_Y_MAX",
                "MOT_SPIN_ARM", "MOT_SPIN_MIN"}
    rows, unresolved = [], []
    for issue in issues:
        key = issue["parameter"]
        value = fragments[issue["file"]][key]
        spec = catalog[key]
        limits = spec.get("Range")
        inside = limits and Decimal(limits["low"]) <= value <= Decimal(limits["high"])
        if key in by_key and by_key[key]["within_multi"]:
            category = "within multicopter range"
        elif key in examples and inside and spec.get("Values"):
            category = "within range, differs from examples"
        elif key in ("SERIAL3_BAUD", "SERIAL5_BAUD") and value == 1000 and inside:
            category = "covered by serial fallback"
        elif key in ("MOT_BAT_VOLT_MAX", "MOT_BAT_VOLT_MIN") and limits and not inside:
            category = "outside voltage range"
            unresolved.append(key)
        elif key == "MOT_PWM_TYPE" and value not in pwm:
            category = "absent from PWM enum"
            unresolved.append(key)
        elif key == "OA_OPTIONS" and value == 1:
            category = "bit declared, effect unconfirmed"
            unresolved.append(key)
        else:
            raise ValueError(f"{key}: finding needs a new source review")
        rows.append(dict(parameter=key, archive=str(value), json_range=limits, category=category))
    return dict(scope="Static source annotations for FRAME_CLASS 1 only. Runtime behavior unverified.",
                controller_ranges=ranges, findings=rows, counts=dict(Counter(r["category"] for r in rows)),
                unresolved=unresolved, outside_multi=[k for k, r in by_key.items() if not r["within_multi"]])
