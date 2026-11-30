"""Results page from bench/results (run bench/run.py first).

    uv run python bench/page.py NOTES.py OUT.html

NOTES.py is hand-written and defines STAMP, NOTES, LOSS_TITLE, LOSS_TEXT and LIMITS (HTML strings). Tables use the
like-for-like plateful number (at Bambu's gap where Bambu's gap is wider than 2 mm), as bench/run.py's summary does.
"""

import json
import sys
from html import escape
from pathlib import Path

from figures import colours, columns, gap_note, simplify

BENCH = Path(__file__).parent
R = BENCH / "results"
NAMES = {
    "RecommendedConfig_ModularRotatingDeskOrg-683170": "Modular Rotating Desk Organizer (your H2D project)",
    "RecommendedConfig_ModularRotatingDeskOrg-5bd806": "Modular Rotating Desk Organizer (earlier copy)",
    "Spartan_Master_Chief": "Spartan articulated figure (MakerWorld)",
    "series_1_part_packs": "Build Your Own Mech, series 1 (MakerWorld)",
    "Dummy_13_200_MALE_FEMALE_weapons_stand_b": "Dummy 13 at 200% with weapons (MakerWorld)",
    "DryPods_AMS2": "AMS 2 dry pods", "BentoBoxV2": "BentoBox V2", "Medium_Parts_Middle_Hinge": "Medium parts, middle hinge",
    "ALL_TEXT_ADJUSTED_FIT_PETG-09cc77": "Text labels, 123 parts", "ALL_TEXT_ADJUSTED_FIT_PETG-8b2880": "Text labels, 26 parts",
    "Alex_Lade_4x5_3x5_2x4_2x3": "Alex drawer inserts", "All_Bins": "All bins (H2D)", "All_Clips": "All clips",
    "Bambu_Lab_AMS_2_Pro_Lattice_Dry_Pods_V2_-72cc91": "AMS 2 Pro lattice dry pods (a)",
    "Bambu_Lab_AMS_2_Pro_Lattice_Dry_Pods_V2_-9b5e86": "AMS 2 Pro lattice dry pods (b)",
    "Bambu_spool_border_filament_clip_v5": "Spool border clips", "Boxes_H1": "Boxes H1 (grid boxes)",
    "Dessicant": "Desiccant holders", "Master_Bathroom_Drawers": "Bathroom drawer inserts", "axles": "Porsche 911 kit (axles)",
}  # fmt: skip
DESK = "real/RecommendedConfig_ModularRotatingDeskOrg-683170"
BOXES = "real/Boxes_H1-3eba20-pooled"


def name(case_id):
    stem = case_id.split("/", 1)[1]
    return next((v for k, v in NAMES.items() if stem.startswith(k)), stem)


def num(v):
    return f'<td class="num">{v}</td>'


def table(rows, hand=True):
    """Like-for-like rows of one mode; skipped and failed cases go to their own list below the table."""
    ok = [r for r in rows if r["status"] == "ok"]

    def mark(r):
        d = r["bambu"] - r["plateful"]
        return ('<span class="tag win">fewer</span>' if d > 0 else '<span class="tag lose">more</span>' if d < 0
                else '<span class="tag tie">same</span>')  # fmt: skip

    body = []
    for r in sorted(ok, key=lambda r: (r["plateful"] - r["bambu"], name(r["case"]))):
        gap = "" if r["bambu_gap"] is None else f"{r['bambu_gap']:.0f} mm"
        flag = f' <span class="muted">({escape("; ".join(r["nozzle_flags"]))})</span>' if r["nozzle_flags"] else ""
        body.append(f'<tr><td>{escape(name(r["case"]))}{flag}</td>{num(r["parts"])}' + (num(r["saved"]) if hand else "")
                    + num(r["bambu"]) + num(r["plateful"]) + f"<td>{mark(r)}</td>" + num(r["plateful_2mm"]) + num(gap) + "</tr>")  # fmt: skip
    total = (f'<tr class="total"><td>Total, {len(ok)} projects</td><td></td>' + (num(sum(r["saved"] for r in ok)) if hand else "")
             + num(sum(r["bambu"] for r in ok)) + num(sum(r["plateful"] for r in ok)) + "<td></td>"
             + num(sum(r["plateful_2mm"] for r in ok)) + "<td></td></tr>")  # fmt: skip
    head = ("<tr><th>Project</th><th>Parts</th>" + ("<th>As saved</th>" if hand else "")
            + "<th>Bambu Studio</th><th>plateful, same gap</th><th></th><th>plateful, 2 mm</th><th>Bambu's gap</th></tr>")  # fmt: skip
    out = f'<div class="scroll"><table><thead>{head}</thead><tbody>{"".join(body)}{total}</tbody></table></div>'
    if rest := [r for r in rows if r["status"] != "ok"]:
        items = "".join(
            f"<li><strong>{escape(name(r['case']))}</strong>: {r['status']}, {escape(r['reason'][:200])}</li>"
            for r in rest
        )
        out += f"<p>Not in the table:</p><ul>{items}</ul>"
    return out, ok


