#!/usr/bin/env bash
# Regenerate design artifacts from a clearance-study run and a local KiCad installation.
set -euo pipefail
if (( $# < 5 || $# > 6 )); then
    echo "Usage: $0 RUN D6_STEP PCB_PYTHON KICAD_CLI NEW_DIRECTORY [PROFILE]" >&2
    exit 2
fi
root=$(cd "$(dirname "$0")/.." && pwd)
run=$(realpath "$1")
diode=$(realpath "$2")
pcb_python=$(command -v -- "$3")
pcb_python=$(realpath -s "$pcb_python")
cli=$(command -v -- "$4")
cli=$(realpath -s "$cli")
out=$(realpath -m "$5")
profile=$(realpath "${6:-$root/profiles/combined.json}")
cd "$root"
mkdir "$out"
boards="$out/boards"
cad="$out/cad"
"$pcb_python" -m quiver.combined_boards "$cli" "$boards" --profile "$profile"
status=0
python -m quiver.combined "$run" "$boards/edge" "$boards/landing/main_pcb/"*.kicad_pcb \
    "$boards/reference/placement-review.csv" "$diode" "$cad" --profile "$profile" --jobs "${JOBS:-4}" || status=$?
# Exit 1 also denotes a completed scan with findings. Require complete outputs before proceeding.
if (( status > 1 )) || [[ ! -s "$cad/assembly.html" || ! -s "$cad/assembly.step" ]]; then
    echo "Incomplete assembly build" >&2
    exit 2
fi
python -m quiver.combined_fit "$cad" "$out/sheets"
python -m quiver.backup_tray "$cad" "$run/models/2412_review_candidate.step" "$out/tray"
echo "HOLD. Inspect $cad/interference/review.html"
exit "$status"
