// Run the site's Python side under Pyodide in Node, with timings: the same wheel and glue the page loads.
// Usage (from web/, after ./build.sh): npm i --no-save pyodide@314.0.8 && node node-check.mjs <project.3mf> [seconds...]
import { loadPyodide } from "pyodide";
import { readFileSync, writeFileSync } from "node:fs";

const [src, ...budgets] = process.argv.slice(2);
const lap = (label, t0) => console.log(`${label}: ${((performance.now() - t0) / 1000).toFixed(2)} s`);

let t0 = performance.now();
const py = await loadPyodide();
await py.loadPackage(["numpy", "scipy", "shapely"], { messageCallback: () => {} });
py.unpackArchive(new Uint8Array(readFileSync("_site/plateful.whl")), "zip", { extractDir: "/plateful" });
py.runPython("import sys; sys.path.insert(0, '/plateful')");
py.runPython(readFileSync("plateful_web.py", "utf8"));
lap("pyodide + packages + plateful", t0);

py.FS.writeFile("/tmp/in.3mf", readFileSync(src));
t0 = performance.now();
let traced = "";
py.globals.set("on_traced", (done, total) => (traced = `${done} of ${total}`)); // as worker.js passes it
py.runPython("project = load_project('/tmp/in.3mf', progress=on_traced)");
console.log(`outlines traced: ${traced}`);
lap("load project", t0);
py.runPython("model_s = describe(project)['model_s']");
t0 = performance.now();
py.runPython("project = load_project('/tmp/in.3mf')"); // again, from the outlines the first load kept
lap("load again from kept outlines", t0);
console.log(py.runPython("d = describe(project); f\"{d['printer']}, {d['plate']}: {d['parts']} parts, {len(d['scene']['parts'])} outlines, model time {d['model_s']} s\""));
py.runPython("assert d['model_s'] == model_s, f\"model time {d['model_s']} s from kept outlines, {model_s} s traced\"");
for (const [algo, s] of [["greedy", 0], ...(budgets.length ? budgets : ["10"]).map((b) => ["auto", Number(b)])]) {
  t0 = performance.now();
  const summary = py.runPython(`r = pack(project, '/tmp/in.packed.3mf', '${algo}', ${s}); r['summary']`);
  lap(`pack ${algo} ${s} s -> ${summary}`, t0);
}
t0 = performance.now();
console.log(py.runPython("check(project, '/tmp/in.packed.3mf', r['after'])"));
lap("check", t0);
if (process.env.OUT) writeFileSync(process.env.OUT, py.FS.readFile("/tmp/in.packed.3mf"));
