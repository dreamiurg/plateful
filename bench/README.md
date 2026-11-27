# plateful benchmark

How good are plateful's layouts? Each case lays out the same parts three ways and measures them:
- as saved: a designer's or owner's hand layout;
- Bambu Studio's own auto-arrange, through its CLI, which runs the same global arrange as the GUI button;
- plateful, through `plateful.cli.pack_project`, the code the command runs, with the command's defaults.

    uv run python bench/run.py                         # both suites, from where the last run stopped
    uv run python bench/run.py --suite all --force     # everything from scratch
    uv run python bench/run.py --suite real --time 60  # plateful seconds per project (default: the command's --time)
    uv run python bench/run.py --suite synthetic --seeds 5 --printer h2d
    uv run python bench/page.py NOTES.py OUT.html      # results page from bench/results
    uv run python bench/figures.py                     # docs/images/*.svg, *.png and CREDITS.md

## Running it

- `--jobs` sets the number of cases run in parallel. The default is 4, or fewer on a small machine.
- Results go to `bench/results/{real,synthetic}/<case>.json` plus `bench/results/summary.json`. The tables are printed at the end.
- A case whose JSON exists without an `error` key is skipped, unless you pass `--force`.
- It needs Bambu Studio (see `plateful.printer.bambu_binary`).

## plateful's side

- **Settings:** plateful runs with the command's defaults: 2 mm clearance, 15 degree rotation steps, strategy `rr`, seed 0.
- **Time budget:** `--time` is one budget for the whole project, like the command's `--time`. `pack_project` shares it among the filament groups in proportion to their part counts.
- **Grouping, prime tower and nozzle:** these are all `pack_project`'s.
  - It groups parts by filament set, including painted and support filaments.
  - It keeps a group that mixes filaments clear of the prime tower.
  - On the H2D, a group that does not fit where both nozzles reach falls back to one nozzle's area. Such rows are flagged with the nozzle area used, because Bambu's layout may not use that strip.
- **Valid layouts:** `pack` raises on any invalid layout, so every plateful layout that appears passed its exact-geometry check.

## Suites

**Real projects** (your own list in `corpus.toml`, copied from `corpus.example.toml`; git ignores it) are third-party `.3mf` files outside the repo. They are read, never modified: every edit goes into a temp copy. Projects that print by object (the project setting or any plate's own) are recorded as skipped and kept out of every total. By-object printing needs gantry clearance that plateful does not model, and the command refuses such projects. Each project runs in two modes:

- `per-filament`: the project as it is. This is how the owner prints, with each filament group on its own plates. The Bambu baseline runs once per plateful group, on a copy where every other group's items are `printable="0"`, so Bambu arranges that group alone. With one filament left it reserves no prime tower.
- `pooled`: one pooled copy, with every `extruder` set to 1 and every `paint_color` stripped from the meshes. The same copy goes to Bambu's arrange and to plateful, so neither sees a second filament. This isolates the packing itself.

**Synthetic puzzles** have a known answer.
- A dissection of the plate's usable area into pieces guarantees that a one-plate layout exists.
- Every piece then shrinks by half the 2 mm clearance, so that layout has exactly 2 mm between parts and 1 mm to the edge. The run asserts this with `plateful.pack.validate`.
- The pieces are scrambled: turned by a random multiple of 90 degrees and placed at the origin.
- They are written as prism STLs, with holes as through-holes, by `tests/make_fixtures.py`'s `prism` and `write_stl`.
- `project_from_stls` builds a project from them, and both packers get that same project.

Families:
- `rects`: guillotine-cut rectangles.
- `jigsaw`: polyomino-like pieces of 1-6 cells on a grid of cells about 20 mm across.
- `nested`: rectangular frames whose hole is cut into pieces, square frames with a round hole that holds a ring holding a disc, and ordinary rectangles.

Fill levels 50-100 % drop random pieces until the kept pieces cover that share of the usable area, measured before the shrink. `footprint fill` is the share after the shrink. The table gives the share of instances each packer fits on one plate.

## Reading the numbers

- **plates**: plates used. The saved count is distinct plates over all parts, because hand layouts may mix filaments on one plate.
- **Bambu's gap and like for like**:
  - Bambu's gap is the smallest part-to-part distance on any of its plates, measured per group.
  - Where it is more than 2.2 mm, plateful runs again at that gap, on that group alone, with the group's share of the budget.
  - The like-for-like `plateful` number, used in the totals and in the synthetic table, is that run. `plateful 2 mm` is always the 2 mm run.
  - On nearly empty plates the measured gap can overstate Bambu's real spacing.
- **area bound**: ceil(summed footprint area / usable area). This is a lower bound, not a target: it ignores shape and gaps.
- **fill** per plate: footprint area / usable area. The usable area is the project plate's both-nozzle area, the same for every layout of a case.
- **bbox area**: the bounding box of each plate's parts, smaller being tighter. When plate counts tie, compare it on the least-filled plate.
- **status**: a case or group that raises is a `failed` row with its reason. Totals say how many projects they cover.

## Results page

`bench/page.py` reads `bench/results/summary.json` and the case JSONs, takes hand-written text from a notes file (`STAMP`, `NOTES`, `LOSS_TITLE`, `LOSS_TEXT`, `LIMITS`), and writes one HTML page styled by `bench/page.css`. Picture-first: right after the headline numbers come comparison strips (as saved, Bambu, like-for-like plateful, each a plate count and to-scale thumbnails). They cover the desk organizer, every project where the plate counts differ, five ties and three puzzles. Tables follow.

`bench/figures.py` writes standalone figures to `docs/images/` (SVG, plus 2000 px PNG rendered by headless Google Chrome, no project dependency) and `docs/images/CREDITS.md` from each pictured project's own metadata. Both scripts simplify outlines by 0.1 mm for drawing only.

## Limits

- The area bound is loose, especially for frames, rings and odd shapes.
- Hand layouts and Bambu may use plate areas plateful avoids by default, such as the H2D strips only one nozzle reaches.
- plateful's search runs to a wall-clock budget, and its FFTs use every core. Parallel jobs and other load therefore shorten the effective search. Each result records `jobs` and `load_avg`.
- The prime tower size is plateful's estimate (`prime_tower_keep_out`), not Bambu's sliced tower.
