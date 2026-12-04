// Hologram AR - main app
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/addons/loaders/DRACOLoader.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import * as core from './core.js?v=16';
import { VERT, FRAG } from './shaders.js?v=16';

const THREE_VERSION = '0.170.0';
const IS_MOBILE = /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent);
const IMAGE_EXT = ['png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp'];
const MODEL_EXT = ['glb', 'gltf', 'obj'];

// ---------------------------------------------------------------- settings
const S = {
  count: IS_MOBILE ? 30000 : 50000,
  layout: 'grid',          // 'grid' = front projected grid (video look), 'surface' = 360
  order: 'random',
  view: { size: 1.6, height: 0.25 },
  ar: { size: 0.45, height: 0.08 },
  cam: { size: 0.8, height: 0.15 },
  camFov: 63,                // field of view of the phone camera (camera mode)
  dot: 0.0025,
  pixel: true,
  orig: 0.45,
  detail: 0.9,
  contrast: 1.6,
  shading: 0.8,
  glow: 0.95,
  white: 0.6,
  spin: 0.0,
  scatter: 0.25,
  stagger: 0.8,
  sweep: 0.5,
  turb: 0.0015,
  glitch: 0.025,
  glitchChance: 0.04,
  flicker: 0.3,
  scan: 0.2,
  morphTime: 2.2,
  hold: 3.0,
  tint: '#18c8ff',
  bloom: true,
  base: true,
  auto: false,
};
let camMode = false;           // phone camera + gyroscope mode (phones without ARCore)
const prof = () => (camMode ? S.cam : renderer.xr.isPresenting ? S.ar : S.view);

// ---------------------------------------------------------------- DOM
const $ = (id) => document.getElementById(id);
const canvas = $('c');
const ui = $('ui');
const chipsEl = $('chips');
const toastEl = $('toast');
const loadingEl = $('loading');
const fileInput = $('file');

let toastTimer = 0;
function toast(msg, ms = 4000) {
  toastEl.textContent = msg;
  toastEl.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toastEl.classList.remove('show'), ms);
}
function loading(msg) {
  if (msg) {
    loadingEl.querySelector('span').textContent = msg;
    loadingEl.hidden = false;
  } else loadingEl.hidden = true;
}
const nextFrame = () => new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)));

// ---------------------------------------------------------------- three setup
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.xr.enabled = true;

const BG = new THREE.Color(0x02060a);
const scene = new THREE.Scene();
scene.background = BG;

const camera = new THREE.PerspectiveCamera(45, window.innerWidth / window.innerHeight, 0.01, 100);
camera.position.set(0, 1.25, 3.6);
const controls = new OrbitControls(camera, canvas);
controls.target.set(0, 1.05, 0);
controls.enableDamping = true;
controls.minDistance = 0.4;
controls.maxDistance = 12;
controls.update();

const grid = new THREE.GridHelper(12, 48, 0x0d4a5c, 0x08252f);
grid.material.transparent = true;
grid.material.opacity = 0.5;
scene.add(grid);

const composer = new EffectComposer(renderer);
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(new THREE.Vector2(window.innerWidth, window.innerHeight), 0.75, 0.45, 0.2);
composer.addPass(bloom);
composer.addPass(new OutputPass());

// ---------------------------------------------------------------- hologram
function makeBase() {
  const g = new THREE.Group();
  const add = { transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide };
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.4, 0.43, 96),
    new THREE.MeshBasicMaterial({ color: 0x35e0ff, opacity: 0.9, ...add }));
  ring.rotation.x = -Math.PI / 2;
  g.add(ring);
  const cv = document.createElement('canvas');
  cv.width = cv.height = 128;
  const ctx = cv.getContext('2d');
  const grd = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
  grd.addColorStop(0, 'rgba(120,230,255,0.55)');
  grd.addColorStop(0.6, 'rgba(40,160,255,0.18)');
  grd.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = grd;
  ctx.fillRect(0, 0, 128, 128);
  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.SRGBColorSpace;
  const disc = new THREE.Mesh(new THREE.CircleGeometry(0.42, 64),
    new THREE.MeshBasicMaterial({ map: tex, ...add }));
  disc.rotation.x = -Math.PI / 2;
  disc.position.y = 0.002;
  g.add(disc);
  // faint light beam from the base up to the hologram
  const bc = document.createElement('canvas');
  bc.width = 4; bc.height = 128;
  const bx = bc.getContext('2d');
  const lg = bx.createLinearGradient(0, 128, 0, 0);
  lg.addColorStop(0, 'rgba(90,220,255,0.35)');
  lg.addColorStop(1, 'rgba(90,220,255,0)');
  bx.fillStyle = lg;
  bx.fillRect(0, 0, 4, 128);
  const btex = new THREE.CanvasTexture(bc);
  btex.colorSpace = THREE.SRGBColorSpace;
  const beamGeo = new THREE.CylinderGeometry(0.36, 0.42, 1, 48, 1, true);
  beamGeo.translate(0, 0.5, 0);
  const beam = new THREE.Mesh(beamGeo, new THREE.MeshBasicMaterial({ map: btex, ...add }));
  beam.name = 'beam';
  g.add(beam);
  return g;
}

class Hologram {
  constructor(count) {
    this.group = new THREE.Group();
    const u = (v) => ({ value: v });
    this.uniforms = {
      uTime: u(0), uProgress: u(1), uStagger: u(S.stagger), uSweep: u(S.sweep), uScatter: u(S.scatter),
      uSize: u(1), uHeight: u(0), uFloatAmt: u(0.02), uFloatSpeed: u(0.25), uSpin: u(0),
      uTurb: u(S.turb), uGlitch: u(S.glitch), uGlitchChance: u(S.glitchChance), uGlitchRate: u(10),
      uDot: u(S.dot), uViewportH: u(1000), uGlowScale: u(2.2),
      uTintA: u(new THREE.Color()), uTintB: u(new THREE.Color()),
      uOrig: u(S.orig), uDetail: u(S.detail), uContrast: u(S.contrast), uShading: u(S.shading),
      uFlicker: u(S.flicker), uGlow: u(S.glow), uWhite: u(S.white), uScan: u(S.scan), uScanDensity: u(90),
      uPixel: u(1), uHalo: u(0.25), uSRGB: u(0), uAlpha: u(0.35),
    };
    this.material = new THREE.RawShaderMaterial({
      glslVersion: THREE.GLSL3,
      vertexShader: VERT,
      fragmentShader: FRAG,
      uniforms: this.uniforms,
      transparent: true,
      depthWrite: false,
      blending: THREE.CustomBlending,
      blendEquation: THREE.AddEquation,
      blendSrc: THREE.OneFactor,
      blendDst: THREE.OneFactor,
      blendSrcAlpha: THREE.OneFactor,
      blendDstAlpha: THREE.OneFactor,
    });
    this.points = new THREE.Points(new THREE.BufferGeometry(), this.material);
    this.points.frustumCulled = false;
    this.group.add(this.points);
    this.base = makeBase();
    this.group.add(this.base);
    this.progress = 1;
    this.duration = 2;
    this.setCount(count);
  }

