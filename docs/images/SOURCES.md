# README artwork

## Six Catan bases

The [hero PNG](catan-six-bases.png) shows Bambu Studio’s Prepare view from above. On the left are the two plates produced by auto-arrange for the six blue base pieces in *The Settlers of Catan 3D Board (Improved)*. On the right is plateful’s layout of those same six pieces. Both layouts use a 2 mm gap. The counts apply to the blue bases only. The image records part placement in the slicer. [Model credits and original designs](../credits.md#catan-board)

The [editable composition](catan-six-bases.svg) contains the three screenshot crops. To regenerate the PNG, export the SVG’s page at its intrinsic size of 1760 × 544 with a transparent background. To update the pictures, replace the embedded images in reading order, keeping all three plates at the same scale. The labels and arrow are separate from the screenshots.

The screenshot handoff supplied `catan-before-14.png`, `catan-before-20.png` and `catan-after-14-lowres.png`. The two close-ups show the selected bed on a Bambu Lab P1S. The after image is an **interim crop** from the real packed-project overview. Its lighter grid is Bambu Studio’s unselected bed. It can be replaced with a selected-plate close-up in the third image slot. The composition trims the grey workspace and applies the same display gamma of 1.65 to all three crops. The after crop is displayed at half its native pixel width.

## Nine fewer plates

[benchmark-plates.svg](benchmark-plates.svg) is the editable graphic. The two bars start at zero and their lengths are proportional to 66 and 57. Each small symbol represents one project. The six filled symbols mark the projects that used fewer plates, and the thirteen outlines mark ties. The difference of nine plates and the counts come from the same-spacing comparison in the [benchmark](../benchmark.md).

## Save, pack, slice

[save-pack-slice.svg](save-pack-slice.svg) is the editable graphic. The file, terminal and sliced layers are hand-drawn symbols for the three steps in the [README](../../README.md). Both SVG diagrams use a viewBox for scaling and have an intrinsic width of 1760 pixels.

## Gear inside a frame

[gear-inside-frame.webp](gear-inside-frame.webp) is a conceptual illustration made with the built-in image generator. The gear and frame are generic shapes. There are no model measurements or benchmark results in the illustration.

The generation prompt was

> Use case: infographic-diagram. Draw a wordless two-panel explanatory illustration for a hobbyist guide to arranging 3D prints. It should read like a beautiful two-ink risograph workshop manual, not a screenshot or a photograph. Very wide horizontal landscape canvas, cream paper background, bold dark petrol outlines, marine teal for a simple flat open hexagonal frame and tangerine for a small six-tooth gear. On the left half show ONE large empty hexagonal frame and ONE small gear sitting next to it to its right. A short right-pointing ink arrow at center separates the halves. On the right half show the exact same size frame with the exact same little gear fully inside its hole; a wide cream gap surrounds the gear on every side. Straight overhead, flat shapes, visually consistent scale and orientation either side. Sparse, just these two comparable arrangements and the arrow, no plate outlines, no embellishments, no numbers, no text, no labels, no lettering, no title. Gentle ink grain within solid colors, crisp negative space. Make the nesting idea obvious at thumbnail size.

The selected output was 1774 × 887. To prepare the web copy, convert the generated PNG with `magick input.png -strip -quality 87 gear-inside-frame.webp`.

All plate counts in these graphics are measured. None of the artwork contains placeholder data.
