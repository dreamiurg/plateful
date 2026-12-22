// Bambu Studio's total estimated seconds, summed across the plates of a single browser run.
// Bind both sides to the files we sliced. Different placements on the same beds can take different times.
export const samples = {
  marble: {
    bytes: 6016345,
    input: "301ffd43b56b0903ed7432b0d7940b1da3ace69ba29278e34d782f239254c34f",
    before: 70804,
    outputs: { "47066e246da57eccc1930da0101e611594a149330cec565735b9348da333a9e8": 66453 },
  },
  grid: {
    bytes: 847617,
    input: "9c40d0c7ccecabc553b3548ba9f97c1c225406d6854f8462405238aaceb0b0ac",
    before: 15585,
    outputs: { "24c6ba1d56f1295d965c0e0226d7209f85cfd7b9eedc6ddaad7ae8ee9e9c7436": 14641 },
  },
  bento: {
    bytes: 622886,
    input: "25a9e3c8ad469d184de5d5ed77bf9562f1eba23d6b722a0bd1898ab49e73cdc4",
    before: 76001,
    outputs: {
      "2c00e70f5268243002b425987fdae7c0a6859dc06db949814208cc729577d302": 73860,
      "8f4f4f9c7664ed37f9e5df180cfe1c62ce9dfc2436eee479216f53cc157a9fdf": 75586,
    },
  },
};

// Avoid hashing arbitrary large uploads. Only an exact match can use the slicer's timings.
export async function sampleFor(bytes) {
  const candidates = Object.values(samples).filter(s => s.bytes === bytes.byteLength);
  if (!candidates.length || !globalThis.crypto?.subtle) return null;
  const hash = await fingerprint(bytes).catch(() => null);
  return candidates.find(s => s.input === hash) ?? null;
}

export async function fingerprint(bytes) {
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(hash), x => x.toString(16).padStart(2, "0")).join("");
}

export function duration(seconds) {
  const minutes = Math.round(seconds / 60);
  if (!minutes) return "<1 min";
  if (minutes < 60) return minutes + " min";
  return Math.floor(minutes / 60) + "h" + (minutes % 60 ? " " + (minutes % 60) + "m" : "");
}

export function clock(seconds) {
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
    .map(x => String(x).padStart(2, "0")).join(":");
}

export function estimate(project, result, prep) {
  if (project.geometry || result.printer || result.byLayer) return null;
  const starts = layout => new Set(layout.poses.map(p => p[0])).size;
  const from = starts(project.scene.before), to = starts(result.after);
  if (from <= to || !to) return null;
  const swaps = from - to;
  if (result.slice) return { ...result.slice, saved: result.slice.before - result.slice.after, swaps, sliced: true };
  if (!prep) return null;
  const model = project.model_s;
  return { saved: swaps * prep, swaps, before: model && model + from * prep, after: model && model + to * prep };
}