  setCount(n) {
    this.count = n;
    const g = new THREE.BufferGeometry();
    const attr = (size) => new THREE.BufferAttribute(new Float32Array(n * size), size);
    for (const name of ['position', 'aTo', 'dFrom', 'dTo', 'cFrom', 'cTo']) g.setAttribute(name, attr(3));
    const rnd = attr(1);
    const rng = core.mulberry32(99);
    for (let i = 0; i < n; i++) rnd.array[i] = rng();
    g.setAttribute('aRand', rnd);
    g.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 10);
    this.points.geometry.dispose();
    this.points.geometry = g;
  }

  _attrs() {
    const a = this.points.geometry.attributes;
    return [a.position, a.aTo, a.dFrom, a.dTo, a.cFrom, a.cTo];
  }

  show(block) {
    const [p, pt, d, dt, c, ct] = this._attrs();
    p.array.set(block.pos); pt.array.set(block.pos);
    d.array.set(block.data); dt.array.set(block.data);
    c.array.set(block.hue); ct.array.set(block.hue);
    for (const x of this._attrs()) x.needsUpdate = true;
    this.progress = 1;
  }

  morph(block, duration) {
    const [p, pt, d, dt, c, ct] = this._attrs();
    p.array.set(pt.array); d.array.set(dt.array); c.array.set(ct.array);   // from = current shape
    pt.array.set(block.pos); dt.array.set(block.data); ct.array.set(block.hue);
    for (const x of this._attrs()) x.needsUpdate = true;
    this.progress = 0;
    this.duration = Math.max(0.1, duration);
  }

  update(dt) {
    if (this.progress < 1) this.progress = Math.min(1, this.progress + dt / this.duration);
    this.uniforms.uProgress.value = this.progress;
  }
}

const holo = new Hologram(S.count);
scene.add(holo.group);

const reticle = new THREE.Mesh(
  new THREE.RingGeometry(0.07, 0.09, 40).rotateX(-Math.PI / 2),
  new THREE.MeshBasicMaterial({ color: 0x55eeff, transparent: true, opacity: 0.9 }));
reticle.matrixAutoUpdate = false;
reticle.visible = false;
scene.add(reticle);

function applySettings() {
  const U = holo.uniforms;
  const P = prof();
  U.uSize.value = P.size;
  U.uHeight.value = P.height;
  U.uDot.value = S.dot;
  U.uPixel.value = S.pixel ? 1 : 0;
  U.uOrig.value = S.orig;
  U.uDetail.value = S.detail;
  U.uContrast.value = S.contrast;
  U.uShading.value = S.shading;
  U.uGlow.value = S.glow;
  U.uWhite.value = S.white;
  U.uSpin.value = S.spin;
  U.uScatter.value = S.scatter;
  U.uStagger.value = S.stagger;
  U.uSweep.value = S.sweep;
  U.uTurb.value = S.turb;
  U.uGlitch.value = S.glitch;
  U.uGlitchChance.value = S.glitchChance;
  U.uFlicker.value = S.flicker;
  U.uScan.value = S.scan;
  U.uFloatAmt.value = ((renderer.xr.isPresenting || camMode) ? 0.004 : 0.025) * P.size;
  if (camMode && camera.fov !== S.camFov) { camera.fov = S.camFov; camera.updateProjectionMatrix(); }
  const tint = new THREE.Color(S.tint);
  U.uTintA.value.copy(tint);
  U.uTintB.value.copy(tint).lerp(new THREE.Color(1, 1, 1), 0.35);
  holo.base.visible = S.base;
  holo.base.scale.setScalar(P.size);
  const beam = holo.base.getObjectByName('beam');
  beam.visible = P.height > 0.01;
  beam.scale.set(1, Math.max(P.height / P.size, 0.001), 1);
  const ar = renderer.xr.isPresenting || camMode;
  const useBloom = S.bloom && !ar;
  U.uHalo.value = useBloom ? 0.08 : 0.15;
  U.uGlowScale.value = useBloom ? 1.5 : 1.8;
  if (!ar) controls.target.set(0, P.height + P.size * 0.5, 0);
}

// ---------------------------------------------------------------- shapes
const shapes = [];            // { name, source, seed, demo }
let blocks = [];              // [cloud, shape1, shape2, ...]
let current = 0;              // index into blocks
let lastMorph = 0;

function buildBlock(shape) {
  const rng = core.mulberry32(shape.seed);
  const src = shape.source;
  const smp = src.type === 'image'
    ? core.sampleImage(src.img, S.count, {})
    : core.sampleMesh(src.mesh, S.count, S.layout, rng);
  return core.finalize(smp, S.count, S.order, rng);
}

async function rebuildAll() {
  loading('Building dots…');
  await nextFrame();
  try {
    holo.setCount(S.count);
    blocks = [core.cloud(S.count, core.mulberry32(1))];
    for (const s of shapes) {
      try { blocks.push(buildBlock(s)); }
      catch (e) { console.error(e); blocks.push(core.cloud(S.count, core.mulberry32(s.seed))); }
    }
    if (current >= blocks.length) current = 0;
    holo.show(blocks[current]);
  } finally {
    loading(null);
  }
}

function goTo(i) {
  if (i < 0 || i >= blocks.length) return;
  if (i === current && holo.progress >= 1) return;
  holo.morph(blocks[i], S.morphTime);
  current = i;
  lastMorph = performance.now();
  renderChips();
}
function next() {
  if (!shapes.length) return toast('Add a model or image first (+ button)');
  goTo(current >= shapes.length ? 1 : current + 1);
}
function prev() {
  if (!shapes.length) return toast('Add a model or image first (+ button)');
  goTo(current <= 1 ? shapes.length : current - 1);
}

