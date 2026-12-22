# FAQ

[Back to the README](../README.md)

**Which printers does it work with?**
In [the browser](https://dreamiurg.net/plateful/), search [402 printers](../src/plateful/beds.py) by brand or model, or choose a custom rectangle or circle. The list includes Bambu Lab, Creality, Prusa, Elegoo, Anycubic and Flashforge. Plateful uses each printer’s build volume and known keep-out areas.

For compatible Bambu Studio and OrcaSlicer projects, you can keep the printer in the file or switch between [15 Bambu Lab profiles](options.md#another-printer). Choosing a printer marked **Models only** asks before switching modes. Parts with different materials may then share a plate. You can return to the original project at any time.

**What happens to loose models?**
Open one or more STL or 3MF files. Plateful treats STL coordinates as millimetres, levels each model's base on the bed and packs the requested copies. Download one 3MF or STL per bed, in a ZIP for multiple beds. Import each plate as a single assembly to keep the layout. In this mode choose your materials, supports, brims and settings again. Use a single compatible project to preserve settings.

**Is it safe for my print?**
Plateful only slides parts around the plate and turns them flat on it. It keeps each part upright and leaves your original file untouched. In project mode, the default settings preserve the original colours, filaments and print settings. It drops any sliced G-code saved in the project, since that no longer matches, so slice again before you print.

Every layout is checked against the parts' exact shapes before it is saved: no part overlaps another, every part keeps the gap from its neighbours and stays clear of the plate edge and of areas the printer can't print on. With `--verify`, Plateful also has Bambu Studio slice the new file and checks that every part landed on the plate it should.

**Does it work with multi-colour projects?**
In project mode, parts that print in the same filament (or the same set of filaments) share plates, and no plate mixes two sets, so you don't get colour changes you didn't have before. A part painted in white and black goes on plates with other white-and-black parts, and those plates keep room for the prime tower.

**Why is one plate still half empty?**
The BentoBox demo uses two materials and three filaments. Plateful fits all ten black PLA parts on one plate. The white PETG part and the two orange PETG parts fit together on a second plate for a two-colour print. In project mode, Plateful gives each PETG colour its own plate to avoid mid-print filament changes and extra purging. The [time comparison](benchmark.md#time-saved-printing) is between four and three single-colour plates. We haven't timed the two-colour alternative.

Part shape matters too. If two large parts can't share a plate at any angle, they each need their own plate.

**Can it use the whole plate on an H2D?**
Not all at once. By default it keeps every part where both nozzles reach: the middle of the plate, not the strips at each side that only one nozzle reaches. If a part is too wide for the middle, Plateful uses one nozzle's side and tells you which filament to load on which nozzle. With `--nozzle left` or `--nozzle right` it uses one nozzle's wider area for every plate.

**My parts have wide brims. Is that a problem?**
Plateful measures the gap between the parts, not their brims. Neighbouring brims can merge, as they do with Bambu Studio's own arrange. To keep them apart, raise the gap to twice the brim width: `--clearance 10` for 5 mm brims. Plateful warns you when it sees wide brims.

**Will my settings survive?**
With a compatible project, Plateful keeps the print settings, filaments, colours and per-part settings by default. One catch: a plate's own settings, such as a manual filament-to-nozzle map or its own print order, stay with the plate number, and that plate may now hold different parts. Plateful tells you when that happens, so check those plates.

**What is the .html file next to the new project?**
A page that shows every plate before and after, so you can see what moved without opening Bambu Studio:

![The report page Plateful writes: 5 parts, 4 plates before, 2 plates after](images/report.png)

**Does it change my parts?**
No. It moves and turns them on the plate, nothing else.

More limits are listed under [Options](options.md#limits).