def synthetic(table_):
    fams = sorted({v["family"] for v in table_.values()})
    fills = sorted({v["fill"] for v in table_.values()})
    rows = ""
    for fam in fams:
        for who, key in (("Bambu Studio", "bambu_one_plate"), ("plateful", "plateful_one_plate")):
            cells = ""
            for f in fills:
                v = table_.get(f"{fam} {f}")
                cells += f'<td class="num">{round(100 * v[key])}%</td>' if v and v[key] is not None else "<td></td>"
            rows += f"<tr><td>{fam}</td><td>{who}</td>{cells}</tr>"
    head = "<tr><th>Puzzle family</th><th>Packer</th>" + "".join(f"<th>{f}% cut</th>" for f in fills) + "</tr>"
    n = max(v["n"] for v in table_.values())
    return f'<div class="scroll"><table><thead>{head}</thead><tbody>{rows}</tbody></table></div>', n


def thumb(d, p, fills, group):
    """One plate as a small to-scale SVG (paths simplified for drawing only)."""
    w, h = d["width"], d["depth"]
    fill = f' style="fill:{fills[group]}"' if group in fills else ""
    parts = "".join(f'<path class="part"{fill} d="{simplify(q)}"/>' for q in p["paths"])
    return (f'<svg class="thumb" viewBox="-2 -2 {w + 4} {h + 4}" role="img" aria-label="plate, {p["n"]} parts, '
            f'{p["fill"]:.0%} full"><g transform="matrix(1 0 0 -1 0 {h})" fill-rule="evenodd">'
            f'<rect class="bed" width="{w}" height="{h}"/><path class="keep" d="{d["keepout"]}"/>{parts}</g></svg>')  # fmt: skip


def strip(case, title, caption=""):
    """Three columns, as saved / Bambu / plateful (like for like), each its plate count and a wrapping row of plates."""
    d = json.loads((R / f"{case}.json").read_text())
    if "groups" not in d:
        return ""
    fills = colours(d)
    first = "Known one-plate answer" if "family" in d else "Original (as saved)"
    note = gap_note(d)
    caption = " ".join(x for x in (caption, note + "." if note else "") if x)
    cols = []
    for k, (name, col) in enumerate(zip((first, "Bambu Studio auto-arrange", "plateful"), columns(d))):
        thumbs = "".join(thumb(d, p, fills, g) for p, g in col)
        cols.append(f'<div class="col{" ours" if k == 2 else ""}"><h4>{escape(name)}</h4><p class="count"><b>{len(col)}</b> '
                    f'plate{"s" if len(col) != 1 else ""}</p><div class="thumbs">{thumbs}</div></div>')  # fmt: skip
    cap = f"<p>{escape(caption)}</p>" if caption else ""
    return f'<section class="strip"><h3>{escape(title)}</h3>{cap}<div class="cols">{"".join(cols)}</div></section>'


def strips(s, loss_title, loss_text) -> str:
    """The desk organizer both ways, the notes' highlighted case (Boxes H1), every other project where Bambu and
    plateful differ, five ties with the most parts, and three puzzles."""
    ok = [r for r in s["cases"] if r["status"] == "ok"]
    real = [r for r in ok if r["suite"] == "real"]
    single = {r["project"] for r in real if r["mode"] == "per-filament" and len(r["groups"]) == 1}
    real = [r for r in real if not (r["mode"] == "pooled" and r["project"] in single)]  # same parts, same run twice
    mode = {"per-filament": "one filament per plate", "pooled": "every part on one filament"}
    out = [strip(DESK + "-per-filament", "Your desk organizer, one filament per plate", "Parts in their filament colours."),
           strip(DESK + "-pooled", "Your desk organizer, every part on one filament"),
           strip(BOXES, loss_title, loss_text)]  # fmt: skip
    real = [r for r in real if not r["case"].startswith((DESK, BOXES.rsplit("-", 1)[0]))]
    differ = sorted((r for r in real if r["bambu"] != r["plateful"]),
                    key=lambda r: (r["plateful"] - r["bambu"], name(r["case"])))  # fmt: skip
    ties, projects = [], {r["project"] for r in differ}
    for r in sorted((r for r in real if r["bambu"] == r["plateful"]), key=lambda r: -r["parts"]):
        if r["project"] not in projects and len(ties) < 5:
            ties.append(r)
            projects.add(r["project"])
    for r in differ + ties:
        tag = (
            "same plates"
            if r["bambu"] == r["plateful"]
            else "fewer plates"
            if r["plateful"] < r["bambu"]
            else "more plates"
        )
        out.append(strip(r["case"], f"{name(r['case'])}, {mode[r['mode']]}", f"{r['parts']} parts. plateful: {tag}."))
    syn = [r for r in ok if r["suite"] == "synthetic"]
    for fam, want_win in (("jigsaw", True), ("nested", True), ("rects", False)):
        hits = [r for r in syn if r["family"] == fam and r["plateful"] == 1 and (r["bambu"] > 1 or not want_win)]
        if hits:
            r = max(hits, key=lambda r: (r["fill"], -r["seed"]))
            out.append(strip(r["case"], f"Puzzle: {fam}, {r['fill']}% of the plate cut into {r['groups'][0]['parts']} pieces",
                             "Scrambled pieces; a one-plate layout is known to exist."))  # fmt: skip
    return "\n".join(out)