async function addShape(name, source, { demo = false, show = true } = {}) {
  if (!demo) {                       // first real upload: drop the demo shapes
    for (let i = shapes.length - 1; i >= 0; i--) {
      if (shapes[i].demo) {
        shapes.splice(i, 1);
        blocks.splice(i + 1, 1);
        if (current === i + 1) current = 0;
        else if (current > i + 1) current--;
      }
    }
  }
  const shape = { name, source, seed: (Math.random() * 1e9) | 0, demo };
  const block = buildBlock(shape);
  shapes.push(shape);
  blocks.push(block);
  renderChips();
  if (show) goTo(blocks.length - 1);
}

function removeShape(i) {                // i = block index (1..)
  shapes.splice(i - 1, 1);
  blocks.splice(i, 1);
  if (current === i) { current = -1; goTo(0); }
  else if (current > i) current--;
  renderChips();
}

function renderChips() {
  chipsEl.innerHTML = '';
  shapes.forEach((s, k) => {
    const i = k + 1;
    const b = document.createElement('button');
    b.className = 'chip' + (current === i ? ' active' : '');
    b.title = s.name;
    const label = document.createElement('span');
    label.textContent = `${i}. ${s.name}`;
    b.appendChild(label);
    const x = document.createElement('span');
    x.className = 'x';
    x.textContent = '×';
    x.title = 'Remove';
    x.addEventListener('click', (e) => { e.stopPropagation(); removeShape(i); });
    b.appendChild(x);
    b.addEventListener('click', () => goTo(i));
    chipsEl.appendChild(b);
  });
  $('empty').hidden = shapes.length > 0;
  if (typeof updateStartInfo === 'function') updateStartInfo();
}

// ---------------------------------------------------------------- loading files
const draco = new DRACOLoader();
draco.setDecoderPath(`https://cdn.jsdelivr.net/npm/three@${THREE_VERSION}/examples/jsm/libs/draco/gltf/`);

function textureData(tex, textures) {
  try {
    const img = tex && tex.image;
    if (!img || img.data) return -1;                   // DataTexture / compressed: skip
    const w0 = img.width || img.naturalWidth || 0;
    const h0 = img.height || img.naturalHeight || 0;
    if (!w0 || !h0) return -1;
    const s = Math.min(1, 512 / Math.max(w0, h0));
    const w = Math.max(1, Math.round(w0 * s));
    const h = Math.max(1, Math.round(h0 * s));
    const cv = document.createElement('canvas');
    cv.width = w; cv.height = h;
    const ctx = cv.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(img, 0, 0, w, h);
    const bytes = ctx.getImageData(0, 0, w, h).data;
    textures.push({ w, h, data: core.bytesToLinearRGB(bytes, w, h), flipY: !!tex.flipY });
    return textures.length - 1;
  } catch (e) {
    console.warn('Could not read texture', e);
    return -1;
  }
}

/** three.js object -> flat triangle data (world space) for the sampler */
function extractMesh(root) {
  root.updateMatrixWorld(true);
  const meshes = [];
  root.traverse((o) => {
    if (o.isMesh && o.geometry && o.geometry.attributes.position) meshes.push(o);
  });
  let T = 0;
  for (const o of meshes) {
    const g = o.geometry;
    T += Math.floor((g.index ? g.index.count : g.attributes.position.count) / 3);
  }
  if (!T) return null;
  const tris = new Float32Array(T * 9);
  const corner = new Float32Array(T * 9);
  const uvs = new Float32Array(T * 6);
  const texIds = new Int32Array(T).fill(-1);
  const textures = [];
  const texCache = new Map();
  const v = new THREE.Vector3();
  const white = new THREE.Color(1, 1, 1);
  let anyTex = false;
  let t = 0;
  for (const o of meshes) {
    const g = o.geometry;
    const pa = g.attributes.position, ua = g.attributes.uv, ca = g.attributes.color, idx = g.index;
    if (o.isSkinnedMesh && o.skeleton) o.skeleton.update();
    const nv = pa.count;
    const wp = new Float32Array(nv * 3);
    for (let i = 0; i < nv; i++) {
      if (o.getVertexPosition) o.getVertexPosition(i, v);
      else v.fromBufferAttribute(pa, i);
      v.applyMatrix4(o.matrixWorld);
      wp[i * 3] = v.x; wp[i * 3 + 1] = v.y; wp[i * 3 + 2] = v.z;
    }
    const mats = Array.isArray(o.material) ? o.material : [o.material];
    const n = idx ? idx.count : nv;
    const groups = g.groups && g.groups.length ? g.groups : [{ start: 0, count: n, materialIndex: 0 }];
    for (const grp of groups) {
      const mat = mats[grp.materialIndex || 0] || mats[0];
      const base = mat && mat.color ? mat.color : white;
      const useVC = !!(ca && mat && mat.vertexColors);
      let tid = -1;
      if (ua && mat && mat.map) {
        if (!texCache.has(mat.map)) texCache.set(mat.map, textureData(mat.map, textures));
        tid = texCache.get(mat.map);
        if (tid >= 0) anyTex = true;
      }
      const end = Math.min(grp.start + grp.count, n);
      for (let k = grp.start; k + 2 < end && t < T; k += 3) {
        for (let c = 0; c < 3; c++) {
          const vi = idx ? idx.getX(k + c) : k + c;
          const o9 = t * 9 + c * 3;
          tris[o9] = wp[vi * 3]; tris[o9 + 1] = wp[vi * 3 + 1]; tris[o9 + 2] = wp[vi * 3 + 2];
          let r = base.r, gg = base.g, b = base.b;
          if (useVC) { r *= ca.getX(vi); gg *= ca.getY(vi); b *= ca.getZ(vi); }
          corner[o9] = r; corner[o9 + 1] = gg; corner[o9 + 2] = b;
          if (ua) { uvs[t * 6 + c * 2] = ua.getX(vi); uvs[t * 6 + c * 2 + 1] = ua.getY(vi); }
        }
        texIds[t] = tid;
        t++;
      }
    }
  }
  if (!t) return null;
  return {
    tris: tris.slice(0, t * 9),
    corner: corner.slice(0, t * 9),
    uvs: anyTex ? uvs.slice(0, t * 6) : null,
    texIds: texIds.slice(0, t),
    textures,
  };
}

