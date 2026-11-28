# README handoff

The [README](README.md) leads with six blue Catan bases. The sixth base gets a plate to itself in Bambu Studio’s auto-arrange. With plateful, it fits beside the other five. The caption credits the designers and gives the clearance for both layouts.

The rest of the page covers what happens to the original project, three benchmark lines and three steps to try it. The command stays selectable as text. The supporting graphics live in the guides so readers see one comparison on the front page.

## Artwork

| Image | What it shows | How it was made |
| --- | --- | --- |
| [Catan comparison](docs/images/catan-six-bases.png) | Two plates become one for the six blue bases, at a 2 mm minimum gap. | Composed three real Bambu Studio screenshot crops at the same plate scale. The [editable SVG](docs/images/catan-six-bases.svg) embeds all three crops. The PNG is the 2× export for GitHub. |
| [Benchmark](docs/images/benchmark-plates.svg) | 66 plates become 57. Six of 19 projects needed fewer plates and 13 tied. | Drew proportional bars and one symbol per project from the same-spacing results in [the benchmark](docs/benchmark.md). |
| [Save, pack, slice](docs/images/save-pack-slice.svg) | The three steps from saving a project to slicing the packed copy. | Drew a project file, a terminal and a stack of slices as an editable SVG. |
| [Gear inside a frame](docs/images/gear-inside-frame.webp) | The same small gear can sit beside a frame or inside it. | Generated a wordless illustration with ImageGen and exported it as WebP. The shapes are illustrative. |

The [sources](docs/images/SOURCES.md) include the generation prompt, the editable files and export instructions. All reported plate counts are real. The Catan result covers one filament group. The 19-project result is a separate comparison. There are no placeholder numbers or print-time estimates.

The dedicated screenshot handoff arrived before export. I used its two selected-plate close-ups and its interim 368 × 368 after crop from the real overview. That crop shows the unselected bed, which is why the grid is lighter on the right. It is the only temporary asset. A matching selected-plate close-up can drop into the third slot in the SVG. The handoff also records that Bambu Studio sliced both comparison projects.

## Checks

- Ran the README command from a temporary directory on a copy of the X1C fixture. It wrote the packed project and HTML report. The original SHA-256 checksum stayed the same and the packed 3MF passed a ZIP integrity check.
- Rendered the actual README as GitHub-flavoured Markdown at 880 px in light and dark palettes. Inspected the page and the individual graphics at display size. These were local previews.

## With more time

Give the page to a Bambu owner who has never seen plateful. After ten seconds, ask which layout saves a plate and what happens to their original file. Then watch them try the command with one of their own projects. That would test both the first impression and the step from Bambu Studio into a terminal.
