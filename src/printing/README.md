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
  Review the seam and fit independently. The original STEP remains in CAD
  and still contains the defect.

The 2321 and 2412 workarounds are tied to the source file digests.
Changes to the source require another review. The mesh exporter discards
facets with repeated vertices after float32 conversion. It reads each final
file back, checks for finite coordinates and nonzero triangle area, requires
exactly one opposite edge for every directed edge, and checks signed volume
against the solid within 0.5%. These checks cannot establish clearance,
strength, self-intersection freedom or fit. The models retain their CAD
orientation. Printer profiles, process settings and physical samples remain
unqualified.