function disposeObject(root) {
  root.traverse((o) => {
    if (o.geometry) o.geometry.dispose();
    const mats = o.material ? (Array.isArray(o.material) ? o.material : [o.material]) : [];
    for (const m of mats) {
      for (const k of Object.keys(m)) {
        const val = m[k];
        if (val && val.isTexture) {
          if (val.image && typeof val.image.close === 'function') val.image.close();
          val.dispose();
        }
      }
      m.dispose();
    }
  });
}

async function loadModel(url, ext, fileMap) {
  const manager = new THREE.LoadingManager();
  if (fileMap) {
    manager.setURLModifier((u) => {
      const name = decodeURIComponent(u.split('/').pop().split('?')[0]);
      return fileMap.get(name) || u;
    });
  }
  let root;
  if (ext === 'obj') {
    root = await new OBJLoader(manager).loadAsync(url);
  } else {
    const loader = new GLTFLoader(manager);
    loader.setDRACOLoader(draco);
    loader.setMeshoptDecoder(MeshoptDecoder);
    const gltf = await loader.loadAsync(url);
    root = gltf.scene || gltf.scenes[0];
  }
  const mesh = extractMesh(root);
  disposeObject(root);
  if (!mesh) throw new Error('No mesh found in the file');
  return mesh;
}

async function loadImage(url) {
  const img = new Image();
  img.crossOrigin = 'anonymous';
  img.src = url;
  await img.decode();
  const s = Math.min(1, 1024 / Math.max(img.naturalWidth, img.naturalHeight));
  const w = Math.max(1, Math.round(img.naturalWidth * s));
  const h = Math.max(1, Math.round(img.naturalHeight * s));
  const cv = document.createElement('canvas');
  cv.width = w; cv.height = h;
  const ctx = cv.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(img, 0, 0, w, h);
  return { w, h, data: ctx.getImageData(0, 0, w, h).data };
}

const extOf = (name) => (name.split('?')[0].split('.').pop() || '').toLowerCase();
const baseName = (name) => decodeURIComponent(name.split('?')[0].split('/').pop()).replace(/\.[^.]+$/, '');

async function addFromURL(url, name, ext = extOf(url), fileMap = null) {
  loading(`Loading ${name}…`);
  await nextFrame();
  try {
    if (IMAGE_EXT.includes(ext)) {
      const img = await loadImage(url);
      loading(`Making dots: ${name}…`);
      await nextFrame();
      await addShape(name, { type: 'image', img });
    } else if (MODEL_EXT.includes(ext)) {
      const mesh = await loadModel(url, ext, fileMap);
      loading(`Making dots: ${name}…`);
      await nextFrame();
      await addShape(name, { type: 'mesh', mesh });
    } else {
      throw new Error(`Unsupported file type .${ext}`);
    }
  } finally {
    loading(null);
  }
}

async function handleFiles(list) {
  const files = [...list];
  if (!files.length) return;
  const fileMap = new Map(files.map((f) => [f.name, URL.createObjectURL(f)]));
  // with a .gltf, the other files (.bin, textures) are its resources, not shapes
  const hasGltf = files.some((f) => extOf(f.name) === 'gltf');
  const mains = files.filter((f) => MODEL_EXT.includes(extOf(f.name)) ||
    (!hasGltf && IMAGE_EXT.includes(extOf(f.name))));
  if (!mains.length) toast('Pick a .glb / .gltf / .obj model or a picture');
  for (const f of mains) {
    try {
      await addFromURL(fileMap.get(f.name), baseName(f.name), extOf(f.name), fileMap);
    } catch (e) {
      console.error(e);
      toast(`${f.name}: ${e.message || e}`);
    }
  }
  setTimeout(() => fileMap.forEach((u) => URL.revokeObjectURL(u)), 60000);
}

// ---------------------------------------------------------------- demo shapes
function demoMesh(geometry, colorA, colorB) {
  const pos = geometry.attributes.position;
  const col = new Float32Array(pos.count * 3);
  geometry.computeBoundingBox();
  const bb = geometry.boundingBox;
  const a = new THREE.Color(colorA), b = new THREE.Color(colorB), c = new THREE.Color();
  for (let i = 0; i < pos.count; i++) {
    const f = (pos.getY(i) - bb.min.y) / (bb.max.y - bb.min.y || 1);
    c.copy(a).lerp(b, f);
    col[i * 3] = c.r; col[i * 3 + 1] = c.g; col[i * 3 + 2] = c.b;
  }
  geometry.setAttribute('color', new THREE.BufferAttribute(col, 3));
  const m = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ vertexColors: true }));
  return extractMesh(m);
}

async function addDemos() {
  await addShape('Demo Knot', { type: 'mesh', mesh: demoMesh(new THREE.TorusKnotGeometry(1, 0.32, 260, 40), '#2244ff', '#ff44aa') }, { demo: true, show: false });
  await addShape('Demo Orb', { type: 'mesh', mesh: demoMesh(new THREE.IcosahedronGeometry(1, 6), '#ffaa22', '#22ffee') }, { demo: true, show: false });
  goTo(1);
}

async function preload() {
  const list = [];
  const q = new URLSearchParams(location.search).get('model');
  if (q) q.split(',').filter(Boolean).forEach((u) => list.push({ url: u, name: baseName(u) }));
  try {
    const r = await fetch('models/models.json', { cache: 'no-store' });
    if (r.ok) {
      const arr = await r.json();
      for (const m of arr) {
        if (typeof m === 'string') list.push({ url: `models/${m}`, name: baseName(m) });
        else if (m && m.url) list.push({ url: m.url, name: m.name || baseName(m.url) });
      }
    }
  } catch (e) { /* no models.json - fine */ }
  if (!list.length) return addDemos();
  for (const m of list) {
    try { await addFromURL(m.url, m.name); }
    catch (e) { console.error(e); toast(`${m.name}: ${e.message || e}`); }
  }
  if (!shapes.length) addDemos();
}

// ---------------------------------------------------------------- AR (WebXR)
// Flow: Start AR -> camera opens -> find the floor -> tap = place & LOCK.
// Once placed, the hologram is pinned to the real world (WebXR anchor when the
// phone supports it), so walking around / turning the phone does not move it.
// Taps on the camera view are ignored until you press "Move".
let hitSource = null;
let arState = 'off';          // 'off' | 'scan' | 'placed'
let anchor = null;
let placeRequested = false;
let placeToken = 0;
let yaw = 0;

