"""Verify the upstream source baseline reported by the archived firmware, without executing it."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from quiver.bom import REPO_ROOT

SOURCE = REPO_ROOT / "build/firmware-source"
RECORDS = REPO_ROOT / "verification"


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", root, *args], text=True).strip()


def check_checkout(root, revision):
    if not (root / ".git").exists() or git(root, "rev-parse", "HEAD") != revision:
        raise ValueError(f"{root}: wrong or missing checkout")
    if git(root, "status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=none"):
        raise ValueError(f"{root}: local changes present")


def verify(root, firmware, lock):
    check_checkout(root, firmware["reported_revision"])
    if git(root, "rev-parse", "HEAD^{tree}") != lock["tree"]:
        raise ValueError("unexpected upstream tree")
    entries = git(root, "ls-tree", "-r", "HEAD").splitlines()
    modules = {line.split("\t", 1)[1]: line.split()[2] for line in entries if line.startswith("160000 ")}
    if modules != lock["submodules"]:
        raise ValueError("unexpected submodule inventory")
    for path, revision in (modules | lock["nested"]).items():
        check_checkout(root / path, revision)
    for name, blob in lock["driver_blobs"].items():
        for commit in ("HEAD", lock["comparison_revision"]):
            if git(root, "rev-parse", f"{commit}:{name}") != blob:
                raise ValueError(f"{name}: different driver at {commit}")


def fetch(root, firmware, lock):
    """Populate only a new checkout. Leave existing checkouts untouched."""
    if root.exists():
        raise ValueError(f"{root} already exists. Run without --fetch to verify it.")
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root.parent) as tmp:
        stage = Path(tmp) / "source"
        stage.mkdir()
        git(stage, "init", "-q")
        git(stage, "remote", "add", "origin", firmware["source_repository"])
        git(stage, "fetch", "--no-tags", "--depth=1", "origin",
            firmware["reported_revision"], lock["comparison_revision"] + ":refs/remotes/review/31663")
        git(stage, "checkout", "--detach", firmware["reported_revision"])
        if git(stage, "rev-parse", "HEAD^{tree}") != lock["tree"]:
            raise ValueError("unexpected upstream tree")
        git(stage, "submodule", "update", "--init", "--recursive", "--depth", "1", "--jobs", "4")
        verify(stage, firmware, lock)
        stage.rename(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="retrieve the locked public source first")
    parser.add_argument("--source", type=Path, default=SOURCE)
    args = parser.parse_args()
    try:
        firmware = json.loads((RECORDS / "firmware.json").read_text())
        lock = json.loads((RECORDS / "firmware-source.json").read_text())
        if args.fetch:
            fetch(args.source, firmware, lock)
        verify(args.source, firmware, lock)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(f"Verified {firmware['reported_revision']} and {len(lock['submodules']) + len(lock['nested'])} submodule checkouts.")
    print("Both driver files match the recorded PR revision. Use verification/firmware-build/rebuild.sh for a separate binary comparison.")


if __name__ == "__main__":
    main()
