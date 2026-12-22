"""Run ArduPilot's native unit tests in an isolated copy of the locked source checkout."""
import argparse
import csv
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
RECIPE = Path(__file__).resolve().parent


def run_tests(source, output):
    output.mkdir(parents=True, exist_ok=False)
    tests = sorted((source / "build/sitl/tests").glob("test_*"))
    if not tests:
        raise ValueError("no native test executables")
    rows = []
    for path in tests:
        folder = output / path.name
        folder.mkdir()
        with (folder / "test.log").open("w") as log:
            try:
                status = subprocess.run([path.resolve(), "--gtest_output=xml:result.xml"], cwd=folder,
                                        stdout=log, stderr=subprocess.STDOUT, timeout=600).returncode
            except subprocess.TimeoutExpired:
                status = "timeout"
        result = folder / "result.xml"
        counts = {}
        if result.exists():
            xml = ElementTree.parse(result)
            cases = xml.findall(".//testcase")
            counts = dict(cases=len(cases), skipped=sum(c.get("status") != "run" or
                          c.find("skipped") is not None for c in cases),
                          failed=sum(c.find("failure") is not None or c.find("error") is not None
                                     for c in cases))
        rows.append(dict(executable=path.name, status=status, **counts))
    with (output / "host-tests.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["executable", "status", "cases", "skipped", "failed"],
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    failures = [r for r in rows if r["status"] or not r.get("cases") or r["failed"]]
    print(f"{len(tests)} host executables, {len(failures)} failed or incomplete")
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new directory")
    args = parser.parse_args()
    subprocess.run([sys.executable, "-m", "quiver.firmware_source"], check=True, cwd=ROOT)
    source = ROOT / "build/firmware-source"
    for cmd in [["status", "--porcelain", "--ignored"],
                ["submodule", "foreach", "--quiet", "--recursive", "git status --porcelain --ignored"]]:
        if subprocess.check_output(["git", *cmd], cwd=source):
            raise ValueError("unexpected files in source cache")
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as tmp:
        work = Path(tmp)
        checkout = shutil.copytree(source, work / "source")
        subprocess.run([sys.executable, "-m", "venv", work / "env"], check=True)
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        env["PATH"] = str(work / "env/bin") + os.pathsep + env["PATH"]
        for cmd in [["python", "-m", "pip", "install", "-r", RECIPE / "requirements.txt"],
                    ["./waf", "configure", "--board", "sitl", "--debug", "--no-submodule-update"],
                    ["./waf", "tests", "-j" + env.get("JOBS", "4")]]:
            subprocess.run(cmd, check=True, cwd=checkout, env=env)
        return run_tests(checkout, args.output)


if __name__ == "__main__":
    sys.exit(main())
