# plateful · Same parts, fewer build plates

![Before, Bambu Studio auto-arrange puts five blue Catan bases on one plate and the sixth on another. After, plateful fits all six on one plate.](docs/images/catan-six-bases.png)<br>
Six blue Catan bases, with a 2 mm minimum gap in both layouts. [Model by ReinusWeinus and Dakanzla](docs/credits.md#catan-board).

plateful slides and turns parts flat, tucking small pieces inside rings that Bambu Studio’s auto-arrange leaves empty. It saves a new project with the same colours and print settings. Your original stays untouched.

**19 real projects**, with the same spacing in both tools.<br>
**66 plates** with Bambu Studio auto-arrange, **57** with plateful.<br>
**6 projects** used fewer plates, **13** tied, **0** used more. [See the benchmark](docs/benchmark.md).

## Try it on your project

1. Save your project as a `.3mf` file in Bambu Studio.
2. [Install uv](https://docs.astral.sh/uv/getting-started/installation/) once. Open a terminal in your project folder and run this with your project’s file name.
   ```sh
   uvx --from git+https://github.com/dreamiurg/plateful plateful your-project.3mf
   ```
3. Open the new `.packed.3mf` file beside your original in Bambu Studio, slice it and print.

[Examples](docs/examples.md) · [How it works](docs/how-it-works.md) · [FAQ](docs/faq.md) · [Options](docs/options.md) · [Credits and license](docs/credits.md)

This source snapshot was reissued on December 20, 2026 under the [PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0). Plateful is free for noncommercial use, including home and hobby projects. A print shop cannot use it to prepare customer orders or prints for sale. Previously distributed copies, including the original packages on PyPI through 1.6.1, keep their original license.
