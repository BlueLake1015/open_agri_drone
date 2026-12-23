#!/usr/bin/env bash
# Run from a clean PT3 checkout on Linux with CPython 3.12.
set -euo pipefail
cd "$(dirname "$0")/.."
envdir="${1:-build/review-env}"
if [[ -e "$envdir" ]]; then
    echo "Select a new environment directory" >&2
    exit 2
fi
python3.12 -m venv "$envdir"
py="$envdir/bin/python"
"$py" -m pip install -e './src[dev]' -c src/constraints.txt
"$py" -m pip check
"$py" -m quiver.bom validate
"$py" -m quiver.bom render --check
"$py" -m quiver.handover
"$py" -m pytest -q src/tests/test_offline.py src/tests/test_handover.py src/tests/test_engineering_desk.py
