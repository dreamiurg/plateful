"""The before/after report: one self-contained HTML page, inline SVG, no scripts, no external assets."""

import re
from html import escape
from pathlib import Path

import shapely
from shapely.geometry import box

from plateful.model import PlateSpec
from plateful.pack import utilization

THUMB = 200  # px for a plate's width
UNKNOWN = "#9a9a9a"
STYLE = """
:root{color-scheme:light dark;--fg:#1d1d1f;--muted:#6e6e73;--bg:#fff;--plate:#f2f2ee;--edge:#8a8a8a;--no:#e8b4b4}
@media (prefers-color-scheme:dark){:root{--fg:#ececee;--muted:#a1a1a6;--bg:#18181a;--plate:#2b2b2e;--edge:#77777c;--no:#5a3436}}
body{margin:0;padding:16px;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
h1{font-size:20px;margin:0;overflow-wrap:anywhere}.result{font-size:17px;margin:4px 0 8px}
ul{margin:0 0 12px;padding-left:20px;color:var(--muted)}
.legend{display:flex;flex-wrap:wrap;gap:6px 16px;align-items:center;color:var(--muted);font-size:13px;margin-bottom:20px}
.sw{display:inline-block;width:12px;height:12px;border:1px solid var(--fg);border-radius:2px;vertical-align:-2px;margin-right:5px}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,440px),1fr));gap:24px}
h2{font-size:16px;margin:0 0 10px}.plates{display:flex;flex-wrap:wrap;gap:16px;align-items:flex-start}
figure{margin:0;max-width:100%}svg{max-width:100%;height:auto;display:block}figcaption{font-size:13px;color:var(--muted);text-align:center;margin-top:4px}
svg .plate{fill:var(--plate);stroke:var(--edge)}svg .no{fill:var(--no)}svg .part{stroke:var(--fg)}
"""


def _path(geom) -> str:
    polys = getattr(geom, "geoms", [geom])
    rings = [r for p in polys if not p.is_empty for r in (p.exterior, *p.interiors)]
    return " ".join("M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in r.coords) + " Z" for r in rings)


def _colour(colours: list[str], filament: int) -> str:
    c = colours[filament - 1][:7] if 0 < filament <= len(colours) else ""
    return c if re.fullmatch(r"#[0-9A-Fa-f]{6}", c) else UNKNOWN  # project data: only a plain hex colour goes in


def plate_svg(number: int, parts, plate: PlateSpec, colours: list[str]) -> str:
    """One plate, drawn to the same scale as every other: `parts` is [(footprint, filament)]."""
    w, d = plate.width, plate.depth
    footprints = [f for f, _ in parts]
    # the view grows to show parts lying off the plate (possible in the original layout)
    x0, y0, x1, y1 = shapely.total_bounds([box(0, 0, w, d), *footprints])
    shapes = "".join(f'<path class="part" d="{_path(f)}" fill="{_colour(colours, k)}"/>' for f, k in parts)
    return (
        f'<figure><svg viewBox="{x0 - 2:.2f} {d - y1 - 2:.2f} {x1 - x0 + 4:.2f} {y1 - y0 + 4:.2f}" '
        f'width="{(x1 - x0 + 4) * THUMB / w:.0f}" role="img" aria-label="plate {number}" xmlns="http://www.w3.org/2000/svg">'
        f'<g transform="matrix(1 0 0 -1 0 {d})" fill-rule="evenodd" stroke-width="{w / THUMB:.2f}">'
        f'<rect class="plate" width="{w}" height="{d}"/>'
        f'<path class="no" d="{_path(box(0, 0, w, d).difference(plate.usable))}"/>{shapes}</g></svg>'
        f"<figcaption>Plate {number} · {len(parts)} part{'s' * (len(parts) != 1)} · "
        f"{utilization(footprints, plate):.0%}</figcaption></figure>"
    )


def write_report(path, title: str, summary: str, notes: list[str], before, after, colours: list[str]) -> None:
    """`before` and `after` are [(plate number, [(footprint, filament)], PlateSpec)]; `colours` are the project's
    filament_colour values, filament 1 first."""
    used = sorted({k for _, parts, _ in [*before, *after] for _, k in parts})
    legend = "".join(
        f'<span><i class="sw" style="background:{_colour(colours, k)}"></i>Filament {k}</span>' for k in used
    )
    legend += '<span><i class="sw" style="background:var(--no)"></i>No parts here: keep-out zone, prime tower or beyond the nozzle\'s reach</span>'

    def column(heading, plates):
        figs = "".join(plate_svg(n, parts, spec, colours) for n, parts, spec in plates)
        return f'<section><h2>{heading}</h2><div class="plates">{figs}</div></section>'

    Path(path).write_text(
        f"<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
        f"<title>{escape(title)}: Plateful</title><style>{STYLE}</style>"
        f"<h1>{escape(title)}</h1><p class='result'>{escape(summary)}</p>"
        + ("<ul>" + "".join(f"<li>{escape(n)}</li>" for n in notes) + "</ul>" if notes else "")
        + f"<div class='legend'>{legend}</div>"
        + f"<div class='cols'>{column('Before', before)}{column('After: Plateful', after)}</div></html>",
        encoding="utf-8",
    )
