// Runs plateful under Pyodide, off the page's thread.
// In: {cmd: "open", name, bytes} | {cmd: "pack", seconds, gap}. Out: {type: "status" | "opened" | "result" | "error", ...}.
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

const post = (type, data = {}, transfer = []) => postMessage({ type, ...data }, transfer);
const step = (msg, seconds = 0) => post("status", { msg, seconds });

const LOADING = "Loading Python and its packages (about 24 MB the first time)";
let loaded = false;
const ready = (async () => {
  const py = await loadPyodide();
  await py.loadPackage(["numpy", "scipy", "shapely"], { messageCallback: () => {} });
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

async function open(py, name, bytes) {
  for (const f of [src, out, out?.replace(/\.3mf$/, ".html")]) try { f && py.FS.unlink(f); } catch {} // .html: the report pack_and_save writes
  py.globals.set("project", null);
  stem = name.replace(/\.3mf$/i, "").replace(/[/\\]/g, "_");
  src = `/work/${stem}.3mf`;
  out = `/work/${stem}.packed.3mf`;
  py.FS.mkdirTree("/work");
  py.FS.writeFile(src, new Uint8Array(bytes));
  py.globals.set("src", src);
  step("Reading the project and tracing each part's outline");
  const t0 = performance.now();
  py.runPython("project = load(src)");
  console.log(`load: ${((performance.now() - t0) / 1000).toFixed(2)} s`);
  post("opened", { name, ...toJs(py.runPython("describe(project)")) });
}

function pack(py, seconds, gap) {
  for (const [phase, algo, s] of [["first", "greedy", 0], ["final", "auto", seconds]]) {
    step(phase === "first" ? "Packing" : "Searching for a tighter packing", s);
    const t0 = performance.now();
    const r = toJs(py.globals.get("pack")(py.globals.get("project"), out, algo, s, gap));
    console.log(`pack ${algo} ${s} s: ${((performance.now() - t0) / 1000).toFixed(2)} s, ${r.summary}`);
    const file = py.FS.readFile(out);
    post("result", { phase, ...r, file, filename: `${stem}.packed.3mf` }, [file.buffer]);
  }
}

onmessage = async ({ data: m }) => {
  let py;
  if (!loaded) step(LOADING);
  try {
    py = await ready;
  } catch (e) {
    return post("error", { msg: `Could not start Python: ${lastLine(e)}` });
  }
  try {
    if (m.cmd === "open") await open(py, m.name, m.bytes);
    else pack(py, m.seconds, m.gap);
  } catch (e) {
    post("error", { msg: lastLine(e), cmd: m.cmd });
  }
};
