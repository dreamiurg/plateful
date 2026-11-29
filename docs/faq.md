# FAQ

[Back to the README](../README.md)

**Which printers does it work with?**
Any Bambu Lab printer Bambu Studio saves projects for. Plateful reads the plate size and the no-go areas from your project file. The test projects were made for the X1 Carbon, H2D, A1, A1 mini and X2D. With `--printer` it packs the project for another Bambu Lab printer instead ([Options](options.md#another-printer)).

**Is it safe for my print?**
Plateful only slides parts around the plate and turns them flat on it. It never tilts a part, never changes colours, filaments or print settings, and never writes over your original file. It drops any sliced G-code saved in the project, since that no longer matches, so slice again before you print.

Every layout is checked against the parts' exact shapes before it is saved: no part overlaps another, every part keeps the gap from its neighbours and stays clear of the plate edge and of areas the printer can't print on. With `--verify`, Plateful also has Bambu Studio slice the new file and checks that every part landed on the plate it should.

**Does it work with multi-colour projects?**
Yes. Parts that print in the same filament (or the same set of filaments) share plates, and no plate mixes two sets, so you don't get colour changes you didn't have before. A part painted in white and black goes on plates with other white-and-black parts, and those plates keep room for the prime tower.

**Why is one plate still half empty?**
Because the parts left for that filament don't fill it. Plateful keeps filaments apart, so a filament with a few parts gets a plate of its own, however empty. The other common reason is one big part: if two big parts can't share a plate at any angle, they get a plate each.

**Can it use the whole plate on an H2D?**
Not all at once. By default it keeps every part where both nozzles reach: the middle of the plate, not the strips at each side that only one nozzle reaches. If a part is too wide for the middle, Plateful uses one nozzle's side and tells you which filament to load on which nozzle. With `--nozzle left` or `--nozzle right` it uses one nozzle's wider area for every plate.

**My parts have wide brims. Is that a problem?**
Plateful measures the gap between the parts, not their brims. Neighbouring brims can merge, as they do with Bambu Studio's own arrange. To keep them apart, raise the gap to twice the brim width: `--clearance 10` for 5 mm brims. Plateful warns you when it sees wide brims.

**Will my settings survive?**
Yes. Print settings, filaments, colours and per-part settings are copied over as they are. One catch: a plate's own settings, such as a manual filament-to-nozzle map or its own print order, stay with the plate number, and that plate may now hold different parts. Plateful tells you when that happens, so check those plates.

**What is the .html file next to the new project?**
A page that shows every plate before and after, so you can see what moved without opening Bambu Studio:

![The report page Plateful writes: 5 parts, 4 plates before, 2 plates after](images/report.png)

**Does it change my parts?**
No. It moves and turns them on the plate, nothing else.

More limits are listed under [Options](options.md#limits).
