// Hologram AR - core dot sampling (no three.js dependency, runs in browser and Node)
// Coordinates: Y up, model faces +Z, base on y = 0, centred on x/z, largest side = 1.

export const LIGHT = (() => {
  const v = [-0.45, 0.55, 0.7];
  const l = Math.hypot(...v);
  return v.map((x) => x / l);
})();

export function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const SRGB_LUT = new Float32Array(256);
for (let i = 0; i < 256; i++) {
  const c = i / 255;
  SRGB_LUT[i] = c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
}
export function srgbByteToLinear(b) {
  return SRGB_LUT[b];
}

/** RGBA bytes (canvas ImageData) -> linear float RGB */
export function bytesToLinearRGB(bytes, w, h) {
  const out = new Float32Array(w * h * 3);
  for (let i = 0, j = 0; i < w * h; i++, j += 4) {
    out[i * 3] = SRGB_LUT[bytes[j]];
    out[i * 3 + 1] = SRGB_LUT[bytes[j + 1]];
    out[i * 3 + 2] = SRGB_LUT[bytes[j + 2]];
  }
  return out;
}

/** Normalize triangles in place: base on y=0, centred, largest side = 1 */
export function normalizeTris(tris) {
  const mn = [Infinity, Infinity, Infinity];
  const mx = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < tris.length; i += 3) {
    for (let k = 0; k < 3; k++) {
      const v = tris[i + k];
      if (v < mn[k]) mn[k] = v;
      if (v > mx[k]) mx[k] = v;
    }
  }
  const size = Math.max(mx[0] - mn[0], mx[1] - mn[1], mx[2] - mn[2], 1e-9);
  const s = 1 / size;
  const ox = (mn[0] + mx[0]) / 2;
  const oy = mn[1];
  const oz = (mn[2] + mx[2]) / 2;
  for (let i = 0; i < tris.length; i += 3) {
    tris[i] = (tris[i] - ox) * s;
    tris[i + 1] = (tris[i + 1] - oy) * s;
    tris[i + 2] = (tris[i + 2] - oz) * s;
  }
  return tris;
}

function triNormal(t, i, out) {
  const o = i * 9;
  const ax = t[o + 3] - t[o], ay = t[o + 4] - t[o + 1], az = t[o + 5] - t[o + 2];
  const bx = t[o + 6] - t[o], by = t[o + 7] - t[o + 1], bz = t[o + 8] - t[o + 2];
  const nx = ay * bz - az * by, ny = az * bx - ax * bz, nz = ax * by - ay * bx;
  const l = Math.hypot(nx, ny, nz);
  out[0] = l > 0 ? nx / l : 0;
  out[1] = l > 0 ? ny / l : 0;
  out[2] = l > 0 ? nz / l : 1;
  return l * 0.5;
}

/** Area-weighted random points on the surface */
export function sampleSurface(mesh, count, rng) {
  const t = mesh.tris;
  const T = t.length / 9;
  const cdf = new Float64Array(T);
  const n = [0, 0, 0];
  let total = 0;
  for (let i = 0; i < T; i++) {
    total += triNormal(t, i, n);
    cdf[i] = total;
  }
  if (!(total > 0)) throw new Error('Model has no surface area');
  const pos = new Float32Array(count * 3);
  const nrm = new Float32Array(count * 3);
  const tri = new Int32Array(count);
  const bary = new Float32Array(count * 3);
  for (let s = 0; s < count; s++) {
    const r = rng() * total;
    let lo = 0, hi = T - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (cdf[mid] < r) lo = mid + 1;
      else hi = mid;
    }
    const i = lo;
    const r1 = Math.sqrt(rng()), r2 = rng();
    const b0 = 1 - r1, b1 = r1 * (1 - r2), b2 = r1 * r2;
    const o = i * 9;
    for (let k = 0; k < 3; k++) {
      pos[s * 3 + k] = b0 * t[o + k] + b1 * t[o + 3 + k] + b2 * t[o + 6 + k];
    }
    triNormal(t, i, n);
    nrm[s * 3] = n[0]; nrm[s * 3 + 1] = n[1]; nrm[s * 3 + 2] = n[2];
    tri[s] = i;
    bary[s * 3] = b0; bary[s * 3 + 1] = b1; bary[s * 3 + 2] = b2;
  }
  return { pos, nrm, tri, bary, count };
}

/**
 * "Projected grid" look (like the reference video): sample the surface densely,
 * then keep only the front-most point in every cell of a regular X/Y grid
 * seen from the front (+Z). Cell size is searched so ~count cells are filled.
 */
