# README artwork

## Animated layouts

The two supplied animations use real top-down part outlines from the project files. Each shows Bambu Studio’s auto-arranged layout first and plateful’s layout last. The motion between them illustrates the change of placement.

| Animation | Parts shown | Still images |
| --- | --- | --- |
| [Dummy 13](demo-dummy13.gif) | The 55 parts in filament group 1 of The Holy Priest’s 200% profile of Dummy 13 by Lucky 13 Toys. Bambu Studio puts 16 on a second plate. All 55 fit on one plate with plateful. | [Before](demo-dummy13-before.png) · [After](demo-dummy13-after.png) |
| [H2D / H2S / H2C Toolbox](demo-toolbox.gif) | Four trays in filament group 3 of Maxx Design’s toolbox. Each starts on its own plate. In the packed layout they fit in pairs. | [Before](demo-toolbox-before.png) · [After](demo-toolbox-after.png) |

[demo-three-way.gif](demo-three-way.gif) and its last frame [demo-three-way.png](demo-three-way.png) show the same 55 Dummy 13 parts as downloaded (3 plates), then as Orca Slicer's auto-arrange (2), Bambu Studio's auto-arrange (2) and plateful (1) place them, all at 2 mm and with rotations on. Regenerate them with [make_three_way.py](../make_three_way.py).

Both examples use the same 2 mm spacing for both tools. The GIFs and stills came with the project handoff. The [README tables](../../README.md#example-plate-counts) count whole projects.

## Save, pack, slice

[save-pack-slice.svg](save-pack-slice.svg) is the editable graphic. The file, terminal and sliced layers are hand-drawn symbols for the three steps in the [README](../../README.md). Its viewBox scales to the reader’s screen.

## Gear inside a frame

[gear-inside-frame.webp](gear-inside-frame.webp) is a conceptual illustration made with the built-in image generator. The gear and frame are generic shapes. There are no model measurements or benchmark results in the illustration.

The generation prompt was

> Use case: infographic-diagram. Draw a wordless two-panel explanatory illustration for a hobbyist guide to arranging 3D prints. It should read like a beautiful two-ink risograph workshop manual, not a screenshot or a photograph. Very wide horizontal landscape canvas, cream paper background, bold dark petrol outlines, marine teal for a simple flat open hexagonal frame and tangerine for a small six-tooth gear. On the left half show ONE large empty hexagonal frame and ONE small gear sitting next to it to its right. A short right-pointing ink arrow at center separates the halves. On the right half show the exact same size frame with the exact same little gear fully inside its hole; a wide cream gap surrounds the gear on every side. Straight overhead, flat shapes, visually consistent scale and orientation either side. Sparse, just these two comparable arrangements and the arrow, no plate outlines, no embellishments, no numbers, no text, no labels, no lettering, no title. Gentle ink grain within solid colors, crisp negative space. Make the nesting idea obvious at thumbnail size.

The selected output was 1774 × 887. To prepare the web copy, convert the generated PNG with `magick input.png -strip -quality 87 gear-inside-frame.webp`.

All plate counts in these graphics are measured. None of the artwork contains placeholder data.
