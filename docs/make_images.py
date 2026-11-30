"""The README's pictures of the desk organizer: Bambu Studio's own 3D renders of every plate, before and after.

    uv run python docs/make_images.py ORIGINAL.3mf PACKED.3mf REPORT_PROJECT.3mf

    e.g. uv run python docs/make_images.py desk-organizer.3mf \\
         out/DeskOrganizer.packed.3mf drawers.3mf

ORIGINAL is the desk organizer as downloaded (read, never changed); PACKED is plateful's output for it.
REPORT_PROJECT is packed again, into a temp folder, for a screenshot of the report page plateful writes.

"Before" is Bambu Studio's auto-arrange run one filament group at a time, as bench/run.py's bambu_arrange does.
Bambu Studio renders each plate (--export-png, iso view). It zooms every render to its parts, so each render is
scaled back to one size and set on a drawn plate. Pages are composed in HTML and screenshotted with headless Google
Chrome. Writes docs/images/before-after.png, before-after-narrow.png, closeup.png and report.png.
Needs Bambu Studio, Google Chrome and ImageMagick's `magick`.
"""

import itertools
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import shapely
from shapely import affinity

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
import run  # noqa: E402  (bench/ is not a package)

from plateful import threemf  # noqa: E402
from plateful.cli import main as plateful_main  # noqa: E402
from plateful.printer import bambu_binary  # noqa: E402

OUT = ROOT / "docs" / "images"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
AZ, EL = 45, 45  # Bambu Studio's iso camera, fitted against its renders of flat plates
FONT = "-apple-system, 'Helvetica Neue', Helvetica, Arial, sans-serif"
BG, INK, MUTED, PLATE, PLATE_EDGE, PLATE_SIDE = "#eceef1", "#1c1f24", "#5b626d", "#a7acb4", "#8d939c", "#7b818a"


def bambu(*args: str) -> None:
    """Bambu Studio's CLI with a timeout and one retry: it now and then hangs on a macOS dialog."""
    for attempt in (1, 2):
        try:
            subprocess.run([bambu_binary(), "--debug", "1", *args], capture_output=True, timeout=300, check=True)
            return
        except subprocess.TimeoutExpired:
            if attempt == 2:
                raise


def only(src: Path, keep: set[int], out: Path) -> Path:
    """A copy of src whose build items not in `keep` are unprintable (Bambu neither arranges nor renders them)."""

    def edit(name, data):
        if name != threemf.MODEL:
            return data
        text, n = data.decode(), itertools.count()
        b = text.index("<build")
        tail = threemf.ITEM_TAG.sub(lambda m: m.group() if next(n) in keep else run._unprintable(m.group()), text[b:])
        return (text[:b] + tail).encode()

    return run._rewrite(src, out, edit)


def renders(src: Path, d: Path) -> list[Path]:
    d.mkdir(parents=True, exist_ok=True)
    bambu("--export-png", "0", "--camera-view", "0", "--outputdir", str(d), str(src))
    return sorted(d.glob("plate_*_0.png"), key=lambda p: int(p.name.split("_")[1]))


def alpha(png: Path) -> np.ndarray:
    raw = subprocess.run(
        ["magick", str(png), "-alpha", "extract", "-depth", "8", "gray:-"], capture_output=True, check=True
    ).stdout
    n = math.isqrt(len(raw))
    return np.frombuffer(raw, np.uint8).reshape(n, n) > 20


def iso(geom):
    """Plate-frame geometry -> iso screen units (mm, y down)."""
    return affinity.scale(affinity.rotate(geom, AZ, origin=(0, 0)), 1, -math.sin(math.radians(EL)), origin=(0, 0))


def fit(png: Path, footprints) -> tuple[float, float, float]:
    """px per mm and the pixel position of the plate origin in a render. The render's width is set by the parts'
    footprints alone (heights only stretch it vertically), and its lowest pixel is a footprint point at z = 0."""
    ys, xs = np.nonzero(alpha(png))
    x0, _, x1, y1 = iso(shapely.union_all(footprints)).bounds
    s = (xs.max() + 1 - xs.min()) / (x1 - x0)
    return s, xs.min() - s * x0, ys.max() + 1 - s * y1


# ---------- the pictures ----------


