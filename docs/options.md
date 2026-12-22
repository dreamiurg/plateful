# Options

[Back to the README](../README.md)

![Save your 3MF project in Bambu Studio, run Plateful, then open and slice the packed copy.](images/save-pack-slice.svg)

    plateful project.3mf                 writes project.packed.3mf and project.packed.html
    plateful project.3mf --verify        also slices the result with Bambu Studio to check it
    plateful stls/ --printer h2d         a folder of STL files: builds the project first

If you run Plateful through `uvx`, put the options after the file name:

    uvx plateful your-project.3mf --clearance 10

| Option | Default | What it does |
|---|---|---|
| `-o OUT` | `<input>.packed.3mf` | where to write the new project |
| `--time SECONDS` | see `plateful --help` | time budget for packing. More time can help fit parts together. |
| `--clearance MM` | 2 | gap between parts; parts sit half of it from the plate edge and from no-go areas |
| `--rotation-step DEGREES` | 15 | angles tried when turning a part |
| `--algo NAME` | auto | packing method: `auto` picks one, `greedy` is one fast pass, `rr` keeps improving the layout for `--time`; `plateful --help` lists the others |
| `--nozzle both\|left\|right` | both | H2D: keep parts where both nozzles reach, or where one does |
| `--config FILE.toml` | | no-go areas and nozzle reach for a printer with the same plate size (see [`src/plateful/printers/`](../src/plateful/printers/)) |
| `--printer NAME` | the file's printer | for a `.3mf`: write the packed copy for another Bambu Lab printer (see below). For a folder of STL files: `x1c`, `h2d` or a printer TOML file |
| `--by-layer` | | switch a project that prints by object to by layer in the packed copy |
| `--seed N` | 0 | random seed for the methods that use one |
| `--verify` | | slice the output with Bambu Studio and check every plate |
| `--open` | | open the output in Bambu Studio |

`--verify` and STL folders need Bambu Studio installed (`/Applications/BambuStudio.app` on a Mac, or set `BAMBU_STUDIO` to the program). If Bambu Studio rejects the result, the output is renamed to `<name>.failed.3mf`, so nothing it rejected sits under the name you asked for.

## Another printer

`--printer` packs a project made for one Bambu Lab printer onto another's bed, for example a MakerWorld project saved for the X1 Carbon, packed for an A1 mini: `plateful project.3mf --printer a1m`. Names and short ids both work: `x1c`, `x1`, `x1e`, `p1p`, `p1s`, `p2s`, `a1`, `a1m` (or `"A1 mini"`), `a2l`, `h2s`, `h2d`, `h2dp`, `h2c`, `h3c`, `x2d`.

The packed copy gets the new printer's own settings from Bambu Studio (bed, no-go areas, height, start and end G-code, speed limits, nozzles) and its process preset of the same name, such as "0.20mm Standard", with any process settings you had changed carried over. Filament presets stay as they were. The list comes from Bambu Studio 02.09.01.70; [`tests/make_printers.py`](../tests/make_printers.py) rebuilds it from a newer one.

Plateful refuses a move it can't make safely, and says why: a part too big or too tall for the new printer, a project set up for a nozzle other than 0.4 mm, a process preset the new printer doesn't have, a hand-made filament-to-nozzle map going to a one-nozzle printer, or a part on a locked plate that would end up off the new bed.

## Limits

- Brims and supports are not measured. The gap is between the parts themselves. With wide brims, raise the gap: `--clearance 10` for 5 mm brims. Plateful warns you when it sees brims wider than half the gap.
- Projects that print one object at a time ("By object") are refused. That mode needs room around each part for the print head, and Plateful doesn't know how much. Switch the project to "By layer", pass `--by-layer` to have Plateful switch the packed copy, or pass `--clearance` to pack it anyway.
- The prime tower's size is an estimate (a square as wide as the tower); its real depth is only known after slicing.
- Locked plates and their parts are left alone. Plates holding unprintable items get no new parts. An empty plate before a locked plate (or one with unprintable items) can't be removed; the summary names it.
- Items parked off every plate stay where they are. If a new plate would open under one, Plateful stops and asks you to move or delete it.
- A plate's own settings, such as a manual filament-to-nozzle map or its own print order, stay with the plate number, and that plate may now hold other parts. Plateful tells you when that happens.
- `--time` doesn't limit the first greedy pass for each filament. With `--algo quick`, small groups also get a fixed number of moves to fit on one plate. These moves can finish early or exceed the budget. Any remaining time goes to the usual search if the group still needs more than one plate.
- It's tested on macOS. Packing itself is plain Python; `--open` on Windows and Linux is untested.
