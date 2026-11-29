# Benchmark

[Back to the README](../README.md)

The [example plate counts](../README.md#example-plate-counts) give the totals for the full benchmark and label the separate quick first pass on MakerWorld projects. The full benchmark used projects I had on my computer and a few MakerWorld kits.

Each filament had its own plates. I measured the gap in Bambu Studio’s auto-arranged layout and used the same spacing in Plateful. Some projects had wider gaps than Plateful’s default.

On puzzles with a known one-plate answer, both packers solve everything up to 60% of the plate. From 70% Bambu Studio solves none of the interlocking or nested puzzles; Plateful solves most at 70 to 80% and none at 100%.

Fewer plates means fewer plate swaps, fewer heat-ups and fewer trips to the printer. I haven't measured how much print time that saves, so I won't put a number on it. When a project already fits well, Plateful gives you the same plate count back.

## What to keep in mind

- Results vary a little between runs: the search is timed.
- Bambu Studio's wide gaps are measured from its own layouts, not read from its settings.
- One project that prints object by object is left out.
- Three projects were written back to files and sliced by Bambu Studio. The rest were compared as layouts that passed Plateful's exact-geometry check.
- The puzzle table has three puzzles per cell: enough to see the trend, not more.

How the benchmark runs, and how to run it yourself: [`bench/README.md`](../bench/README.md).
