# Benchmark

[Back to the README](../README.md)

The [example plate counts](../README.md#example-plate-counts) give the totals for the full benchmark. It used projects I had on my computer and a few MakerWorld kits.

Each real project went through the command as you would run it, and Bambu Studio sliced the file it wrote. Each filament had its own plates. Plates that Plateful leaves as they are, mostly ones with supports, were not compared. Wherever Bambu Studio’s auto-arrange put two parts on one plate (18 of the 20 projects compared), it left 2.0 to 2.2 mm between them, the same as Plateful’s 2 mm.

On puzzles with a known one-plate answer, both packers solve everything up to 60% of the plate. From 70% Bambu Studio solves none of the interlocking or nested puzzles; Plateful solves all but two of them at 70 to 80% and none from 90%.

Fewer plates means fewer plate swaps, fewer heat-ups and fewer trips to the printer. I haven't measured how much print time that saves, so I won't put a number on it. When a project already fits well, Plateful gives you the same plate count back.

## What to keep in mind

- Results vary a little between runs: the search is timed.
- Bambu Studio's gap is measured from its own layouts, not read from its settings.
- Two projects that print object by object are left out, and so is one whose plates are all locked.
- Bambu Studio sliced every file Plateful changed. One project that Plateful left as it was does not slice, and neither does its original.
- A model that is in the set twice (a second download, or a second print profile) is counted once.
- The puzzle table has three puzzles per cell: enough to see the trend, not more.

How the benchmark runs, and how to run it yourself: [`bench/README.md`](../bench/README.md).
