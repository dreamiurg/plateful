# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Hobbyists with a multi-plate project from MakerWorld or a collection of STL and 3MF models. They want to finish printing sooner with fewer trips to the printer. Many arrive from a community link with no file at hand and decide in seconds whether the tool is worth trying.

## Product Purpose

Plateful packs compatible Bambu Studio and OrcaSlicer projects while keeping their print settings. The browser can also pack standalone models for 402 printers or a custom bed and export one geometry file per plate. A visitor can see the result, drop a file and download a packed copy to slice.

## Positioning

It packs by each part's true outline, so parts slide and turn into the spaces inside and between other parts. This can use space left open by a slicer's auto-arrange. It runs in the browser tab; the file is never uploaded.

## Operating Context

- Flow: open a .3mf, pack, compare before and after, download, slice in Bambu Studio.
- The same engine is a command-line tool (`plateful`), faster and with more options; the site is the convenient way in.
- The landing page shows the result of packing a real project. Opening a file takes the visitor to a workspace with settings and a plate viewer.

## Capabilities and Constraints

- Reads the printer, plates and part outlines from the project; can set the packed copy up for another Bambu Lab printer; can switch a by-object project to by-layer.
- Static site on GitHub Pages; Python runs under Pyodide in a worker (about 24 MB on first use); big projects take tens of seconds to read.
- The original file is never changed.

## Brand Commitments

- Name in prose: "Plateful" (the command and package stay `plateful`).
- Voice: calm, provide value, no hype. Honest numbers: about one plate in four saved where parts can fit together; plates with supports are left as they are, and many projects keep their plate count.
- The default theme is graphite with amber actions. Parts keep their original plate colour in the 3D and top views.
- The first screen plays one real packing and lets people switch projects. How it works compares Orca Slicer, Bambu Studio and Plateful.
- Not to be used as the example: the Settlers of Catan board. Not to be claimed: a run time, or that it never needs more plates than Bambu Studio.

## Evidence on Hand

- `docs/images/demo-three-way.json` and `.gif`: the six parts of one filament of the Card Shuffler, as downloaded on 2 plates, Orca Slicer 2, Bambu Studio 2, Plateful 1, all at 2 mm (measured). The command packs the whole project from 8 plates to 5.
- Benchmark of 1 Dec 2026: 36 real projects, 20 packed and 16 left as they were (supports, mostly); of the 20, 9 on fewer plates than Bambu Studio's auto-arrange (40 instead of 54), 11 the same; Bambu Studio sliced all 20 packed files.
- **Try demo** opens the [selected example](docs/credits.md#interactive-demo). Marble Run shows 42 parts from plates 6–11 on an A1. Gridfinity shows a full project. BentoBox starts from Bambu Studio’s auto-arrange. The time saved card uses the difference between the full Bambu Studio slice times for one run. Other layouts can give different results. The four-way benchmark and the fallback estimate count savings from skipped starts alone.

## Product Principles

1. Show, don't tell: the demo and the user's own plates carry the message.
2. One obvious next action on every screen.
3. Honest about what it saves and when it doesn't.
4. The user's file is theirs: nothing uploaded, original untouched.

## Accessibility & Inclusion

WCAG AA contrast in both themes; keyboard operable; motion respects prefers-reduced-motion.
