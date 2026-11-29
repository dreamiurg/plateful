# plateful

plateful is a command-line utility that arranges parts on build plates for Bambu Lab printers. Bambu Studio’s auto-arrange can leave the inside of a frame empty. plateful uses several algorithms to slide and rotate parts into spaces like that. It saves the layout as a new project with the same colours and print settings.

On multi-plate projects where parts can fit together, expect to save about one plate in four. About half the projects we tried were already packed tightly and kept the same plate count.

![Bambu Studio places 16 of these 55 Dummy 13 parts on a second plate. With plateful, all 55 fit on one plate at the same 2 mm spacing.](docs/images/demo-dummy13.gif)

Dummy 13 at 200%. The 55 parts shown use one filament and fit on one plate instead of two. [Before](docs/images/demo-dummy13-before.png) · [After](docs/images/demo-dummy13-after.png) · [Model credits](docs/credits.md#animated-layouts)

## Try it

[Try it in your browser](https://dreamiurg.net/plateful/). It runs on your computer, so your project never leaves it. The command line is faster and has more options; to use it, [install uv](https://docs.astral.sh/uv/getting-started/installation/) once.

1. Save your project as a `.3mf` file in Bambu Studio.
2. Open a terminal in the project folder. Run this command with your file name in place of `your-project.3mf`.
   ```sh
   uvx --from git+https://github.com/dreamiurg/plateful plateful your-project.3mf
   ```
3. Open the new `.packed.3mf` file in Bambu Studio and slice it. Your original file stays as you saved it.

## Example plate counts

These are whole projects. Each filament has its own plates, and both tools use the same spacing between parts.

<!-- BENCHMARK RESULTS: night run of 28 Nov 2026, default algorithm, 20 s, Bambu's own measured gap. Update after the next full run. -->
In our last run on 33 real projects, 15 fit on fewer plates (94 plates became 72) and 18 kept the same count.

| Project | Bambu Studio | plateful |
| --- | ---: | ---: |
| Dummy 13 at 200% | 3 | 2 |
| Bathroom drawer inserts | 3 | 2 |
| Harry Potter Chess Set | 4 | 2 |
| BentoBox V2 | 4 | 3 |
| Card Shuffler | 5 | 4 |
| Himitsu Bako puzzle box | 6 | 6 |

<!-- END BENCHMARK RESULTS -->

[More examples](docs/examples.md) · [Benchmark method](docs/benchmark.md) · [How it works](docs/how-it-works.md) · [Options](docs/options.md) · [FAQ](docs/faq.md) · [Credits](docs/credits.md)

This source snapshot was reissued on December 20, 2026 under the [PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0). Plateful is free for noncommercial use, including home and hobby projects. A print shop cannot use it to prepare customer orders or prints for sale. Previously distributed copies, including the original packages on PyPI through 1.6.1, keep their original license.
