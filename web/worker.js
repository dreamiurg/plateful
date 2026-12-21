// Runs plateful under Pyodide, off the page's thread.
// In: {cmd: "open", name, bytes, quiet?, traced?} | {cmd: "pack", seconds, gap, printer?, byLayer?}, one at a time.
// `traced` is the outlines text an earlier "opened" sent back for the same file: with it, nothing is traced again.
// Out: {type: "status" (a new step) | "progress" (done of total in this step) | "opened" | "result" | "error", ...}.
// The page cancels by terminating this worker and starting a new one.
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

const post = (type, data = {}, transfer = []) => postMessage({ type, ...data }, transfer);
const step = (msg, seconds = 0) => post("status", { msg, seconds });

// loading starts as soon as the worker does, maybe before the page is busy: a job repeats the current step
let loading = "Loading Python (1 of 3): the runtime, about 6 MB the first time";
const loadStep = (msg) => step((loading = msg));
let loaded = false;
const ready = (async () => {
  const py = await loadPyodide();
  loadStep("Loading Python (2 of 3): numpy, scipy and shapely, about 17 MB the first time");
  await py.loadPackage(["numpy", "scipy", "shapely"], { messageCallback: () => {} });
  loadStep("Loading Python (3 of 3): Plateful");
  const wheel = await fetch(new URL("plateful.whl" + location.search, location));
  if (!wheel.ok) throw new Error(`plateful.whl: HTTP ${wheel.status}`);
  py.unpackArchive(await wheel.arrayBuffer(), "zip", { extractDir: "/plateful" });
  py.runPython("import sys; sys.path.insert(0, '/plateful')");
  py.runPython(await (await fetch(new URL("plateful_web.py" + location.search, location))).text());
  loaded = true;
  return py;
})();
ready.catch(() => {}); // reported when a job awaits it

// a PythonError's message is a traceback: keep its last line, without the exception class and our folder
const lastLine = (e) =>
  String(e.message ?? e).trim().split("\n").pop().replace(/^[\w.]+(Error|Exception|BadZipFile): /, "").replaceAll("/work/", "");

const toJs = (r) => r.toJs({ dict_converter: Object.fromEntries });
let stem, src, out; // the open project; `save` re-reads its file, so it stays on the FS until the next open
let printers; // the picker's choices, sent with the first "opened"

// throttled, so a project of many small parts does not flood the page; the last one always goes
let lastPost = 0;
function onTraced(done, total) {
  const now = performance.now();
  if (done < total && now - lastPost < 100) return;
  lastPost = now;
  post("progress", { done, total });
}

function open(py, name, bytes, quiet, traced) {
  // .html: the report pack_and_save writes; .traced: the outlines load_project keeps
  for (const f of [src, src && src + ".traced", out, out?.replace(/\.3mf$/, ".html")]) try { f && py.FS.unlink(f); } catch {}
  py.globals.set("project", null);
  stem = name.replace(/\.3mf$/i, "").replace(/[/\\]/g, "_");
  src = `/work/${stem}.3mf`;
  out = `/work/${stem}.packed.3mf`;
  py.FS.mkdirTree("/work");
  py.FS.writeFile(src, new Uint8Array(bytes));
  if (traced) py.FS.writeFile(src + ".traced", traced);
  step(traced ? "Reading the project" : "Tracing part outlines");
  const t0 = performance.now();
  const meshes = [];
  const project = py.globals.get("load_project")(src, onTraced, (mesh) => meshes.push(mesh.toJs()));
  py.globals.set("project", project);
  project.destroy();
  console.log(`load: ${((performance.now() - t0) / 1000).toFixed(2)} s`);
  const outlines = traced ? undefined : py.FS.readFile(src + ".traced", { encoding: "utf8" });
  const list = printers ? undefined : (printers = toJs(py.runPython("printers()")));
  const info = toJs(py.runPython("describe(project)"));
  // A warm reopen uses the page's existing scene. Oversized projects keep their complete 2D view.
  info.scene.meshes = meshes.length && meshes.length === info.parts ? meshes : null;
  const transfer = info.scene.meshes?.flatMap(([vertices, indices]) => [vertices.buffer, indices.buffer]);
  post("opened", { name, quiet, traced: outlines, printers: list, ...info }, transfer);
}

function pack(py, seconds, gap, printer, byLayer) {
  for (const [phase, algo, s] of [["first", "greedy", 0], ["final", "auto", seconds]]) {
    step(phase === "first" ? "Packing: first pass" : "Searching for a tighter packing", s);
    const t0 = performance.now();
    const r = toJs(py.globals.get("pack")(py.globals.get("project"), out, algo, s, gap, printer ?? null, !!byLayer));
    console.log(`pack ${algo} ${s} s: ${((performance.now() - t0) / 1000).toFixed(2)} s, ${r.summary}`);
    const file = py.FS.readFile(out);
    post("result", { phase, ...r, file, filename: `${stem}.packed.3mf` }, [file.buffer]);
  }
}

onmessage = async ({ data: m }) => {
  let py;
  if (!loaded) step(loading);
  try {
    py = await ready;
  } catch (e) {
    return post("error", { msg: `Could not start Python: ${lastLine(e)}` });
  }
  try {
    if (m.cmd === "open") open(py, m.name, m.bytes, m.quiet, m.traced);
    else pack(py, m.seconds, m.gap, m.printer, m.byLayer);
  } catch (e) {
    post("error", { msg: lastLine(e), cmd: m.cmd, quiet: m.quiet });
  }
};