def page(notes: dict) -> str:
    s = json.loads((R / "summary.json").read_text())
    real = [r for r in s["cases"] if r["suite"] == "real"]
    pf_table, _pf = table([r for r in real if r["mode"] == "per-filament"])
    po_table, _ = table([r for r in real if r["mode"] == "pooled"], hand=False)
    syn_table, syn_n = synthetic(s["synthetic"])
    t = s["real_totals"]["per-filament"]
    budget = next((r["budget"] for r in s["cases"] if r.get("budget")), None)
    STAMP, NOTES, LOSS_TITLE, LOSS_TEXT, LIMITS = (
        notes[k] for k in ("STAMP", "NOTES", "LOSS_TITLE", "LOSS_TEXT", "LIMITS")
    )
    css = (BENCH / "page.css").read_text()
    return f"""<title>Plateful Results</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Space+Grotesk:wght@500;600&display=swap">
<style>{css}</style>
<div class="page">
<h1>Plateful Results</h1>
<p class="lede">{STAMP} The same parts laid out three ways: as the file was saved, by Bambu Studio's auto-arrange, and by plateful. Fewer plates is better.</p>
<div class="tiles">
<div class="tile"><b>{t["bambu"]} &rarr; {t["plateful"]}</b><span>plates across {t["projects"]} real projects, Bambu Studio &rarr; plateful, one filament per plate, same gap as Bambu used</span></div>
<div class="tile"><b>{t["wins"]} / {t["ties"]} / {t["losses"]}</b><span>projects where plateful needs fewer / the same / more plates than Bambu Studio</span></div>
<div class="tile"><b>{t["plateful_2mm"]}</b><span>plates for the same projects when plateful uses its 2 mm gap everywhere</span></div>
</div>
<h2>Same parts, three layouts</h2>
<p>Each strip shows the same parts laid out three ways, plates drawn to scale. Red areas are keep-out zones.</p>
{strips(s, LOSS_TITLE, LOSS_TEXT)}
{NOTES}
<h2>Real projects, one filament per plate</h2>
<p>This is how you print: parts of different filaments never share a plate. "Same gap" means plateful was run with the smallest part-to-part distance Bambu Studio left in its own layout of that filament group, wherever that is wider than 2 mm, so the comparison is about packing, not spacing. Where Bambu's gap is 2 mm the two plateful columns are the same run. A note after a name means plateful used one H2D nozzle's area there, a strip Bambu's layout may not have used.</p>
{pf_table}
<h2>Real projects, every part on one filament</h2>
<p>A copy of each project with every part set to filament 1 and colour painting removed, given to both packers. This isolates the packing itself.</p>
{po_table}
<h2>Puzzles with a known answer</h2>
<p>A region of the X1 Carbon plate is cut into pieces, each shrunk by 1 mm so the original arrangement has exactly 2 mm gaps, then the pieces are scrambled. A one-plate layout is known to exist. The table shows how often each packer finds one, over {syn_n} puzzles per cell. "70% cut" means the pieces came from 70% of the plate.</p>
{syn_table}
<ul>
<li><strong>rects:</strong> plain rectangles. <strong>jigsaw:</strong> L, T, U and S shapes that must interlock. <strong>nested:</strong> frames and rings with smaller pieces cut from inside their holes.</li>
</ul>
<h2>How the comparison is made</h2>
<ul>
<li><strong>Bambu Studio auto-arrange</strong> is Bambu Studio's own arrange, run from its command line with rotations allowed. For the per-filament tables it arranges one filament group at a time, the rest set unprintable; a group of one filament gets no prime tower.</li>
<li><strong>plateful</strong> ran through the same code as the command, with its defaults and its {budget:g}-second budget for the whole project, shared by the filament groups.</li>
<li><strong>Every plateful layout</strong> passed plateful's exact-geometry check: the set gap between parts and half of it to plate edges and keep-out zones.</li>
<li><strong>Projects set to print object by object</strong> are left out: that needs gantry clearance plateful does not model, and the command refuses them.</li>
<li><strong>"As saved"</strong> counts the plates in the file as downloaded. Designers often spread parts over plates on purpose (by colour, by assembly step), so it is context, not a competitor.</li>
</ul>
<h2>Limits of these numbers</h2>
<ul>
{LIMITS}
</ul>
</div>"""


if __name__ == "__main__":
    notes: dict = {}
    # hand-written notes file, trusted like any script you run
    exec(Path(sys.argv[1]).read_text(), notes)  # nosemgrep: python.lang.security.audit.exec-detected.exec-detected
    Path(sys.argv[2]).write_text(page(notes))