async function arSupported() {
  // remembered: this phone said "AR supported" before but could not start it (no ARCore)
  try { if (localStorage.getItem('hg-noar') === '1') return false; } catch (e) { /* ignore */ }
  try { return !!navigator.xr && await navigator.xr.isSessionSupported('immersive-ar'); }
  catch (e) { return false; }
}

function arUnsupportedMessage() {
  toast(/iPhone|iPad|iPod/i.test(navigator.userAgent)
    ? 'iPhone Safari does not support WebXR AR yet. Use an Android phone with Chrome.'
    : 'AR needs Chrome on an Android phone with "Google Play Services for AR" installed.', 6000);
}

function setScanning() {
  if (anchor) { try { anchor.delete(); } catch (e) { /* ignore */ } }
  anchor = null;
  placeRequested = false;
  placeToken++;
  arState = 'scan';
  $('arHint').textContent = 'Move your phone slowly to find the floor, then tap to place the hologram';
  $('arHint').hidden = false;
  document.body.classList.remove('placed');
}

async function startAR() {
  if (renderer.xr.isPresenting) {
    renderer.xr.getSession().end();
    return;
  }
  if (!(await arSupported())) { arUnsupportedMessage(); return; }
  try {
    const session = await navigator.xr.requestSession('immersive-ar', {
      requiredFeatures: ['hit-test'],
      optionalFeatures: ['dom-overlay', 'local-floor', 'anchors'],
      domOverlay: { root: ui },
    });
    renderer.xr.setReferenceSpaceType('local');
    await renderer.xr.setSession(session);
    $('start').hidden = true;
    document.body.classList.add('ar');
    scene.background = null;
    renderer.setClearColor(0x000000, 0);
    grid.visible = false;
    controls.enabled = false;
    holo.group.visible = false;
    holo.group.position.set(0, 0, 0);
    setScanning();
    applySettings();
    syncSliders();
    const viewer = await session.requestReferenceSpace('viewer');
    hitSource = await session.requestHitTestSource({ space: viewer });
    session.addEventListener('select', () => { if (arState === 'scan' && reticle.visible) placeRequested = true; });
    session.addEventListener('end', endAR);
  } catch (e) {
    console.error(e);
    // Phones without ARCore often claim AR support and then fail here
    // ("The specified session configuration is not supported").
    // Remember it and switch to camera + gyroscope mode instead.
    try { localStorage.setItem('hg-noar', '1'); } catch (err) { /* ignore */ }
    $('startArBtn').textContent = '📷 Start camera';
    if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
      toast('ARCore is not available on this phone - using camera mode instead.', 4000);
      return startCameraMode();
    }
    toast('Could not start AR: ' + (e.message || e), 6000);
  }
}

/** called inside the XR animation frame, so the hit result is still valid */
function placeAt(hit, pose) {
  const p = pose.transform.position;
  holo.group.position.set(p.x, p.y, p.z);
  const cam = renderer.xr.getCamera();
  const cp = new THREE.Vector3().setFromMatrixPosition(cam.matrixWorld);
  yaw = Math.atan2(cp.x - p.x, cp.z - p.z);           // face the viewer
  holo.group.rotation.set(0, yaw, 0);
  holo.group.visible = true;
  reticle.visible = false;
  arState = 'placed';
  document.body.classList.add('placed');
  $('arHint').textContent = 'Placed & locked. 1 finger: move it. 2 fingers: pinch = size, twist = turn.';
  setTimeout(() => { if (arState === 'placed') $('arHint').hidden = true; }, 3500);
  const token = ++placeToken;
  if (typeof hit.createAnchor === 'function') {
    hit.createAnchor().then((a) => {
      if (token === placeToken && arState === 'placed') anchor = a;
      else a.delete();
    }).catch(() => { /* anchors not supported: the fixed world position is used */ });
  }
}

function moveHologram() { if (arState !== 'off') setScanning(); }
function turnHologram() {
  yaw += Math.PI / 6;
  holo.group.rotation.set(0, yaw, 0);
}
function scaleHologram(f) {
  const P = prof();
  P.size = Math.min(5, Math.max(0.05, P.size * f));
  applySettings();
  syncSliders();
}

function endAR() {
  hitSource = null;
  if (anchor) { try { anchor.delete(); } catch (e) { /* ignore */ } }
  anchor = null;
  arState = 'off';
  placeRequested = false;
  reticle.visible = false;
  document.body.classList.remove('ar', 'placed');
  scene.background = BG;
  renderer.setClearColor(BG, 1);
  grid.visible = true;
  controls.enabled = true;
  holo.group.position.set(0, 0, 0);
  holo.group.rotation.set(0, 0, 0);
  holo.group.visible = true;
  $('arHint').hidden = true;
  applySettings();
  syncSliders();
  onResize();
}

// ---------------------------------------------------------------- Camera mode (no ARCore needed)
// The phone camera is shown behind the 3D view and the gyroscope turns the 3D camera,
// so the hologram stays at the same spot in the room when you turn the phone.
// (Walking around is not tracked in this mode - that needs ARCore.)
const camVideo = $('camVideo');
const EYE = 1.35;                       // assumed phone height above the floor (m)
let camStream = null;
let camState = 'off';                   // 'off' | 'scan' | 'placed'
let orient = null;
let orientSeen = false;
const camTargetQ = new THREE.Quaternion();
const _zee = new THREE.Vector3(0, 0, 1);
const _euler = new THREE.Euler();
const _q0 = new THREE.Quaternion();
const _q1 = new THREE.Quaternion(-Math.sqrt(0.5), 0, 0, Math.sqrt(0.5));   // -90deg around X
const _fp = new THREE.Vector3();

let orientSensor = null;
let sensorQ = null;
const _qFix = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), -Math.PI / 2);   // Z-up -> Y-up

function startOrientationSensor() {
  if (!('RelativeOrientationSensor' in window)) return false;
  try {
    const sensor = new window.RelativeOrientationSensor({ frequency: 60, referenceFrame: 'screen' });
    sensor.addEventListener('reading', () => {
      if (sensor.quaternion) { sensorQ = sensor.quaternion; orientSeen = true; }
    });
    sensor.addEventListener('error', (ev) => {
      console.warn('Orientation sensor error, using deviceorientation', ev.error);
      sensorQ = null;
      orientSensor = null;
      window.addEventListener('deviceorientation', onDeviceOrientation);
    });
    sensor.start();
    orientSensor = sensor;
    return true;
  } catch (e) {
    console.warn('RelativeOrientationSensor not usable', e);
    return false;
  }
}

