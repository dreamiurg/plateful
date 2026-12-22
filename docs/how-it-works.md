# How it works

[Back to the README](../README.md)

Bambu Studio's auto-arrange treats every part as a solid blob. The empty space inside a frame or a ring, or the inside corner of an L-shaped part, stays empty. Plateful uses that space.

![Illustration of a small gear beside an open frame, then tucked inside it with room on every side.](images/gear-inside-frame.webp)

1. It reads each part's outline as seen from above (its footprint, holes included) straight from the project file.
2. It groups the parts by filament. Each group gets plates of its own.
3. For every part it tries positions and angles on a fine grid and keeps the ones where the part fits: inside a hole of a bigger part, next to it, or tucked into its corner.
4. Quick tries moving parts to free up a plate. It bases the number of moves on the layout and bed size. With the same inputs, settings and browser build of Plateful, a slower device takes longer to do the same search. Normal, Thorough and the command line’s `--time` option use a timer instead.
5. Whatever layout comes out is checked against the exact outlines before it is written: no overlaps, the full gap everywhere, nothing on a no-go area.
6. It writes a copy of your project in which only the parts' positions and angles differ.

## For developers

A packing method is one file in [`src/plateful/algos/`](../src/plateful/algos/): add a module with a `run` function and a one-line docstring, and `--algo` picks it up. Every layout it returns goes through the same exact check, so a new method can't produce a bad file.

The [benchmark method](benchmark.md) explains how the plate counts were compared.

The pictures are made by scripts in this folder:

- [`make_images.py`](make_images.py): the desk organizer renders and the report screenshot on the [Examples](examples.md) page.
- [`bench/figures.py`](../bench/figures.py): the outline figures on the [Examples](examples.md) page.
