# PT3 mechanical review files

Run `python -m quiver.review.part` in the installed environment from the
repository root. The command stages all exports and checks them before
publishing to `build/part-review/`. Use `--output` to select a separate
directory. Each row of `parts.csv` records the source STEP digest, material,
quantity, GPS variant, bounds in mm and solid volume in mm³. The
[reference inventory](../../verification/baselines/parts.csv) records the local run.

## Frame sketches and hollow sections

The [frame profile](../../profiles/frame/README.md) adds editable contours and
individual orthographic DXF views for all four faces of each hollow section.
Use `python -m quiver.variant build frame --parts` to generate these views
and six corresponding STEP models.

## Flat geometry

| ID | Stock | Closed boundaries including the perimeter |
| --- | --- | ---: |
| 1111 | 1 mm aluminium | 59 |
| 1112 | 1 mm aluminium | 59 |
| 1113 | 4 mm aluminium | 55 |
| 3324 | 5 mm aluminium | 3 |

Each DXF is the upper planar face translated to Z = 0 with original XY
coordinates. The exporter checks thickness and volume, then reopens the
DXF to verify units, bounds, loop closure and perimeter lengths. Keep the
original STEP as the reference for features. These nominal profiles carry
no manufacturing tolerances, offsets or process qualification. No flat
pattern was assumed for hollow beams 1211, 1212 and 1221 or bent busbars
4010. Those require separate fabrication drawings.

## Tube stock

The [stock allocation](tube-stock.csv) covers the ten lengths in the CAD
assemblies with the five stock tubes budgeted in the BOM. Two 500 mm
lengths consume a full nominal metre before any cutting loss. Pooling
the three identical tubes budgeted under 1310 and 1320 leaves at least
100 mm per stock tube for losses, trim and stock variation. Confirm actual
stock dimensions and material equivalence before using the allocation.
The tests compare lengths and counts with the CAD constants and BOM.

## Printed parts

See the [mesh review notes](../printing/README.md) for the adapter, altitude
sensor mount and enclosure cap. The export contains both GPS options.
