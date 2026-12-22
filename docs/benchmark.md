# Benchmark

[Back to the README](../README.md)

## Time saved printing

Bambu Studio estimated **2 h 3 min 56 s less printing** across the three [website demos](credits.md#interactive-demo) in one browser run. These are slicer estimates for sequential jobs on each project's printer. They exclude the time a finished plate waits for someone to swap it.

| Demo | Parts | Printer | Plates | Original | Plateful | Saved |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Marble Run 003, plates 6–11 | 42 | A1 | 6 → 2 | 19:40:04 | 18:27:33 | 1:12:31 |
| Gridfinity for IKEA Alex | 30 | X1 Carbon | 6 → 4 | 04:19:45 | 04:04:01 | 0:15:44 |
| BentoBox V2 | 13 | X1 Carbon | 4 → 3 | 21:06:41 | 20:31:00 | 0:35:41 |
| **Total** | **85** | | **16 → 9** | **45:06:30** | **43:02:34** | **2:03:56** |

To repeat this comparison, open each demo and pack it with the browser defaults (Quick, 2 mm). Slice both the [original files](../web/demo/) and the downloads in Bambu Studio using the project's printer and settings. Sum the estimated **total** time in the G-code headers for all occupied plates on each side, including warm-up, levelling and purging. The Marble Run demo uses an A1 on both sides. Gridfinity starts from the author's layout. BentoBox starts from Bambu Studio's auto-arrange, grouped by filament.

Quick now repeats the same search moves for BentoBox on each device. The previous timed search could find a different layout on the same three plates. Bambu Studio estimated 20:59:46 for one such layout, saving 6 min 55 s. The 35 min 41 s saving above applies to the specific layout in the demo.

BentoBox uses two materials and three filaments. Plateful fits all ten black PLA parts on one plate and keeps white and orange PETG on separate plates. Both PETG colours fit together for a two-colour print, which can add filament changes and purging. The table compares four single-colour plates with three. We haven't timed the two-plate alternative. Preview colours identify the starting plates.

The site matches a demo's input and downloaded file to [previously sliced files](../web/estimates.mjs) by SHA-256. Other supported layouts get a rough estimate that holds model time constant and counts the skipped starts. A new printer, a changed print sequence or a models-only export gets no savings claim.

## Plate counts against auto-arrange

The [example plate counts](../README.md#example-plate-counts) come from a run of 36 real projects with the default command-line search (20 seconds). Plateful left 16 unchanged, mostly because of supports. The comparison covers the other 20, including ties.

| Projects | Bambu Studio auto-arrange | Plateful |
| --- | ---: | ---: |
| 9 where Plateful used fewer plates | 54 | 40 |
| 11 ties | 28 | 28 |
| All 20 compared | 82 | 68 |

Across the 609 parts in these 20 projects, Plateful used **17% fewer plates** in total (14 divided by 82). Giving each project equal weight, the mean reduction was **11.75%**. The sample comes from projects I had on my computer and a few MakerWorld kits. Results vary by project.

Each real project went through the command as you would run it, and Bambu Studio sliced the file it wrote. Both tools grouped parts by filament set. Plates that Plateful leaves as they are, mostly ones with supports, were not compared. Wherever Bambu Studio’s auto-arrange put two parts on one plate (18 of the 20 projects compared), it left 2.0 to 2.2 mm between them, the same as Plateful’s 2 mm.

On puzzles with a known one-plate answer, both packers solve everything up to 60% of the plate. From 70% Bambu Studio solves none of the interlocking or nested puzzles; Plateful solves all but two of them at 70 to 80% and none from 90%.

## Four layouts compared

The website compares Plateful, Bambu Studio auto-arrange, OrcaSlicer auto-arrange and the original layout on the two examples with results for all four. Both views use the same 36 parts at 2 mm spacing for the three packers. The demo time estimates above and the 20-project comparison use different samples. A dash means we have no equivalent measurement.

| Example | Parts | Plateful | Bambu Studio | OrcaSlicer | Original |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gridfinity for IKEA Alex | 30 | 4 | 5 | 5 | 6 |
| [Card Shuffler](credits.md#animated-layouts), first filament | 6 | 1 | 2 | 2 | 2 |
| Marble Run demo | 42 | 2 | — | 2 | 6 |

The two shared examples total 5 plates versus 7 for either slicer (29% fewer). Including Marble Run gives 7 versus 9 for OrcaSlicer (22% fewer). The 20-project benchmark uses the full Marble Run and Card Shuffler projects. The OrcaSlicer run for BentoBox mixed three filaments on one plate, so it falls outside this comparison.

**Print time** uses the same [rough time model](../src/plateful/estimate.py) for all four layouts. For the X1 Carbon, the model estimates 14,018 seconds for the Gridfinity parts and 30,079 seconds for the six Card Shuffler parts on filament 1. Each plate adds [436 seconds of preparation](../src/plateful/printers/bambu.json). Five, seven and eight plates give approximately 12 h 51 min, 13 h 6 min and 13 h 13 min respectively. Two fewer starts save an estimated 14 min 32 s. This calculation holds printing time for the parts constant. It does not measure toolpath changes or account for time spent waiting between jobs.

## What to keep in mind

- Results vary a little between runs: the search is timed.
- Bambu Studio's gap is measured from its own layouts, not read from its settings.
- Two projects that print object by object are left out, and so is one whose plates are all locked.
- Bambu Studio sliced every file Plateful changed. One project that Plateful left as it was does not slice, and neither does its original.
- A model that is in the set twice (a second download, or a second print profile) is counted once.
- The puzzle table has three puzzles per cell: enough to see the trend, not more.

How the benchmark runs, and how to run it yourself: [`bench/README.md`](../bench/README.md).
