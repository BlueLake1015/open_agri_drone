# Editable frame

This profile reconstructs plates 1111, 1112 and 1113 and hollow sections
1211, 1212 and 1221 from [six sketches](sketches/). The original STEP files
remain comparison references. An edited sketch changes the review geometry
and assembly only when its profile is selected.

## Offline editor

From the repository root, activate the Python environment and run the following.

```sh
python -m quiver.variant editor frame
```

Open the printed HTML file in a browser. Select a face and use the drawing or
the list to choose an existing circular hole. Edit its coordinates or diameter
and click **Apply**. The hole menu also supports adding and removing holes.
Choose **Outer outline** or a cutout to edit its points. Moving an endpoint
moves both connected edges. Arc points control curvature. Rebuild to catch
invalid wires, intersections and lost openings.

**Undo** reverses sketch edits on that part. Download each
changed sketch into `profiles/frame/sketches/` with its original filename.
For thickness changes download `profile.yaml` into `profiles/frame/` as well.
The downloaded settings use JSON syntax accepted by the YAML loader and
omit comments. Downloads are local. Closing the page loses unsaved edits.
Run the editor command again after changing files on disk.

To work on a separate design, use the following commands. Replace `study`
with the new profile name throughout.

```sh
python -m quiver.variant create study
python -m quiver.variant sketch study all
python -m quiver.variant editor study
python -m quiver.variant build study --parts
```

The `all` option creates ten sketches. It includes the six frame parts,
the 3324 heatsink, both [spacers](../spacers/profile.yaml) and the four mounting posts on 2341. The 2131
flat end is editable outside the protected wiring passage, whose molded
shape comes from the original STEP. The sketch command accepts individual
IDs as well. It refuses to overwrite a
sketch or mix it with a forked STEP for the same part. `fork study all` skips
already sketched parts. Keep the chosen sketches under version control.

## Sketch format and checks

All coordinates are millimetres. Each face has one `level` along its named
axis. X faces use Y,Z points and Z faces use X,Y points. Positive and
negative faces share the same coordinate directions. The editor displays
the corresponding orthographic view.

- `outline` describes the outer wire. Each pair of points is a straight line.
  Three points describe a circular arc through the middle point.
- `holes` contains centre coordinates followed by diameter.
- `cutouts` contains additional closed wires using the same edge format.
  Edit the JSON directly to add segments or entire cutouts.
- `plate_thickness_mm` and `beam_wall_mm` in the YAML map quoted BOM IDs
  to dimensions. The first plate grows upward from its lower mating face.
  The other two grow downward. Each beam is the union of four inward
  extrusions with a common wall thickness.

The generated `models/` STEP files are reimported and checked for positive
volume, validity and consistent area and volume. The `--parts` option adds
12 individual beam views in `beam-faces/` alongside the plate DXFs and
selected meshes. These views preserve each face's coordinate system.
They are inspection drawings. They do not include bend compensation,
cut sequencing, tolerances or tooling allowances.

The tests compare each original face with exactly one reconstructed face
by area and centre of mass at the reference dimensions. Modified outlines
can change section sizes and interfaces. The stock names and placements
use the original nominal envelope. Recheck all dependent parts and BOM
specifications before adopting a changed envelope. The enclosure, mounts
and purchased modules retain their separate STEP workflows.
