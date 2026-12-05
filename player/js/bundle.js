// Bundle fetch helpers and binary decoders (mirror of analysis/bundle_format.py, spec 0.3.0).
// Pure: no DOM access at import time.

export async function fetchJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`GET ${url}: ${r.status}`);
  return r.json();
}

export async function fetchBuffer(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`GET ${url}: ${r.status}`);
  return r.arrayBuffer();
}

// brain.bin: int8, (n_frames, n_parcels), frame-major. `desc` is meta.brain.
export function decodeBrain(buffer, desc) {
  const nFrames = desc.n_frames;
  const nParcels = desc.n_parcels;
  const missing = desc.missing;
  const scale = desc.scale;
  if (buffer.byteLength !== nFrames * nParcels) {
    throw new Error(`brain.bin: ${buffer.byteLength} bytes, expected ${nFrames * nParcels}`);
  }
  const all = new Int8Array(buffer);
  return {
    nFrames,
    nParcels,
    scale,
    missing,
    start_s: desc.start_s,
    dt_s: desc.dt_s,
    // quantized frame, a view on the buffer (no copy)
    frame(i) {
      return all.subarray(i * nParcels, (i + 1) * nParcels);
    },
    // z value, NaN when missing
    value(i, p) {
      const q = all[i * nParcels + p];
      return q === missing ? NaN : q * scale;
    },
  };
}

// int16 planar signal block (physio.bin, gaze.bin, gaze_model.bin). `desc` is the descriptor.
// Returns {n_samples, start_s, rate_hz, channels: {name: Float32Array}, info: {name: descriptor entry}, names}
export function decodeSignalBlock(buffer, desc) {
  const n = desc.n_samples;
  const nc = desc.channels.length;
  if (buffer.byteLength !== n * nc * 2) {
    throw new Error(`signal block: ${buffer.byteLength} bytes, expected ${n * nc * 2}`);
  }
  // copy into an aligned Int16Array (little-endian host assumed, as for every browser target)
  const q = new Int16Array(buffer.slice(0));
  const channels = {};
  const info = {};
  desc.channels.forEach((ch, c) => {
    const out = new Float32Array(n);
    const base = c * n;
    for (let i = 0; i < n; i++) {
      const v = q[base + i];
      out[i] = v === desc.missing ? NaN : v * ch.scale + ch.offset;
    }
    channels[ch.name] = out;
    info[ch.name] = ch;
  });
  return {
    n_samples: n,
    start_s: desc.start_s,
    rate_hz: desc.rate_hz,
    names: desc.channels.map((c) => c.name),
    channels,
    info,
    // extra descriptor keys (kind, model, label for gaze_model)
    desc,
  };
}
