# PT3 print geometry review

Run `python -m quiver.part_review` from the repository root. Read
`build/part-review/parts.csv` alongside the twelve binary STL files.
The coordinates are in millimetres. Each design appears once. Quantities
are in the inventory. Mount 2331 belongs to the Holybro configuration
and 2333 belongs to Here4. The remaining ten designs are shared.

## Exceptions in the imported models

- **2311 main PCB mount** contains 34 solids. The export isolates the one
  child named `SOLID` according to the BOM note, omitting 33 hardware bodies.
- **2321 altitude sensor mount** lost a conical face during direct meshing.
  The exporter splits the affected face at its axis and sews it back into
  the shell in memory. It checks area and volume against the original.
- **2412 enclosure cap** contains a self-intersecting boundary on a narrow
  planar face of about 0.894 mm². The export removes that face and sews
  the adjacent boundaries with a 0.01 mm tolerance. The separate
  `2412_review_candidate.step` passed solid validation before and after
  reimport. Its reported volume changed from 343301.28 to 343292.72 mm³.
  Review the seam and fit independently. The original STEP remains in the reference assembly.
  The [mechanical review profile](../../profiles/mechanical-review/profile.yaml)
  uses the repaired STEP for both the mesh and the placed assembly.

The 2321 and 2412 workarounds are tied to the source file digests.
Changes to the source require another review. The mesh exporter discards
facets with repeated vertices after float32 conversion. It reads each final
file back, checks for finite coordinates and nonzero triangle area, requires
exactly one opposite edge for every directed edge, and checks signed volume
against the solid within 0.5%. These checks cannot establish clearance,
strength, self-intersection freedom or fit. The models retain their CAD
orientation. Printer profiles, process settings and physical samples remain
unqualified.

## Bore review

The [profile command](../../profiles/README.md#mount-and-enclosure-bores)
builds adjusted mounts and enclosure bodies in Open CASCADE's native BREP
format. In trials, STEP round trips changed the measured volume of several
curved parts. BREP keeps the intermediate solid available for inspection
without a second STEP conversion. The full assembly is still exported as
STEP and may lose detail or colour. Use the individual BREP for comparison.

The checks compare the change in material to the expected cylindrical
volume difference within 0.5% or 0.005 mm³, whichever is larger. They also
compare all detected circular rims before and after the edit, including
the axes, centres, axial lengths and requested diameters. After reopening
the BREP, the volume must agree within a relative tolerance of 1e-8.
The `--parts` mesh checks still apply. The adapter on 2311 produces
separate printable and assembly files so that all 33 hardware bodies remain
in the assembly.

New bore trials cover the side and bottom spacers, battery slider,
battery PCB cover and altitude sensor mount. The 2313 and 2321 trials
retain face boundaries during the Boolean operations. Automatic face
merging previously invalidated the cover and reopened the cone seam
during meshing. The reopened BREP and final mesh checks still apply.
The 2412 cap remains outside the bore editor. Its earlier trial exceeded
the expected volume change. Passing these checks does not qualify a part.