export function sampleFrontGrid(mesh, count, rng) {
  const dense = sampleSurface(mesh, Math.min(count * 12, 2_400_000), rng);
  const P = dense.pos;
  const K = dense.count;
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (let i = 0; i < K; i++) {
    const x = P[i * 3], y = P[i * 3 + 1];
    if (x < x0) x0 = x; if (x > x1) x1 = x;
    if (y < y0) y0 = y; if (y > y1) y1 = y;
  }
  const W = Math.max(x1 - x0, 1e-6), H = Math.max(y1 - y0, 1e-6);

  const fill = (cell, keep) => {
    const gx = Math.max(1, Math.ceil(W / cell) + 1);
    const gy = Math.max(1, Math.ceil(H / cell) + 1);
    const depth = new Float32Array(gx * gy).fill(-Infinity);
    const best = keep ? new Int32Array(gx * gy).fill(-1) : null;
    let filled = 0;
    for (let i = 0; i < K; i++) {
      const cx = Math.floor((P[i * 3] - x0) / cell);
      const cy = Math.floor((P[i * 3 + 1] - y0) / cell);
      const c = cx + cy * gx;
      const z = P[i * 3 + 2];
      if (depth[c] === -Infinity) filled++;
      if (z > depth[c]) {
        depth[c] = z;
        if (best) best[c] = i;
      }
    }
    return { filled, gx, gy, best };
  };

  // binary search the cell size (filled cells shrink as cells grow)
  let lo = Math.sqrt((W * H) / count) * 0.2;
  let hi = Math.sqrt((W * H) / count) * 4;
  for (let it = 0; it < 18; it++) {
    const mid = Math.sqrt(lo * hi);
    if (fill(mid, false).filled > count) lo = mid;
    else hi = mid;
  }
  const cell = hi;
  const { gx, gy, best } = fill(cell, true);
  const idx = [];
  for (let c = 0; c < gx * gy; c++) if (best[c] >= 0) idx.push(c);
  const M = idx.length;
  const pos = new Float32Array(M * 3);
  const nrm = new Float32Array(M * 3);
  const tri = new Int32Array(M);
  const bary = new Float32Array(M * 3);
  for (let m = 0; m < M; m++) {
    const c = idx[m];
    const i = best[c];
    const cx = c % gx, cy = Math.floor(c / gx);
    pos[m * 3] = x0 + (cx + 0.5) * cell;
    pos[m * 3 + 1] = y0 + (cy + 0.5) * cell;
    pos[m * 3 + 2] = P[i * 3 + 2];
    let nx = dense.nrm[i * 3], ny = dense.nrm[i * 3 + 1], nz = dense.nrm[i * 3 + 2];
    if (nz < 0) { nx = -nx; ny = -ny; nz = -nz; }        // face the viewer
    nrm[m * 3] = nx; nrm[m * 3 + 1] = ny; nrm[m * 3 + 2] = nz;
    tri[m] = dense.tri[i];
    bary[m * 3] = dense.bary[i * 3];
    bary[m * 3 + 1] = dense.bary[i * 3 + 1];
    bary[m * 3 + 2] = dense.bary[i * 3 + 2];
  }
  return { pos, nrm, tri, bary, count: M };
}

function shadeFromNormals(nrm, count) {
  const out = new Float32Array(count);
  for (let i = 0; i < count; i++) {
    const d = nrm[i * 3] * LIGHT[0] + nrm[i * 3 + 1] * LIGHT[1] + nrm[i * 3 + 2] * LIGHT[2];
    const h = Math.min(1, Math.max(0, 0.5 + 0.5 * d));
    out[i] = 0.06 + 0.94 * h * h;
  }
  return out;
}

const frac = (x) => x - Math.floor(x);

