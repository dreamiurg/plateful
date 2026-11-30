# Plateful

Packs the parts of a Bambu Studio project onto fewer build plates, in your browser or on your computer.

[![PyPI](https://img.shields.io/pypi/v/plateful)](https://pypi.org/project/plateful/) [![CI](https://github.com/dreamiurg/plateful/actions/workflows/ci.yml/badge.svg)](https://github.com/dreamiurg/plateful/actions/workflows/ci.yml) [![Python](https://img.shields.io/pypi/pyversions/plateful)](https://pypi.org/project/plateful/) [![PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/license-PolyForm%20Noncommercial-blue)](https://polyformproject.org/licenses/noncommercial/1.0.0)

**[Try it in your browser](https://dreamiurg.net/plateful/?utm_source=plateful&utm_medium=readme)**: nothing to install, and your file is never uploaded. Or [run it on your computer](#run-it-on-your-computer).

![An example of packing: 55 parts of one colour, as downloaded on 3 plates, then arranged by Plateful (1 plate), Orca Slicer (2 plates) and Bambu Studio (2 plates), all with 2 mm between parts.](https://raw.githubusercontent.com/dreamiurg/plateful/main/docs/images/demo-three-way.gif)

An example of packing: the 55 one-colour parts of a [printable action figure](https://makerworld.com/en/models/638587-dummy-13-version-1-0), arranged by Plateful, Orca Slicer and Bambu Studio with 2 mm between parts and rotations on: 1, 2 and 2 plates. [Still image](https://raw.githubusercontent.com/dreamiurg/plateful/main/docs/images/demo-three-way.png) · [Model credits](https://github.com/dreamiurg/plateful/blob/main/docs/credits.md#animated-layouts)

Plateful is a plate optimizer for Bambu Lab 3D printers. It re-packs a Bambu Studio project so parts nest inside and between each other, in the gaps the slicer's auto-arrange leaves empty, and saves a new project with the same colours and settings.

What to expect: on multi-plate projects where parts can fit together, about one plate in four is saved. About half the projects I tried were already packed tightly and kept the same plate count.

## Run it on your computer

The [browser version](https://dreamiurg.net/plateful/?utm_source=plateful&utm_medium=readme) needs no setup. The command line is faster and has more options; [install uv](https://docs.astral.sh/uv/getting-started/installation/) once, then:

1. Save your project as a `.3mf` file in Bambu Studio.
2. Open a terminal in the project folder. Run this command with your file name in place of `your-project.3mf`.
   ```sh
   uvx plateful your-project.3mf
   ```
3. Open the new `.packed.3mf` file in Bambu Studio and slice it. Your original file stays as you saved it.

## Example plate counts

These are whole projects. Each filament has its own plates, and both tools use the same spacing between parts.

<!-- BENCHMARK RESULTS: night run of 28 Nov 2026, default algorithm, 20 s, Bambu's own measured gap. Update after the next full run. -->
In my last run on 33 real projects, 15 fit on fewer plates (94 plates became 72) and 18 kept the same count.

| Project | Bambu Studio | Plateful |
| --- | ---: | ---: |
| Action figure (the example above) | 3 | 2 |
| Bathroom drawer inserts | 3 | 2 |
| Harry Potter Chess Set | 4 | 2 |
| BentoBox V2 | 4 | 3 |
| Card Shuffler | 5 | 4 |
| Himitsu Bako puzzle box | 6 | 6 |

<!-- END BENCHMARK RESULTS -->

[More examples](https://github.com/dreamiurg/plateful/blob/main/docs/examples.md) · [Benchmark method](https://github.com/dreamiurg/plateful/blob/main/docs/benchmark.md) · [How it works](https://github.com/dreamiurg/plateful/blob/main/docs/how-it-works.md) · [Options](https://github.com/dreamiurg/plateful/blob/main/docs/options.md) · [FAQ](https://github.com/dreamiurg/plateful/blob/main/docs/faq.md) · [Credits](https://github.com/dreamiurg/plateful/blob/main/docs/credits.md)

---

**Try also:** [Porthole](https://porthole.dreamiurg.net/?utm_source=plateful&utm_medium=readme), games and a printable case for a round ESP32 screen.

Made by [@dreamiurg](https://dreamiurg.net/projects/?utm_source=plateful&utm_medium=readme) · [Buy me a coffee](https://ko-fi.com/dreamiurg)

This source snapshot was reissued on December 20, 2026 under the [PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0). Plateful is free for noncommercial use, including home and hobby projects. A print shop cannot use it to prepare customer orders or prints for sale. Previously distributed copies, including the original packages on PyPI through 1.6.1, keep their original license.
