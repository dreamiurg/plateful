# README handoff

The [README](README.md) introduces the utility, explains when parts can share a plate, and gives three steps to use it on a saved Bambu Studio project. The two tables show whole-project plate counts, including projects whose counts stayed the same. The full benchmark and the quick MakerWorld pass are labelled separately.

## Images

The README leads with the supplied Dummy 13 animation. It follows one filament group from the 200% print profile. The supplied toolbox animation appears in [More examples](docs/examples.md) and shows just the four trays. Both use real part outlines and measured endpoint layouts. The intermediate motion illustrates how the placement changes. Each animation has links to its before and after stills. [Asset sources and model credits](docs/images/SOURCES.md)

The earlier Catan screenshots are archived. The previous benchmark graphic was retired so the next run can be updated in one place.

## Checks

- Inspected the rendered README at an 880 px content width with light and dark GitHub-style colours. Checked the animation endpoints, the copyable command and both tables.
- Decoded all 35 frames of each GIF. Both loop and have the supplied dimensions.
- Verified the local image and documentation links. The command is unchanged from the earlier fixture check, which produced a packed copy and preserved the original.

## Before merge

- **Check the browser version.** The URL returned HTTP 404 during this revision. Once deployed, open a sample project, pack it, and open the downloaded copy in Bambu Studio. Then remove the pending-deployment wording. [GitHub Pages](https://dreamiurg.github.io/plateful/)
- When the full rerun finishes, update the total and example rows in the marked `BENCHMARK RESULTS` block in [README.md](README.md#example-plate-counts). Move a quick-pass row into the full results only after that project has a full run.
