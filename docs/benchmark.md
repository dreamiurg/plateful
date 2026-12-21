# Benchmark

[Back to the README](../README.md)

The [example plate counts](../README.md#example-plate-counts) come from a run of 36 real projects with the default command-line search (20 seconds). Plateful left 16 unchanged, mostly because of supports. The comparison covers the other 20, including ties.

| Projects | Bambu Studio auto-arrange | Plateful |
| --- | ---: | ---: |
| 9 where Plateful used fewer plates | 54 | 40 |
| 11 ties | 28 | 28 |
| All 20 compared | 82 | 68 |

The 14 plates saved across these projects amount to **17% fewer plates** (14 divided by 82). The sample comes from projects I had on my computer and a few MakerWorld kits. Results vary by project.

Each real project went through the command as you would run it, and Bambu Studio sliced the file it wrote. Both tools grouped parts by filament set. Plates that Plateful leaves as they are, mostly ones with supports, were not compared. Wherever Bambu Studio’s auto-arrange put two parts on one plate (18 of the 20 projects compared), it left 2.0 to 2.2 mm between them, the same as Plateful’s 2 mm.

On puzzles with a known one-plate answer, both packers solve everything up to 60% of the plate. From 70% Bambu Studio solves none of the interlocking or nested puzzles; Plateful solves all but two of them at 70 to 80% and none from 90%.

The website estimates printer preparation time separately. It multiplies the number of starts avoided by Bambu Studio’s estimate for heating, levelling and purging on that printer. The [Marble Run demo](credits.md#interactive-demo) skips four starts on an A1, at 375 seconds each, or roughly 25 minutes. We haven’t measured changes to total printing time.

## What to keep in mind

- Results vary a little between runs: the search is timed.
- Bambu Studio's gap is measured from its own layouts, not read from its settings.
- Two projects that print object by object are left out, and so is one whose plates are all locked.
- Bambu Studio sliced every file Plateful changed. One project that Plateful left as it was does not slice, and neither does its original.
- A model that is in the set twice (a second download, or a second print profile) is counted once.
- The puzzle table has three puzzles per cell: enough to see the trend, not more.

How the benchmark runs, and how to run it yourself: [`bench/README.md`](../bench/README.md).
