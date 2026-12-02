"""The README's three-way animation: one filament group of a project as downloaded, then as OrcaSlicer's auto-arrange,
Bambu Studio's auto-arrange and plateful place it, one row each, every plate at the same scale.

    uv run python docs/make_three_way.py PROJECT.3mf --filament 1 --caption "An example of packing: 6 parts that print in one colour"

Both slicers run their command-line auto-arrange with rotations on (bench/run.py's bambu_arrange: the project's other
build items are set unprintable, so only this group is arranged). plateful packs the same parts with the command's
defaults at Bambu's measured gap when that is wider than 2 mm, as the benchmark does. Every frame is an HTML page
screenshotted with headless Google Chrome; ImageMagick's `magick` joins them. Writes OUT.gif and OUT.png (the last
frame). Needs both slicers, Google Chrome and `magick`.

With --json the same measurements go to OUT.json instead, for the site's live version of the animation (web/index.html
draws it; it needs only the two slicers):

    uv run python docs/make_three_way.py PROJECT.3mf --filament 1 --caption "..." --json
"""

import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

import numpy as np
import shapely
from shapely import affinity

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
import run  # noqa: E402  (bench/ is not a package)
from make_images import CHROME  # noqa: E402

from plateful import threemf  # noqa: E402
from plateful.model import placed  # noqa: E402
from plateful.printer import plate_from_settings  # noqa: E402

ORCA = "/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer"
STEPS = 34  # frames of movement


def centred(g):
    c = g.centroid
    return affinity.translate(g, -c.x, -c.y), (round(c.x, 2), round(c.y, 2))


def svg_path(g, up: bool = False) -> str:
    """SVG path data of a (multi)polygon, y negated (SVG's y points down) unless `up`."""
    k = 1 if up else -1
    rings = [r for p in getattr(g, "geoms", [g]) if not p.is_empty for r in (p.exterior, *p.interiors)]
    return " ".join("M" + " L".join(f"{x:.1f},{k * y:.1f}" for x, y in r.coords) + "Z" for r in rings)


def z_angle(m) -> float:
    return math.degrees(math.atan2(m[1, 0], m[0, 0]))


def poses(src_proj, parts, arr) -> dict[int, tuple]:
    """Each part's (plate, x, y, rotation) in a slicer's arranged copy. The slicers reorder build items, so an arranged
    item is matched to a part of the same name whose matrix it equals up to a turn about Z, and the turned outline
    must cover the arranged one."""
    free = {p.key: p for p in parts}
    plates = sorted({q.plate for q in arr.parts})
    out = {}
    for q in arr.parts:
        mq = arr._items[q.key][0]
        shape_q, c = centred(q.footprint)
        best = None
        for p in free.values():
            if p.name != q.name:
                continue
            rel = mq[:3, :3] @ np.linalg.inv(src_proj._items[p.key][0][:3, :3])
            if not np.allclose(rel[2], [0, 0, 1], atol=1e-4) or np.linalg.det(rel) < 0:
                continue  # not a turn about Z: a different object of the same name
            a = z_angle(rel)
            err = affinity.rotate(centred(p.footprint)[0], a, origin=(0, 0)).symmetric_difference(shape_q).area
            if best is None or err < best[0]:
                best = (err, p.key, a)
        assert best and best[0] < 0.02 * q.footprint.area, f"no part matches the arranged {q.name!r}"
        del free[best[1]]
        out[best[1]] = (plates.index(q.plate), *c, round(best[2], 2))
    assert not free, f"{len(free)} parts missing from the arranged copy"
    return out