function onDeviceOrientation(e) {
  if (e.alpha == null && e.beta == null && e.gamma == null) return;
  orient = { a: e.alpha || 0, b: e.beta || 0, g: e.gamma || 0 };
  orientSeen = true;
}

function screenAngle() {
  const a = (screen.orientation && typeof screen.orientation.angle === 'number')
    ? screen.orientation.angle : (window.orientation || 0);
  return THREE.MathUtils.degToRad(a);
}

function orientationQuaternion(out) {
  const D = THREE.MathUtils.degToRad;
  _euler.set(D(orient.b), D(orient.a), -D(orient.g), 'YXZ');
  out.setFromEuler(_euler);
  out.multiply(_q1);                                          // camera looks out of the back
  out.multiply(_q0.setFromAxisAngle(_zee, -screenAngle()));   // portrait / landscape
  return out;
}

/** where the phone is pointing on the (assumed) floor, or 1.8 m ahead */
function camFloorPoint(out) {
  const fwd = new THREE.Vector3(0, 0, -1).applyQuaternion(camera.quaternion);
  const pos = camera.position;
  if (fwd.y < -0.08) {
    const t = -pos.y / fwd.y;
    if (t > 0.4 && t < 8) return out.copy(pos).addScaledVector(fwd, t);
  }
  const h = new THREE.Vector3(fwd.x, 0, fwd.z);
  if (h.lengthSq() < 1e-6) h.set(0, 0, -1);
  h.normalize();
  return out.set(pos.x + h.x * 1.8, 0, pos.z + h.z * 1.8);
}

function camScan() {
  camState = 'scan';
  document.body.classList.remove('placed');
  $('arHint').textContent = 'Point the phone at the floor where you want the hologram, then tap the screen';
  $('arHint').hidden = false;
}

function placeCam() {
  const p = camFloorPoint(_fp);
  holo.group.position.copy(p);
  yaw = Math.atan2(camera.position.x - p.x, camera.position.z - p.z);
  holo.group.rotation.set(0, yaw, 0);
  holo.group.visible = true;
  reticle.visible = false;
  camState = 'placed';
  document.body.classList.add('placed');
  $('arHint').textContent = 'Placed & locked. 1 finger: move it. 2 fingers: pinch = size, twist = turn.';
  setTimeout(() => { if (camState === 'placed') $('arHint').hidden = true; }, 3500);
}

async function startCameraMode() {
  try {
    // iPhone asks for motion-sensor permission (must happen right after the tap)
    if (typeof DeviceOrientationEvent !== 'undefined' &&
        typeof DeviceOrientationEvent.requestPermission === 'function') {
      try { await DeviceOrientationEvent.requestPermission(); } catch (e) { /* denied */ }
    }
    camStream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } },
      audio: false,
    });
  } catch (e) {
    console.error(e);
    const why = e && e.name === 'NotAllowedError'
      ? 'Camera permission is blocked. Chrome menu > Settings > Site settings > Camera > allow this site.'
      : 'Camera could not start: ' + (e.name || '') + ' ' + (e.message || e);
    toast(why, 10000);
    $('start').hidden = false;
    $('startInfo').textContent = why;
    return;
  }
  camVideo.srcObject = camStream;
  camVideo.hidden = false;
  try { await camVideo.play(); } catch (e) { /* autoplay with muted+playsinline normally works */ }
  if (!startOrientationSensor()) window.addEventListener('deviceorientation', onDeviceOrientation);
  camMode = true;
  sensorQ = null;
  orient = null;
  orientSeen = false;
  $('start').hidden = true;
  document.body.classList.add('ar', 'cam');
  scene.background = null;
  renderer.setClearColor(0x000000, 0);
  grid.visible = false;
  controls.enabled = false;
  camera.fov = S.camFov;
  camera.position.set(0, EYE, 0);
  camera.quaternion.identity();
  camera.updateProjectionMatrix();
  holo.group.visible = false;
  camScan();
  applySettings();
  syncSliders();
  setTimeout(() => {
    if (camMode && !orientSeen) toast('No motion sensor found: the hologram will stay in the middle of the screen.', 6000);
  }, 1500);
}

function stopCameraMode() {
  window.removeEventListener('deviceorientation', onDeviceOrientation);
  if (orientSensor) { try { orientSensor.stop(); } catch (e) { /* ignore */ } }
  orientSensor = null;
  sensorQ = null;
  if (camStream) camStream.getTracks().forEach((t) => t.stop());
  camStream = null;
  camVideo.srcObject = null;
  camVideo.hidden = true;
  camMode = false;
  camState = 'off';
  orient = null;
  reticle.visible = false;
  document.body.classList.remove('ar', 'cam', 'placed');
  scene.background = BG;
  renderer.setClearColor(BG, 1);
  grid.visible = true;
  controls.enabled = true;
  camera.fov = 45;
  camera.position.set(0, 1.25, 3.6);
  camera.updateProjectionMatrix();
  holo.group.position.set(0, 0, 0);
  holo.group.rotation.set(0, 0, 0);
  holo.group.visible = true;
  $('arHint').hidden = true;
  applySettings();
  controls.update();
  syncSliders();
  onResize();
}

// ---- touch gestures (camera mode and AR): pinch = bigger/smaller, two-finger twist or
//      one-finger drag = turn. Taps on the buttons are ignored here.
const touchPts = new Map();
let gesture = null;
let gestureMoved = false;
const onControls = (e) => !!(e.target && e.target.closest && e.target.closest('.panel, header, .start'));
const gestureActive = () => camMode || renderer.xr.isPresenting;
const ptsArr = () => [...touchPts.values()];
const dist2 = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
const ang2 = (a, b) => Math.atan2(b.y - a.y, b.x - a.x);
const _ray = new THREE.Raycaster();
const _ndc = new THREE.Vector2();
const _plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);

/** point on the floor (at the hologram's base height) under a finger, or null */
function floorUnderFinger(pt, out) {
  let cam = camera;
  if (renderer.xr.isPresenting) {
    const xc = renderer.xr.getCamera();
    cam = (xc.cameras && xc.cameras.length) ? xc.cameras[0] : xc;
  }
  _ndc.set((pt.x / window.innerWidth) * 2 - 1, -(pt.y / window.innerHeight) * 2 + 1);
  _ray.setFromCamera(_ndc, cam);
  _plane.constant = -holo.group.position.y;
  return _ray.ray.intersectPlane(_plane, out);
}

