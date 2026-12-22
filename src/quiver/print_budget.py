"""Estimate print material sensitivity from verified review meshes. No tooling output."""
import argparse
import csv
from hashlib import sha256
import json
from math import ceil, isclose, isfinite
from pathlib import Path

import numpy as np

from quiver.part_review import check_stl


def occupancy(path, pitch):
    """Sample STL interiors on a centered grid in export axes, returned in Z,Y,X order."""
    from vtkmodules.vtkIOGeometry import vtkSTLReader
    from vtkmodules.vtkImagingStencil import vtkPolyDataToImageStencil, vtkImageStencilToImage
    from vtkmodules.util.numpy_support import vtk_to_numpy

    reader = vtkSTLReader()
    reader.SetFileName(str(path))
    reader.Update()
    limits = np.asarray(reader.GetOutput().GetBounds()).reshape(3, 2)
    counts = [ceil((b-a)/pitch) for a, b in limits]
    if min(counts) < 1 or counts[0]*counts[1]*counts[2] > 1_500_000_000:
        raise ValueError("empty or excessive grid")
    origin = limits.mean(axis=1) - (np.array(counts)-1)*pitch/2
    stencil = vtkPolyDataToImageStencil()
    stencil.SetInputConnection(reader.GetOutputPort())
    stencil.SetOutputOrigin(*origin)
    stencil.SetOutputSpacing(pitch, pitch, pitch)
    stencil.SetOutputWholeExtent(*(n for count in counts for n in (0, count-1)))
    image = vtkImageStencilToImage()
    image.SetInputConnection(stencil.GetOutputPort())
    image.SetInsideValue(1)
    image.SetOutsideValue(0)
    image.SetOutputScalarTypeToUnsignedChar()
    image.Update()
    return vtk_to_numpy(image.GetOutput().GetPointData().GetScalars()).reshape(counts[::-1])


def core_volume(mask, pitch, wall, skin):
    """Rectangular erosion. A core cell needs material on both sides along each axis."""
    from scipy.ndimage import minimum_filter1d
    if mask.ndim != 3 or not all(isfinite(x) and x > 0 for x in (pitch, wall, skin)):
        raise ValueError("invalid mask or thicknesses")
    data = mask.copy()
    for axis, depth in enumerate((wall, wall, skin)):
        n = round(depth / pitch)
        if not n or not isclose(n * pitch, depth, abs_tol=1e-8):
            raise ValueError("grid must divide wall and skin thicknesses")
        minimum_filter1d(data, 2*n+1, axis=2-axis, mode="constant", cval=0, output=data)
    return np.count_nonzero(data)*pitch**3


def estimate(path, volume, pitch, wall, skin, fill, density):
    mask = occupancy(path, pitch)
    sampled = np.count_nonzero(mask)*pitch**3
    if not sampled or not isfinite(volume) or volume <= 0:
        raise ValueError("empty or invalid geometry")
    fraction = core_volume(mask, pitch, wall, skin)/sampled
    # Anchor the total to CAD. Only the inferred fraction comes from the grid.
    mass = volume*(1-(1-fill)*fraction)*density/1000
    return dict(pitch_mm=pitch, volume_error=round(sampled/volume-1, 6),
                core_fraction=round(fraction, 6), mass_g=round(mass, 4))


def study(directory, output, wall=2.4, skin=0.8, fill=0.2, density=1.25):
    if (not all(isfinite(x) and x > 0 for x in (density, wall, skin))
            or not 0 <= fill <= 1):
        raise ValueError("invalid material assumptions")
    with (directory / "parts.csv").open(newline="", encoding="utf-8") as stream:
        prints = [r for r in csv.DictReader(stream) if r["file"].endswith(".stl")]
    if not prints or len({r["id"] for r in prints}) != len(prints):
        raise ValueError("expected unique print records")
    records = []
    for row in prints:
        key, name, qty = row["id"], row["file"], int(row["qty"])
        if Path(name).name != name or qty < 1 or row["material"] != "PETG-CF":
            raise ValueError(f"{key}: check geometry, material and quantity")
        path = directory / name
        volume = float(row["volume_mm3"])
        if check_stl(path, volume) != int(row["triangles"]):
            raise ValueError("triangle count mismatch")
        grids = [estimate(path, volume, pitch, wall, skin, fill, density) for pitch in (0.4, 0.2)]
        coarse, fine = grids
        records.append(dict(id=key, qty=qty, sha256=sha256(path.read_bytes()).hexdigest(),
                            volume_mm3=volume, grids=grids, solid_g=round(volume*density/1000, 4),
                            relative_mass_change=round(abs(coarse["mass_g"]/fine["mass_g"]-1), 6)))
        print(key, fine, flush=True)
    total = sum(r["qty"]*r["grids"][-1]["mass_g"] for r in records)
    result = dict(scope="isolated printed bodies only, mesh axes, rectangular shell",
                  wall_mm=wall, skin_mm=skin, core_fill=fill, assumed_density_g_cm3=density,
                  count=sum(r["qty"] for r in records), subtotal_g=round(total, 4),
                  solid_total_g=round(sum(r["qty"]*r["solid_g"] for r in records), 4), prints=records)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("geometry", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--wall", type=float, default=2.4)
    parser.add_argument("--skin", type=float, default=0.8)
    parser.add_argument("--fill", type=float, default=0.2)
    parser.add_argument("--density", type=float, default=1.25)
    args = parser.parse_args()
    study(args.geometry, args.output, args.wall, args.skin, args.fill, args.density)
