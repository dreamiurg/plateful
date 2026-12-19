# Plateful

Packs the parts of a Bambu Studio project onto fewer build plates, in your browser or on your computer.

[![PyPI](https://img.shields.io/pypi/v/plateful)](https://pypi.org/project/plateful/) [![CI](https://github.com/dreamiurg/plateful/actions/workflows/ci.yml/badge.svg)](https://github.com/dreamiurg/plateful/actions/workflows/ci.yml) [![Python](https://img.shields.io/pypi/pyversions/plateful)](https://pypi.org/project/plateful/) [![PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/license-PolyForm%20Noncommercial-blue)](https://polyformproject.org/licenses/noncommercial/1.0.0)

**[Try it in your browser](https://dreamiurg.net/plateful/?utm_source=plateful&utm_medium=readme)**: nothing to install, and your file is never uploaded. Or [run it on your computer](#run-it-on-your-computer).

![An example of packing: 6 parts of one colour, as downloaded on 2 plates, then arranged by Plateful (1 plate), Orca Slicer (2 plates) and Bambu Studio (2 plates), all with 2 mm between parts.](https://raw.githubusercontent.com/dreamiurg/plateful/main/docs/images/demo-three-way.gif)

An example of packing: the 6 parts of one colour in a [card shuffler](https://makerworld.com/en/models/497170-card-shuffler), arranged by Plateful, Orca Slicer and Bambu Studio with 2 mm between parts and rotations on: 1, 2 and 2 plates. The whole project is in the [table below](#example-plate-counts). [Still image](https://raw.githubusercontent.com/dreamiurg/plateful/main/docs/images/demo-three-way.png) · [Model credits](https://github.com/dreamiurg/plateful/blob/main/docs/credits.md#animated-layouts)

Plateful is a plate optimizer for Bambu Lab 3D printers. It re-packs a Bambu Studio project so parts nest inside and between each other, in the gaps the slicer's auto-arrange leaves empty, and saves a new project with the same colours and settings.

What to expect: on projects where parts can fit together, about one plate in four is saved. Plates whose parts print with supports are left as they are, because supports reach past a part's outline. Many projects I tried came back with the same plate count.

## Run it on your computer

The [browser version](https://dreamiurg.net/plateful/?utm_source=plateful&utm_medium=readme) needs no setup. The command line is faster and has more options; [install uv](https://docs.astral.sh/uv/getting-started/installation/) once, then:

1. Save your project as a `.3mf` file in Bambu Studio.
2. Open a terminal in the project folder. Run this command with your file name in place of `your-project.3mf`.
   ```sh
   uvx plateful your-project.3mf
   ```
3. Open the new `.packed.3mf` file in Bambu Studio and slice it. Your original file stays as you saved it.

## Example plate counts

These are whole projects, packed by the command as you would run it. Each filament has its own plates, and both tools leave about 2 mm between parts.

<!-- BENCHMARK RESULTS: night run of 1 Dec 2026 on commit fbf78d0, default settings (20 s, 2 mm), every packed file sliced by Bambu Studio. Update after the next full run. -->
In my last run on 36 real projects, Plateful packed 20 and left 16 as they were: 11 print with supports, and the rest would have needed more plates or use variable layer height. Of the 20 it packed, 9 took fewer plates than Bambu Studio's auto-arrange (40 plates instead of 54) and 11 took the same. Bambu Studio sliced all 20 packed files.

| Project | As saved | Bambu Studio | Plateful |
| --- | ---: | ---: | ---: |
| Bathroom drawer inserts | 4 | 3 | 2 |
| Card Shuffler | 8 | 6 | 5 |
| Marble Run 003 | 11 | 10 | 8 |
| BentoBox V2 | 3 | 4 | 3 |
| Chess Prestige | 4 | 3 | 3 |

"As saved" is the project as its author laid it out, and "Bambu Studio" is its auto-arrange of the same parts.

<!-- END BENCHMARK RESULTS -->

[More examples](https://github.com/dreamiurg/plateful/blob/main/docs/examples.md) · [Benchmark method](https://github.com/dreamiurg/plateful/blob/main/docs/benchmark.md) · [How it works](https://github.com/dreamiurg/plateful/blob/main/docs/how-it-works.md) · [Options](https://github.com/dreamiurg/plateful/blob/main/docs/options.md) · [FAQ](https://github.com/dreamiurg/plateful/blob/main/docs/faq.md) · [Credits](https://github.com/dreamiurg/plateful/blob/main/docs/credits.md)

This source snapshot was reissued on December 20, 2026 under the [PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0). Plateful is free for noncommercial use, including home and hobby projects. A print shop cannot use it to prepare customer orders or prints for sale. Previously distributed copies, including the original packages on PyPI through 1.6.1, keep their original license.

Ideas and help are welcome: open a pull request, [create an issue](https://github.com/dreamiurg/plateful/issues), or just write to me at hello@dreamiurg.net. More about me and what changed lately is on the [About page](https://dreamiurg.net/plateful/about/).

---

**Try also:** [Porthole](https://porthole.games/), games and a printable case for a round ESP32 screen.

Made by [@dreamiurg](https://dreamiurg.net/projects/?utm_source=plateful&utm_medium=readme) · [Buy me a coffee](https://ko-fi.com/dreamiurg)