function beginGesture() {
  const pts = ptsArr();
  if (pts.length >= 2) {
    gesture = { type: 'pinch', d0: Math.max(dist2(pts[0], pts[1]), 1), a0: ang2(pts[0], pts[1]), size0: prof().size, yaw0: yaw };
  } else if (pts.length === 1) {
    const start = floorUnderFinger(pts[0], new THREE.Vector3());
    gesture = { type: 'drag', x0: pts[0].x, y0: pts[0].y,
      offset: start ? holo.group.position.clone().sub(start) : null };
  } else gesture = null;
}

window.addEventListener('pointerdown', (e) => {
  if (!gestureActive() || onControls(e)) return;
  if (touchPts.size === 0) gestureMoved = false;
  touchPts.set(e.pointerId, { x: e.clientX, y: e.clientY });
  beginGesture();
});
window.addEventListener('pointermove', (e) => {
  if (!touchPts.has(e.pointerId) || !gesture) return;
  touchPts.set(e.pointerId, { x: e.clientX, y: e.clientY });
  const pts = ptsArr();
  const placed = camMode ? camState === 'placed' : arState === 'placed';
  if (gesture.type === 'pinch' && pts.length >= 2) {
    gestureMoved = true;
    const P = prof();
    P.size = Math.min(5, Math.max(0.05, gesture.size0 * dist2(pts[0], pts[1]) / gesture.d0));
    if (placed) {
      yaw = gesture.yaw0 - (ang2(pts[0], pts[1]) - gesture.a0);
      holo.group.rotation.set(0, yaw, 0);
    }
    applySettings();
  } else if (gesture.type === 'drag' && pts.length === 1 && placed && gesture.offset) {
    // one finger: slide the hologram over the floor
    if (Math.hypot(pts[0].x - gesture.x0, pts[0].y - gesture.y0) > 10) gestureMoved = true;
    if (gestureMoved) {
      const p = floorUnderFinger(pts[0], new THREE.Vector3());
      if (p && p.distanceTo(camera.getWorldPosition(new THREE.Vector3())) < 12) {
        if (anchor) { try { anchor.delete(); } catch (err) { /* ignore */ } anchor = null; }
        holo.group.position.set(p.x + gesture.offset.x, holo.group.position.y, p.z + gesture.offset.z);
      }
    }
  }
});
const endPointer = (e) => {
  if (!touchPts.has(e.pointerId)) return;
  touchPts.delete(e.pointerId);
  beginGesture();
  if (touchPts.size === 0) syncSliders();
};
window.addEventListener('pointerup', endPointer);
window.addEventListener('pointercancel', endPointer);

window.addEventListener('click', (e) => {
  if (camMode && camState === 'scan' && !onControls(e) && !gestureMoved) placeCam();
});

/** best camera experience this phone can do: ARCore (WebXR) or camera + gyroscope */
async function startCamera() {
  if (renderer.xr.isPresenting) { renderer.xr.getSession().end(); return; }
  if (camMode) { stopCameraMode(); return; }
  if (await arSupported()) return startAR();
  if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) return startCameraMode();
  toast('This browser cannot open the camera. Open the link in Chrome on your phone.', 6000);
}

// ---------------------------------------------------------------- loop
const clock = new THREE.Clock();
let elapsed = 0;

renderer.setAnimationLoop((time, frame) => {
  const dt = Math.min(clock.getDelta(), 0.1);
  elapsed += dt;
  holo.update(dt);
  const U = holo.uniforms;
  U.uTime.value = elapsed;

  if (S.auto && shapes.length > 1 && holo.progress >= 1 &&
      performance.now() - lastMorph > (S.morphTime + S.hold) * 1000) next();

  if (renderer.xr.isPresenting) {
    const ref = renderer.xr.getReferenceSpace();
    if (frame && hitSource && arState === 'scan') {
      const results = frame.getHitTestResults(hitSource);
      const pose = results.length ? results[0].getPose(ref) : null;
      if (pose) {
        reticle.visible = true;
        reticle.matrix.fromArray(pose.transform.matrix);
        if (placeRequested) {
          placeRequested = false;
          placeAt(results[0], pose);
        }
      } else reticle.visible = false;
    }
    if (frame && anchor && arState === 'placed') {
      // follow the anchor: ARCore keeps correcting it so the hologram stays glued to the floor
      const tracked = !frame.trackedAnchors || frame.trackedAnchors.has(anchor);
      const ap = tracked ? frame.getPose(anchor.anchorSpace, ref) : null;
      if (ap) holo.group.position.set(ap.transform.position.x, ap.transform.position.y, ap.transform.position.z);
    }
    const session = renderer.xr.getSession();
    const layer = session && session.renderState.baseLayer;
    U.uViewportH.value = layer ? layer.framebufferHeight : canvas.height;
    U.uSRGB.value = 1;
    renderer.render(scene, camera);
  } else if (camMode) {
    if (sensorQ) {
      camTargetQ.fromArray(sensorQ).premultiply(_qFix);      // fused gyro: smooth, little lag
      camera.quaternion.slerp(camTargetQ, 0.85);
    } else if (orient) {
      orientationQuaternion(camTargetQ);
      camera.quaternion.slerp(camTargetQ, 0.5);
    }
    camera.updateMatrixWorld();
    if (camState === 'scan') {
      camFloorPoint(_fp);
      reticle.matrix.makeTranslation(_fp.x, 0.003, _fp.z);
      reticle.visible = true;
    }
    U.uViewportH.value = renderer.domElement.height;
    U.uSRGB.value = 1;
    renderer.render(scene, camera);
  } else {
    controls.update();
    U.uViewportH.value = renderer.domElement.height;
    if (S.bloom) {
      U.uSRGB.value = 0;
      composer.render(dt);
    } else {
      U.uSRGB.value = 1;
      renderer.render(scene, camera);
    }
  }
});

function onResize() {
  if (renderer.xr.isPresenting) return;
  const w = window.innerWidth, h = window.innerHeight;
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  renderer.setSize(w, h);
  composer.setPixelRatio(renderer.getPixelRatio());
  composer.setSize(w, h);
}
window.addEventListener('resize', onResize);

