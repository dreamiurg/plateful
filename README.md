# plateful

Same parts, fewer build plates.

![The blue parts of a desk organizer. Bambu Studio's auto-arrange puts them on 2 plates. plateful puts them on 1, with small parts inside the hexagon frame and the panels' windows.](docs/images/readme-hero.png)
<sub>Modular Rotating Desk Organizer by JonoB. Outlines to scale, red strips: areas the printer can't use.</sub>

Bambu Studio's auto-arrange treats every part as a solid block, so the space inside frames and rings stays empty. plateful puts small parts in that space and fits parts into each other, so the same parts need fewer plates.

## Try it

1. Save your project in Bambu Studio (File > Save Project).
2. Run plateful on it in Terminal:

       uvx --from git+https://github.com/dreamiurg/plateful plateful your-project.3mf

3. Open `your-project.packed.3mf` in Bambu Studio, slice it and print.

New to Terminal? You need `uv`, a free tool that runs Python programs. On a Mac, paste this into Terminal once, then open a new Terminal window:

    curl -LsSf https://astral.sh/uv/install.sh | sh

Tip: type the command without the file name, then drag your `.3mf` from Finder into the window.

<!-- NUMBERS: update together with docs/benchmark.md (source: bench/results/summary.json, bench/page_notes.py). -->
## What you get

- On 19 real projects, Bambu Studio's auto-arrange needed 66 plates. plateful needed 57, at the same gap between parts.
- Fewer plates on 6 projects, the same on 13, never more.
- Your colours, settings and original file are left alone. plateful only moves and turns parts on the plate.
<!-- /NUMBERS -->

## Good to know

- Slice the new file again before you print.
- Wide brims need a bigger gap: `--clearance 10` for 5 mm brims.
- Each filament keeps its own plates, so you get no new colour changes.
- On the H2D, parts stay where both nozzles can reach.
- Tested with projects for the X1 Carbon, H2D, A1, A1 mini and X2D.

## More

- [Options](docs/options.md): every flag, and the limits
- [FAQ](docs/faq.md)
- [How it works](docs/how-it-works.md)
- [More examples](docs/examples.md)
- [Benchmark](docs/benchmark.md)
- [Credits and license](docs/credits.md)

This source snapshot was reissued on December 20, 2026 under the [PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0). Plateful is free for noncommercial use, including home and hobby projects. A print shop cannot use it to prepare customer orders or prints for sale. Previously distributed copies, including the original packages on PyPI through 1.6.1, keep their original license.
