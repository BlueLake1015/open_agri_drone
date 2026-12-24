# PT3 mount and cover refinement

**HOLD for manufacture and operation.** This study asks which edits reduce
predicted movement of the two prints under the same vertical load.
The [frame study](STRUCTURAL.md) identified a large change with mesh size.
Here the print models use ten-node quadratic tetrahedra alongside the
earlier four-node linear elements. The [rib recipe](../profiles/battery-rib.json)
adds one transverse rib with four short extensions to the thicker mount.
The cover, all ten mount bores and the four cover seats stay fixed.

## Design comparison

**Use the ribbed version for the next mechanical study.** It reduced
predicted movement across all 24 quadratic combinations of fastener
representation, spring setting and mesh for each load, relative to
the thicker mount. The ranges were 17.1–20.0% at the floor and
22.1–23.7% at the tab. This ranking applies to the assumed fixture.

| Print design | Floor (mm/N) | Cover tab (mm/N) |
| --- | ---: | ---: |
| Original | 0.3746 | 2.0446 |
| Revised | 0.9166 | 7.5604 |
| Thicker | 0.8486 | 6.9856 |
| Ribbed | 0.6819 | 5.3429 |

The table uses quadratic elements on the 1.4 mm mesh, rim transfer,
1,000 N/mm springs and the flexible frame. Relative to the thicker
mount, the rib reduced modeled displacement by 19.65% and 23.52%.
Refining the ribbed print mesh from 2 to 1.4 mm changed those results by
0.47% and 0.82%. Refining the fastener regions at the 2 mm setting
changed them by 0.03% and 0.13%.

The earlier linear elements substantially understated flexibility. On
the same 1.4 mm mesh and with identical pressure loads, the ribbed
tab result changed from 2.5111 to 5.3429 mm/N with the quadratic model.
For the thicker design the mount accounted for 97.15% of the local
strain energy under tab loading, which motivated adding material across
the mount. Even the ribbed design remains more flexible than the
interfering original. These values are small-displacement slopes.
Motion of several millimeters could change contact or geometry enough
to invalidate a linear prediction at 1 N. Next, check geometric
nonlinearity, seated contact and the fastener load path before selecting
dimensions. No strength or retention margin is established.

The [results](quadratic/response.csv) include both the local motion at a
rigid foundation and the total motion with the flexible frame. Use
`total_mm_per_n` for the latter. The frame uses its finest earlier mesh
throughout the comparison. The rib adds 1,718.17 mm³ of CAD material.
At the assumed solid density of 1,250 kg/m³ that would add 2.15 g.
Printing method, actual infill and fastener restraint can change the result.

The original print geometry conflicts with the modeled pack. The revised
and thicker designs are the previous experimental candidates. The ribbed
design combines the thicker prints and the existing PCB corner cuts.
The three attachment axes support a free plane, so the unloaded PCB
would add no vertical reaction to these two static load cases. The PCB
is omitted from the stiffness solve. The separate assembly scan uses
the populated model.

## CAD checks

The [rib clearance check](quadratic/gaps.json) measures the proposed
addition against the 173 board solids, cover and 21 battery solids.
The smallest distances from the rib itself are 0.6650 mm to board
component 140, 3.95 mm to the cover and 7.9312 mm to the plug. These
distances do not describe the clearance of the entire mount. The
[existing seat areas](quadratic/mates.csv) and [model exchange checks](quadratic/models.csv)
are reported separately. An independent parts-only regeneration produced
byte-identical mount and cover BREP files.

The [assembly scan](quadratic/summary.json) completed 3,240 instance
pairs with zero incomplete checks. It found [no new interference](quadratic/comparison.json).
The populated 3320 board and 3410 pack still conflict. The independent
[connector study](BATTERY_EDGE.md) found both guide bodies and all
twelve connector columns involved, including one contact missed by the
standard CAD scan. The rib makes no change to these parts. Resolve
the supplier variant and seated dimensions before changing their geometry.

## Numerical method

* The [solver](../src/quiver/bay_elements.py) uses the same straight-sided
  tetrahedra for both displacement orders. It integrates a total of 1 N
  uniformly across a 60 × 6 mm floor patch or 24 × 2.5 mm tab patch.
  It clips each surface triangle to the rectangle and integrates the shape
  functions over the clipped region. This replaces discrete point loads
  that can create singular local responses. Compare element orders within
  this study using the same mesh and load.