def data(src: Path, filaments: frozenset[int], budget: float) -> dict:
    proj = threemf.load(src)
    parts = [p for p in proj.parts if p.filaments == filaments]
    keys = {p.key for p in parts}
    rows, laid = {}, {}  # name -> {part key: pose}, name -> [(plate, footprint)]
    for name, binary in (("Orca Slicer", ORCA), ("Bambu Studio", None)):
        arr = run.bambu_arrange(src, keys, binary)
        laid[name] = [(q.plate, q.footprint) for q in arr.parts]
        rows[name] = poses(proj, parts, arr)
    gaps = {n: min(g for g in map(run.min_gap, run.by_plate(v)) if g is not None) for n, v in laid.items()}
    gap = gaps["Bambu Studio"]
    clearance = math.floor(gap * 100) / 100 if gap > run.DEFAULT_CLEARANCE + run.GAP_SLACK else run.DEFAULT_CLEARANCE
    packing, seconds = run.plateful(replace(proj, parts=parts), clearance, budget)
    plates = sorted({q.plate for q in packing.placements})
    by_key = {p.key: p for p in parts}
    rows["Plateful"], laid["Plateful"] = {}, []
    for q in packing.placements:
        fp = placed(by_key[q.key], q)
        rows["Plateful"][q.key] = (plates.index(q.plate), *centred(fp)[1], q.angle)
        laid["Plateful"].append((q.plate, fp))
    gaps["Plateful"] = min(g for g in map(run.min_gap, run.by_plate(laid["Plateful"])) if g is not None)
    usable = plate_from_settings(proj.settings).usable
    for n, v in laid.items():  # the picture's header claims one spacing for all three
        assert all(usable.buffer(0.01).contains(fp) for _, fp in v), (
            f"{n} places a part outside the plate's usable area"
        )
        assert gaps[n] > clearance - 0.01 and (n == "Plateful" or gaps[n] < clearance + run.GAP_SLACK), (
            f"{n}'s gap is {gaps[n]:.2f} mm"
        )
    rows = {"Plateful": rows["Plateful"], **rows}  # Plateful's row leads, the slicers' follow
    saved = sorted({p.plate for p in parts})
    W, D = proj.plate_size
    out = []
    for p in sorted(parts, key=lambda p: -p.footprint.area):
        shape, c = centred(p.footprint.simplify(0.1))
        out.append(
            {
                "d": svg_path(shape),
                "up": svg_path(shape, up=True),
                "s": [saved.index(p.plate), *c, 0],
                "r": [rows[n][p.key] for n in rows],
            }
        )
    print(f"{src.name}: {len(parts)} parts on {len(saved)} plates; " + ", ".join(
        f"{n} {1 + max(v[0] for v in rows[n].values())}" for n in rows) +
        "; smallest gaps " + ", ".join(f"{n} {g:.2f}" for n, g in gaps.items()) + f" mm; Plateful at {clearance:g} mm in {seconds}s")  # fmt: skip
    return {"w": W, "d": D, "keep": svg_path(shapely.box(0, 0, W, D).difference(usable)),
            "keep_up": svg_path(shapely.box(0, 0, W, D).difference(usable), up=True),
            "saved": len(saved), "names": list(rows), "parts": out, "clearance": clearance,
            "counts": [1 + max(v[0] for v in rows[n].values()) for n in rows]}  # fmt: skip


WIDTH, PAD, LAB, GX, GY, CAP = 900, 24, 190, 16, 22, 30  # px, except GX (mm between plates in a row)

PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;background:#f6f6f2;font-family:-apple-system,"Helvetica Neue",Arial,sans-serif;color:#1d2420}
.f{width:__W__px;padding:18px __PAD__px 0;box-sizing:border-box}
.title{position:relative;height:34px;font-size:25px;font-weight:700}
.title div{position:absolute;left:0;top:0;white-space:nowrap}
.title small{font-weight:500;color:#5f6b66}
svg{display:block;margin-top:10px;overflow:visible}
.name{font-size:16px;font-weight:600;fill:#5f6b66}.count{font-size:30px;font-weight:700;fill:#1d2420}
.mine .name,.mine .count{fill:#2f6db5}
.plate{fill:#e3e4df;stroke:#9a9c98;stroke-width:1.5}.keep{fill:#e8b0a8}
.ghost{fill:none;stroke:#b5b8b2;stroke-width:2;stroke-dasharray:9 8}
.part{fill:#10345c;fill-rule:evenodd}
.cap{font-size:14px;color:#6b746f;margin-top:10px}
</style></head><body><div class="f"><div class="title"><div id="t0"></div><div id="t1"></div></div>
<svg id="s"></svg><div class="cap" id="cap"></div></div><script>
const D=__DATA__, P=+new URLSearchParams(location.search).get("p"), {w:W,d:H,k,lab:LAB,gx:GX,gy:GY,n:N}=D;
const NS="http://www.w3.org/2000/svg", el=(n,a,t)=>{const e=document.createElementNS(NS,n);for(const x in a)e.setAttribute(x,a[x]);if(t)e.textContent=t;return e};
const s=document.getElementById("s"), RH=H*k;
s.setAttribute("width",LAB+(N*W+(N-1)*GX)*k);s.setAttribute("height",3*RH+2*GY);
const ease=t=>t<.5?4*t*t*t:1-Math.pow(-2*t+2,3)/2, clamp=t=>Math.min(1,Math.max(0,t)), fade=clamp((P-0.6)/0.4);
const X=(slot,x)=>slot*(W+GX)+x, Y=y=>H-y;
D.names.forEach((name,row)=>{const c=D.counts[row], g=el("g",{class:name==="Plateful"?"mine":""});
  const lines=name==="Plateful"?[name]:[name,"auto-arrange"], y0=row*(RH+GY)+RH/2;
  lines.forEach((l,j)=>g.append(el("text",{class:"name",x:0,y:y0-12-20*(lines.length-1-j)},l)));
  g.append(el("text",{class:"count",x:0,y:y0+26,opacity:fade},c+(c===1?" plate":" plates")));
  const r=el("g",{transform:`translate(${LAB} ${row*(RH+GY)}) scale(${k})`});
  for(let slot=0;slot<N;slot++){
    if(slot<D.saved&&slot>=c)r.append(el("rect",{class:"ghost",x:X(slot,0),y:0,width:W,height:H,rx:4,opacity:fade}));
    const p=el("g",{opacity:(slot<D.saved?1-fade:0)+(slot<c?fade:0)});
    p.append(el("rect",{class:"plate",x:X(slot,0),y:0,width:W,height:H,rx:4}));
    if(D.keep)p.append(el("path",{class:"keep",d:D.keep,transform:`translate(${X(slot,0)} ${H})`}));
    r.append(p)}
  D.parts.forEach((q,i)=>{const a=q.s,b=q.r[row];let rb=b[3];
    while(rb-a[3]>180)rb-=360;while(rb-a[3]<-180)rb+=360;
    const t=ease(clamp((P-0.3*i/Math.max(1,D.parts.length-1))/0.7));
    const x=X(a[0],a[1])+(X(b[0],b[1])-X(a[0],a[1]))*t, y=Y(a[2])+(Y(b[2])-Y(a[2]))*t;
    r.append(el("path",{class:"part",d:q.d,transform:`translate(${x} ${y}) rotate(${-(a[3]+(rb-a[3])*t)})`}))});
  g.append(r);s.append(g)});
const T=[document.getElementById("t0"),document.getElementById("t1")];
T[0].innerHTML=`As downloaded <small>· ${D.saved} plate${D.saved===1?"":"s"}</small>`;
T[1].innerHTML=`Arranged <small>· same parts, ${D.clearance} mm between parts, rotations on</small>`;
T[0].style.opacity=1-fade;T[1].style.opacity=fade;document.getElementById("cap").textContent=D.caption;
</script></body></html>"""


def render(d: dict, out: Path, caption: str) -> None:
    n = max(d["saved"], *d["counts"])
    # px per mm: a row of three plates or more fills WIDTH; with fewer the plates stay that size and the picture
    # is narrower, so its three rows still fit one screen
    k = (WIDTH - 2 * PAD - LAB) / (max(n, 3) * d["w"] + (max(n, 3) - 1) * GX)
    width = min(WIDTH, math.ceil(2 * PAD + LAB + (n * d["w"] + (n - 1) * GX) * k))
    d |= {"n": n, "k": k, "lab": LAB, "gx": GX, "gy": GY, "caption": caption}
    h = math.ceil(18 + 34 + 10 + 3 * d["d"] * k + 2 * GY + 10 + CAP)
    work = Path(tempfile.mkdtemp())
    page = work / "f.html"
    page.write_text(
        PAGE.replace("__DATA__", json.dumps(d, separators=(",", ":")))
        .replace("__W__", str(width))
        .replace("__PAD__", str(PAD))
    )
    frames = []
    for i in range(STEPS + 1):
        f = work / f"f{i:03d}.png"
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={work / 'u'}",
                        "--hide-scrollbars", f"--window-size={width},{h}", f"--screenshot={f}", f"{page.as_uri()}?p={i / STEPS:.4f}"],
                       capture_output=True, timeout=60, check=True)  # fmt: skip
        frames.append(str(f))
    gif = out.with_suffix(".gif")
    subprocess.run(["magick", "-delay", "150", frames[0], "-delay", "7", *frames[1:-1], "-delay", "400", frames[-1],
                    "-loop", "0", "-layers", "Optimize", str(gif)], check=True)  # fmt: skip
    shutil.copy(frames[-1], out.with_suffix(".png"))
    shutil.rmtree(work, ignore_errors=True)
    print(gif, gif.stat().st_size // 1024, "KB", f"{width}x{h}")


def scene(d: dict, caption: str) -> dict:
    """The page's scene format (web/plateful_web.py's docstring): each part's outline (y up) and, per layout, a pose
    per part and the plates it uses, as [plate, parts on it, % used (unknown here: 0), keep-out path]."""

    def layout(name, poses, n):
        return {"name": name, "poses": poses,
                "plates": [[k, sum(1 for p in poses if p[0] == k), 0, d["keep_up"]] for k in range(n)]}  # fmt: skip

    return {"w": d["w"], "d": d["d"], "caption": caption, "clearance": d["clearance"],
            "parts": [[q["up"], "#10345c"] for q in d["parts"]],
            "layouts": [layout("As downloaded", [q["s"] for q in d["parts"]], d["saved"])]
            + [layout(name, [q["r"][i] for q in d["parts"]], d["counts"][i]) for i, name in enumerate(d["names"])]}  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", type=Path)
    ap.add_argument("--filament", default="1", help="the group's filaments, comma separated (default 1)")
    ap.add_argument(
        "--caption",
        required=True,
        help='line under the picture, e.g. "An example of packing: 6 parts that print in one colour"',
    )
    ap.add_argument("--time", type=float, default=20, help="Plateful's time budget in seconds (default 20)")
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "images" / "demo-three-way")
    ap.add_argument("--json", action="store_true", help="write OUT.json for the site instead of the GIF")
    args = ap.parse_args()
    d = data(args.project.expanduser(), frozenset(int(x) for x in args.filament.split(",")), args.time)
    if args.json:
        out = args.out.with_suffix(".json")
        out.write_text(json.dumps(scene(d, args.caption), separators=(",", ":")))
        print(out, out.stat().st_size // 1024, "KB")
    else:
        render(d, args.out, args.caption)


if __name__ == "__main__":
    main()
