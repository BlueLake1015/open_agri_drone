"""Compare an offline APJ artifact to the archived PT3 package without running it."""
import argparse
import base64
from hashlib import sha256
import json
from pathlib import Path
import zlib

from quiver.bom import REPO_ROOT

REFERENCE = REPO_ROOT / "docs/Operations/firmware/arducopter-pixhawk6c.apj"


def decode(package, field, limit):
    packed = base64.b64decode(package[field], validate=True)
    stream = zlib.decompressobj()
    raw = stream.decompress(packed, limit + 1)
    if (len(raw) > limit or not stream.eof or stream.unused_data or
            len(raw) != package[field + "_size"]):
        raise ValueError(f"{field}: inconsistent size or compressed stream")
    return raw


def compare(candidate):
    record = json.loads((REPO_ROOT / "verification/firmware.json").read_text())
    reference = REFERENCE.read_bytes()
    if sha256(reference).hexdigest() != record["files"][REFERENCE.name]:
        raise ValueError("archived APJ differs from firmware inventory")
    baseline = json.loads(reference)
    other = candidate.read_bytes()
    package = json.loads(other)
    if not isinstance(package, dict) or package.get("magic") != "APJFWv1":
        raise ValueError("expected an APJFWv1 package")
    limit = baseline["image_maxsize"]
    image = decode(package, "image", limit)
    external = decode(package, "extf_image", limit)
    original = decode(baseline, "image", limit)
    fields = sorted(key for key in baseline.keys() | package.keys()
                    if key not in {"image", "extf_image"} and
                    (key not in baseline or key not in package or baseline[key] != package[key]))
    return dict(reference=REFERENCE.name, candidate=candidate.name, exact_package=reference == other,
                same_image=image == original, same_external_image=external == decode(baseline, "extf_image", limit),
                package_sha256=sha256(other).hexdigest(), image_sha256=sha256(image).hexdigest(),
                image_size=len(image), metadata_differences=fields)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    try:
        report = compare(args.candidate)
    except (OSError, KeyError, TypeError, ValueError, zlib.error) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))
    return int(not report["exact_package"])


if __name__ == "__main__":
    raise SystemExit(main())
