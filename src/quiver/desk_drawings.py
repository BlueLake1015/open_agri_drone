"""Generate orthographic print review sheets, bore schedules and per-step inspection records."""
import argparse
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import numpy as np
from build123d import import_step, import_brep

from quiver.bom import REPO_ROOT
from quiver.board_fit import write_csv
from quiver.bores import groups
from quiver.fastener_review import declarations, GUIDE
from quiver.frame import extract, face_drawings
from quiver.network_review import read
from quiver.part_review import printable_body, check_stl, read_stl
from quiver.review_package import read_run

REVIEW = {6:"Confirm head, compression and insert engagement", 7:"Check guides and battery datum",
          12:"Confirm both kits and eight M2 sites. Check board revision and J9/J10 hold",
          14:"Check cover, enclosure, pack and seal interfaces", 15:"Verify spacer alignment and joint preload",
          16:"Confirm sensor version and cable gauge", 19:"Confirm mates, wiring revisions and cable identity",
          20:"Verify seal specification and allowances", 21:"Verify LiDAR revision and cable view"}


def steps(guide):
    fasteners = list(declarations(guide))
    for block in re.split(r"^### Step ",guide,flags=re.M)[1:]:
        title,body = block.split("\n",1)
        n, name = title.split(". ",1)
        kit = body.split("- Parts needed:\n")[1].split("\n\n")[0]
        ids = [part for line in kit.split("\n- ")[0].splitlines()
               for part in re.findall(r"(?<![\d-])[1-4]\d{3}(?!\d)",line.partition("(")[0])]
        hardware = [f"{r['id']} × {r['listed_qty'] or '?'}" for r in fasteners if r["step"] == int(n)]
        yield dict(step=n,title=name.strip(), listed_ids=" ".join(dict.fromkeys(ids)),
                   hardware=", ".join(hardware), check=REVIEW.get(int(n),"Check drawing revision, part identity and fit"),
                   status="HOLD", reviewer="", evidence="")


