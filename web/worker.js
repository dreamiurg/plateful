// Runs plateful under Pyodide, off the page's thread.
// In: {cmd: "open", files, modelsOnly, quiet, traced?}, {cmd: "pack", seconds, gap, printer?, byLayer?, models?}.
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

function toJs(r) {
  try { return r.toJs({ dict_converter: Object.fromEntries }); }
  finally { r.destroy(); }
}
let stem, sources = [], out; // the open project; `save` re-reads its file, so it stays on the FS until the next open


// throttled, so a project of many small parts does not flood the page; the last one always goes
let lastPost = 0;
function onTraced(done, total) {
  const now = performance.now();
  if (done < total && now - lastPost < 100) return;
  lastPost = now;
  post("progress", { done, total });
}

function open(py, { files, modelsOnly, quiet, traced }) {
  for (const f of [...sources, sources[0] && sources[0] + ".traced", out, out?.replace(/\.3mf$/, ".html")]) {
    if (f && py.FS.analyzePath(f).exists) py.FS.unlink(f);
  }
  py.globals.set("project", null);
  stem = files.length > 1 ? "Parts" : files[0].name.replace(/\.(3mf|stl)$/i, "").replace(/[/\\]/g, "_");
  out = `/work/${stem}.packed.3mf`;
  py.FS.mkdirTree("/work");
  sources = files.map(({ name, bytes }, i) => {
    py.FS.mkdirTree(`/work/${i}`);
    const path = `/work/${i}/${name.replace(/[/\\]/g, "_")}`;
    py.FS.writeFile(path, new Uint8Array(bytes));
    return path;
  });
  const src = sources[0];
  if (traced) py.FS.writeFile(src + ".traced", traced);
  step(traced ? "Reading the project" : "Tracing part outlines");
  const meshes = [];
  const preview = quiet ? null : (mesh) => meshes.push(mesh.toJs());
  let project;
  if (!modelsOnly && sources.length === 1 && /\.3mf$/i.test(src)) {
    try { project = py.globals.get("load_project")(src, onTraced, preview); }
    catch (error) {
      if (lastLine(error) !== "GEOMETRY_ONLY") throw error;
    }
  }
  const geometry = !project;
  if (geometry) project = py.globals.get("load_models")(sources, onTraced, preview);
  py.globals.set("project", project);
  project.destroy();
  if (quiet) return post("opened", { quiet });
  const outlines = geometry ? undefined : py.FS.readFile(src + ".traced", { encoding: "utf8" });
  const list = geometry ? undefined : toJs(py.runPython("printers()"));
  const info = toJs(py.runPython(geometry ? "describe_models(project)" : "describe(project)"));
  info.beds = toJs(py.runPython("model_beds()"));
  info.scene.meshes = meshes.length && meshes.length === info.parts ? meshes : null;
  const transfer = info.scene.meshes?.flatMap(([vertices, indices]) => [vertices.buffer, indices.buffer]);
  post("opened", { traced: outlines, printers: list, ...info }, transfer);
}

function pack(py, { seconds, gap, printer, byLayer, models }) {
  for (const [phase, algo, s] of [["first", "greedy", 0], ["final", "auto", seconds]]) {
    step(phase === "first" ? "Packing: first pass" : "Searching for a tighter packing", s === 10 ? 0 : s);
    const args = models ? [models.bed, ...models.size, models.format, models.copies] : [printer ?? null, !!byLayer];
    const project = py.globals.get("project");
    let r;
    try { r = toJs(py.globals.get(models ? "pack_models" : "pack")(project, out, algo, s, gap, ...args)); }
    finally { project.destroy(); }
    console.log(`pack ${algo} ${s} s: ${r.summary}`);
    const file = py.FS.readFile(out);
    post("result", { phase, ...r, file, filename: `${stem}.packed.${r.ext ?? "3mf"}` }, [file.buffer]);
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
    if (m.cmd === "open") open(py, m);
    else pack(py, m);
  } catch (e) {
    post("error", { msg: lastLine(e), cmd: m.cmd, quiet: m.quiet });
  }
};
