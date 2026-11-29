# Options

[Back to the README](../README.md)

![Save your 3MF project in Bambu Studio, run Plateful, then open and slice the packed copy.](images/save-pack-slice.svg)

    plateful project.3mf                 writes project.packed.3mf and project.packed.html
    plateful project.3mf --verify        also slices the result with Bambu Studio to check it
    plateful stls/ --printer h2d         a folder of STL files: builds the project first

If you run Plateful through `uvx`, put the options after the file name:

    uvx --from git+https://github.com/dreamiurg/plateful plateful your-project.3mf --clearance 10

| Option | Default | What it does |
|---|---|---|
| `-o OUT` | `<input>.packed.3mf` | where to write the new project |
| `--time SECONDS` | see `plateful --help` | time budget for packing. More time can help fit parts together. |
| `--clearance MM` | 2 | gap between parts; parts sit half of it from the plate edge and from no-go areas |
| `--rotation-step DEGREES` | 15 | angles tried when turning a part |
| `--algo NAME` | auto | packing method: `auto` picks one, `greedy` is one fast pass, `rr` keeps improving the layout for `--time`; `plateful --help` lists the others |
| `--nozzle both\|left\|right` | both | H2D: keep parts where both nozzles reach, or where one does |
| `--config FILE.toml` | | no-go areas and nozzle reach for a printer with the same plate size (see [`src/plateful/printers/`](../src/plateful/printers/)) |
| `--printer x1c\|h2d\|FILE.toml` | | the printer, for a folder of STL files |
| `--seed N` | 0 | random seed for the methods that use one |
| `--verify` | | slice the output with Bambu Studio and check every plate |
| `--open` | | open the output in Bambu Studio |

`--verify` and STL folders need Bambu Studio installed (`/Applications/BambuStudio.app` on a Mac, or set `BAMBU_STUDIO` to the program). If Bambu Studio rejects the result, the output is renamed to `<name>.failed.3mf`, so nothing it rejected sits under the name you asked for.

## Limits

- Brims and supports are not measured. The gap is between the parts themselves. With wide brims, raise the gap: `--clearance 10` for 5 mm brims. Plateful warns you when it sees brims wider than half the gap.
- Projects that print one object at a time ("By object") are refused. That mode needs room around each part for the print head, and Plateful doesn't know how much. Switch the project to "By layer", or pass `--clearance` to pack it anyway.
- The prime tower's size is an estimate (a square as wide as the tower); its real depth is only known after slicing.
- Locked plates and their parts are left alone. Plates holding unprintable items get no new parts. An empty plate before a locked plate (or one with unprintable items) can't be removed; the summary names it.
- Items parked off every plate stay where they are. If a new plate would open under one, Plateful stops and asks you to move or delete it.
- A plate's own settings, such as a manual filament-to-nozzle map or its own print order, stay with the plate number, and that plate may now hold other parts. Plateful tells you when that happens.
- `--time` doesn't limit the first quick pass for each filament, so a very large project can take longer than `--time`.
- It's tested on macOS. Packing itself is plain Python; `--open` on Windows and Linux is untested.