def edges(triangles):
    verts, ix = np.unique(triangles.reshape(-1,3),axis=0,return_inverse=True)
    ids = ix.reshape(-1,3)
    a,b,c = triangles.transpose(1,0,2)
    normals = np.cross(b-a,c-a)
    normals /= np.linalg.norm(normals,axis=1)[:,None]
    nxt = np.roll(ids,-1,axis=1)
    order = np.argsort((np.minimum(ids,nxt)*len(verts)+np.maximum(ids,nxt)).ravel()).reshape(-1,2)
    pairs = normals[order//3]
    crease = (pairs[:,0]*pairs[:,1]).sum(axis=1) < np.cos(np.deg2rad(22))
    lines = verts[ids.ravel()[order]]
    return lines, pairs, crease


def section(triangles, axis, level):
    a,b = triangles, np.roll(triangles,-1,axis=1)
    hits = (a[:,:,axis] < level) != (b[:,:,axis] < level)
    x,y = a[hits], b[hits]
    return (x + (y-x)*((level-x[:,axis])/(y[:,axis]-x[:,axis]))[:,None]).reshape(-1,2,3)


def projection(values):
    lines, pairs, crease = values
    for i,j,k in ((0,1,2),(0,2,1),(1,2,0)):
        side = pairs[:,:,k] > 1e-5
        keep = crease | (side[:,0] != side[:,1])
        yield i, j, lines[keep][:,:,[i,j]]


def path(lines, center, offset, scale):
    xy = np.round((lines-center)*[scale,-scale]+offset,2)
    xy = xy[np.linalg.norm(xy[:,0]-xy[:,1],axis=1)>0.02]
    if not len(xy):
        return ""
    return "".join("M%.2f %.2fL%.2f %.2f"%tuple(x) for x in xy.reshape(-1,4))


def sheet(file, row, name, count):
    if check_stl(file,float(row["volume_mm3"])) != int(row["triangles"]):
        raise ValueError("mesh inventory changed")
    t = read_stl(file)["vertices"].astype(float)
    xyz = t.reshape(-1,3)
    dims = np.array([float(row[k+"_mm"]) for k in "xyz"])
    if not np.allclose(np.ptp(xyz,axis=0),dims,atol=.03):
        raise ValueError("mesh and source extents disagree")
    center = (xyz.min(axis=0)+xyz.max(axis=0))/2
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1180" height="850" viewBox="0 0 1180 850">',
           '<rect width="1180" height="850" fill="white"/><g font-family="sans-serif" fill="#132f40">',
           '<text x="40" y="40" font-size="16" letter-spacing="3">QUIVER   /   PT3     +     PRINT REVIEW</text>',
           f'<text x="40" y="80" font-size="25">{row["id"]}   {escape(name)}</text>',
           f'<text x="1135" y="40" text-anchor="end" fill="#aa421b">HOLD   /   NOMINAL ONLY</text>',
           f'<text x="1135" y="78" text-anchor="end">{row["material"]}   ·   Qty {row["qty"]}   ·   {count} complete bores</text>']
    views = list(projection(edges(t)))
    views.append((0,1,section(t,2,center[2])[:,:,:2]))
    for idx, (i,j,raw) in enumerate(views):
        x,y = 40+560*(idx%2),107+333*(idx//2)
        scale = min(438/dims[i], 220/dims[j])
        title = "XYZ"[i]+" / "+"XYZ"[j] if idx != 3 else f"MID SECTION    Z = {center[2]:.3f} mm"
        content = path(raw, center[[i,j]], [x+274,y+158], scale)
        a,b = dims[i]*scale/2,dims[j]*scale/2
        svg += [f'<rect x="{x}" y="{y}" width="540" height="315" fill="#f7fafb" stroke="#cfdbde"/>',
                f'<text x="{x+16}" y="{y+25}" font-size="14" font-weight="bold">{title}</text>']
        if content:
            svg.append(f'<path d="{content}" fill="none" stroke="#185065" stroke-width="0.85"/>')
        else:
            svg.append(f'<text x="{x+180}" y="{y+160}">Empty section</text>')
        if idx != 3:
            svg += [f'<path d="M{x+274-a} {y+279}v10m0 -5h{2*a}m0 -5v10M{x+33} {y+158-b}h10m-5 0v{2*b}m-5 0h10" stroke="#138272"/>',
                    f'<text x="{x+274}" y="{y+305}" text-anchor="middle" font-size="14">{dims[i]:.3f} mm</text>',
                    f'<text transform="translate({x+26} {y+158}) rotate(-90)" text-anchor="middle" font-size="14">{dims[j]:.3f} mm</text>']
    svg += ['<text x="40" y="796" font-size="15">Shown edges include hidden features. Independent scales. Verify bores in the CAD schedule. Tolerances pending.</text>',
            f'<text x="40" y="826" font-size="14">STL   /   {escape(file.name)}    ·    SHA-256   {sha256(file.read_bytes()).hexdigest()}</text></g></svg>']
    return "\n".join(svg)+"\n"


def stock_sheets(out, items):
    """Nominal lengths and end profiles only. No tooling or loss allowance."""
    import ezdxf
    from ezdxf import bbox
    from quiver.drawings import sheet as flat_sheet

    schedule = []
    for path in sorted((out/"beam-faces").glob("*.dxf")):
        key = path.name[:4]
        bounds = bbox.extents(ezdxf.readfile(path).modelspace()).size
        row = dict(x_mm=bounds.x,y_mm=bounds.y,
                   material=items[key]["material"],qty=items[key]["qty_vehicle"],z_mm=2 if key=="1221" else 1)
        holes = flat_sheet(path,out/(path.stem+".svg"),row)
        schedule.extend(dict(face=path.stem,diameter_mm=d,x_mm=x,y_mm=y) for d,x,y in holes)
    write_csv(out/"beam-circles.csv",schedule)
    for key, length, od, bore in [("1310",400,30,28),("1320",500,30,28),("1412",360,30,28),("1350",66,40,30)]:
        row=items[key]
        if key!="1350" and row["spec"] != f"{od}x{bore} mm tube, cut to {length} mm":
            raise ValueError("stock specification changed")
        note = ("Arm end detail is an unapproved CAD comparison." if key=="1412" else
                "Verify material and end allowances.")
        h=od*700/length
        g=bore*700/length
        svg=f"""<svg xmlns="http://www.w3.org/2000/svg" width="1180" height="850" viewBox="0 0 1180 850">
<rect width="1180" height="850" fill="white"/><g fill="#132f40" font-family="sans-serif" font-size="18">
<text x="54" y="52">QUIVER   /   PT3     +     STOCK REVIEW</text><text x="54" y="100" font-size="27">{key}    {escape(row["name"])}</text>
<text x="1120" y="52" text-anchor="end" fill="#aa421b">HOLD   /   NOMINAL ONLY</text>
<g fill="#f3f8f8" stroke="#185065" stroke-width="2">
<rect x="75" y="{410-h/2}" width="700" height="{h}"/><path stroke-dasharray="6 4" d="M75 {410-g/2}h700 M75 {410+g/2}h700"/>
<circle cx="975" cy="410" r="115"/><circle cx="975" cy="410" r="{115*bore/od}" fill="white"/>
<path d="M75 143v20m0 -10h700m0 -10v20" stroke="#138272"/></g>
<text x="425" y="144" text-anchor="middle">{length} mm</text>
<text x="975" y="570" text-anchor="middle">OD {od} mm   ·   ID {bore} mm</text>
<text x="54" y="704">Material   {escape(row["material"])}    ·    Qty   {row["qty_vehicle"]}    ·    Nominal wall   {(od-bore)/2:g} mm</text>
<text x="54" y="752">{note}</text><text x="54" y="798">Independent scales. No acceptance tolerances assigned.</text>
</g></svg>"""
        (out/f"{key}.svg").write_text(svg+"\n")


def run(folder, out):
    profile, items = read_run(folder)
    if profile != "clearance-study":
        raise ValueError("expected clearance study")
    out.mkdir(parents=True)
    manifest = json.loads((folder/"design.json").read_text())
    bores = []
    with TemporaryDirectory() as work:
        for row in read(folder/"geometry/parts.csv"):
            key = row["id"]
            file = folder/"geometry"/row["file"]
            if file.suffix == ".dxf":
                (out/f"{key}.svg").write_bytes(file.with_suffix(".svg").read_bytes())
                continue
            src = items[key]["design_ref"]
            if key == "2341":
                src, = [k for k in manifest["models"] if Path(k).name.startswith("2341")]
            model = manifest["models"].get(src)
            source = folder/model["path"] if model and key != "2311" else REPO_ROOT/src
            digest = sha256(source.read_bytes()).hexdigest()
            if row["source_sha256"] != digest:
                raise ValueError(f"{key}: changed CAD")
            shape = (import_step if source.suffix == ".step" else import_brep)(source)
            body = printable_body(key, shape, digest, Path(work))
            previous = len(bores)
            for tag,group in sorted(groups(body).items()):
                for n,h in enumerate(group,1):
                    bores.append(dict(part=key,feature=f"{tag}/{n}",axis=h.axis,diameter_mm=round(2*h.radius,6),
                                      depth_mm=round(h.length,6),**{f"{end}_{axis}_mm":round(v,6)
                                      for end,point in [("start",h.start),("end",h.end)] for axis,v in zip("xyz",point)},
                                      tolerance="",basis="",status="HOLD"))
            (out/f"{key}.svg").write_text(sheet(file,row,items[key]["name"],len(bores)-previous))
            print(key,len(bores)-previous,flush=True)
    for key in ("1211","1212","1221"):
        face_drawings(out/"beam-faces",key,extract(key,REPO_ROOT/items[key]["design_ref"]))
    stock_sheets(out, items)
    write_csv(out/"bores.csv",bores)
    write_csv(out/"assembly-steps.csv",list(steps(GUIDE.read_text())))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder",type=Path)
    cli.add_argument("--output",type=Path,required=True)
    opt = cli.parse_args()
    run(opt.folder,opt.output)