// ---------------------------------------------------------------- UI
const SLIDERS = [
  { key: 'size', label: 'Size (m)', min: 0.1, max: 4, step: 0.05, profile: true },
  { key: 'height', label: 'Height (m)', min: 0, max: 2, step: 0.01, profile: true },
  { key: 'orig', label: 'Original colors', min: 0, max: 1, step: 0.01 },
  { key: 'detail', label: 'Texture detail', min: 0, max: 1, step: 0.01 },
  { key: 'contrast', label: 'Detail contrast', min: 0.5, max: 3, step: 0.05 },
  { key: 'glow', label: 'Glow', min: 0.2, max: 4, step: 0.05 },
  { key: 'dot', label: 'Dot size', min: 0.0005, max: 0.015, step: 0.0001 },
  { key: 'count', label: 'Dots', min: 5000, max: 200000, step: 5000, rebuild: true },
  { key: 'morphTime', label: 'Morph time (s)', min: 0.3, max: 8, step: 0.1 },
  { key: 'scatter', label: 'Scatter', min: 0, max: 1.5, step: 0.01 },
  { key: 'spin', label: 'Spin', min: -1.5, max: 1.5, step: 0.05 },
  { key: 'glitch', label: 'Glitch', min: 0, max: 0.15, step: 0.005 },
  { key: 'flicker', label: 'Flicker', min: 0, max: 1, step: 0.01 },
  { key: 'hold', label: 'Auto: seconds per shape', min: 0.5, max: 15, step: 0.5 },
  { key: 'camFov', label: 'Camera FOV (if it slides when turning)', min: 35, max: 95, step: 1 },
];

function buildSettings() {
  const box = $('sliders');
  for (const d of SLIDERS) {
    const row = document.createElement('label');
    row.className = 'slider';
    const name = document.createElement('span');
    name.textContent = d.label;
    const val = document.createElement('output');
    const inp = document.createElement('input');
    inp.type = 'range';
    inp.min = d.min; inp.max = d.max; inp.step = d.step;
    const get = () => (d.profile ? prof()[d.key] : S[d.key]);
    const fmt = (x) => (d.step >= 1 ? String(Math.round(x)) : (+x).toFixed(d.step < 0.01 ? 4 : 2));
    const sync = () => { inp.value = get(); val.textContent = fmt(get()); };
    d.sync = sync;
    sync();
    inp.addEventListener('input', () => {
      const x = parseFloat(inp.value);
      if (d.profile) prof()[d.key] = x; else S[d.key] = x;
      val.textContent = fmt(x);
      if (!d.rebuild) applySettings();
    });
    if (d.rebuild) inp.addEventListener('change', () => rebuildAll());
    row.append(name, val, inp);
    box.appendChild(row);
  }
  $('tint').value = S.tint;
  $('tint').addEventListener('input', (e) => { S.tint = e.target.value; applySettings(); });
  const toggle = (id, key, after) => {
    const el = $(id);
    el.checked = S[key];
    el.addEventListener('change', () => { S[key] = el.checked; applySettings(); if (after) after(); });
  };
  toggle('pixel', 'pixel');
  toggle('bloom', 'bloom');
  toggle('baseToggle', 'base');
  const lay = $('layout');
  lay.value = S.layout;
  lay.addEventListener('change', () => { S.layout = lay.value; rebuildAll(); });
  const ord = $('order');
  ord.value = S.order;
  ord.addEventListener('change', () => { S.order = ord.value; rebuildAll(); });
}

function syncSliders() { for (const d of SLIDERS) if (d.sync) d.sync(); }

// keep taps on the controls from placing the hologram in AR
for (const el of document.querySelectorAll('.panel, header')) {
  el.addEventListener('beforexrselect', (e) => e.preventDefault());
}

$('addBtn').addEventListener('click', () => fileInput.click());
fileInput.addEventListener('change', async () => {
  await handleFiles(fileInput.files);
  fileInput.value = '';
});
$('nextBtn').addEventListener('click', next);
$('prevBtn').addEventListener('click', prev);
$('cloudBtn').addEventListener('click', () => goTo(0));
$('autoBtn').addEventListener('click', (e) => {
  S.auto = !S.auto;
  e.currentTarget.classList.toggle('on', S.auto);
  lastMorph = performance.now();
});
$('settingsBtn').addEventListener('click', () => { $('settings').hidden = !$('settings').hidden; syncSliders(); });
$('arBtn').addEventListener('click', () => startCamera());
$('moveBtn').addEventListener('click', () => (camMode ? camScan() : moveHologram()));
$('turnBtn').addEventListener('click', turnHologram);
$('biggerBtn').addEventListener('click', () => scaleHologram(1.15));
$('smallerBtn').addEventListener('click', () => scaleHologram(1 / 1.15));
$('exitArBtn').addEventListener('click', () => {
  if (renderer.xr.isPresenting) renderer.xr.getSession().end();
  else if (camMode) stopCameraMode();
});

// start screen: one tap opens the AR camera (browsers need a tap before using AR)
$('startArBtn').addEventListener('click', () => startCamera());
$('startAddBtn').addEventListener('click', () => fileInput.click());
$('startViewBtn').addEventListener('click', () => { $('start').hidden = true; });
$('startCamOnlyBtn').addEventListener('click', () => { if (!camMode) startCameraMode(); });
function updateStartInfo() {
  const real = shapes.filter((x) => !x.demo).length;
  $('startInfo').textContent = real
    ? `${real} model${real > 1 ? 's' : ''} ready - tap Start AR camera`
    : 'Add your own model / picture, or start AR with the demo shapes';
}

window.addEventListener('dragover', (e) => { e.preventDefault(); });
window.addEventListener('drop', (e) => { e.preventDefault(); handleFiles(e.dataTransfer.files); });
window.addEventListener('keydown', (e) => {
  if (e.target.tagName === 'INPUT') return;
  if (e.key === 'ArrowRight' || e.key === ' ') next();
  if (e.key === 'ArrowLeft') prev();
});

(async () => {
  const arOK = await arSupported();
  const camOK = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  if (arOK || (IS_MOBILE && camOK)) {
    $('arBtn').classList.add('ready');
    $('start').hidden = false;            // phone: show the "Start camera" screen
    if (arOK && camOK) $('startCamOnlyBtn').hidden = false;   // in case ARCore fails
    if (!arOK) {
      $('startArBtn').textContent = '📷 Start camera';
      $('startText').textContent = 'Opens your camera. Point at the floor and tap to place the hologram - ' +
        'it stays in place when you turn the phone.';
    }
  }
  buildSettings();
  applySettings();
  await rebuildAll();
  renderChips();
  await preload();
})();
