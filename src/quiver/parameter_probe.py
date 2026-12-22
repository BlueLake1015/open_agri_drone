"""Compile source expressions in an isolated host test. No controller or HAL is connected."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from quiver.firmware_source import git, SOURCE, RECORDS, verify
from quiver.sitl_review import selection


def probe():
    firmware = json.loads((RECORDS/"firmware.json").read_text())
    verify(SOURCE, firmware, json.loads((RECORDS/"firmware-source.json").read_text()))
    sources = {}

    def fetch(name):
        filename = "libraries/"+name
        sources[filename] = git(SOURCE, "rev-parse", "HEAD:"+filename)
        return git(SOURCE, "show", "HEAD:"+filename)

    header = fetch("AP_Motors/AP_Motors_Class.h")
    outputs = fetch("AP_Motors/AP_Motors_Class.cpp")
    voltage = fetch("AP_Motors/AP_Motors_Thrust_Linearization.cpp")
    enum, = re.findall(r"enum class PWMType : uint8_t \{.*?\};", header, re.S)
    normal, = re.findall(r"bool is_normal_pwm_type\(\) const \{[^}]+\}", header)
    digital, = re.findall(r"bool AP_Motors::is_digital_pwm_type\(\) const\s*\{.*?\n\}", outputs, re.S)
    body, = re.findall(r"const PWMType type = _pwm_type;\s*(switch \(type\).*?)\n\}", outputs, re.S)
    fallback, = re.findall(r"default:\s*hal.rcout->set_output_mode\(mask, AP_HAL::RCOutput::(\w+)\);", body)
    cases = re.findall(r"case PWMType::(\w+):", body)
    guard, = re.findall(r"if \((\(batt_voltage_max <= 0.*?\))\) \{", voltage)
    floor, = re.findall(r"batt_voltage_min.set\(MAX\(batt_voltage_min, (.*?)\)\);", voltage)
    if not cases or len(cases) != len(set(cases)):
        raise ValueError("unexpected PWM switch")
    # Keep both upstream classification predicates. Replace case bodies with
    # identification only. Exercise the exact voltage guard and minimum expression.
    test = """
#include <cstdint>
#include <iostream>
struct AP_Motors {
    %s
    PWMType _pwm_type;
    %s
    bool is_digital_pwm_type() const;
};
%s
int main() {
    int code;
    float batt_voltage_max, batt_voltage_min, _batt_voltage;
    while (std::cin >> code >> batt_voltage_max >> batt_voltage_min >> _batt_voltage) {
        AP_Motors m{static_cast<AP_Motors::PWMType>(code)};
        bool listed = true;
        switch (m._pwm_type) {
            %s
            break;
            default: listed = false;
        }
        bool reset = (%s);
        float lower = %s;
        std::cout << listed << " " << m.is_normal_pwm_type() << " " << m.is_digital_pwm_type()
                  << " " << reset << " " << (!reset && batt_voltage_min < lower) << std::endl;
    }
}
""" % (enum, normal, digital, " ".join("case AP_Motors::PWMType::"+c+":" for c in cases), guard, floor)
    values = selection()
    hi, lo, code = (values[n] for n in ("MOT_BAT_VOLT_MAX", "MOT_BAT_VOLT_MIN", "MOT_PWM_TYPE"))
    if not code.is_integer() or not 0 <= code <= 255 or not 0 < lo < hi:
        raise ValueError("unrecognized parameter encoding")
    inputs = [(int(code), hi, lo, 0), (int(code), hi, lo, lo),
              (0, hi, lo, lo), (4, hi, lo, lo), (0, hi, hi/2, lo), (0, hi, hi, hi)]
    with TemporaryDirectory() as work:
        binary = Path(work)/"probe"
        subprocess.run(["c++", "-std=c++17", "-x", "c++", "-", "-o", binary],
                       input=test, text=True, check=True)
        data = "".join(" ".join(map(str, row))+"\n" for row in inputs)
        lines = subprocess.check_output([binary], input=data, text=True).splitlines()
    trials = []
    for row, output in zip(inputs, lines, strict=True):
        listed, normal, digital, reset, change = map(int, output.split())
        trials.append(dict(pwm=row[0], maximum=row[1], minimum=row[2], synthetic_input=row[3],
                           explicit_case=bool(listed), normal_predicate=bool(normal),
                           digital_predicate=bool(digital), reset=bool(reset), raises_minimum=bool(change)))
    # Bound the negative result to named uses in this revision and to specific consumers.
    matches = git(SOURCE, "grep", "-n", "-w", "OA_OPTION_WP_RESET", "HEAD", "--",
                  "libraries", "ArduCopter").splitlines()
    active = [line.split(":", 3)[1:3] for line in matches
              if not line.split(":", 3)[3].lstrip().startswith("//")]
    if len(active) != 1 or active[0][0] != "libraries/AC_Avoidance/AP_OAPathPlanner.h":
        raise ValueError("revisit OA option references")
    masks = {}
    for filename in ["AC_Avoidance/AP_OADijkstra.cpp", "AC_WPNav/AC_WPNav_OA.cpp"]:
        text = fetch(filename)
        masks[filename] = sorted(set(re.findall(r"OA_OPTION_[A-Z_]+", re.sub("//.*", "", text))))
    return dict(revision=firmware["reported_revision"], sources=sources,
                scope="Host predicates and extracted guards only. No target outputs or runtime qualification.",
                default_mode_in_rc_set_freq=fallback, cases=trials,
                wp_reset_named_occurrences_excluding_line_comments=active, named_masks=masks)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    result = probe()
    with args.output.open("x") as stream:
        stream.write(json.dumps(result, indent=2, allow_nan=False)+"\n")