/** Linear RGB at each sample: corner colours x texture */
function colorsAt(mesh, s) {
  const out = new Float32Array(s.count * 3);
  const cc = mesh.corner, uvs = mesh.uvs, ids = mesh.texIds, texs = mesh.textures || [];
  for (let m = 0; m < s.count; m++) {
    const t = s.tri[m];
    const b0 = s.bary[m * 3], b1 = s.bary[m * 3 + 1], b2 = s.bary[m * 3 + 2];
    let r = 1, g = 1, b = 1;
    if (cc) {
      const o = t * 9;
      r = b0 * cc[o] + b1 * cc[o + 3] + b2 * cc[o + 6];
      g = b0 * cc[o + 1] + b1 * cc[o + 4] + b2 * cc[o + 7];
      b = b0 * cc[o + 2] + b1 * cc[o + 5] + b2 * cc[o + 8];
    }
    const id = ids ? ids[t] : -1;
    if (id >= 0 && uvs && texs[id]) {
      const tex = texs[id];
      const o = t * 6;
      const u = b0 * uvs[o] + b1 * uvs[o + 2] + b2 * uvs[o + 4];
      const v = b0 * uvs[o + 1] + b1 * uvs[o + 3] + b2 * uvs[o + 5];
      const px = Math.min(tex.w - 1, Math.floor(frac(u) * tex.w));
      const fv = frac(v);
      const py = Math.min(tex.h - 1, Math.floor((tex.flipY ? 1 - fv : fv) * tex.h));
      const k = (py * tex.w + px) * 3;
      r *= tex.data[k]; g *= tex.data[k + 1]; b *= tex.data[k + 2];
    }
    out[m * 3] = r; out[m * 3 + 1] = g; out[m * 3 + 2] = b;
  }
  return out;
}

/**
 * mesh = { tris: Float32Array(T*9), corner: Float32Array(T*9) linear rgb | null,
 *          uvs: Float32Array(T*6) | null, texIds: Int32Array(T) | null,
 *          textures: [{w, h, data: Float32Array(w*h*3) linear, flipY}] }
 * mode = 'grid' (front projected grid) | 'surface' (360 degrees)
 */
export function sampleMesh(mesh, count, mode, rng) {
  normalizeTris(mesh.tris);
  const s = mode === 'surface' ? sampleSurface(mesh, count, rng) : sampleFrontGrid(mesh, count, rng);
  return { pos: s.pos, shade: shadeFromNormals(s.nrm, s.count), rgb: colorsAt(mesh, s), count: s.count };
}

/**
 * img = { w, h, data: RGBA bytes (row 0 = top) }
 * Dots on a regular grid -> crisp "pixel" hologram of the picture.
 */
export function sampleImage(img, count, { threshold = 0.05, invert = false, relief = 0.04 } = {}) {
  const { w, h, data } = img;
  let hasAlpha = false;
  for (let i = 3; i < data.length; i += 4) if (data[i] < 250) { hasAlpha = true; break; }
  const lumAt = (i) => {
    const l = (0.2126 * data[i] + 0.7152 * data[i + 1] + 0.0722 * data[i + 2]) / 255;
    return invert ? 1 - l : l;
  };
  const visible = (i) => (hasAlpha ? data[i + 3] > 127 : true) && lumAt(i) > threshold;
  let vis = 0;
  const stride = Math.max(1, Math.floor(Math.sqrt((w * h) / 40000)));
  let tot = 0;
  for (let y = 0; y < h; y += stride) for (let x = 0; x < w; x += stride) {
    tot++;
    if (visible((y * w + x) * 4)) vis++;
  }
  const cov = vis / Math.max(tot, 1);
  if (cov <= 0) throw new Error('Image has no visible pixels (try Invert or a lower threshold)');
  const aspect = w / h;
  const gy = Math.max(2, Math.round(Math.sqrt(count / (cov * aspect))));
  const gx = Math.max(2, Math.round(gy * aspect));
  const pts = [], rgb = [], lums = [];
  for (let j = 0; j < gy; j++) {
    const row = Math.min(h - 1, Math.floor(((j + 0.5) / gy) * h));
    for (let i = 0; i < gx; i++) {
      const col = Math.min(w - 1, Math.floor(((i + 0.5) / gx) * w));
      const k = (row * w + col) * 4;
      if (!visible(k)) continue;
      const l = lumAt(k);
      pts.push((i + 0.5) / gx * aspect, 1 - (j + 0.5) / gy, relief * l);
      let r = data[k], g = data[k + 1], b = data[k + 2];
      if (invert) { r = 255 - r; g = 255 - g; b = 255 - b; }
      rgb.push(SRGB_LUT[r], SRGB_LUT[g], SRGB_LUT[b]);
      lums.push(l);
    }
  }
  const M = lums.length;
  if (!M) throw new Error('Image has no visible pixels');
  const pos = new Float32Array(pts);
  // crop to content: centred, on y = 0, largest side = 1
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (let m = 0; m < M; m++) {
    const x = pos[m * 3], y = pos[m * 3 + 1];
    if (x < x0) x0 = x; if (x > x1) x1 = x;
    if (y < y0) y0 = y; if (y > y1) y1 = y;
  }
  const ext = Math.max(x1 - x0, y1 - y0, 1e-6);
  for (let m = 0; m < M; m++) {
    pos[m * 3] = (pos[m * 3] - (x0 + x1) / 2) / ext;
    pos[m * 3 + 1] = (pos[m * 3 + 1] - y0) / ext;
  }
  return { pos, shade: new Float32Array(M).fill(1), rgb: new Float32Array(rgb), count: M };
}

