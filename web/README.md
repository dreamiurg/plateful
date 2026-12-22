# Plateful in the browser

https://dreamiurg.net/plateful/ runs the plateful package itself in the browser, with no server: CPython
compiled to WebAssembly ([Pyodide](https://pyodide.org) 314.0.8, pinned) in a Web Worker. The project file is read
and packed on the visitor's machine and never uploaded.

## Run it locally

The build needs uv and npm. Three.js, OrbitControls, icons and their licenses ship with the static site.

```sh
web/build.sh                                  # web/_site: page, worker, glue and plateful.whl
python3 -m http.server 8765 -d web/_site      # open http://127.0.0.1:8765/
```

Check the Python side under Pyodide without a browser (CI runs this before each deploy):

```sh
cd web && npm i --no-save pyodide@314.0.8 && npm test
```

After a web release, open the [live site](https://dreamiurg.net/plateful/) in a fresh iPhone Safari tab
(device or iOS simulator) and in a desktop browser. Check that Marble Run plays once and settles on two plates.
Choose **Try demo**, then **Pack 42 parts** with the defaults. Check **Before** and **After**, download the
result and reopen it to confirm 42 parts on two plates. Repeat with Gridfinity on desktop and BentoBox on both.
For BentoBox, check that Quick at 2 mm shows 21:06:41 → 20:31:00 and reopens with 13 parts on three plates.
The iOS geometry failure was reproducible in Safari even when desktop WebKit and Node passed.

## How it works

- `index.html` opens with a before-and-after example. Choose **Open 3MF or STL**, drop a file anywhere or
  choose **Try demo**. Only the demo button fetches the [selected project](../docs/credits.md#interactive-demo).
  It uses the same local viewer, packer and download flow as a file from your device.
  Review the plates, printer, part spacing and search time, then pack. The viewer shows the best layout so far.
  When the search ends, compare Before and After and download the packed copy. The header has a file picker
  and a theme switch. The site remembers the chosen theme and defaults to dark. Python starts loading on
  hover or focus of the open button, on drag over the page or on opening the first file.
- `about/index.html`: who makes Plateful, what changed lately and how to get in touch; static, no script but the
  theme. Update its What's new list when a release changes what people see.
- `estimates.mjs` holds the [sample slice times](../docs/benchmark.md#time-saved-printing) and fallback estimates.
- For STL, standard 3MF or multiple files, the worker reads printable meshes only. Pick a named bed or a
  custom rectangle or circle, choose copies and export STL or 3MF per plate. Multiple plates download in a ZIP.
  The same searchable list appears in project mode. Choosing a models-only printer asks before reopening the file
  as geometry. Check that cancelling keeps the project, and accepting uses the selected printer even if the browser
  remembers a different one. Recheck materials, supports and settings in the slicer.
  Try a pair of STLs on a named bed, then a small custom bed, download both formats and reopen them.
  Check that returning from models only restores the demo credit and timing.
- `worker.js`: loads Pyodide with numpy, scipy and shapely from jsDelivr, unpacks `plateful.whl` (a fixed name, so
  a version bump needs nothing here) and puts it on `sys.path`. It takes two messages: `open` loads the project and
  sends back the printer, the counts and the scene (below); `pack` packs with `greedy`
  (shown and downloadable at once), then with `auto` for the chosen search, which replaces it. Quick can
  finish before or after its target time.
- Progress: each step posts a line; tracing posts "n of total" from `load(..., progress=)`, and the page's own timer
  fills the bar for the search budget and shows elapsed seconds, as Python blocks the worker. Cancel (or Esc)
  terminates the worker, since Pyodide here cannot be interrupted (that needs `SharedArrayBuffer`, so COOP/COEP
  headers Pages does not send), and starts a new one. After a cancelled pack the project is read again in the new
  worker when Pack is pressed, from the outlines the first worker traced (`load_project` keeps them, the page holds
  them), so nothing is traced again.
- `plateful_web.py`: the glue. `load_project` loads with the kept outlines. `describe` returns the scene: each
  part's outline once, in its own frame, and the Before layout (a pose per part: plate, x, y, angle, and each
  plate's part count, use and keep-out zones). `pack` calls the public `plateful.cli.pack_and_save`, so the page
  saves exactly as the command line does, and returns the After layout. `check` (node-check) also confirms each
  After pose against the saved file.
- `viewer.js` loads on demand. It uses Three.js to draw the project's normal volumes in the same local frame
  as their outlines. The worker transfers indexed meshes once, then sends poses for the packed layout.
  Colour identifies the original plate in both views and never changes the filament in the file.
  Drag or use arrow keys to rotate, scroll or use +/− to zoom, and choose Fit to reset the camera.
  The SVG Top view animates layout changes unless reduced motion is enabled. It also works on its own
  if WebGL 2 is unavailable or the preview exceeds three million triangles or three million vertices.
- `demo/` contains three 3MF projects and Blender renders of their starting and packed layouts. Movement between
  the layouts is illustrative. Each selection plays once in the current theme. Reduced motion and blocked
  autoplay show the packed still with a replay button. The timed search can find a different layout.
- OrcaSlicer 2.5.3 projects with an embedded printable area have also been tested with their original printer
  on X1 Carbon and Creality K1C. Reopen and slice the result in OrcaSlicer. Printer switching uses Bambu Studio presets.
- How it works plays the README's three-way comparison live from `docs/images/demo-three-way.json`
  (`docs/make_three_way.py --json`, which runs Orca Slicer's and Bambu Studio's auto-arrange): as downloaded, then
  each row arranged at once, then back. With reduced motion it shows the arranged rows still; without the JSON or
  without scripts it shows the GIF.
- `build.sh`: assembles `web/_site` (with `docs/images/demo-three-way.gif`, and the JSON when there is one);
  `.github/workflows/pages.yml` runs it, checks under Pyodide and deploys.

The search defaults to Quick (about 10 s), with Normal (30 s) and Thorough (90 s) to choose from.
On the original printer, Quick uses a fixed number of search moves for small projects (up to 16 parts,
bed up to 256 × 256 mm). If a filament group needs two plates after the first pass, it tries one move
per part to fit it on one. On success it spends six more moves per part tightening that layout. Otherwise
it continues the timed search. This lets BentoBox reproduce the sliced layout even on slower devices.
Part spacing sets
`--clearance` (default 2 mm, up to 50 mm on the page). Printer starts at the file's own printer. Choosing a
different printer sets `--printer` for the packed copy. Top shows both beds at the same scale. The 3D view
fits each layout separately. For by-object projects, "Switch to by layer" sets `--by-layer`. "Keep by object"
requires changing the default 2 mm spacing in the browser. The web app omits `--verify` and
`--open` (they need Bambu Studio), the CLI’s slicer-based STL folder import, `--config`, `--rotation-step`, `--nozzle`, `--seed` and
`--algo`.

Keep the Pyodide version in `worker.js`, the command examples here and in `node-check.mjs`, and both workflows
(`ci.yml` and `pages.yml`) in sync.

## Measured

ModularRotatingDeskOrganizer (5.6 MB, 19 parts on 4 plates), Apple Silicon:

| Step | Native | Chrome, Pyodide |
| --- | --- | --- |
| Load the project | 1.5 s | 4.3 s |
| Greedy pack | 1.4 s | 1.7 s |
| Search 10 s | 4 plates | 4 plates |

Native loads faster because it traces outlines on several threads; Pyodide has one. First visit downloads about
24 MB compressed (scipy 13.9 MB, Python runtime 3.4 MB, numpy 2.9 MB, standard library 2.5 MB, shapely 0.85 MB).

## Hosting

GitHub Pages from the workflow, no special headers: Pyodide here needs no `SharedArrayBuffer`, so no COOP/COEP.
jsDelivr sends `Access-Control-Allow-Origin: *` and `application/wasm`. The page must be served over http(s), not
opened from a `file://` URL.
