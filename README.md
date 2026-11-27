# plateful

Fits the parts of your Bambu Studio project onto fewer build plates.

<picture>
  <source media="(max-width: 700px)" srcset="docs/images/before-after-narrow.png">
  <img src="docs/images/before-after.png" alt="A desk organizer project. Bambu Studio's auto-arrange needs 6 plates, plateful needs 4. Same parts, same 2 mm gap, each filament on its own plates.">
</picture>

## What it does

- You save your project in Bambu Studio and run plateful on the file.
- It lays the parts out again by their real shapes: small parts go inside rings and frames, L-shapes fit into each other.
- You get a new project file with the same parts on fewer plates. Your original file is never touched.

Bambu Studio's auto-arrange treats every part as a solid blob, so the empty space inside a frame or the corner of an L stays empty. plateful uses it.

![Small parts printed inside a hexagon rim and inside the open window of a frame panel](docs/images/closeup.png)

<!-- Benchmark numbers live in this section, plus the desk organizer's 6 and 4 in the top image's alt text.
     Source: bench/results/summary.json and bench/page_notes.py. -->
## What you get

I tried it on 19 real projects: ones I had on my computer plus a few MakerWorld kits, so not a scientific sample. Each filament got its own plates, and plateful used the same gap between parts that Bambu Studio did:

- Bambu Studio's auto-arrange needed **66 plates** in total, plateful **57**.
- plateful needed fewer plates on 6 projects and the same number on the other 13. It never needed more.
- On the desk organizer above, auto-arrange needs 6 plates and plateful 4. The designer's own hand layout in that file also uses 4, so plateful gets you there without the hand work.

Fewer plates means fewer plate swaps, fewer heat-ups and fewer trips to the printer. I haven't measured how much print time that saves, so I won't put a number on it. When a project already fits well, plateful gives you the same plate count back.

## Try it