def plate_svg(k: float, plate, ox: float, oy: float, dashed=False) -> str:
    """A drawn plate at k px per mm with its origin at (ox, oy): top face and a thin front edge."""
    top = affinity.affine_transform(iso(plate), [k, 0, 0, k, ox, oy])
    pts = list(top.exterior.coords)[:-1]
    path = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + " Z"
    if dashed:
        cx, cy = top.centroid.x, top.centroid.y
        return (
            f'<path d="{path}" fill="none" stroke="{PLATE_EDGE}" stroke-width="2" stroke-dasharray="8 7"/>'
            f'<text x="{cx:.1f}" y="{cy:.1f}" text-anchor="middle" dominant-baseline="middle" fill="{MUTED}" '
            f'font-family="{FONT}" font-size="{28 * k / 0.6:.0f}">not needed</text>'
        )
    t = 7 * k / 0.6  # plate thickness, px
    lo = max(pts, key=lambda p: p[1])
    i = pts.index(lo)
    side = [pts[i - 1], lo, pts[(i + 1) % len(pts)]]
    edge = (
        "M"
        + " L".join(f"{x:.1f},{y:.1f}" for x, y in side)
        + " "
        + " L".join(f"{x:.1f},{y + t:.1f}" for x, y in reversed(side))
        + " Z"
    )
    return f'<path d="{edge}" fill="{PLATE_SIDE}"/><path d="{path}" fill="{PLATE}" stroke="{PLATE_EDGE}" stroke-width="1.5"/>'


def scene(slots, k: float, top: float, plate) -> tuple[str, float, float]:
    """One row of plates. slots: [(png, s, tx, ty) or None for a plate that is gone]. Returns html, width, height."""
    x0, y0, x1, y1 = iso(plate).bounds
    w, h = (x1 - x0) * k, (y1 - y0) * k
    gap = 0.11 * w
    ox0, oy = -x0 * k, top - y0 * k
    svg, imgs = [], []
    for j, slot in enumerate(slots):
        ox = ox0 + j * (w + gap)
        svg.append(plate_svg(k, plate, ox, oy, dashed=slot is None))
        if slot:
            png, s, tx, ty = slot
            r = k / s
            imgs.append(
                f'<img src="{png.as_uri()}" style="position:absolute;left:{ox - tx * r:.1f}px;top:{oy - ty * r:.1f}px;width:{512 * r:.1f}px">'
            )
    width, height = len(slots) * w + (len(slots) - 1) * gap, top + h + 12 * k / 0.6
    html = (f'<div style="position:relative;width:{width:.0f}px;height:{height:.0f}px">'
            f'<svg width="{width:.0f}" height="{height:.0f}" style="position:absolute;left:0;top:0">{"".join(svg)}</svg>'
            f'{"".join(imgs)}</div>')  # fmt: skip
    return html, width, height


def page(body: str, width: int) -> str:
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>body{{margin:0;background:{BG};color:{INK};'
            f'font-family:{FONT}}}.wrap{{width:{width}px;padding:56px 64px 48px;box-sizing:border-box}}'
            f'h2{{font-size:{54 if width > 1200 else 42}px;font-weight:650;margin:0 0 6px;letter-spacing:-.01em}}h2 b{{font-weight:800}}'
            f'.sub{{font-size:24px;color:{MUTED};margin:0 0 4px}}.row{{margin-bottom:34px}}'
            f'.note{{font-size:30px;color:{MUTED};margin-top:8px}}.tiles{{display:flex;gap:40px}}'
            f'.tile{{flex:1;background:{PLATE};border-radius:18px;display:flex;align-items:center;justify-content:center;'
            f'height:420px}}.tile img{{width:88%;height:88%;object-fit:contain}}</style></head>'
            f'<body><div class="wrap">{body}</div></body></html>')  # fmt: skip


def shoot(html: str, out: Path, width: int) -> None:
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "p.html"
        f.write_text(html)
        # tall window, then trim the empty background below the content
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--screenshot={out}",
                        f"--window-size={width},3000", f"--user-data-dir={d}/u", f.as_uri()],
                       capture_output=True, timeout=120, check=True)  # fmt: skip
    h = subprocess.run(
        ["magick", str(out), "-trim", "-format", "%h", "info:"], capture_output=True, text=True, check=True
    ).stdout
    subprocess.run(["magick", str(out), "-trim", "+repage", "-background", BG, "-gravity", "center",
                    "-extent", f"{width}x{int(h) + 96}", str(out)], check=True)  # fmt: skip


def nests(parts) -> list[tuple]:
    """(frame, [parts inside it]) on one plate, most guests first: a part counts as inside when it lies within the
    frame's outline with the holes filled."""

    def filled(g):
        return shapely.union_all([shapely.Polygon(q.exterior) for q in getattr(g, "geoms", [g])])

    out = [(a, [b for b in parts if b is not a and filled(a.footprint).contains(b.footprint)]) for a in parts]
    return sorted([x for x in out if x[1]], key=lambda x: -len(x[1]))


def closeups(packed: Path, out, tmp: Path) -> str:
    """Tiles of plateful's own nests: each frame with the parts it holds, rendered alone so Bambu zooms in on it."""
    plate = max(range(out.plate_count), key=lambda k: len(nests([q for q in out.parts if q.plate == k])))
    tiles = []
    for j, (frame, guests) in enumerate(nests([q for q in out.parts if q.plate == plate])[:2]):
        d = tmp / f"nest{j}"
        d.mkdir()
        png = renders(only(packed, {frame.key, *(g.key for g in guests)}, d / "in.3mf"), d / "png")[plate]
        crop = d / "crop.png"
        subprocess.run(["magick", str(png), "-trim", "+repage", "-bordercolor", "none", "-border", "18",
                        str(crop)], check=True)  # fmt: skip
        tiles.append(f'<div class="tile"><img src="{crop.as_uri()}"></div>')
    return "".join(tiles)


