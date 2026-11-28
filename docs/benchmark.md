# Benchmark

[Back to the README](../README.md)

<!-- Keep the README and images/benchmark-plates.svg in step with these numbers. Source: bench/page_notes.py and the benchmark run. -->

I ran plateful and Bambu Studio's own auto-arrange on the same 19 real projects: ones I had on my computer plus a few MakerWorld kits, so not a scientific sample. Each filament got its own plates, and plateful used the same gap between parts that Bambu Studio did.

![At matched spacing, Bambu Studio used 66 plates and plateful used 57. Six projects used fewer plates, thirteen tied and none used more.](images/benchmark-plates.svg)

- Bambu Studio's auto-arrange needed **66 plates** in total, plateful **57**.
- plateful needed fewer plates on 6 projects and the same number on the other 13. It never needed more.
- At plateful's default 2 mm gap everywhere it needs 51 plates. On five projects Bambu Studio spaces parts 12 to 24 mm apart, so for the comparison above plateful was run at Bambu's spacing there.
- On puzzles with a known one-plate answer, both packers solve everything up to 60% of the plate. From 70% Bambu Studio solves none of the interlocking or nested puzzles; plateful solves most at 70 to 80% and none at 100%.

Fewer plates means fewer plate swaps, fewer heat-ups and fewer trips to the printer. I haven't measured how much print time that saves, so I won't put a number on it. When a project already fits well, plateful gives you the same plate count back.

## What to keep in mind

- Results vary a little between runs: the search is timed.
- Bambu Studio's wide gaps are measured from its own layouts, not read from its settings.
- One project that prints object by object is left out.
- Three projects were written back to files and sliced by Bambu Studio. The rest were compared as layouts that passed plateful's exact-geometry check.
- The puzzle table has three puzzles per cell: enough to see the trend, not more.

How the benchmark runs, and how to run it yourself: [`bench/README.md`](../bench/README.md).
