"""Hand-written notes for the results page. Rewrite after every benchmark run: these are claims about that run."""

STAMP = "Benchmark of 1 December on commit fbf78d0, with the command's default settings (20 seconds per project)."
NOTES = """<ul>
<li><strong>Against Bambu Studio's auto-arrange, 2 mm gap, one filament per plate:</strong> of 36 real projects plateful packed 20 and left 16 as they were (supports, mostly). On the 20 it needs fewer plates on 9 (40 plates instead of 54), the same on 11, and more on none. Bambu Studio sliced all 20 packed files.</li>
<li><strong>Your desk organizer:</strong> 4 plates instead of Bambu's 6 with colours kept apart, 3 instead of 4 with everything on one filament.</li>
<li><strong>Puzzles with a known one-plate answer:</strong> both packers solve everything up to 60% of the plate. From 70% Bambu Studio solves none of the interlocking or nested puzzles; plateful solves all but two of them at 70 to 80% and none from 90%.</li>
<li><strong>What is left out:</strong> plates whose parts print with supports stay as they are and are not compared, because supports reach past a part's outline. Wherever Bambu Studio put two parts on one plate (18 of the 20 projects compared) it spaced them 2.0 to 2.2 mm apart, the same as plateful.</li>
</ul>"""
LOSS_TITLE = "Grid boxes: an exact fit"
LOSS_TEXT = "24 boxes on a 41.5 mm grid. The 209 mm box and a 41 mm box side by side use 254 of the 256 mm. An earlier version of plateful missed this fit and lost to Bambu Studio by one plate; placing by exact geometry closed it."
LIMITS = """<li>Search results vary a little between runs.</li>
<li>Bambu Studio's gap is measured from its own layouts, not read from its settings.</li>
<li>Two projects that print object by object are left out: that mode needs clearance around the print head, which plateful does not model. So is one whose plates are all locked.</li>
<li>Bambu Studio sliced every file plateful changed. One project plateful left as it was does not slice, and neither does its original. Copies with everything on one filament were compared as layouts only.</li>
<li>The puzzle table has three puzzles per cell: enough to see the trend, not more.</li>
<li>The projects are the ones on this computer plus a few MakerWorld kits, not a representative sample. A study over the most popular multi-plate MakerWorld projects is in progress.</li>"""
