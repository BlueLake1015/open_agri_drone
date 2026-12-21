"""Check static metadata and content only. No firmware is run or installed."""
import base64
import hashlib
import json
from pathlib import Path
import zlib

ROOT = Path(__file__).resolve().parents[2]
FIRMWARE = ROOT / "docs" / "Operations" / "firmware"


def test_archived_firmware_images_agree():
    record = json.loads((ROOT / "verification/firmware.json").read_text())
    apj = json.loads((FIRMWARE / "arducopter-pixhawk6c.apj").read_text())
    header, separator, image = (FIRMWARE / "arducopter-pixhawk6c.abin").read_bytes().partition(b"\n--\n")
    assert separator
    revision = record["reported_revision"]
    assert f"git version: {revision}" in header.decode("ascii").splitlines()
    assert apj["git_identity"] == revision[:8]
    assert apj["summary"] == record["target"]
    assert apj["image_size"] == len(image) == record["image_size"]
    assert hashlib.sha256(image).hexdigest() == record["image_sha256"]
    assert zlib.decompress(base64.b64decode(apj["image"], validate=True)) == image


def test_controller_and_archived_release():
    from quiver.bom import load_bom

    record = json.loads((ROOT / "verification/firmware.json").read_text())
    controller = load_bom().by_id()[record["controller_bom_id"]]
    assert record["controller"] in controller.name
    assert record["target"] == "Pixhawk6C"  # Holybro's published Pix32 v6 mapping
    package = json.loads((FIRMWARE / "arducopter-pixhawk6c.apj").read_text())
    assert package["magic"] == "APJFWv1"
    assert package["board_id"] == record["board_id"]
    assert package["image_size"] + package["flash_free"] == package["image_maxsize"]
    image = (FIRMWARE / "arducopter-pixhawk6c.abin").read_bytes()
    assert record["version_string"].encode() in image


def test_firmware_support_files_and_packages_match_inventory():
    record = json.loads((ROOT / "verification/firmware.json").read_text())
    hashes = {
        path.relative_to(FIRMWARE).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in FIRMWARE.rglob("*")
        if path.is_file() and path.suffix in {".apj", ".abin", ".param", ".lua", ".py"}
    }
    assert hashes == record["files"]


def test_checkout_drift_is_detected(tmp_path):
    import subprocess
    import pytest
    from quiver.firmware_source import check_checkout, verify

    def git(*args):
        return subprocess.check_output(["git", "-C", tmp_path, *args], text=True).strip()

    git("init", "-q")
    test_file = tmp_path / "mock.txt"
    test_file.write_text("test")
    git("add", test_file.name)
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "test")
    rev = git("rev-parse", "HEAD")
    lock = {"tree": git("rev-parse", "HEAD^{tree}"), "submodules": {}, "nested": {},
            "comparison_revision": rev, "driver_blobs": {"mock.txt": git("rev-parse", "HEAD:mock.txt")}}
    verify(tmp_path, {"reported_revision": rev}, lock)
    with pytest.raises(ValueError, match="wrong"):
        check_checkout(tmp_path, "0" * 40)
    test_file.write_text("changed")
    with pytest.raises(ValueError, match="changes"):
        check_checkout(tmp_path, rev)


def test_offline_candidate_comparison(tmp_path):
    import pytest
    from quiver.firmware_compare import REFERENCE, compare
    assert compare(REFERENCE)["exact_package"]
    path = tmp_path / "candidate.apj"
    package = json.loads(REFERENCE.read_bytes())
    package["summary"] = "Example"
    path.write_text(json.dumps(package))
    result = compare(path)
    assert result["same_image"] and not result["exact_package"]
    assert result["metadata_differences"] == ["summary"]
    package["image_size"] -= 1
    path.write_text(json.dumps(package))
    with pytest.raises(ValueError, match="size"):
        compare(path)
