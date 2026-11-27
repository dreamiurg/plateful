# plateful

Packs 3D-print parts onto Bambu Lab build plates much denser than Bambu Studio's
auto-arrange: parts are placed by their true outline, so L-shapes interlock and
small parts go inside rings and frames.

Parts are grouped by the filaments they print with: their assigned filament, the
filaments painted on them, and the support filaments when supports are on. Each
group gets plates of its own, so no plate mixes groups. A group with more than one
filament keeps clear of the prime tower. The input file is never overwritten.

What changes in the output: part positions (X/Y and rotation about Z only), plates
added as needed, trailing plates left empty removed, and sliced G-code dropped
(it no longer matches). Everything else is copied as is. Per-plate settings (a
manual filament-to-nozzle map, a plate's own print sequence) stay with the plate
number, so they may now apply to different parts; plateful warns when that happens.

## Install

    uv tool install .

## Use

    plateful project.3mf             # writes project.packed.3mf and project.packed.html
    plateful project.3mf --verify    # also slices the result with Bambu Studio to check it
    plateful stls/ --printer h2d     # a folder of STL files: builds the project first

The HTML report shows each plate before and after. The summary lists the plates
before and after, how full each plate is, and any filament group that needed
more than one plate. Locked plates and their parts are left alone. With `--verify`,
an output Bambu Studio rejects is renamed to `<name>.failed.3mf`.

On an H2D, a group with a part too wide for the area both nozzles reach is packed
on one nozzle's area instead, and the summary says which filament to load on which
nozzle.

| Flag | Default | |
|---|---|---|
| `-o OUT` | `<input>.packed.3mf` | output project |
| `--time S` | 20 | seconds for the whole run; more time packs tighter |
| `--clearance MM` | 2 | gap between parts; parts sit half of it from the plate edge and keep-out zones |
| `--rotation-step DEG` | 15 | rotations tried about Z |
| `--algo NAME` | auto | packing algorithm: `auto` picks one, `greedy` is one fast pass, `rr` keeps improving for `--time`; `plateful --help` lists all |
| `--nozzle both\|left\|right` | both | H2D: keep parts where both nozzles, or one, reach |
| `--config FILE.toml` | | keep-out zones and nozzle reach for the same plate size (see `src/plateful/printers/`) |
| `--printer x1c\|h2d\|FILE.toml` | | printer for a folder of STL files |
| `--seed N` | 0 | seed for the `rr` search |
| `--verify` | | slice the output with Bambu Studio and check each plate holds the expected parts |
| `--open` | | open the output in Bambu Studio (macOS) |

## Limits

- By-object printing is not supported: plateful stops unless you pass `--clearance`
  yourself, because it does not model the gantry clearance that needs.
- Brims are not measured. When a brim is wider than half the clearance, neighbouring
  brims merge (as in Bambu Studio's own arrange); plateful says so.
- The prime tower's size is an estimate (a square of its width); its real depth is only
  known after slicing.
- Items parked off every plate are left where they are. If a new plate would open
  under one, plateful stops and asks you to move or delete it.
- Plates holding unprintable items get no new parts.
- An empty plate before a locked plate (or one with unprintable items) cannot be
  removed; the summary names it.
- `--time` does not bound the first greedy pass of each group, so a very large project
  can take longer than `--time`.
- STL input and `--verify` need Bambu Studio (`/Applications/BambuStudio.app`, or set
  `BAMBU_STUDIO` to the binary).

This source snapshot was reissued on December 20, 2026 under the [PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0). Plateful is free for noncommercial use, including home and hobby projects. A print shop cannot use it to prepare customer orders or prints for sale. Previously distributed copies, including the original packages on PyPI through 1.6.1, keep their original license.
