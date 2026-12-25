"""Install all seven candidate placements in the lead-trimmed assembly for a fit trial."""

import json
from hashlib import sha256
from math import dist

from build123d import Compound

from quiver.board_proofs import check_positions
from quiver.board_spacing import MOVES
from quiver.bom import REPO_ROOT
from quiver.equipment.pcb.assembly import _MAIN_PCB_DZ
from quiver.placement_study import population


def install(board, layout, placements, diode):
    digest = sha256(layout.read_bytes()).hexdigest()
    if (
        digest
        != json.loads((REPO_ROOT / "verification/digital/landing.json").read_text())[
            "layout_sha256"
        ]
    ):
        raise ValueError("unexpected main artwork")
    solids, groups, _, positions = population(placements, diode)
    for row in positions:
        dx, dy = MOVES.get(row["Ref"], (0, 0))
        row["PosX"] = str(float(row["PosX"]) + dx)
        row["PosY"] = str(float(row["PosY"]) - dy)
    check_positions(layout.read_text(), positions)
    installed = list(board.solids())

    def box(s):
        b = s.bounding_box()
        return (*b.min, *b.max)

    boxes = list(map(box, installed))
    if len(installed) != 206:
        raise ValueError("expected filtered 3310")
    log = []
    for ref, ids in sorted(groups.items()):
        dx, dy = MOVES[ref]
        moved = 0
        for i in ids:
            part = solids[i].translate((0, 0, _MAIN_PCB_DZ))
            bounds = box(part)
            matches = [j for j, b in enumerate(boxes) if dist(b, bounds) < 1e-4]
            revised = part.translate((dx, -dy, 0))
            if matches:
                (j,) = matches
                if abs(installed[j].volume - part.volume) > 1e-5:
                    raise ValueError("component identity mismatch")
                installed[j] = revised
                moved += 1
            else:
                if (
                    i < 1607
                    and (bounds[3] - bounds[0])
                    * (bounds[4] - bounds[1])
                    * (bounds[5] - bounds[2])
                    >= 50
                ):
                    raise ValueError(f"{ref} missing from filtered board")
                installed.append(revised)
        log.append(
            {
                "ref": ref,
                "dx_mm": dx,
                "dy_mm": -dy,
                "moved": moved,
                "added": len(ids) - moved,
            }
        )
    return Compound(installed, label=board.label), {
        "layout_sha256": digest,
        "components": log,
        "solids": len(installed),
    }
