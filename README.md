# Plateful

[![CI](https://github.com/dreamiurg/plateful/actions/workflows/ci.yml/badge.svg)](https://github.com/dreamiurg/plateful/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Plateful is a command-line utility that arranges parts on build plates for Bambu Lab printers. Bambu Studio’s auto-arrange can leave the inside of a frame empty. Plateful uses several algorithms to slide and rotate parts into spaces like that. It saves the layout as a new project with the same colours and print settings.

On multi-plate projects where parts can fit together, expect to save about one plate in four. About half the projects we tried were already packed tightly and kept the same plate count.

![The 55 Dummy 13 parts of one filament, as downloaded on 3 plates, then arranged by Orca Slicer (2 plates), Bambu Studio (2 plates) and Plateful (1 plate), all with 2 mm between parts.](docs/images/demo-three-way.gif)

A real project: [Dummy 13](https://makerworld.com/en/models/638587-dummy-13-version-1-0), the printable action figure by Lucky 13 Toys. Its 55 parts of one colour, arranged by Orca Slicer, Bambu Studio and Plateful with 2 mm between parts and rotations on: 2, 2 and 1 plates. [Still image](docs/images/demo-three-way.png) · [Model credits](docs/credits.md#animated-layouts)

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

| Project | Bambu Studio | Plateful |
| --- | ---: | ---: |
| Dummy 13 action figure | 3 | 2 |
| Bathroom drawer inserts | 3 | 2 |
| Harry Potter Chess Set | 4 | 2 |
| BentoBox V2 | 4 | 3 |
| Card Shuffler | 5 | 4 |
| Himitsu Bako puzzle box | 6 | 6 |

<!-- END BENCHMARK RESULTS -->

[More examples](docs/examples.md) · [Benchmark method](docs/benchmark.md) · [How it works](docs/how-it-works.md) · [Options](docs/options.md) · [FAQ](docs/faq.md) · [Credits](docs/credits.md)
