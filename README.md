# plateful

plateful is a command-line utility that arranges parts on build plates for Bambu Lab printers. Bambu Studio’s auto-arrange can leave the inside of a frame empty. plateful uses several algorithms to slide and rotate parts into spaces like that. It saves the layout as a new project with the same colours and print settings.

On multi-plate projects where parts fit together, a typical saving is about one plate in three or four. If a project is already packed tightly, expect the same plate count.

![Bambu Studio places 16 of these 55 Dummy 13 parts on a second plate. With plateful, all 55 fit on one plate at the same 2 mm spacing.](docs/images/demo-dummy13.gif)

Dummy 13 at 200%. The 55 parts shown use one filament and fit on one plate instead of two. [Before](docs/images/demo-dummy13-before.png) · [After](docs/images/demo-dummy13-after.png) · [Model credits](docs/credits.md#animated-layouts)

## Try it

A [browser version](https://dreamiurg.github.io/plateful/) is being deployed. It will run on your computer so your project stays there. To use the command line now, [install uv](https://docs.astral.sh/uv/getting-started/installation/) once.

1. Save your project as a `.3mf` file in Bambu Studio.
2. Open a terminal in the project folder. Run this command with your file name in place of `your-project.3mf`.
   ```sh
   uvx --from git+https://github.com/dreamiurg/plateful plateful your-project.3mf
   ```
3. Open the new `.packed.3mf` file in Bambu Studio and slice it. Your original file stays as you saved it.

## Example plate counts

These are whole projects. Each filament has its own plates, and both tools use the same spacing between parts.

<!-- BENCHMARK RESULTS: Update the total and both tables here after the next full run. Keep quick-pass results separate. -->
Across 19 projects in the full benchmark, Bambu Studio’s auto-arrange used 66 plates and plateful used 57.

| Full benchmark | Bambu Studio | plateful |
| --- | ---: | ---: |
| Dummy 13 at 200% | 3 | 2 |
| Bathroom drawer inserts | 3 | 2 |
| BentoBox V2 | 4 | 4 |

| Quick first pass on MakerWorld projects | Bambu Studio | plateful |
| --- | ---: | ---: |
| Harry Potter Chess Set | 4 | 2 |
| Iron Man helmet | 4 | 3 |
| Card Shuffler | 4 | 4 |
| Himitsu Bako puzzle box | 5 | 5 |

<!-- END BENCHMARK RESULTS -->

[More examples](docs/examples.md) · [Benchmark method](docs/benchmark.md) · [How it works](docs/how-it-works.md) · [Options](docs/options.md) · [FAQ](docs/faq.md) · [Credits](docs/credits.md)

This source snapshot was reissued on December 20, 2026 under the [PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0). Plateful is free for noncommercial use, including home and hobby projects. A print shop cannot use it to prepare customer orders or prints for sale. Previously distributed copies, including the original packages on PyPI through 1.6.1, keep their original license.
