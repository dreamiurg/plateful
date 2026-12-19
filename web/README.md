# Plateful in the browser

https://dreamiurg.net/plateful/ runs the plateful package itself in the browser, with no server: CPython
compiled to WebAssembly ([Pyodide](https://pyodide.org) 314.0.8, pinned) in a Web Worker. The project file is read
and packed on the visitor's machine and never uploaded.

## Run it locally

```sh
web/build.sh                                  # web/_site: page, worker, glue and plateful.whl
python3 -m http.server 8765 -d web/_site      # open http://127.0.0.1:8765/
```

Check the Python side under Pyodide without a browser (CI runs this before each deploy):

```sh
cd web && npm i --no-save pyodide@314.0.8 && node node-check.mjs ../tests/fixtures/x1c.3mf 2
```

## How it works

- `index.html`: the page, one window with five pages and one primary button on each: Welcome (the three-way
  animation, a drop zone with "Choose a .3mf file", other ways to run Plateful), Opening (a progress card in the
  drop zone's place), Review (the plates as they are, and a panel with the printer, Gap, Search and "Pack N parts"),
  Packing (the panel becomes a progress card; the viewer shows the best packing so far) and Result ("5 → 3
  plates", Download, Before / After). The header only shows where you are: Open · Set up · Pack · Download. Dark by
  default; the theme button switches to light and is remembered. Python starts loading when the pointer or focus
  reaches "Choose a .3mf file", when a file is dragged over the page, or on the first file (a 24 MB download the
  first time, cached after).
- `about/index.html`: who makes Plateful, what changed lately and how to get in touch; static, no script but the
  theme. Update its What's new list and the Updated date in both pages' footers when a release changes what people see.
- `worker.js`: loads Pyodide with numpy, scipy and shapely from jsDelivr, unpacks `plateful.whl` (a fixed name, so
  a version bump needs nothing here) and puts it on `sys.path`. It takes two messages: `open` loads the project and
  sends back the printer, the counts and the scene (below); `pack` packs with `greedy`
  (shown and downloadable at once), then with `auto` for the chosen search time, which replaces it.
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
- The page draws a scene as one SVG and moves every part from one layout to the other (about 1.2 s, eased and a
  little staggered; plates that empty fade to a dashed outline). With reduced motion it switches at once.
- The Welcome page plays the README's three-way comparison live from `docs/images/demo-three-way.json`
  (`docs/make_three_way.py --json`, which runs Orca Slicer's and Bambu Studio's auto-arrange): as downloaded, then
  each row arranged at once, then back. With reduced motion it shows the arranged rows still; without the JSON or
  without scripts it shows the GIF.
- `build.sh`: assembles `web/_site` (with `docs/images/demo-three-way.gif`, and the JSON when there is one);
  `.github/workflows/pages.yml` runs it, checks under Pyodide and deploys.

The search defaults to Quick (10 s), with Normal (30 s) and Thorough (90 s) to choose from. Gap is `--clearance` (default 2 mm, up to
50 mm on the page). Printer is `--printer`: a type-to-search list of the printers Plateful can set a copy up for,
starting at the file's own; only a different choice is passed on, and the result draws the new bed at the same scale
as the old. A project that prints by object shows a notice: "Switch to by layer" is `--by-layer`; "Keep by object"
packs with the Gap you set, and at the default Gap is refused, as on the command line. Not on the web: `--verify` and
`--open` (they need Bambu Studio), a folder of STL files, `--config`, `--rotation-step`, `--nozzle`, `--seed` and
`--algo`.

The Pyodide version is pinned in `worker.js`, `node-check.mjs`'s usage line and `pages.yml`: change all three
together.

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