plateful runs from the Terminal. You need [uv](https://docs.astral.sh/uv/), a free tool that installs and runs Python programs. On a Mac, paste this into Terminal once:

    curl -LsSf https://astral.sh/uv/install.sh | sh

Then close Terminal and open a new window, so it finds uv. The first run also needs git; if your Mac doesn't have it yet, it offers to install Apple's command line tools: say yes and run plateful again once that's done.

To pack a project:

1. **Save your project in Bambu Studio** (File > Save Project). Arrange it however you like, plateful will move the parts anyway.
2. **Run plateful on it.** In Terminal, type the line below without `your-project.3mf`, drag your `.3mf` file from Finder into the window (that types its full name for you) and press Return:

       uvx --from git+https://github.com/dreamiurg/plateful plateful your-project.3mf

   It takes about 20 seconds. The first run also downloads plateful, which takes a little longer.
3. **Open the new file.** Next to your project you'll find `your-project.packed.3mf`. Open it in Bambu Studio, slice it and print as usual. You'll also find `your-project.packed.html`, a page that shows every plate before and after:

![The report page plateful writes: 5 parts, 4 plates before, 2 plates after](docs/images/report.png)

A web page where you drop a file and get the packed one back is on the way, for simple projects. The command line will stay the place for the options below.

## Is it safe for my print?

plateful only slides parts around the plate and turns them flat on it. It never tilts a part, never changes colours, filaments or print settings, and never writes over your original file. It also drops any sliced G-code saved in the project, since that no longer matches, so slice again before you print.

Every layout is checked against the parts' exact shapes before it is saved: no part overlaps another, every part keeps the gap from its neighbours and stays clear of the plate edge and of areas the printer can't print on. If you have Bambu Studio installed, add `--verify` and plateful also has Bambu Studio slice the new file and checks every part landed on the plate it should.

Things to know:

- **Each filament gets plates of its own.** Parts that print in the same filament (or the same set of filaments) share plates, and no plate mixes two sets, so you don't get colour changes you didn't have before.
- **Multi-colour parts stay together by their colours.** A part painted in white and black goes on plates with other white-and-black parts, and those plates keep space free for the prime tower.
- **Brims and supports are not measured.** The 2 mm gap is between the parts themselves. If you use wide brims, raise the gap, for example `--clearance 10` for 5 mm brims. plateful warns you when it sees brims wider than half the gap.
- **Projects that print one object at a time are refused.** That mode needs room around each part for the print head, and plateful doesn't know how much. Switch the project to "By layer" in Bambu Studio, or set `--clearance` yourself to pack it anyway.
- **On the H2D, parts stay where both nozzles can reach.** That's the middle of the plate, not the strips at each side that only one nozzle reaches. If a part is too wide for the middle, plateful uses one nozzle's side and tells you which filament to load on which nozzle.
- **Locked plates are left alone.** So are their parts.

## FAQ

**Which printers does it work with?**
Any Bambu Lab printer Bambu Studio saves projects for. plateful reads the plate size and the no-go areas from your project file. The test projects were made for the X1 Carbon, H2D, A1, A1 mini and X2D.

**Does it work with multi-colour projects?**
Yes. Each filament, or each combination of filaments on a painted part, gets its own plates, and plates that need a prime tower keep room for it.

**Will my settings survive?**
Yes. Print settings, filaments, colours and per-part settings are copied over as they are. One catch: a plate's own settings, such as a manual filament-to-nozzle map or its own print order, stay with the plate number, and that plate may now hold different parts. plateful tells you when that happens, so check those plates.

**Why is one plate still half empty?**
Because the parts left for that filament don't fill it. plateful keeps filaments apart, so a filament with a few parts gets a plate of its own, however empty. The other common reason is one big part: if two big parts can't share a plate at any angle, they get a plate each.

**Can it use the whole plate on an H2D?**
Not all at once. By default it keeps every part where both nozzles reach. With `--nozzle left` or `--nozzle right` it uses the wider area one nozzle reaches, and then every filament on those plates has to be loaded on that nozzle.

**Does it change my parts?**
No. It moves and turns them on the plate, nothing else.

---

## More examples

The same desk organizer comparison seen from above, as outlines drawn to scale:

![Desk organizer outlines: original, Bambu Studio's auto-arrange and plateful](docs/images/hero.png)

More projects, with every part on one filament so the comparison is about fitting parts only:

![Several projects compared: original layout, Bambu Studio's auto-arrange and plateful](docs/images/gallery.png)

Close-ups of single projects: [desk organizer on one filament](docs/images/desk-pooled.png), [bathroom drawer inserts](docs/images/bathroom-drawers.png), [Dummy 13 figure kit](docs/images/dummy13.png), [Spartan figure](docs/images/spartan.png), [Gridfinity boxes](docs/images/boxes-h1.png), [large storage bins on an H2D](docs/images/all-bins.png), [BentoBox V2](docs/images/bentobox.png). And two puzzles with a known answer, where the pieces of one full plate are scrambled and have to be put back: [jigsaw pieces](docs/images/puzzle-jigsaw.png), [nested pieces](docs/images/puzzle-nested.png).

## Options

    plateful project.3mf                 writes project.packed.3mf and project.packed.html
    plateful project.3mf --verify        also slices the result with Bambu Studio to check it
    plateful stls/ --printer h2d         a folder of STL files: builds the project first

| Option | Default | What it does |
|---|---|---|
| `-o OUT` | `<input>.packed.3mf` | where to write the new project |
| `--time SECONDS` | 20 | time for the whole run; more time can pack tighter |
| `--clearance MM` | 2 | gap between parts; parts sit half of it from the plate edge and no-go areas |
| `--rotation-step DEGREES` | 15 | angles tried when turning a part |
| `--algo NAME` | auto | packing method: `auto` picks one, `greedy` is one fast pass, `rr` keeps improving the layout for `--time` |
| `--nozzle both\|left\|right` | both | H2D: keep parts where both nozzles reach, or where one does |
| `--config FILE.toml` | | no-go areas and nozzle reach for a printer with the same plate size (see `src/plateful/printers/`) |
| `--printer x1c\|h2d\|FILE.toml` | | the printer, for a folder of STL files |
| `--seed N` | 0 | random seed for `rr` |
| `--verify` | | slice the output with Bambu Studio and check every plate |
| `--open` | | open the output in Bambu Studio |

`--verify` and STL folders need Bambu Studio installed (`/Applications/BambuStudio.app` on a Mac, or set `BAMBU_STUDIO` to the program). If Bambu Studio rejects the result, the output is renamed to `<name>.failed.3mf`.

More limits, in detail:

- The prime tower's size is an estimate (a square as wide as the tower); its real depth is only known after slicing.
- Items parked off every plate stay where they are. If a new plate would open under one, plateful stops and asks you to move or delete it.
- Plates holding unprintable items get no new parts. An empty plate before a locked plate (or one with unprintable items) can't be removed; the summary names it.
- `--time` doesn't limit the first quick pass for each filament, so a very large project can take longer than `--time`.
- It's tested on macOS. Packing itself is plain Python; `--open` on Windows and Linux is untested.

## How it works

plateful reads each part's outline as seen from above (its footprint, holes included) straight from the project file. It then tries positions and angles for every part on a fine grid and keeps the ones where the part fits, filling plates one filament group at a time. The default method starts with a quick pass, then for the rest of `--time` keeps pulling a few parts out and putting them back somewhere better. Whatever layout comes out is checked against the exact outlines before it is written.

The numbers in [What you get](#what-you-get) come from the benchmark in [`bench/`](bench/README.md), which runs plateful and Bambu Studio's own auto-arrange on the same projects and on puzzles with a known one-plate answer.

A packing method is one file in [`src/plateful/algos/`](src/plateful/algos/): add a module with a `run` function and a one-line docstring, and `--algo` picks it up. Every layout it returns goes through the same exact check, so a new method can't produce a bad file. The pictures in this README are made by [`docs/make_images.py`](docs/make_images.py).

## Credits

The pictures show other people's models. Titles and designers as recorded in each project file:

- **Modular Rotating Desk Organizer** by JonoB (the desk organizer at the top)
- **H2D / H2S / H2C Poop Chute** by CUBEIFY
- **Dummy 13** by The Holy Priest
- **Spartan - Master Articulated** by Mythmarco
- **BentoBox V2.0 Activated Carbon Filter** by thrutheframe
- **Gridfinity Boxes for Gridfinity with Pin** by One Maker Show

Full list with print profiles: [docs/images/CREDITS.md](docs/images/CREDITS.md). The puzzle pictures show generated shapes.

## License

This source snapshot was reissued on December 20, 2026 under the [PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0). Plateful is free for noncommercial use, including home and hobby projects. A print shop cannot use it to prepare customer orders or prints for sale. Previously distributed copies, including the original packages on PyPI through 1.6.1, keep their original license.