def main() -> None:
    original = Path(sys.argv[1]).expanduser()
    packed, other = Path(sys.argv[2]), Path(sys.argv[3]).expanduser()
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        report = Path(t) / "report.packed.3mf"
        if plateful_main([str(other), "-o", str(report)]) != 0:
            raise SystemExit(f"Plateful failed on {other}")
        draw(original, packed, report.with_suffix(".html"), Path(t))


def draw(original: Path, packed: Path, report: Path, tmp: Path) -> None:
    proj = threemf.load(original)
    plate = shapely.geometry.box(0, 0, *proj.plate_size)
    groups: dict[frozenset, list] = {}
    for p in proj.parts:
        groups.setdefault(p.filaments, []).append(p)
    before, after = {}, {}
    for fil in sorted(groups, key=sorted):  # Bambu's auto-arrange, one filament group at a time
        d = tmp / f"before-{'+'.join(map(str, sorted(fil)))}"
        d.mkdir()
        inp = only(original, {p.key for p in groups[fil]}, d / "in.3mf")
        bambu("--arrange", "1", "--allow-rotations", "--outputdir", str(d), "--export-3mf", "arr.3mf", str(inp))
        arr = threemf.load(d / "arr.3mf")
        before[fil] = [(png, *fit(png, [q.footprint for q in arr.parts if q.plate == k]))
                       for k, png in enumerate(renders(d / "arr.3mf", d / "png"))]  # fmt: skip
    out = threemf.load(packed)
    for k, png in enumerate(renders(packed, tmp / "after")):
        mine = [q for q in out.parts if q.plate == k]
        after.setdefault(next(iter({q.filaments for q in mine})), []).append(
            (png, *fit(png, [q.footprint for q in mine]))
        )

    nb, na = sum(map(len, before.values())), sum(map(len, after.values()))
    print(
        f"before {nb} plates, after {na} plates",
        {"+".join(map(str, sorted(f))): (len(before[f]), len(after.get(f, []))) for f in before},
    )

    def above(png, s, ty):
        """How far a render reaches above its plate's back corner, in render px."""
        ys, _ = np.nonzero(alpha(png))
        return max(0.0, ty + s * iso(plate).bounds[1] - ys.min())

    def rows(per_row: int, width: int):
        # columns line up by filament; a plate plateful did without stays as a dashed outline
        b, a = [], []
        for f in before:
            n = len(before[f])
            b += before[f]
            a += after.get(f, []) + [None] * (n - len(after.get(f, [])))
        inner = width - 128
        x0, _, x1, _ = iso(plate).bounds
        cols = min(per_row, len(b))
        k = inner / (cols * (x1 - x0) + (cols - 1) * 0.11 * (x1 - x0))
        top = max(above(png, s, ty) * k / s for png, s, _, ty in b + [x for x in a if x]) + 6
        chunks = lambda xs: [xs[i : i + per_row] for i in range(0, len(xs), per_row)]  # noqa: E731
        rb = "".join(scene(c, k, top, plate)[0] for c in chunks(b))
        ra = "".join(scene(c, k, top, plate)[0] for c in chunks(a))
        return rb, ra

    for name, width, per_row in (("before-after", 2000, 6), ("before-after-narrow", 1000, 3)):
        rb, ra = rows(per_row, width)
        body = (f'<div class="row"><h2>Bambu Studio auto-arrange: <b>{nb} plates</b></h2>{rb}</div>'
                f'<div class="row"><h2>Plateful: <b>{na} plates</b></h2>{ra}</div>'
                f'<div class="note">Same parts, same 2 mm gap, each filament on its own plates.</div>')  # fmt: skip
        shoot(page(body, width), OUT / f"{name}.png", width)
        print("wrote", OUT / f"{name}.png")

    shoot(page(f'<div class="tiles">{closeups(packed, out, tmp)}</div>', 1600), OUT / "closeup.png", 1600)
    print("wrote", OUT / "closeup.png")

    # the report plateful writes beside its output, as a browser shows it (2x for sharp text)
    shot = OUT / "report.png"
    with tempfile.TemporaryDirectory() as d:
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2",
                        f"--screenshot={shot}", "--window-size=1000,2000", f"--user-data-dir={d}/u", report.resolve().as_uri()],
                       capture_output=True, timeout=120, check=True)  # fmt: skip
    subprocess.run(
        ["magick", str(shot), "-trim", "+repage", "-bordercolor", "white", "-border", "40", str(shot)], check=True
    )
    print("wrote", shot)


if __name__ == "__main__":
    main()
