"""Hand-written notes for the results page. Rewrite after every benchmark run: these are claims about that run."""

STAMP = "Benchmark of 27 November on the final code, with the command's default settings (20 seconds per project)."
NOTES = """<ul>
<li><strong>Against Bambu Studio's auto-arrange, same gap, one filament per plate:</strong> 66 plates become 57 across 19 real projects. plateful needs fewer plates on 6 projects, the same on 13, and more on none.</li>
<li><strong>Your desk organizer:</strong> 4 plates instead of Bambu's 6 with colours kept apart, 3 instead of 4 with everything on one filament. The packed project was written to a file and Bambu Studio sliced all 4 plates.</li>
<li><strong>Puzzles with a known one-plate answer:</strong> both packers solve everything up to 60% of the plate. From 70% Bambu Studio solves none of the interlocking or nested puzzles; plateful solves most at 70 to 80% and none at 100%.</li>
<li><strong>What "same gap" means:</strong> on five projects Bambu Studio spaces parts 12 to 24 mm apart. There plateful was run at Bambu's spacing, so the comparison is about packing. At 2 mm everywhere plateful needs 51 plates.</li>
</ul>"""
LOSS_TITLE = "Grid boxes: an exact fit"
LOSS_TEXT = "24 boxes on a 41.5 mm grid. The 209 mm box and a 41 mm box side by side use 254 of the 256 mm. An earlier version of plateful missed this fit and lost to Bambu Studio by one plate; placing by exact geometry closed it."
LIMITS = """<li>Search results vary a little between runs, and the machine was busy with other work during this one.</li>
<li>Bambu Studio's wide gaps (12 and 24 mm on five projects) are measured from its own layouts, not read from its settings.</li>
<li>One project that prints object by object is left out: that mode needs clearance around the print head, which plateful does not model.</li>
<li>Three projects were written back to files and sliced by Bambu Studio (your desk organizer, All clips, All bins). The rest were compared as layouts that passed plateful's exact-geometry check.</li>
<li>The puzzle table has three puzzles per cell: enough to see the trend, not more.</li>
<li>The projects are the ones on this computer plus a few MakerWorld kits, not a representative sample. A study over the most popular multi-plate MakerWorld projects is in progress.</li>"""