* Bolt forces act through a length-weighted average around the selected
  rim or an area-weighted average over the cylindrical bore wall. The
  geometric approximation is faceted in both cases. Quadratic edge averages
  use Simpson weights. The quadratic triangle average gives one third of
  the weight to each edge midpoint. These are idealized load distributions.
  No thread engagement, preload, separation, slip or contact friction is
  simulated.
* The [four mesh settings](quadratic/meshes.csv) use maximum element sizes
  of 3, 2 and 1.4 mm and a separate 2 mm case with a 0.65 mm target in
  4 mm radius balls at the fasteners. The local size transitions back over
  4 mm. Remeshing can also change nearby elements. The study treats the
  mesh differences as sensitivity estimates. No rigorous error bound or
  physical correlation is available.
* A QR decomposition constructs interface forces orthogonal to the rigid
  vertical displacement and two tilts. Six displacement constraints remove
  rigid motion only during sparse factorization. The solver checks every
  equilibrium equation including those six, verifies reciprocity and
  compares work to strain energy. It rejects a linear result more compliant
  than the quadratic result on the same mesh beyond numerical tolerance.
* [Frame reduction](../src/quiver/bay_support.py) applies three unit
  loads at the middle plate attachment holes. The three resulting
  displacements define a compliance matrix. Three noncollinear vertical
  connections can follow any three support displacements through rigid
  translation and tilt. The solver checks that base forces are unchanged
  by support flexibility and compares total motion with the sum of local
  motion and frame motion. Replaying all six previous coarse-mesh floor
  and tab cases with the original 65-point loads reproduced the previous
  results within 5.5 × 10⁻⁹ mm/N.
* The pressure integration tests check first and second moments.
  An analytic pure bending test on a cube verifies the quadratic strain
  field and total external work. A separate intentionally unbalanced
  test load must fail. These checks cover mathematical consistency.
  They do not measure installed behavior.

## Reproduce the comparison

The saved [matrices](quadratic/matrices.json) allow a fresh solve of
all 384 combinations without remeshing. Use the project environment
from the repository root and fresh output paths.

```sh
python -m quiver.bay_comparison --html build/quadratic.html
python -m quiver.battery_bay --parts-only --recipe profiles/battery-stiffness.json --rib profiles/battery-rib.json --output build/rib-parts
python -m pytest -q src/tests/test_bay_refinement.py
```

The optional quadratic dependencies enable the bending and geometry
tests and the full mesh rebuild. This run used Linux x86-64, Python 3.12,
Gmsh 4.13.1, scikit-fem 11.0.0 and CVXOPT 1.3.2 with CHOLMOD. Run the
large solves sequentially on memory-limited machines. The CAD inputs
are the same directories described in [the previous study](STRUCTURAL.md#reproduce).
RUN is the clearance-study reference directory. The assembly scan
returns 1 for the recorded battery conflict. Inspect the summary for
incomplete pairs before interpreting it.

```sh
python -m pip install -e './src[quadratic]' -c src/constraints.txt
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m quiver.battery_edge_fit "$RUN" build/3320-board --recipe profiles/battery-stiffness.json --rib profiles/battery-rib.json --output build/ribbed --jobs 8
python -m quiver.bay_rib build/ribbed "$RUN/models/3410_battery.binbrep" --output build/rib-gaps.json
python -m quiver.bay_support build/3320-assembly --output build/support.json
for variant in original trial reinforced ribbed; do
    case "$variant" in
        original)    source_dir="$RUN" ;;
        trial)       source_dir=build/3320-assembly ;;
        reinforced)  source_dir=build/thicker ;;
        ribbed)      source_dir=build/ribbed ;;
    esac
    for level in coarse medium fine holes; do
        python -m quiver.bay_refinement "$source_dir" "$variant" "$level" --output "build/reductions/$variant/$level" || exit 1
    done
done
python -m quiver.bay_comparison --collect build/reductions --support build/support.json --data build/recomputed --html build/recomputed.html
```

The HTML comparison uses the four recorded designs and default material
settings. The individual reduction command also accepts a separate
`--profile` for experiments. Preserve the source recipes and repeat CAD
and solver checks for every edit. For browser tests, use the [desktop
test packages](OFFLINE.md#automated-desktop-regression) and run
`node verification/quadratic-check.mjs build/quadratic.html build/test-ui build/browser-test verification/quadratic/response.csv`.