/**
 * Pick exactly `count` dots and build GPU data:
 *   pos  = xyz
 *   data = (light shade, texture brightness, dot size)
 *   hue  = texture colour with brightest channel = 1 (brightness lives in data.y)
 */
export function finalize(sample, count, order, rng) {
  const M = sample.count;
  if (!M) throw new Error('No dots');
  const lum = new Float32Array(M);
  for (let m = 0; m < M; m++) {
    const l = 0.2126 * sample.rgb[m * 3] + 0.7152 * sample.rgb[m * 3 + 1] + 0.0722 * sample.rgb[m * 3 + 2];
    lum[m] = Math.pow(Math.max(l, 0), 1 / 2.2);
  }
  const sorted = Float32Array.from(lum).sort();
  const ref = Math.max(sorted[Math.min(M - 1, Math.floor(M * 0.98))], 1e-4);

  // choose indices
  let idx;
  if (M >= count) {
    idx = new Int32Array(M);
    for (let i = 0; i < M; i++) idx[i] = i;
    for (let i = 0; i < count; i++) {            // partial Fisher-Yates
      const j = i + Math.floor(rng() * (M - i));
      const t = idx[i]; idx[i] = idx[j]; idx[j] = t;
    }
    idx = idx.slice(0, count);
  } else {
    idx = new Int32Array(count);
    for (let i = 0; i < count; i++) idx[i] = i < M ? i : Math.floor(rng() * M);
  }
  if (order === 'height') {
    const arr = Array.from(idx);
    arr.sort((a, b) => sample.pos[a * 3 + 1] - sample.pos[b * 3 + 1] || sample.pos[a * 3] - sample.pos[b * 3]);
    idx = Int32Array.from(arr);
  } else {
    for (let i = count - 1; i > 0; i--) {
      const j = Math.floor(rng() * (i + 1));
      const t = idx[i]; idx[i] = idx[j]; idx[j] = t;
    }
  }

  const pos = new Float32Array(count * 3);
  const data = new Float32Array(count * 3);
  const hue = new Float32Array(count * 3);
  for (let n = 0; n < count; n++) {
    const m = idx[n];
    pos[n * 3] = sample.pos[m * 3];
    pos[n * 3 + 1] = sample.pos[m * 3 + 1];
    pos[n * 3 + 2] = sample.pos[m * 3 + 2];
    data[n * 3] = sample.shade[m];
    data[n * 3 + 1] = 0.1 + 0.9 * Math.min(1, lum[m] / ref);
    data[n * 3 + 2] = 1;
    const r = sample.rgb[m * 3], g = sample.rgb[m * 3 + 1], b = sample.rgb[m * 3 + 2];
    const mx = Math.max(r, g, b, 1e-6);
    const lin = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    const w = Math.min(1, Math.max(0, lin / 0.02));       // near-black -> neutral
    hue[n * 3] = (r / mx) * w + (1 - w);
    hue[n * 3 + 1] = (g / mx) * w + (1 - w);
    hue[n * 3 + 2] = (b / mx) * w + (1 - w);
  }
  return { pos, data, hue };
}

/** Floating cloud of dots (start / dissolve state) */
export function cloud(count, rng) {
  const pos = new Float32Array(count * 3);
  const data = new Float32Array(count * 3);
  const hue = new Float32Array(count * 3);
  for (let n = 0; n < count; n++) {
    const r = 0.6 * Math.sqrt(rng());
    const th = rng() * Math.PI * 2;
    pos[n * 3] = r * Math.cos(th);
    pos[n * 3 + 1] = -0.1 + rng() * 1.25;
    pos[n * 3 + 2] = r * Math.sin(th);
    data[n * 3] = 0.5; data[n * 3 + 1] = 0.6; data[n * 3 + 2] = 0.55;
    hue[n * 3] = 0.35; hue[n * 3 + 1] = 0.85; hue[n * 3 + 2] = 1.0;
  }
  return { pos, data, hue };
}
