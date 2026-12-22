import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { estimate, sampleFor, samples } from "./estimates.mjs";

test("each demo still matches the input sliced for its sample", async () => {
  for (const name of ["marble", "grid", "bento"]) {
    const data = readFileSync(new URL(`./demo/${name}/model.3mf`, import.meta.url));
    assert.equal(await sampleFor(data), samples[name], name);
    data[0] ^= 1;
    assert.equal(await sampleFor(data), null);
  }
});

const project = { plates: 5, model_s: 1000, scene: { before: { poses: [[0], [0], [2], [4]] } } };
const result = { plates: 2, after: { poses: [[0], [0], [1], [1]] } };

test("rough totals count occupied beds, excluding empty slots and duplicate starts", () => {
  assert.deepEqual(estimate(project, result, 300), { before: 1900, after: 1600, saved: 300, swaps: 1 });
  assert.equal(estimate(project, { after: { poses: [[0], [1], [1], [2]] } }, 300), null);
});

test("matched slice totals include changes in toolpath time", () => {
  const slice = { before: 1850, after: 1490 };
  assert.deepEqual(estimate(project, { ...result, slice }, 300), { ...slice, saved: 360, swaps: 1, sliced: true });
});

test("no savings claim for loose models, a printer switch or a changed print sequence", () => {
  assert.equal(estimate({ ...project, geometry: true }, result, 300), null);
  assert.equal(estimate(project, { ...result, printer: "Bambu Lab A1" }, 300), null);
  assert.equal(estimate(project, { ...result, byLayer: true }, 300), null);
});
