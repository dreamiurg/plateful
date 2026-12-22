// Run the site's Python side under Pyodide in Node, with timings: the same wheel and glue the page loads.
// Usage (from web/, after ./build.sh): npm i --no-save pyodide@314.0.8 && node node-check.mjs <project.3mf> [seconds...]
import { fingerprint, samples } from "./estimates.mjs";
import { loadPyodide } from "pyodide";
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";

const [src, ...budgets] = process.argv.slice(2);
const demo = src.replaceAll("\\", "/").match(/(?:^|\/)demo\/(marble|grid|bento)\/model\.3mf$/)?.[1];
const lap = (label, t0) => console.log(`${label}: ${((performance.now() - t0) / 1000).toFixed(2)} s`);

let t0 = performance.now();
const py = await loadPyodide();
await py.loadPackage(["numpy", "scipy", "shapely"], { messageCallback: () => {} });
py.unpackArchive(new Uint8Array(readFileSync("_site/plateful.whl")), "zip", { extractDir: "/plateful" });
py.runPython("import sys; sys.path.insert(0, '/plateful')");
py.runPython(readFileSync("_site/plateful_web.py", "utf8"));
lap("pyodide + packages + plateful", t0);

py.FS.writeFile("/tmp/in.3mf", readFileSync(src));
t0 = performance.now();
let traced = "";
const meshes = [];
py.globals.set("on_mesh", mesh => meshes.push(mesh.toJs()));
py.globals.set("on_traced", (done, total) => (traced = `${done} of ${total}`)); // as worker.js passes it
py.runPython("project = load_project('/tmp/in.3mf', progress=on_traced, on_mesh=on_mesh)");
console.log(`outlines traced: ${traced}`);
lap("load project", t0);
if (demo === "bento") {
  // Switching from project mode to models only must still draw all 13 outlines.
  py.runPython(`
paths = [path for path, _ in describe_models(load_models(['/tmp/in.3mf']))['scene']['parts']]
assert len(paths) == 13 and all(p.startswith("M") and "nan" not in p and "inf" not in p for p in paths)
`);
}
if (/fixtures\/(x1c|h2d)\.3mf$/.test(src)) {
  assert.equal(meshes.length, py.runPython("len(project.parts)"));
  for (const [vertices, indices] of meshes) {
    assert(vertices instanceof Float32Array && vertices.length % 3 === 0);
    assert(indices instanceof Uint32Array && indices.length > 0 && indices.length % 3 === 0);
    assert(indices.every(index => index < vertices.length / 3));
  }
  const [bar] = meshes[py.runPython("[p.name for p in project.parts].index('bar.stl')")];
  // The 60 × 8 × 4 mm fixture is centred on its XY footprint, with the base still at z = 0.
  for (const [i, range] of [[-30, 30], [-4, 4], [0, 4]].entries()) {
    const axis = bar.filter((_, j) => j % 3 === i);
    assert.deepEqual([Math.min(...axis), Math.max(...axis)], range);
  }
  // Exercise the worker's JS array, preview callback and positional arguments in models-only mode.
  const previews = [];
  const models = py.globals.get("load_models")(["/tmp/in.3mf"], py.globals.get("on_traced"), m => previews.push(m.toJs()));
  assert.equal(previews.length, meshes.length);
  const out = "/tmp/models.3mf";
  const packed = py.globals.get("pack_models")(models, out, "greedy", 0, 2, "custom", 160, 160, 180, "3mf", 2);
  const { ext, after } = packed.toJs({ dict_converter: Object.fromEntries });
  assert.equal(ext, "3mf");
  assert.equal(after.poses.length, meshes.length * 2);
  const reopened = py.globals.get("load_models")([out]);
  assert.equal(reopened.length, after.poses.length);
  for (const proxy of [reopened, packed, models]) proxy.destroy();
}
py.runPython("model_s = describe(project)['model_s']");
t0 = performance.now();
const firstLoad = meshes.length;
py.runPython("project = load_project('/tmp/in.3mf', on_mesh=on_mesh)"); // from the outlines the first load kept
assert.equal(meshes.length, firstLoad, "a warm reopen reuses the page's existing 3D scene");
lap("load again from kept outlines", t0);
console.log(py.runPython("d = describe(project); f\"{d['printer']}, {d['plate']}: {d['parts']} parts, {len(d['scene']['parts'])} outlines, model time {d['model_s']} s\""));
py.runPython("assert d['model_s'] == model_s, f\"model time {d['model_s']} s from kept outlines, {model_s} s traced\"");
for (const [algo, s] of [["greedy", 0], ...(budgets.length ? budgets : ["10"]).map((b) => ["auto", Number(b)])]) {
  t0 = performance.now();
  const summary = py.runPython(`r = pack(project, '/tmp/in.packed.3mf', '${algo}', ${s}); r['summary']`);
  if (demo) {
    // A timed search may stop at the first layout. Check the bounds and the example's prep estimate.
    const [parts, before, packed, first, minutes] = { marble: [42, 6, 2, 2, 25], grid: [30, 6, 4, 5, 15], bento: [13, 4, 3, 4, 7] }[demo];
    assert.equal(meshes.length, parts);
    assert.equal(py.runPython("d['plates']"), before);
    const prep = py.runPython("next(p['prepare_s'] for p in printers() if p['name'] == d['printer'])");
    assert.equal(Math.round((before - packed) * prep / 60), minutes);
    assert.ok(py.runPython("r['plates']") <= first);
    if (algo === "auto" && s === 10) {
      const hash = await fingerprint(py.FS.readFile("/tmp/in.packed.3mf"));
      const expected = { marble: 66453, grid: 14641, bento: 73860 }[demo];
      assert.equal(samples[demo].outputs[hash], expected, `Quick must reproduce the sliced ${demo} layout`);
      assert.equal(py.runPython("r['plates']"), packed);
    }
  }
  lap(`pack ${algo} ${s} s -> ${summary}`, t0);
}
t0 = performance.now();
console.log(py.runPython("check(project, '/tmp/in.packed.3mf', r['after'])"));
lap("check", t0);
if (process.env.OUT) writeFileSync(process.env.OUT, py.FS.readFile("/tmp/in.packed.3mf"));
