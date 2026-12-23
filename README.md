<a href="https://plateful3d.com/">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="https://raw.githubusercontent.com/dreamiurg/plateful/main/.github/images/plateful.jpg">
    <img src="https://raw.githubusercontent.com/dreamiurg/plateful/main/.github/images/marble-run.webp" alt="Plateful Quick rearranges 42 Marble Run parts from six build plates onto two, saving an estimated 1 hour 13 minutes.">
  </picture>
</a>

# Plateful Quick

**[Try in browser →](https://plateful3d.com/)** · [Run locally](#run-locally) · [Benchmark](https://plateful3d.com/#benchmark)

Plateful Quick rearranges **Bambu Studio 3MF projects** so you can print the same parts on fewer plates. Each plate you skip saves a warm-up and a trip to the printer.

Quick is free for noncommercial use. [Open your own file](https://plateful3d.com/) without an account.
Packing runs on your device. The web app also accepts STL files and compatible OrcaSlicer projects.

## Try a project in your browser

Open a demo below, choose **Pack**, then switch between **Before** and **After** to compare layouts.

| Open in browser | Plates | Time saved |
| :--- | :---: | ---: |
| [Marble Run 003](https://plateful3d.com/?demo=marble) · 42 parts | 6 → 2 | **1h 13m** |
| [Gridfinity for IKEA Alex](https://plateful3d.com/?demo=grid) · 30 parts | 6 → 4 | **16m** |
| [BentoBox V2](https://plateful3d.com/?demo=bento) · 13 parts | 4 → 3 | **36m** |

That’s **seven fewer plate swaps** with the default 2 mm spacing, both in the browser and
on the command line. Times are Bambu Studio estimates for the original and repacked browser
demos. Your layout and print time may vary.

<details>
<summary>Demo 3MF files for your slicer</summary>

[Marble Run 003](https://plateful3d.com/demo/marble/model.3mf) ·
[Gridfinity for IKEA Alex](https://plateful3d.com/demo/grid/model.3mf) ·
[BentoBox V2](https://plateful3d.com/demo/bento/model.3mf)

</details>

### Why leave space on a plate?

[![BentoBox V2 before and after packing. Four plates take an estimated 21 h 07 min. Three plates take 20 h 31 min.](https://raw.githubusercontent.com/dreamiurg/plateful/main/.github/images/bentobox.jpg)](https://plateful3d.com/?demo=bento)

In BentoBox, Quick fits all ten black PLA parts on one plate. The white and orange PETG
parts could share a plate, but keeping them separate avoids extra colour changes.
The render colours show which plate each part came from.

Quick rotates parts and checks their outlines, so a small part can fit inside a ring.
It keeps the project's printer, groups parts by filament and leaves locked plates and plates
with supports in place. Some projects already use as few plates as Quick can find.

Printing a batch of one part? The paid [Plateful Pro plan](https://plateful3d.com/pricing/#pro-plan)
includes **Fill plate**, which looks for a layout with up to 100 copies on one supported bed.

## Run locally

With Python 3.11–3.14 and Git installed, activate a virtual environment and open the folder
containing your Bambu Studio project.

```sh
python -m pip install git+https://github.com/dreamiurg/plateful.git
plateful project.3mf
```

Replace `project.3mf` with your filename. Quick writes **`project.packed.3mf`** beside the
original and leaves the original unchanged. Open the copy in Bambu Studio, slice it and
check the preview before printing.

Quick tries rotations in 15° steps, with 2 mm between parts and 1 mm at the plate edge.
This example uses a 3 mm gap and quarter turns.

```sh
plateful project.3mf --clearance 3 --rotation-step 90 -o arranged.3mf
```

- `--by-layer` switches a by-object project to by-layer printing in the packed copy.
- `--verify` slices the result with a local Bambu Studio installation. Set `BAMBU_STUDIO` to its executable if Quick cannot find it.
- `plateful --help` lists nozzle options and custom plate settings.

[Report a problem](https://github.com/dreamiurg/plateful/issues) · [About Plateful](https://plateful3d.com/about/) · [Buy me a coffee](https://buymeacoffee.com/dreamiurg) · [Sponsor on GitHub](https://github.com/sponsors/dreamiurg)

## License and credits

Quick uses the [PolyForm Noncommercial License 1.0.0](https://github.com/dreamiurg/plateful/blob/main/LICENSE).

[Marble Run 003](https://makerworld.com/en/models/14265-marble-run-003) by Bambu Lab and
[BentoBox V2](https://makerworld.com/en/models/12786) by thrutheframe, including the adapted projects
and renders above, are shared under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
[Gridfinity for IKEA Alex](https://makerworld.com/en/models/28581) by ABDELat is [CC0](https://creativecommons.org/publicdomain/zero/1.0/).
[Demo adaptations and credits](https://plateful3d.com/about/#credits)
