/* AFV hero: a brick house rises course by course on a real street, gives way to a brick tower, then the camera cranes
   out over a UK estate (curved roads, cul-de-sacs, semis and terraces, a station quarter) at golden hour. Procedural PBR (canvas textures + normal maps, sky-built PMREM env),
   instanced meshes, rendered on demand. three.js r160 (cdnjs). */
import * as THREE from 'https://cdnjs.cloudflare.com/ajax/libs/three.js/0.160.0/three.module.min.js';

const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const smooth = (a, b, v) => { const t = clamp((v - a) / (b - a)); return t * t * (3 - 2 * t); };
const lerp = (a, b, t) => a + (b - a) * t;
function rng(seed) { return () => { seed |= 0; seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
const R0 = rng(7);
const f4 = (n) => n.toFixed(4);

// ---------- procedural textures
function cnv(w, h) { const c = document.createElement('canvas'); c.width = w; c.height = h; return [c, c.getContext('2d')]; }
function toTex(c, srgb = true) { const t = new THREE.CanvasTexture(c); if (srgb) t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = 8; return t; }
function pixTex(w, h, fn) { // fn(x, y) -> [r, g, b, height]
  const [c, g] = cnv(w, h), im = g.createImageData(w, h), hg = new Float32Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const i = y * w + x, p = fn(x, y); im.data[i * 4] = p[0]; im.data[i * 4 + 1] = p[1]; im.data[i * 4 + 2] = p[2]; im.data[i * 4 + 3] = 255; hg[i] = p[3] || 0; }
  g.putImageData(im, 0, 0); return { map: toTex(c), hg, w, h };
}
function normalTex({ hg, w, h }, k) {
  const [c, g] = cnv(w, h), im = g.createImageData(w, h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const l = hg[y * w + (x - 1 + w) % w], r = hg[y * w + (x + 1) % w], u = hg[((y - 1 + h) % h) * w + x], d = hg[((y + 1) % h) * w + x];
    const nx = (l - r) * k, ny = (d - u) * k, len = Math.hypot(nx, ny, 1), i = (y * w + x) * 4;
    im.data[i] = (nx / len * 0.5 + 0.5) * 255; im.data[i + 1] = (ny / len * 0.5 + 0.5) * 255; im.data[i + 2] = (1 / len * 0.5 + 0.5) * 255; im.data[i + 3] = 255;
  }
  g.putImageData(im, 0, 0); return toTex(c, false);
}
function brickTex() { // 512px = 1.8 m x 1.2 m: 8 stretchers x 16 courses, stretcher bond, lime mortar
  const BW = 64, BH = 32, pal = [[150, 64, 44], [164, 76, 50], [138, 58, 40], [172, 88, 60], [128, 56, 42], [158, 70, 46], [146, 80, 60], [112, 50, 38], [176, 98, 70]];
  const tone = []; for (let r = 0; r < 16; r++) { tone[r] = []; for (let k = 0; k < 10; k++) { const b = pal[(R0() * pal.length) | 0], t = (R0() < 0.1 ? 0.72 : 0.9) + R0() * 0.18; tone[r][k] = b.map((v) => v * t); } }
  return pixTex(512, 512, (x, y) => {
    const r = (y / BH) | 0, off = r % 2 ? BW / 2 : 0, xx = (x + off) % 512, k = (xx / BW) | 0, lx = xx - k * BW, ly = y - r * BH;
    const n = R0() - 0.5;
    if (ly < 4 || lx < 3) { const m = 176 + n * 22; return [m, m - 6, m - 16, 0.18 + n * 0.06]; }
    const e = clamp(Math.min(lx - 3, BW - 1 - lx, ly - 4, BH - 1 - ly) / 3), c = tone[r][k], s = (0.84 + 0.16 * e) * (1 + n * 0.16);
    return [c[0] * s, c[1] * s, c[2] * s, 0.62 + 0.32 * e + n * 0.08];
  });
}
function slateTex() { // 256px = 1.2 m x 0.9 m: natural slate, 8 visible courses
  const tone = []; for (let i = 0; i < 64; i++) tone.push(0.8 + R0() * 0.35);
  return pixTex(256, 256, (x, y) => {
    const r = (y / 32) | 0, off = r % 2 ? 16 : 0, xx = (x + off) % 256, k = (xx / 32) | 0, lx = xx - k * 32, ly = y - r * 32, n = R0() - 0.5;
    if (lx < 2) return [26, 28, 34, 0.1];
    const t = tone[(r * 8 + k) % 64] * (1 + n * 0.08), sh = ly > 28 ? 0.45 : 1;
    return [66 * t * sh, 72 * t * sh, 84 * t * sh, 0.2 + 0.8 * (ly / 32) + n * 0.05];
  });
}
const noiseTex = (base, amp, size = 256, grain = 1) => pixTex(size, size, (x, y) => { const n = (R0() - 0.5) * amp + Math.sin(x * 0.07 * grain + Math.sin(y * 0.05) * 2) * amp * 0.15; return [base[0] * (1 + n), base[1] * (1 + n), base[2] * (1 + n), n]; });
function paveTex() { // 256px = 1.8 m: 600 mm flags
  const tone = []; for (let i = 0; i < 9; i++) tone.push(0.88 + R0() * 0.16);
  return pixTex(256, 256, (x, y) => { const lx = x % 85, ly = y % 85, n = R0() - 0.5; if (lx < 2 || ly < 2) return [92, 90, 86, 0]; const t = tone[((y / 85) | 0) * 3 + ((x / 85) | 0)] * (1 + n * 0.1); return [168 * t, 164 * t, 156 * t, 0.8 + n * 0.1]; });
}

function houseFacade() { // 512x256 atlas: two 2-bay frontages (A | B); mask marks brick so instances can take their own brick tone
  const [c, g] = cnv(512, 256), [ce, ge] = cnv(512, 256), [cm, gm] = cnv(512, 256);
  g.fillStyle = '#a99a8e'; g.fillRect(0, 0, 512, 256);
  for (let r = 0, y = 0; y < 256; r++, y += 6) for (let x = -(r % 2) * 7; x < 512; x += 14) { const v = 0.86 + R0() * 0.24; g.fillStyle = `rgb(${196 * v | 0},${184 * v | 0},${174 * v | 0})`; g.fillRect(x + 1, y + 1, 13, 5); }
  ge.fillStyle = '#000'; ge.fillRect(0, 0, 512, 256); gm.fillStyle = '#fff'; gm.fillRect(0, 0, 512, 256);
  const win = (x, y, w, h, lit) => {
    gm.fillStyle = '#000'; gm.fillRect(x - 8, y - 9, w + 16, h + 18);
    g.fillStyle = '#d8cfbd'; g.fillRect(x - 7, y - 9, w + 14, 9); g.fillRect(x - 7, y + h, w + 14, 8);
    g.fillStyle = '#f3f1ec'; g.fillRect(x, y, w, h);
    const gr = g.createLinearGradient(0, y, 0, y + h); gr.addColorStop(0, '#b4c4d4'); gr.addColorStop(0.45, '#5a6d88'); gr.addColorStop(1, '#202a3c');
    g.fillStyle = gr; g.fillRect(x + 5, y + 5, w - 10, h - 10); g.fillStyle = '#f3f1ec'; g.fillRect(x + w / 2 - 2, y, 4, h); g.fillRect(x, y + h * 0.36, w, 4);
    if (lit) { ge.fillStyle = '#ffd39a'; ge.fillRect(x + 4, y + 4, w - 8, h - 8); }
  };
  const door = (x, y, w, h, colr) => {
    gm.fillStyle = '#000'; gm.fillRect(x - 8, y - 26, w + 16, h + 26);
    g.fillStyle = '#f3f1ec'; g.fillRect(x - 6, y - 24, w + 12, h + 24); g.fillStyle = '#9fb2c6'; g.fillRect(x, y - 20, w, 14);
    g.fillStyle = colr; g.fillRect(x, y, w, h); g.fillStyle = '#d49a3a'; g.fillRect(x + w - 10, y + h / 2, 4, 4);
    g.fillStyle = '#e4ddd0'; g.fillRect(x - 12, y - 30, w + 24, 7); ge.fillStyle = '#ffcf8a'; ge.fillRect(x, y - 20, w, 14);
  };
  // A: door right, sash windows
  win(28, 40, 78, 70, 1); win(150, 40, 78, 70, 0); win(24, 150, 92, 78, 1); door(160, 152, 48, 104, '#1c2c52');
  // B: door left, wide bay below
  door(296, 152, 48, 104, '#5a1f22'); win(392, 40, 78, 70, 1); win(282, 40, 78, 70, 0);
  gm.fillStyle = '#000'; gm.fillRect(372, 140, 128, 104); g.fillStyle = '#d8cfbd'; g.fillRect(374, 142, 124, 102); win(384, 152, 104, 80, 1);
  return { map: toTex(c), emissive: toTex(ce), mask: toTex(cm, false) };
}
function towerFacade() { // 1024px = 12.8 m: 4 bays x 4 floors of brick, recessed windows (reveal shadow + depth in the normal map), stone lintels and sills
  const pal = [[150, 64, 44], [164, 76, 50], [138, 58, 40], [172, 88, 60], [128, 56, 42], [158, 70, 46], [112, 50, 38]];
  const tone = []; for (let i = 0; i < 4096; i++) { const b = pal[(R0() * pal.length) | 0], t = 0.86 + R0() * 0.22; tone.push(b.map((v) => v * t)); }
  const fac = pixTex(1024, 1024, (x, y) => {
    const fy = y % 256, bx = x % 256, n = R0() - 0.5;
    if (bx >= 60 && bx < 196 && fy >= 48 && fy < 200) {
      if (fy < 62 || bx < 70) return [44 + n * 6, 38, 36, 0.0];
      if (bx >= 188 || fy >= 192 || bx < 76 || fy < 68 || (bx >= 124 && bx < 132)) return [62, 66, 72, 0.12];
      const t = (fy - 68) / 124; return [lerp(176, 36, t), lerp(190, 48, t), lerp(206, 68, t), 0.05];
    }
    if (fy >= 32 && fy < 48 && bx >= 50 && bx < 206) return [216 + n * 10, 208 + n * 10, 194 + n * 10, 1.0];
    if (fy >= 200 && fy < 212 && bx >= 52 && bx < 204) return [216 + n * 10, 208 + n * 10, 194 + n * 10, 1.1];
    const r = (y / 6) | 0, off = r % 2 ? 9 : 0, k = ((x + off) / 18) | 0, lx = (x + off) % 18, ly = y % 6;
    if (ly < 1 || lx < 1) { const m = 170 + n * 18; return [m, m - 6, m - 14, 0.62]; }
    const c = tone[(r * 61 + k) % 4096], sc = 1 + n * 0.12; return [c[0] * sc, c[1] * sc, c[2] * sc, 0.9 + n * 0.04];
  });
  const [ce, ge] = cnv(1024, 1024), [cr, gr] = cnv(1024, 1024);
  ge.fillStyle = '#000'; ge.fillRect(0, 0, 1024, 1024); gr.fillStyle = 'rgb(0,225,0)'; gr.fillRect(0, 0, 1024, 1024);
  for (let f = 0; f < 4; f++) for (let b = 0; b < 4; b++) {
    const x = b * 256 + 76, y = f * 256 + 68; gr.fillStyle = 'rgb(0,30,170)'; gr.fillRect(x, y, 112, 124);
    if (R0() < 0.55) { const t = 0.8 + R0() * 0.2; ge.fillStyle = `rgb(${255 * t | 0},${200 * t | 0},${140 * t | 0})`; ge.fillRect(x, y, 112, 124); }
  }
  return { map: fac.map, normal: normalTex(fac, 2.4), emissive: toTex(ce), rm: toTex(cr, false) };
}
const glowTex = () => { const [c, g] = cnv(64, 64), r = g.createRadialGradient(32, 32, 0, 32, 32, 32); r.addColorStop(0, 'rgba(255,255,255,1)'); r.addColorStop(0.35, 'rgba(255,255,255,0.35)'); r.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = r; g.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c); };
const nz = (x, y, z) => (Math.sin(x * 1.7 + y * 2.3) + Math.sin(y * 2.9 + z * 1.3) + Math.sin(z * 2.1 + x * 3.1) + 0.5 * Math.sin(x * 4.3 + z * 3.7 + y * 3.1)) / 3.5;
function canopyGeo(lobes, seg, amp = 0.13) { // smooth clustered crown: subdivided lobes, low-frequency displacement, two-tone vertex colour
  let y0 = 1e9, y1 = -1e9; lobes.forEach(([, cy, , r]) => { y0 = Math.min(y0, cy - r); y1 = Math.max(y1, cy + r); });
  const parts = lobes.map(([cx, cy, cz, r, sx = 1, sy = 1], li) => {
    const g = new THREE.SphereGeometry(1, seg, Math.round(seg * 0.7)), p = g.attributes.position, v = new THREE.Vector3(), cols = [];
    for (let i = 0; i < p.count; i++) {
      v.fromBufferAttribute(p, i); const d = 1 + amp * nz(v.x * 1.4 + li * 3.1, v.y * 1.4, v.z * 1.4) + amp * 0.35 * nz(v.x * 3.3, v.y * 3.3 + li, v.z * 3.3);
      v.set(v.x * r * d * sx, v.y * r * d * sy, v.z * r * d * sx).add(new THREE.Vector3(cx, cy, cz)); p.setXYZ(i, v.x, v.y, v.z);
      const t = clamp((v.y - y0) / (y1 - y0)), k = 0.06 * nz(v.x * 2, v.y * 2, v.z * 2);
      cols.push(lerp(0.62, 1.2, t) + k, lerp(0.68, 1.14, t) + k, lerp(0.6, 0.86, t) + k);
    }
    g.setAttribute('color', new THREE.Float32BufferAttribute(cols, 3)); g.computeVertexNormals(); return g;
  });
  return mergeGeos(parts);
}
const SPECIES = { // oak-like round, columnar (hornbeam/poplar), broad spreading (lime/plane)
  round: [[0, 5.4, 0, 2.2], [1.6, 5.0, 0.5, 1.6], [-1.5, 5.1, -0.6, 1.7], [0.3, 6.7, -0.3, 1.6], [-0.4, 4.4, 1.4, 1.4], [0.7, 4.3, -1.5, 1.3]],
  column: [[0, 4.4, 0, 1.5, 1, 1.3], [0.1, 6.2, 0.1, 1.35, 1, 1.3], [0, 7.8, 0, 1.0, 1, 1.25]],
  broad: [[0, 5.0, 0, 2.0, 1.35, 0.8], [1.9, 4.8, 0.6, 1.6, 1.2, 0.8], [-1.8, 4.9, -0.5, 1.7, 1.2, 0.8], [0.3, 5.9, -1.4, 1.5, 1.2, 0.8]]
};

const blobTex = () => { const [c, g] = cnv(64, 64), r = g.createRadialGradient(32, 32, 4, 32, 32, 32); r.addColorStop(0, 'rgba(0,0,0,0.75)'); r.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = r; g.fillRect(0, 0, 64, 64); const t = new THREE.CanvasTexture(c); return t; };

// world-space UVs (boxes of any size tile at real-world scale; dominant-axis projection)
function worldUV(mat, sx, sy, ox = 0, oy = 0) {
  mat.onBeforeCompile = (sh) => {
    sh.vertexShader = sh.vertexShader.replace('#include <project_vertex>', `#include <project_vertex>
    { vec4 wq = vec4(transformed, 1.0); vec3 wn = objectNormal;
      #ifdef USE_INSTANCING
      wq = instanceMatrix * wq; wn = mat3(instanceMatrix) * wn;
      #endif
      wq = modelMatrix * wq; wn = abs(normalize(mat3(modelMatrix) * wn));
      vec2 wuv = wn.y > 0.7 ? wq.xz : (wn.x > wn.z ? wq.zy : wq.xy);
      wuv = (wuv + vec2(${f4(ox)}, ${f4(oy)})) / vec2(${f4(sx)}, ${f4(sy)});
      #ifdef USE_MAP
      vMapUv = wuv;
      #endif
      #ifdef USE_NORMALMAP
      vNormalMapUv = wuv;
      #endif
      #ifdef USE_ROUGHNESSMAP
      vRoughnessMapUv = wuv;
      #endif
      #ifdef USE_METALNESSMAP
      vMetalnessMapUv = wuv;
      #endif
      #ifdef USE_EMISSIVEMAP
      vEmissiveMapUv = wuv;
      #endif
    }`);
    if (mat.userData.litVar) litVariation(sh);
  };
  mat.customProgramCacheKey = () => `wuv${sx},${sy},${ox},${oy},${!!mat.userData.litVar}`;
  return mat;
}
function litVariation(sh) { // per-instance hash so only some windows glow
  sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying float vLit;').replace('#include <begin_vertex>', '#include <begin_vertex>\n#ifdef USE_INSTANCING\nvLit = fract(sin(dot(instanceMatrix[3].xz, vec2(12.9898, 78.233))) * 43758.5453);\n#else\nvLit = 1.0;\n#endif');
  sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying float vLit;').replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\ntotalEmissiveRadiance *= vLit > 0.3 ? 1.0 : 0.08;');
}
function mergeGeos(list) { // indexed geometries with position/normal(/color) -> one
  let nv = 0, ni = 0; list.forEach((g) => { nv += g.attributes.position.count; ni += g.index.count; });
  const pos = new Float32Array(nv * 3), nor = new Float32Array(nv * 3), colr = new Float32Array(nv * 3), idx = new Uint32Array(ni);
  let ov = 0, oi = 0;
  list.forEach((g) => {
    pos.set(g.attributes.position.array, ov * 3); nor.set(g.attributes.normal.array, ov * 3);
    if (g.attributes.color) colr.set(g.attributes.color.array, ov * 3); else colr.fill(1, ov * 3, (ov + g.attributes.position.count) * 3);
    for (let i = 0; i < g.index.count; i++) idx[oi + i] = g.index.array[i] + ov;
    ov += g.attributes.position.count; oi += g.index.count;
  });
  const m = new THREE.BufferGeometry(); m.setAttribute('position', new THREE.BufferAttribute(pos, 3)); m.setAttribute('normal', new THREE.BufferAttribute(nor, 3)); m.setAttribute('color', new THREE.BufferAttribute(colr, 3)); m.setIndex(new THREE.BufferAttribute(idx, 1));
  return m;
}

function prismGeometry() { // unit gable roof slopes only: x,z in [-.5,.5], y 0..1, ridge along x
  const p = [], A = [-0.5, 0, -0.5], B = [0.5, 0, -0.5], Cc = [0.5, 0, 0.5], D = [-0.5, 0, 0.5], E = [-0.5, 1, 0], F = [0.5, 1, 0];
  const tri = (a, b, c) => p.push(...a, ...b, ...c);
  tri(D, Cc, F); tri(D, F, E); tri(B, A, E); tri(B, E, F);
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(p, 3)); g.computeVertexNormals(); return g;
}
function gableTriGeometry() { // the two triangular gable ends of the unit prism
  const p = [-0.5, 0, -0.5, -0.5, 0, 0.5, -0.5, 1, 0, 0.5, 0, 0.5, 0.5, 0, -0.5, 0.5, 1, 0];
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(p, 3)); g.computeVertexNormals(); return g;
}


export function init(canvas, opts = {}) {
  const mobile = !!opts.mobile, still = opts.still != null;
  const lowPower = mobile || (navigator.hardwareConcurrency || 8) <= 2;
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: !mobile, powerPreference: 'high-performance', preserveDrawingBuffer: still });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, mobile ? 1.5 : 1.75));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.0;
  renderer.shadowMap.enabled = !lowPower; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(40, 1, 0.5, 3000);
  const rand = rng(20261124);
  const col = new THREE.Color(), col2 = new THREE.Color();

  // ---------- sky (late afternoon -> golden hour) and an environment map baked from it
  const sunDir = new THREE.Vector3(-0.62, 0.3, 0.72).normalize();
  const skyMat = (dusk) => new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, fog: false,
    uniforms: {
      uTop: { value: new THREE.Color(0x2e4f86) }, uMid: { value: new THREE.Color(0x86a3c6) }, uHor: { value: new THREE.Color(0xf0c79a) },
      uTopD: { value: new THREE.Color(0x24396e) }, uMidD: { value: new THREE.Color(0x7c7ca2) }, uHorD: { value: new THREE.Color(0xf2a272) },
      uFog: { value: new THREE.Color(0xd2bfa6) }, uSun: { value: sunDir }, uDusk: { value: dusk }, uModel: { value: 0 }
    },
    vertexShader: 'varying vec3 vW; void main(){ vW = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
    fragmentShader: `uniform vec3 uTop,uMid,uHor,uTopD,uMidD,uHorD,uSun,uFog; uniform float uDusk, uModel; varying vec3 vW;
      void main(){ float h = max(vW.y, -0.1);
        vec3 top = mix(uTop, uTopD, uDusk), mid = mix(uMid, uMidD, uDusk), hor = mix(uHor, uHorD, uDusk);
        float sd = max(dot(normalize(vec3(vW.x, 0.0, vW.z)), normalize(vec3(uSun.x, 0.0, uSun.z))), 0.0);
        vec3 c = mix(hor, mid, smoothstep(0.0, 0.28, h)); c = mix(c, top, smoothstep(0.25, 0.9, h));
        c += vec3(1.0, 0.6, 0.3) * pow(sd, 3.0) * (1.0 - smoothstep(0.0, 0.35, h)) * 0.35;
        c += vec3(1.0, 0.8, 0.55) * pow(max(dot(vW, uSun), 0.0), 64.0) * 1.5;
        c = mix(uFog, c, smoothstep(-0.02, 0.06, h));
        c = mix(c, mix(vec3(0.8, 0.78, 0.74), vec3(0.92, 0.9, 0.86), smoothstep(-0.05, 0.6, h)), uModel);
        gl_FragColor = vec4(c, 1.0);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
        // horizon haze: fade to the fog colour as the meshes show it (three uploads mesh fog in output space), feathered over a wide
        // band so the sky never meets the fogged ground in a hard line
        gl_FragColor.rgb = mix(gl_FragColor.rgb, uFog, uModel);
        gl_FragColor.rgb = mix(gl_FragColor.rgb, sRGBTransferOETF(vec4(uFog, 1.0)).rgb, 1.0 - smoothstep(-0.01, 0.3, h));
      }`
  });
  const sky = new THREE.Mesh(new THREE.SphereGeometry(2200, 32, 16), skyMat(0)); scene.add(sky);
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new THREE.Scene(); envScene.add(new THREE.Mesh(new THREE.SphereGeometry(100, 32, 16), skyMat(0)));
  const eg = new THREE.Mesh(new THREE.CircleGeometry(100, 24), new THREE.MeshBasicMaterial({ color: 0x4a4f44 })); eg.rotation.x = -Math.PI / 2; eg.position.y = -1; envScene.add(eg);
  const envRT = pmrem.fromScene(envScene, 0.02, 0.1, 500); scene.environment = envRT.texture; pmrem.dispose();
  scene.fog = new THREE.FogExp2(0xd2bfa6, mobile ? 0.0016 : 0.0012);

  const hemi = new THREE.HemisphereLight(0xc4d4f2, 0x5a4a3a, 0.35); scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xffd0a0, 3.2); scene.add(sun, sun.target);
  if (renderer.shadowMap.enabled) { sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -0.0003; sun.shadow.normalBias = 0.03; sun.shadow.radius = 3; }
  let shadowExt = -1;
  const setShadow = (ext, cx, cz) => {
    sun.target.position.set(cx, 0, cz); sun.position.copy(sunDir).multiplyScalar(500).add(sun.target.position);
    if (!sun.castShadow || Math.abs(ext - shadowExt) < 1) return; shadowExt = ext;
    Object.assign(sun.shadow.camera, { left: -ext, right: ext, top: ext, bottom: -ext, near: 50, far: 1100 }); sun.shadow.camera.updateProjectionMatrix();
  };

  // ---------- materials
  const envMats = [];
  const std = (o) => { const m = new THREE.MeshStandardMaterial(Object.assign({ roughness: 0.9, metalness: 0 }, o)); envMats.push(m); return m; };
  const LAWN_Y = 0.02, HOUSE_Y = 0.3, ROAD_Y = 0.05, PAVE_Y = 0.17, PAVE = 2.4;
  const bt = brickTex();
  const wallMat = worldUV(std({ map: bt.map, normalMap: normalTex(bt, 2.2), normalScale: new THREE.Vector2(0.8, 0.8), roughness: 0.88 }), 1.8, 1.2, 0, -HOUSE_Y);
  const st = slateTex();
  const slateMat = worldUV(std({ map: st.map, normalMap: normalTex(st, 2.5), roughness: 0.55, metalness: 0.05 }), 1.2, 0.9);
  const lt = noiseTex([88, 100, 66], 0.26);
  const lawnMat = worldUV(std({ map: lt.map, normalMap: normalTex(lt, 1.2), roughness: 1 }), 4, 4);
  const pv = paveTex(); const paveMat = worldUV(std({ map: pv.map, normalMap: normalTex(pv, 1.5), roughness: 0.85 }), 1.8, 1.8);
  const at = noiseTex([64, 66, 70], 0.34); const asphMat = worldUV(std({ map: at.map, normalMap: normalTex(at, 1.4), roughness: 0.9 }), 3, 3);
  const ct = noiseTex([178, 174, 166], 0.16, 128); const concMat = worldUV(std({ map: ct.map, roughness: 0.9 }), 2, 2);
  const box = new THREE.BoxGeometry(1, 1, 1);
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), v3 = new THREE.Vector3(), s3 = new THREE.Vector3(), Y = new THREE.Vector3(0, 1, 0);
  const setI = (mesh, i, x, y, z, sx, sy, sz, ry = 0) => { q.setFromAxisAngle(Y, ry); m4.compose(v3.set(x, y, z), q, s3.set(sx || 1e-4, sy || 1e-4, sz || 1e-4)); mesh.setMatrixAt(i, m4); };
  const inst = (geo, mat, n, cast = true, recv = true) => { const m = new THREE.InstancedMesh(geo, mat, Math.max(1, n)); m.castShadow = cast; m.receiveShadow = recv; m.count = n; scene.add(m); return m; };
  const lin = (hex) => col2.set(hex).clone();
  const uModel = { value: 0 };
  const modelize = (mat, hex, expr = 'uModelCol') => {
    const prev = mat.onBeforeCompile, prevKey = mat.customProgramCacheKey, mc = { value: new THREE.Color(hex) };
    mat.onBeforeCompile = (sh, r) => {
      if (prev) prev.call(mat, sh, r); sh.uniforms.uModel = uModel; sh.uniforms.uModelCol = mc;
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform float uModel; uniform vec3 uModelCol;')
        .replace('#include <alphamap_fragment>', `#include <alphamap_fragment>\ndiffuseColor.rgb = mix(diffuseColor.rgb, ${expr}, uModel);`)
        .replace('#include <metalnessmap_fragment>', '#include <metalnessmap_fragment>\nroughnessFactor = mix(roughnessFactor, 0.92, uModel); metalnessFactor = mix(metalnessFactor, 0.0, uModel);')
        .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\ntotalEmissiveRadiance *= 1.0 - uModel;');
    };
    mat.customProgramCacheKey = () => (prevKey ? prevKey.call(mat) : '') + '|mdl' + expr.length;
  };

  // ---------- camera path (desktop base; phones stand further back)
  const HZ = 6.6;
  const KEYS = [
    [0.00, [11.8, 7.6, 23.4], [-0.4, 2.0, HZ]], [0.10, [12.6, 8.2, 24.2], [-0.4, 2.8, HZ]], [0.20, [14.0, 8.6, 25.6], [-0.8, 3.7, HZ]],
    [0.30, [19, 8.4, 31], [3, 4.4, HZ]], [0.40, [40, 22, 60], [0, 12, HZ - 2]], [0.52, [56, 40, 84], [0, 15, HZ - 2]],
    [0.64, [88, 70, 120], [6, 14, -4]], [0.80, [138, 150, 179], [18, 4, -11]], [1.00, [221, 280, 209], [54, 0, -33]]
  ].map(([p, a, b], n) => { if (mobile && n === 6) b = [2, 14, 0]; if (mobile && n === 7) b = [20, 4, -12]; const k = mobile ? (n < 4 ? 1.75 : n < 7 ? 1.5 : n < 8 ? 1.25 : 1.55) : 1; return [p, [b[0] + (a[0] - b[0]) * k, b[1] + (a[1] - b[1]) * k, b[2] + (a[2] - b[2]) * k], b]; });
  const segs = KEYS.slice(0, 5).map((k) => [k[1][0], k[1][2], k[2][0], k[2][2]]);
  const clearOfLens = (x, z, r) => segs.every(([ax, az, bx, bz]) => { const dx = bx - ax, dz = bz - az, t = clamp(((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz)); return Math.hypot(x - ax - dx * t, z - az - dz * t) > r; });
  // anything tall that would sit behind the copy in the early frames is left out
  const probe = new THREE.PerspectiveCamera(mobile ? 50 : 40, mobile ? 390 / 664 : 1.6, 0.5, 3000);
  if (mobile) probe.setViewOffset(390, 664 * 1.36, 0, 664 * 0.36, 390, 664); else probe.setViewOffset(1440 * 1.45, 900, 0, 0, 1440, 900);
  probe.updateProjectionMatrix();
  const probes = KEYS.slice(0, 4).map((k) => { const c = probe.clone(); c.position.set(...k[1]); c.lookAt(...k[2]); c.updateMatrixWorld(); return c; });
  const inCopy = (x, z, top = 8) => probes.some((c) => [0.5, top].some((y) => {
    v3.set(x, y, z); if (v3.distanceTo(c.position) > 80) return false; v3.project(c);
    if (v3.z > 1 || Math.abs(v3.x) > 1.05 || Math.abs(v3.y) > 1.05) return false;
    return (mobile ? v3.y < 0.3 : v3.x < 0.05) || Math.abs(v3.x) > 0.65 || v3.y > 0.75;
  }));

  // ---------- estate road network: curved spine, loops, cul-de-sacs with turning heads
  const LIM = mobile ? 190 : 320;
  const roadDefs = [
    { pts: [[-320, -95], [-190, -22], [-100, 16], [-50, 20], [-25, 20], [0, 20], [25, 20], [50, 20], [100, 26], [150, 46], [250, 112]], half: 4.5, lanes: true },
    { pts: [[-80, 19], [-62, -8], [-40, -27], [0, -28], [40, -26], [66, -8], [84, 22]], half: 3.6, lanes: true },
    { pts: [[-190, -22], [-165, -92], [-85, -142], [20, -152], [95, -122], [132, -62], [150, 46]], half: 3.6, lanes: true },
    { pts: [[0, -28], [8, -70], [4, -110], [18, -150]], half: 3.2 },
    { pts: [[-62, -8], [-100, -40], [-130, -70], [-163, -88]], half: 3.2 },
    { pts: [[-60, 20], [-70, 60], [-30, 95], [20, 92], [62, 60], [62, 21]], half: 3.2 },
    { pts: [[-135, 2], [-150, 45], [-120, 75], [-70, 62]], half: 3.2 },
    { pts: [[-85, -142], [-60, -100], [-40, -72], [-18, -62], [6, -66]], half: 3.2 },
    { pts: [[112, 30], [110, 80], [62, 62]], half: 3.2 },
    { pts: [[40, -26], [64, -42], [80, -52]], half: 3.4, head: true },
    { pts: [[132, -62], [176, -82], [205, -70]], half: 3.2, head: true }
  ];
  const roads = roadDefs.map((d) => {
    const c = new THREE.CatmullRomCurve3(d.pts.map(([x, z]) => new THREE.Vector3(x, 0, z)), false, 'centripetal');
    const len = c.getLength(), n = Math.max(4, Math.round(len / 2)), P = c.getSpacedPoints(n).map((v) => [v.x, v.z]);
    const T = P.map((p, i) => { const a = P[Math.max(0, i - 1)], b = P[Math.min(n, i + 1)], l = Math.hypot(b[0] - a[0], b[1] - a[1]); return [(b[0] - a[0]) / l, (b[1] - a[1]) / l]; });
    const r = { ...d, P, T, len, ds: len / n, n }; if (d.head) { const e = P[n]; r.hx = e[0]; r.hz = e[1]; r.R = d.half + 5.5; } return r;
  });
  const segDist = (r, x, z) => { let m = 1e9; for (let i = 0; i < r.n; i++) { const [ax, az] = r.P[i], [bx, bz] = r.P[i + 1], dx = bx - ax, dz = bz - az, t = clamp(((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz)); m = Math.min(m, Math.hypot(x - ax - dx * t, z - az - dz * t)); } return m; };
  const edgeDist = (x, z, skip) => { let m = 1e9; for (const r of roads) { if (r === skip) continue; m = Math.min(m, segDist(r, x, z) - r.half); if (r.head) m = Math.min(m, Math.hypot(x - r.hx, z - r.hz) - r.R); } return m; };
  const along = (r, a) => { const f = clamp(a / r.ds, 0, r.n - 1e-6), i = Math.floor(f), t = f - i, A = r.P[i], B = r.P[i + 1], l = Math.hypot(B[0] - A[0], B[1] - A[1]) || 1; return [A[0] + (B[0] - A[0]) * t, A[1] + (B[1] - A[1]) * t, (B[0] - A[0]) / l, (B[1] - A[1]) / l]; };
  { // ribbons: asphalt, raised paving, kerb faces
    const A = [], PV = [], KB = [];
    const tri = (arr, a, b, c, n) => { const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2], wx = c[0] - a[0], wy = c[1] - a[1], wz = c[2] - a[2]; const cx = uy * wz - uz * wy, cy = uz * wx - ux * wz, cz = ux * wy - uy * wx; if (cx * n[0] + cy * n[1] + cz * n[2] < 0) [b, c] = [c, b]; arr.push([a, b, c], n); };
    const L = (v, l) => [...v, l];
    const quad = (arr, a, b, c, d, n) => { tri(arr, a, b, c, n); tri(arr, a, c, d, n); };
    const offP = (r, i, o, y) => [r.P[i][0] - r.T[i][1] * o, y, r.P[i][1] + r.T[i][0] * o];
    const onOther = (r, x, z) => edgeDist(x, z, r) < 0.4 || (r.head && Math.hypot(x - r.hx, z - r.hz) < r.R + 0.4);
    for (const r of roads) {
      for (let i = 0; i < r.n; i++) {
        quad(A, L(offP(r, i, -r.half, ROAD_Y), -1), L(offP(r, i, r.half, ROAD_Y), 1), L(offP(r, i + 1, r.half, ROAD_Y), 1), L(offP(r, i + 1, -r.half, ROAD_Y), -1), [0, 1, 0]);
        for (const s of [-1, 1]) {
          const m = offP(r, i, s * (r.half + PAVE / 2), 0), m2 = offP(r, i + 1, s * (r.half + PAVE / 2), 0);
          if (onOther(r, m[0], m[2]) || onOther(r, m2[0], m2[2])) continue;
          const i0 = s * r.half, i1 = s * (r.half + PAVE);
          quad(PV, offP(r, i, i0, PAVE_Y), offP(r, i, i1, PAVE_Y), offP(r, i + 1, i1, PAVE_Y), offP(r, i + 1, i0, PAVE_Y), [0, 1, 0]);
          const nx = r.T[i][1] * s, nz = -r.T[i][0] * s; // faces the carriageway
          quad(KB, offP(r, i, i0, ROAD_Y), offP(r, i + 1, i0, ROAD_Y), offP(r, i + 1, i0, PAVE_Y), offP(r, i, i0, PAVE_Y), [nx, 0, nz]);
          quad(KB, offP(r, i, i1, LAWN_Y), offP(r, i + 1, i1, LAWN_Y), offP(r, i + 1, i1, PAVE_Y), offP(r, i, i1, PAVE_Y), [-nx, 0, -nz]);
        }
      }
      if (r.head) for (let k = 0; k < 32; k++) {
        const a0 = k / 32 * Math.PI * 2, a1 = (k + 1) / 32 * Math.PI * 2, c0 = [Math.cos(a0), Math.sin(a0)], c1 = [Math.cos(a1), Math.sin(a1)];
        const pt = (c, rr, y) => [r.hx + c[0] * rr, y, r.hz + c[1] * rr];
        tri(A, L(pt(c0, 0, ROAD_Y), 0), L(pt(c1, r.R, ROAD_Y), 1), L(pt(c0, r.R, ROAD_Y), 1), [0, 1, 0]);
        const mid = pt([(c0[0] + c1[0]) / 2, (c0[1] + c1[1]) / 2], r.R + 1.2, 0);
        if (segDist(r, mid[0], mid[2]) < r.half + 0.6) continue;
        quad(PV, pt(c0, r.R, PAVE_Y), pt(c0, r.R + PAVE, PAVE_Y), pt(c1, r.R + PAVE, PAVE_Y), pt(c1, r.R, PAVE_Y), [0, 1, 0]);
        quad(KB, pt(c0, r.R, ROAD_Y), pt(c0, r.R, PAVE_Y), pt(c1, r.R, PAVE_Y), pt(c1, r.R, ROAD_Y), [-(c0[0] + c1[0]) / 2, 0, -(c0[1] + c1[1]) / 2]);
        quad(KB, pt(c0, r.R + PAVE, LAWN_Y), pt(c1, r.R + PAVE, LAWN_Y), pt(c1, r.R + PAVE, PAVE_Y), pt(c0, r.R + PAVE, PAVE_Y), [(c0[0] + c1[0]) / 2, 0, (c0[1] + c1[1]) / 2]);
      }
    }
    const build = (arr, mat, recv = true) => {
      const pos = [], nor = [], lat = []; for (let i = 0; i < arr.length; i += 2) for (const v of arr[i]) { pos.push(v[0], v[1], v[2]); lat.push(v[3] || 0); nor.push(...arr[i + 1]); }
      const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute('normal', new THREE.Float32BufferAttribute(nor, 3)); g.setAttribute('aLat', new THREE.Float32BufferAttribute(lat, 1));
      const m = new THREE.Mesh(g, mat); m.receiveShadow = recv; scene.add(m); return m;
    };
    { const prev = asphMat.onBeforeCompile, pk = asphMat.customProgramCacheKey;
      asphMat.onBeforeCompile = (sh, rr) => { prev.call(asphMat, sh, rr); sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nattribute float aLat; varying float vLat;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvLat = aLat;'); sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying float vLat;'); };
      asphMat.customProgramCacheKey = () => pk.call(asphMat) + 'lat'; }
    build(A, asphMat); build(PV, paveMat); build(KB, concMat);
  }
  const fields = new THREE.Mesh(new THREE.PlaneGeometry(6000, 6000), lawnMat); fields.rotation.x = -Math.PI / 2; fields.position.y = LAWN_Y - 0.001; fields.receiveShadow = true; scene.add(fields);
  // lane markings
  const marks = [];
  roads.filter((r) => r.lanes).forEach((r) => { for (let a = 4; a < r.len - 4; a += 9) { const [x, z, tx, tz] = along(r, a); if (edgeDist(x, z, r) < 3 || Math.hypot(x, z) > LIM + 60 || Math.hypot(x, z - 20) < 70) continue; marks.push([x, z, Math.atan2(tx, tz)]); } });
  const markM = inst(box, std({ color: 0xece9df, roughness: 0.6 }), marks.length, false);
  marks.forEach(([x, z, ry], k) => setI(markM, k, x, ROAD_Y + 0.006, z, 0.14, 0.012, 3, ry));
  const rbDome = new THREE.Mesh(new THREE.CylinderGeometry(1.8, 2.1, 0.12, 28), markM.material); rbDome.position.set(62, ROAD_Y + 0.06, 21); scene.add(rbDome);
  const rbRing = new THREE.Mesh(new THREE.RingGeometry(4.6, 4.85, 40).rotateX(-Math.PI / 2), markM.material); rbRing.position.set(62, ROAD_Y + 0.008, 21); scene.add(rbRing);

  // ---------- the hero plot: foundations, brick walls course by course, windows, roof
  const W = 8, D = 6.6, EAVES = 5.4, RIDGE = 3.1, T = 0.28, BH = 0.075;
  const hero = new THREE.Group(); hero.position.set(0, 0, HZ); scene.add(hero);
  const soil = new THREE.Mesh(box, std({ color: 0x5e4a38, roughness: 1 })); soil.receiveShadow = true; hero.add(soil);
  const slab = new THREE.Mesh(box, concMat); slab.scale.set(W + 0.5, HOUSE_Y - LAWN_Y + 0.02, D + 0.5); slab.position.y = (HOUSE_Y + LAWN_Y) / 2; slab.receiveShadow = slab.castShadow = true; hero.add(slab);
  const openings = {
    front: [[-0.5, 0.5, 0, 2.15], [-3.3, -1.6, 0.9, 2.2], [1.6, 3.3, 0.9, 2.2], [-3.3, -1.6, 3.35, 4.6], [-0.45, 0.45, 3.5, 4.6], [1.6, 3.3, 3.35, 4.6]],
    back: [[-2.9, -1.0, 0.9, 2.2], [1.0, 2.9, 0.9, 2.2], [-2.6, -1.2, 3.35, 4.5], [1.2, 2.6, 3.35, 4.5]],
    left: [[-0.6, 0.6, 3.4, 4.4]], right: [[-0.7, 0.7, 0.9, 2.2], [-0.6, 0.6, 3.4, 4.4]]
  };
  const place = (name, u) => name === 'front' ? [u, D / 2 - T / 2, 0] : name === 'back' ? [-u, -D / 2 + T / 2, 0] : name === 'left' ? [-W / 2 + T / 2, -u, Math.PI / 2] : [W / 2 - T / 2, u, Math.PI / 2];
  const lenOf = (name) => (name === 'front' || name === 'back') ? W : D - 2 * T;
  const rects = [];
  for (const [name, list] of Object.entries(openings)) {
    const L = lenOf(name), xs = [...new Set([-L / 2, L / 2, ...list.flatMap(([a, b]) => [a, b])])].sort((a, b) => a - b);
    for (let n = 0; n < xs.length - 1; n++) {
      const x0 = xs[n], x1 = xs[n + 1], cov = list.filter(([a, b]) => a <= x0 + 1e-6 && b >= x1 - 1e-6).sort((a, b) => a[2] - b[2]);
      let cur = 0; const vs = []; cov.forEach(([, , c, d]) => { if (c > cur) vs.push([cur, c]); cur = Math.max(cur, d); }); if (cur < EAVES) vs.push([cur, EAVES]);
      vs.forEach(([v0, v1]) => rects.push({ name, u: (x0 + x1) / 2, l: x1 - x0, v0, v1 }));
    }
  }
  const wallM = new THREE.InstancedMesh(box, wallMat, rects.length); wallM.castShadow = wallM.receiveShadow = true; hero.add(wallM);
  const course = [];
  ['front', 'right', 'back', 'left'].forEach((name) => { const L = lenOf(name); for (let u = -L / 2 + 0.1125; u < L / 2; u += 0.225) course.push({ name, u }); });
  const brickM = new THREE.InstancedMesh(box, std({ color: 0xffffff, roughness: 0.85 }), course.length); brickM.castShadow = true; hero.add(brickM);
  const reds = [0x9e4a2c, 0xa8482a, 0x8c3f26, 0xb0603a, 0x96442a];
  course.forEach((b, k) => brickM.setColorAt(k, col.set(reds[(rand() * reds.length) | 0])));
  const inOpen = (name, u, v) => openings[name].some(([a, b, c, d]) => v > c && v < d && u > a - 0.05 && u < b + 0.05);
  const deck = new THREE.Mesh(box, std({ color: 0xa98e68, roughness: 0.8 })); deck.scale.set(W - 2 * T, 0.22, D - 2 * T); deck.position.y = HOUSE_Y + 2.8; deck.receiveShadow = true; hero.add(deck);
  const frames = [], glass = [];
  for (const [name, list] of Object.entries(openings)) list.forEach(([a, b, c, d], idx) => {
    const door = name === 'front' && idx === 0, u = (a + b) / 2, w = b - a, h = d - c, [, , r] = place(name, u);
    const out = (name === 'front' || name === 'right') ? 1 : -1;
    const atw = (du, dz) => { const [x, z] = place(name, u + du); return [x + (r ? out : 0) * dz, z + (r ? 0 : out) * dz]; };
    const fr = (du, dv, sw, sh, dz, depth, stone) => { const [x, z] = atw(du, dz); frames.push({ x, z, y: HOUSE_Y + c + h / 2 + dv, sw, sh, depth, r, top: d, stone }); };
    fr(-w / 2 + 0.04, 0, 0.08, h, 0.02, 0.14); fr(w / 2 - 0.04, 0, 0.08, h, 0.02, 0.14); fr(0, h / 2 - 0.04, w, 0.08, 0.02, 0.14);
    if (!door) { fr(0, -h / 2 + 0.04, w, 0.08, 0.02, 0.14); fr(0, 0, 0.06, h, 0.02, 0.1); fr(0, h * 0.12, w, 0.06, 0.02, 0.1); fr(0, -h / 2 - 0.05, w + 0.24, 0.1, 0.1, 0.12, true); }
    fr(0, h / 2 + 0.11, w + 0.3, 0.22, 0.12, 0.06, true); frames[frames.length - 1].top = d + 0.3; // lintel shows once the course above it is laid
    if (door) { fr(0, h / 2 + 0.36, w + 0.8, 0.08, 0.45, 0.9, false); fr(-w / 2 - 0.3, h / 2 + 0.17, 0.06, 0.3, 0.3, 0.5, false); fr(w / 2 + 0.3, h / 2 + 0.17, 0.06, 0.3, 0.3, 0.5, false); frames.slice(-3).forEach((f) => { f.top = d + 0.6; }); }
    const [gx, gz] = atw(0, -0.02); glass.push({ x: gx, z: gz, y: HOUSE_Y + c + h / 2, sx: w - 0.08, sy: h - 0.08, r, top: d, door });
  });
  const frameM = new THREE.InstancedMesh(box, std({ color: 0xffffff, roughness: 0.45 }), frames.length); frameM.castShadow = true; hero.add(frameM);
  frames.forEach((f, k) => frameM.setColorAt(k, col.set(f.stone ? 0xd2c7b2 : 0xf4f2ec)));
  const glassMat = std({ color: 0x9fb4cc, roughness: 0.06, metalness: 0.9, emissive: 0xffc27a, emissiveIntensity: 0, envMapIntensity: 1.3 });
  const winGlass = glass.filter((g) => !g.door), doorG = glass.find((g) => g.door);
  const glassM = new THREE.InstancedMesh(box, glassMat, winGlass.length); hero.add(glassM);
  const doorM = new THREE.Mesh(box, std({ color: 0x1a2a55, roughness: 0.35 })); doorM.scale.set(doorG.sx, doorG.sy, 0.08); doorM.position.set(doorG.x, doorG.y, doorG.z + 0.05); hero.add(doorM);
  const knob = new THREE.Mesh(box, std({ color: 0xd49a3a, metalness: 0.9, roughness: 0.25 })); knob.scale.set(0.06, 0.06, 0.06); knob.position.set(doorG.x + 0.32, doorG.y, doorG.z + 0.1); hero.add(knob);
  const showOpenings = (built) => {
    frames.forEach((f, k) => { const on = built >= f.top - 0.01; setI(frameM, k, f.x, f.y, f.z, on ? f.sw : 0, on ? f.sh : 0, on ? f.depth : 0, f.r); }); frameM.instanceMatrix.needsUpdate = true;
    winGlass.forEach((g2, k) => { const on = built >= g2.top - 0.01; setI(glassM, k, g2.x, g2.y, g2.z, on ? g2.sx : 0, on ? g2.sy : 0, on ? 0.05 : 0, g2.r); }); glassM.instanceMatrix.needsUpdate = true;
    doorM.visible = knob.visible = built >= doorG.top;
  };
  const roof = new THREE.Group(); roof.position.y = HOUSE_Y + EAVES; hero.add(roof);
  const gableGeo = new THREE.ExtrudeGeometry(new THREE.Shape([new THREE.Vector2(-D / 2, 0), new THREE.Vector2(D / 2, 0), new THREE.Vector2(0, RIDGE)]), { depth: T, bevelEnabled: false });
  const gables = [-1, 1].map((s) => { const g = new THREE.Mesh(gableGeo, wallMat); g.rotation.y = Math.PI / 2; g.position.set(s * (W / 2) - (s > 0 ? T : 0), 0, 0); g.castShadow = g.receiveShadow = true; roof.add(g); return g; });
  const slopes = new THREE.Group(); roof.add(slopes);
  const slopeLen = Math.hypot(D / 2 + 0.4, RIDGE + 0.3), ang = Math.atan2(RIDGE, D / 2);
  [-1, 1].forEach((s) => {
    const sl = new THREE.Mesh(box, slateMat); sl.scale.set(W + 0.5, 0.12, slopeLen); sl.rotation.x = s * ang; sl.position.set(0, RIDGE / 2 + 0.06, s * (D / 4 + 0.02)); sl.castShadow = sl.receiveShadow = true; slopes.add(sl);
    const fa = new THREE.Mesh(box, std({ color: 0xf2f0ea, roughness: 0.5 })); fa.scale.set(W + 0.55, 0.22, 0.05); fa.position.set(0, -0.1, s * (D / 2 + 0.2)); slopes.add(fa);
  });
  const ridgeT = new THREE.Mesh(new THREE.CylinderGeometry(0.13, 0.13, W + 0.5, 10, 1, false, 0, Math.PI), std({ color: 0x3a2e2a, roughness: 0.7 })); ridgeT.rotation.z = Math.PI / 2; ridgeT.position.y = RIDGE + 0.08; slopes.add(ridgeT);
  const chim = new THREE.Mesh(box, wallMat); chim.scale.set(0.9, 2.2, 0.7); chim.position.set(W / 2 - 1.4, RIDGE - 0.1, -1.0); chim.castShadow = true; slopes.add(chim);
  const pots = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.15, 0.45, 10), std({ color: 0x9a5a3a })); pots.position.set(W / 2 - 1.4, RIDGE + 1.2, -1.0); slopes.add(pots);
  // scaffold: standards on base plates, ledgers, toe boards, guard rails, boards and face braces
  const IN = 0.3, OUT = 1.3, LIFTS = [1.5, 3.4, 5.3];
  const rectPts = (o) => { const hx = W / 2 + o, hz = D / 2 + o, pts = []; for (let i = 0; i <= 4; i++) pts.push([-hx + 2 * hx * i / 4, hz], [-hx + 2 * hx * i / 4, -hz]); for (let i = 1; i < 3; i++) pts.push([-hx, -hz + 2 * hz * i / 3], [hx, -hz + 2 * hz * i / 3]); return pts; };
  const stds = [...rectPts(IN), ...rectPts(OUT)];
  const scaff = new THREE.Group(); hero.add(scaff);
  const tubeMat = std({ color: 0xa4aab0, metalness: 0.75, roughness: 0.38 });
  const poleM = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.03, 0.03, 1, 6), tubeMat, stds.length); poleM.castShadow = true; scaff.add(poleM);
  const sides = (o) => { const hx = W / 2 + o, hz = D / 2 + o; return [[0, hz, 2 * hx, 0], [0, -hz, 2 * hx, 0], [-hx, 0, 2 * hz, 1], [hx, 0, 2 * hz, 1]]; };
  const bars = [];
  stds.forEach(([x, z]) => bars.push({ li: 0, fixed: [x, 0.02, z, 0.16, 0.02, 0.16], t: 'plate' }));
  LIFTS.forEach((L, li) => {
    sides(IN).forEach((s) => bars.push({ li, s, y: L, t: 'ledger' }));
    sides(OUT).forEach((s) => { bars.push({ li, s, y: L, t: 'ledger' }); bars.push({ li, s, y: L + 1.0, t: 'ledger' }); bars.push({ li, s, y: L + 0.5, t: 'ledger' }); bars.push({ li, s, y: L + 0.08, t: 'toe' }); });
    sides((IN + OUT) / 2).forEach((s) => bars.push({ li, s, y: L + 0.03, t: 'board' }));
    [[0, D / 2 + OUT], [0, -D / 2 - OUT]].forEach(([x, z]) => bars.push({ li, brace: [x, z], y: L, t: 'brace' }));
  });
  const barM = new THREE.InstancedMesh(box, std({ color: 0xffffff, roughness: 0.6, metalness: 0.3 }), bars.length); barM.castShadow = barM.receiveShadow = true; scaff.add(barM);
  bars.forEach((b, k) => barM.setColorAt(k, col.set(b.t === 'board' || b.t === 'toe' ? 0x9c7a50 : b.t === 'plate' ? 0x6a6e74 : 0x9aa0a6)));
  const e3 = new THREE.Euler();
  const setScaffold = (lifts) => {
    const top = LIFTS[Math.max(0, lifts - 1)] + 1.1;
    stds.forEach(([x, z], k) => setI(poleM, k, x, HOUSE_Y + top / 2 - 0.15, z, 1, top + 0.3, 1)); poleM.instanceMatrix.needsUpdate = true;
    bars.forEach((b, k) => {
      const on = b.li < lifts;
      if (b.t === 'plate') { const f = b.fixed; setI(barM, k, f[0], HOUSE_Y - 0.12, f[2], f[3], f[4], f[5]); return; }
      if (b.t === 'brace') { // diagonal across the outer face, one per lift
        const len = Math.hypot(W + 2 * OUT, 1.9); e3.set(0, 0, Math.atan2(1.9, W + 2 * OUT)); q.setFromEuler(e3);
        m4.compose(v3.set(b.brace[0], HOUSE_Y + b.y - 0.95, b.brace[1] + Math.sign(b.brace[1]) * 0.05), q, s3.set(on ? len : 1e-4, on ? 0.05 : 1e-4, on ? 0.05 : 1e-4)); barM.setMatrixAt(k, m4); return;
      }
      const [cx, cz, len, rot] = b.s;
      const th = b.t === 'board' ? [len + 0.2, 0.05, OUT - IN + 0.1] : b.t === 'toe' ? [len, 0.15, 0.03] : [len + 0.1, 0.05, 0.05];
      setI(barM, k, cx, HOUSE_Y + b.y, cz, on ? th[0] : 0, on ? th[1] : 0, on ? th[2] : 0, rot ? Math.PI / 2 : 0);
    }); barM.instanceMatrix.needsUpdate = true;
  };
  const props = new THREE.Group(); hero.add(props);

  // ---------- the tower that replaces the house: brick ground floor with a glazed entrance, brick body with recessed windows, parapet, plant
  const tf = towerFacade();
  const towerMatFor = (oy) => worldUV(std({ map: tf.map, normalMap: tf.normal, normalScale: new THREE.Vector2(1.3, 1.3), emissiveMap: tf.emissive, emissive: 0xffffff, emissiveIntensity: 0, roughnessMap: tf.rm, metalnessMap: tf.rm, roughness: 1, metalness: 1 }), 12.8, 12.8, 0, oy);
  const PODH = 4.2, TW = 17, TD = 12, TFLOORS = 10, FH = 3.2, TZ = HZ - 2;
  const heroTowerMat = towerMatFor(-(LAWN_Y + PODH) - 12.8 * 4);
  const capMat = std({ color: 0xd8d0c0, roughness: 0.7 });
  const shopMat = std({ color: 0x8fa4bb, roughness: 0.08, metalness: 0.85, emissive: 0xffd2a0, emissiveIntensity: 0 });
  const tg = new THREE.Group(); tg.position.set(0, 0, TZ); scene.add(tg);
  const plantMat = std({ color: 0x8b9096, roughness: 0.6, metalness: 0.4 }), crownMat = std({ color: 0xd49a3a, emissive: 0xd49a3a, emissiveIntensity: 0.25, metalness: 0.85, roughness: 0.3 });
  const podium = new THREE.Mesh(box, wallMat), entry = new THREE.Mesh(box, shopMat), canopyE = new THREE.Mesh(box, crownMat), body = new THREE.Mesh(box, heroTowerMat), tcap = new THREE.Mesh(box, capMat), plant = new THREE.Mesh(box, plantMat), crown = new THREE.Mesh(box, crownMat);
  [podium, entry, canopyE, body, tcap, plant, crown].forEach((m) => { m.castShadow = m.receiveShadow = true; m.visible = false; tg.add(m); });
  entry.scale.set(6, 3.3, 0.5); entry.position.set(0, LAWN_Y + 1.7, (TD + 0.6) / 2 + 0.05); canopyE.scale.set(7.6, 0.22, 1.9); canopyE.position.set(0, LAWN_Y + 3.55, (TD + 0.6) / 2 + 0.85);

  // ---------- the estate: semis, short terraces and detached homes fronting curved roads
  const hf = houseFacade();
  const houseMat = std({ map: hf.map, emissiveMap: hf.emissive, emissive: 0xffffff, emissiveIntensity: 0, roughness: 0.85 });
  houseMat.onBeforeCompile = (sh) => {
    sh.uniforms.tMask = { value: hf.mask };
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nattribute float aOff; varying float vGold;')
      .replace('#include <uv_vertex>', '#include <uv_vertex>\nvGold = step(1.5, aOff);\n#ifdef USE_MAP\nvMapUv = vec2(vMapUv.x * 0.5 + fract(aOff), vMapUv.y);\n#endif\n#ifdef USE_EMISSIVEMAP\nvEmissiveMapUv = vec2(vEmissiveMapUv.x * 0.5 + fract(aOff), vEmissiveMapUv.y);\n#endif');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform sampler2D tMask; varying float vGold;')
      .replace('#include <map_fragment>', 'vec4 sdc = texture2D(map, vMapUv); float bm = texture2D(tMask, vMapUv).r; diffuseColor.rgb *= sdc.rgb * mix(vec3(1.0), vColor, bm);')
      .replace('#include <color_fragment>', '');
    litVariation(sh);
  };
  houseMat.customProgramCacheKey = () => 'houseAtlas';
  const towerMat = towerMatFor(-LAWN_Y); towerMat.userData.litVar = true;
  const baseLin = lin(0xc4b8ae), redLin = lin(0x96463a);
  const TONES = [0xa4533a, 0x9a4b36, 0x8c4432, 0xa85a44, 0x93503c, 0x9e5240];
  const ROOFS = [0xffffff, 0xffffff, 0xd8a07e, 0xc6896c, 0xcfd4dc];
  const rows = [], units = [], occ = [];
  const S = [100, -68], RD = [0.8, 0.6], RN = [-0.6, 0.8];
  const railDist = (x, z) => Math.abs((x - S[0]) * RN[0] + (z - S[1]) * RN[1]);
  const PARK = [-112, -10, 18]; // village green
  const heroZone = (x, z) => x > -19 && x < 19 && z > -17 && z < 13;
  const zoneOK = (x, z) => Math.hypot(x, z) < LIM && Math.hypot(x - S[0], z - S[1]) > 50 && railDist(x, z) > 15 && Math.hypot(x - PARK[0], z - PARK[1]) > PARK[2] + 4 && !heroZone(x, z);
  const loc = (r, lx, lz) => [r.x + lx * Math.cos(r.ry) + lz * Math.sin(r.ry), r.z - lx * Math.sin(r.ry) + lz * Math.cos(r.ry)];
  const free = (x, z, rr) => occ.every(([ox, oz, or]) => Math.hypot(x - ox, z - oz) > rr + or);
  const mkRow = (x, z, ry, n, uw, d, g, extra = {}) => {
    const L = n * uw, r = { x, z, ry, n, uw, L, d, g, h: 5.2 + rand() * 0.5, back: 9, rh: 2.3 + rand() * 0.6, tone: TONES[(rand() * TONES.length) | 0], roof: ROOFS[(rand() * ROOFS.length) | 0], hedge: rand() < 0.6, ...extra };
    return r;
  };
  const tryRow = (r, check = true) => {
    if (check) {
      const pts = [[-r.L / 2, r.d / 2], [r.L / 2, r.d / 2], [-r.L / 2, -r.d / 2], [r.L / 2, -r.d / 2], [0, 0]].map(([a, b]) => loc(r, a, b));
      if (!pts.every(([x, z]) => zoneOK(x, z) && edgeDist(x, z) > PAVE + 1.6 && clearOfLens(x, z, 7))) return false;
      for (let k = 0; k < r.n; k++) { const [x, z] = loc(r, -r.L / 2 + r.uw * (k + 0.5), 0); if (!free(x, z, Math.max(r.uw, r.d) / 2 + 0.6)) return false; }
      const [bx, bz] = loc(r, 0, -(r.d / 2 + r.back)); if (edgeDist(bx, bz) < 2.5 || !free(bx, bz, 2)) r.back = 3.5;
    }
    for (let k = 0; k < r.n; k++) { const [x, z] = loc(r, -r.L / 2 + r.uw * (k + 0.5), 0); occ.push([x, z, Math.max(r.uw, r.d) / 2 + 0.6]); }
    const [bx, bz] = loc(r, 0, -(r.d / 2 + r.back / 2)); occ.push([bx, bz, Math.min(r.L, r.back) / 2]);
    rows.push(r); return true;
  };
  const pickRow = () => { const t = rand(); return t < 0.28 ? [1, 8 + rand() * 1.2, 6.8 + rand() * 0.6] : t < 0.68 ? [2, 5.6 + rand() * 0.4, 7.2] : [3 + (rand() < 0.5 ? 1 : 0), 5.0 + rand() * 0.3, 7.8]; };
  // hero street: two detached neighbours (they give way to the tower) and a terrace behind
  tryRow(mkRow(-12.2, HZ, 0, 1, 8.2, 6.6, 3.2, { sink: true, tone: 0xa4533a, roof: 0xffffff, hedge: true }), false);
  tryRow(mkRow(12.2, HZ, 0, 1, 8.4, 6.6, 3.2, { sink: true, tone: 0x9a4b36, roof: 0xffffff, hedge: true }), false);
  tryRow(mkRow(0, -8.6, Math.PI, 4, 5.3, 7.6, 9.6, { tone: 0x8c4432, back: 4, sink: true, bare: true }), false);
  for (const r of roads) for (const s of [-1, 1]) {
    let a = 5 + rand() * 4;
    while (a < r.len - 6) {
      const [n, uw, d] = pickRow(), L = n * uw, g = 3.6 + rand() * 1.8, am = a + L / 2; if (am > r.len - 4) break;
      const [px, pz, tx, tz] = along(r, am), nx = -tz * s, nzz = tx * s, off = r.half + PAVE + g + d / 2;
      const row = mkRow(px + nx * off, pz + nzz * off, Math.atan2(-nx, -nzz), n, uw, d, g);
      a += tryRow(row) ? L + 1.6 + rand() * 1.6 : 3;
    }
    if (r.head && s > 0) for (let k = 0; k < 7; k++) {
      const an = k / 7 * Math.PI * 2, dx = Math.cos(an), dz = Math.sin(an), [n, uw, d] = rand() < 0.5 ? [1, 8.2, 7] : [2, 5.6, 7.2], g = 4.5;
      const off = r.R + PAVE + g + d / 2, row = mkRow(r.hx + dx * off, r.hz + dz * off, Math.atan2(-dx, -dz), n, uw, d, g);
      if (segDist(r, r.hx + dx * (r.R + 3), r.hz + dz * (r.R + 3)) < r.half + 1) continue; tryRow(row);
    }
  }
  { const pm = KEYS.slice(6).map((k) => { const c = probe.clone(); c.position.set(...k[1]); c.lookAt(...k[2]); c.updateMatrixWorld(); return c; });
    const shown = (x, z) => pm.every((c) => { v3.set(x, 1, z).project(c); return v3.z < 1 && Math.abs(v3.x) < 0.75 && v3.y > (mobile ? -0.15 : -0.8) && v3.y < 0.62 && (mobile || v3.x > 0.05); });
    let gold = 0; rows.forEach((r) => { const d0 = Math.hypot(r.x, r.z); if (!r.sink && d0 > 40 && d0 < 200 && gold < 6 && rand() < 0.12 && shown(r.x, r.z)) { r.gold = true; gold++; } }); }
  rows.forEach((r) => { for (let k = 0; k < r.n; k++) units.push({ r, k, lx: -r.L / 2 + r.uw * (k + 0.5), v: rand() < 0.5 ? 0 : 0.5, tone: r.n > 2 && rand() < 0.3 ? TONES[(rand() * TONES.length) | 0] : r.tone }); });
  const houseGeo = box.clone(), aOff = new Float32Array(units.length); units.forEach((u, k) => { aOff[k] = u.v + (u.r.gold ? 2 : 0); }); houseGeo.setAttribute('aOff', new THREE.InstancedBufferAttribute(aOff, 1));
  const houseM = inst(houseGeo, houseMat, units.length);
  const roofM = inst(prismGeometry(), slateMat, rows.length), gableM = inst(gableTriGeometry(), wallMat, rows.length);
  const chims = []; rows.forEach((r, ri) => { if (r.n === 1) chims.push([ri, r.L / 2 - 1.2]); else for (let k = 1; k < r.n; k++) chims.push([ri, -r.L / 2 + r.uw * k]); });
  const chimM = inst(box, wallMat, chims.length);
  const blobM = inst(new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ map: blobTex(), transparent: true, depthWrite: false, opacity: renderer.shadowMap.enabled ? 0.3 : 0.55, color: 0x000000, polygonOffset: true, polygonOffsetFactor: -2 }), rows.length + 1, false, false);
  const tint = (hex, ref) => { const c = lin(hex); return new THREE.Color(Math.min(4, c.r / ref.r), Math.min(4, c.g / ref.g), Math.min(4, c.b / ref.b)); };
  units.forEach((u, k) => houseM.setColorAt(k, tint(u.tone, baseLin)));
  rows.forEach((r, k) => { roofM.setColorAt(k, col.set(r.roof)); gableM.setColorAt(k, tint(r.tone, redLin)); });
  chims.forEach(([ri], k) => chimM.setColorAt(k, tint(rows[ri].tone, redLin)));
  let sunk = -1;
  const placeHouses = (sink) => {
    if (Math.abs(sink - sunk) < 1e-3) return; sunk = sink;
    units.forEach((u, k) => { const r = u.r, dy = r.sink ? -sink * 12 : 0, [x, z] = loc(r, u.lx, 0); setI(houseM, k, x, LAWN_Y + r.h / 2 + dy, z, r.uw, r.h, r.d, r.ry); });
    rows.forEach((r, k) => {
      const dy = r.sink ? -sink * 12 : 0;
      setI(roofM, k, r.x, LAWN_Y + r.h + dy, r.z, r.L + 0.5, r.rh, r.d + 0.6, r.ry); setI(gableM, k, r.x, LAWN_Y + r.h + dy, r.z, r.L - 0.01, r.rh, r.d - 0.02, r.ry);
      setI(blobM, k, r.x, LAWN_Y + 0.02, r.z, r.sink && sink > 0.99 ? 0 : r.L + 3.5, 1, r.d + 3.5, r.ry);
    });
    chims.forEach(([ri, lx], k) => { const r = rows[ri], [x, z] = loc(r, lx, -0.6), dy = r.sink ? -sink * 12 : 0; setI(chimM, k, x, LAWN_Y + r.h + r.rh * 0.75 + dy, z, 0.6, 1.9, 0.7, r.ry); });
    [houseM, roofM, gableM, chimM, blobM].forEach((m) => { m.instanceMatrix.needsUpdate = true; });
  };
  setI(blobM, rows.length, 0, LAWN_Y + 0.02, HZ, W + 4, 1, D + 4);
  // front paths, boundary hedges / low brick walls, close-boarded back fences
  const paths = [], hedges = [], walls = [], fences = [];
  units.forEach((u) => {
    if (u.r.bare) return;
    const r = u.r, door = u.lx + (u.v ? -0.27 : 0.27) * r.uw, fz = r.d / 2 + r.g - 0.35, seg = (a, b) => { if (b - a < 0.3) return; if (r.hedge) hedges.push([r, (a + b) / 2, fz, b - a, 0.6, 0.84]); else walls.push([r, (a + b) / 2, fz, b - a]); };
    paths.push([r, door, r.d / 2 + r.g / 2, 1.1, r.g]); seg(u.lx - r.uw / 2, door - 0.6); seg(door + 0.6, u.lx + r.uw / 2);
  });
  rows.forEach((r) => {
    if (r.sink) return;
    hedges.push([r, 0, -(r.d / 2 + r.back), r.L + 0.6, 0.45, 1.2]);
    [-r.L / 2 - 0.3, r.L / 2 + 0.3].forEach((lx) => hedges.push([r, lx, -(r.d / 2 + r.back / 2), 0.45, r.back, 1.2]));
    for (let k = 1; k < r.n; k++) hedges.push([r, -r.L / 2 + r.uw * k, -(r.d / 2 + r.back / 2), 0.35, r.back, 1.0]);
  });
  const earlyEdge = (x, z) => probes.some((c) => { v3.set(x, 0.6, z); if (v3.distanceTo(c.position) > 60) return false; v3.project(c); return v3.z < 1 && Math.abs(v3.x) < 1.1 && Math.abs(v3.y) < 1.1 && Math.abs(v3.x) > 0.6; });
  for (let i = hedges.length - 1; i >= 0; i--) { const [r, lx, lz] = hedges[i], [x, z] = loc(r, lx, lz); if (!clearOfLens(x, z, 6) || earlyEdge(x, z)) hedges.splice(i, 1); }
  const pathM = inst(box, paveMat, paths.length, false);
  paths.forEach(([r, lx, lz, sx, sz], k) => { const [x, z] = loc(r, lx, lz); setI(pathM, k, x, LAWN_Y + 0.02, z, sx, 0.04, sz, r.ry); });
  const hedgeM = inst(box, std({ color: 0x55663f, roughness: 0.95, normalMap: normalTex(lt, 3) }), hedges.length);
  hedges.forEach(([r, lx, lz, sx, sz, h], k) => { const [x, z] = loc(r, lx, lz); setI(hedgeM, k, x, LAWN_Y + h / 2, z, sx, h, sz, r.ry); });
  const lowM = inst(box, wallMat, walls.length);
  walls.forEach(([r, lx, lz, len], k) => { const [x, z] = loc(r, lx, lz); setI(lowM, k, x, LAWN_Y + 0.3, z, len, 0.6, 0.24, r.ry); lowM.setColorAt(k, tint(r.tone, redLin)); });
  const goldRows = rows.filter((r) => r.gold);
  const outM = inst(box, std({ color: 0xd49a3a, emissive: 0xd49a3a, emissiveIntensity: 0.35, roughness: 0.5 }), goldRows.length * 4, false, false); outM.visible = false;
  goldRows.forEach((r, k) => { const z0 = -(r.d / 2 + r.back), z1 = r.d / 2 + r.g - 0.1, x0 = r.L / 2 + 0.6; [[0, z1, 2 * x0 + 0.6, 0.6], [0, z0, 2 * x0 + 0.6, 0.6], [-x0, (z0 + z1) / 2, 0.6, z1 - z0], [x0, (z0 + z1) / 2, 0.6, z1 - z0]].forEach(([lx, lz, sx, sz], j) => { const [x, z] = loc(r, lx, lz); setI(outM, k * 4 + j, x, LAWN_Y + 0.06, z, sx, 0.12, sz, r.ry); }); });

  // ---------- station quarter: rail line, platforms and two mid-rise brick blocks
  const ry0 = Math.atan2(RD[0], RD[1]);
  const towers = [{ x: S[0] + RN[0] * -25, z: S[1] + RN[1] * -25, f: 6, w: 22, d: 12, ry: ry0, t: 0xffffff }, { x: S[0] + RN[0] * 25 + RD[0] * 16, z: S[1] + RN[1] * 25 + RD[1] * 16, f: 5, w: 17, d: 12, ry: ry0 + Math.PI, t: 0xf0d0b8 }];
  const towerM = inst(box, towerMat, towers.length), podM = inst(box, wallMat, towers.length), entM = inst(box, shopMat, towers.length, false), tcapM = inst(box, capMat, towers.length * 2);
  towers.forEach((t, k) => { towerM.setColorAt(k, col.set(t.t)); });
  const misc = []; // [x,y,z,sx,sy,sz,ry,colour]
  const RL = mobile ? 230 : 380;
  misc.push([S[0], 0.16, S[1], 8.5, 0.3, RL, ry0, 0x6f6a62]);
  [-2.6, -1.2, 1.2, 2.6].forEach((o) => misc.push([S[0] + RN[0] * o, 0.38, S[1] + RN[1] * o, 0.09, 0.14, RL, ry0, 0x9ea3a8]));
  [-1, 1].forEach((s2) => { misc.push([S[0] + RN[0] * s2 * 6.3, 0.5, S[1] + RN[1] * s2 * 6.3, 4, 0.9, 110, ry0, 0xbab4a8]); misc.push([S[0] + RN[0] * s2 * 6.6, 4.4, S[1] + RN[1] * s2 * 6.6, 4.8, 0.25, 60, ry0, 0x3e4450]); });
  misc.push([S[0] + RN[0] * -13, 3.2, S[1] + RN[1] * -13 + 0, 9, 6.4, 22, ry0, 0x9a5a40]);
  const miscM = inst(box, std({ color: 0xffffff, roughness: 0.75, metalness: 0.1 }), misc.length);
  misc.forEach(([x, y, z, sx, sy, sz, ry, c], k) => { setI(miscM, k, x, LAWN_Y + y, z, sx, sy, sz, ry); miscM.setColorAt(k, col.set(c)); });
  const growTowers = (g) => {
    towers.forEach((t, k) => {
      const s2 = smooth(k * 0.2, 0.7 + k * 0.2, g), ph = PODH * Math.min(1, s2 * 3), bh = t.f * FH * clamp((s2 - 0.33) / 0.67), fx = Math.sin(t.ry), fz = Math.cos(t.ry);
      setI(podM, k, t.x, LAWN_Y + ph / 2, t.z, s2 ? t.w + 0.6 : 0, ph, t.d + 0.6, t.ry);
      setI(towerM, k, t.x, LAWN_Y + PODH + bh / 2, t.z, bh ? t.w : 0, bh, t.d, t.ry);
      setI(entM, k, t.x + fx * (t.d / 2 + 0.35), LAWN_Y + 1.7, t.z + fz * (t.d / 2 + 0.35), s2 > 0.33 ? 5 : 0, 3.3, 0.5, t.ry);
      setI(tcapM, k * 2, t.x, LAWN_Y + PODH + bh + 0.4, t.z, bh ? t.w + 0.4 : 0, 0.8, t.d + 0.4, t.ry);
      setI(tcapM, k * 2 + 1, t.x + 2, LAWN_Y + PODH + bh + 1.4, t.z, bh ? 5 : 0, 2, 4, t.ry);
    });
    towerM.instanceMatrix.needsUpdate = podM.instanceMatrix.needsUpdate = entM.instanceMatrix.needsUpdate = tcapM.instanceMatrix.needsUpdate = true;
  };

  // ---------- trees: three species, street trees, gardens, park
  const trees = [];
  const addTree = (x, z, s, sp, check = true) => { if (check && (!clearOfLens(x, z, 5.5) || inCopy(x, z, 8 * s) || edgeDist(x, z) < 0.3 || !free(x, z, 1.4) || Math.hypot(x, z) > LIM + 30)) return; trees.push({ x, z, s, sp, r: rand() * 6 }); };
  const spPick = () => { const t = rand(); return t < 0.5 ? 'round' : t < 0.75 ? 'broad' : 'column'; };
  rows.forEach((r) => {
    if (r.sink) return;
    if (r.n <= 2 && rand() < 0.45) { const [x, z] = loc(r, (rand() < 0.5 ? -1 : 1) * (r.L / 2 - 1.2), r.d / 2 + r.g * 0.5); addTree(x, z, 0.7 + rand() * 0.25, rand() < 0.5 ? 'column' : 'round'); }
    if (rand() < 0.6) { const [x, z] = loc(r, (rand() - 0.5) * r.L, -(r.d / 2 + r.back * 0.65)); addTree(x, z, 0.85 + rand() * 0.35, spPick()); }
  });
  roads.filter((r) => r.lanes).forEach((r) => { for (let a = 10; a < r.len; a += 38) { const [x, z, tx, tz] = along(r, a), s = ((a / 24) | 0) % 2 ? 1 : -1, o = r.half + 1.1; const X = x - tz * s * o, Z = z + tx * s * o; if (edgeDist(X, Z, r) > 1.5) addTree(X, Z, 0.75 + rand() * 0.5, rand() < 0.6 ? 'round' : 'column'); } });
  for (let n = 0; n < (mobile ? 8 : 14); n++) { const an = rand() * Math.PI * 2, rr = PARK[2] - 2 + rand() * 3; addTree(PARK[0] + Math.cos(an) * rr, PARK[1] + Math.sin(an) * rr, 1 + rand() * 0.5, spPick()); }
  let wood = 0; const WOOD = mobile ? 34 : 110;
  for (let gx = -LIM; gx < LIM && wood < WOOD; gx += 13) for (let gz = -LIM; gz < LIM && wood < WOOD; gz += 13) {
    const x = gx + (rand() - 0.5) * 9, z = gz + (rand() - 0.5) * 9;
    if (rand() > 0.32 || edgeDist(x, z) < 9 || Math.hypot(x - S[0], z - S[1]) < 45 || railDist(x, z) < 10 || !free(x, z, 5)) continue;
    const n0 = trees.length; addTree(x, z, 0.65 + rand() * 0.85, spPick()); if (trees.length > n0) { wood++; occ.push([x, z, 2.5]); }
  }
  const trunkM = inst(new THREE.CylinderGeometry(0.2, 0.36, 4.6, 8).translate(0, 2.3, 0), std({ color: 0x5f5044, roughness: 0.95 }), trees.length);
  const leafMat = std({ color: 0xffffff, vertexColors: true, roughness: 0.8 });
  const seg = mobile ? 9 : 15;
  const canopy = {}; Object.keys(SPECIES).forEach((sp) => { const list = trees.filter((t) => t.sp === sp); canopy[sp] = { list, mesh: inst(canopyGeo(SPECIES[sp], seg), leafMat, list.length) }; });
  const greens = [0x6a7e48, 0x72844e, 0x627646, 0x7a8652, 0x667a52, 0x808a56];
  trees.forEach((t, k) => { q.setFromAxisAngle(Y, t.r); m4.compose(v3.set(t.x, LAWN_Y, t.z), q, s3.set(t.s, t.s * (0.9 + rand() * 0.2), t.s)); trunkM.setMatrixAt(k, m4); t.m = m4.clone(); });
  Object.values(canopy).forEach(({ list, mesh }) => list.forEach((t, k) => { mesh.setMatrixAt(k, t.m); mesh.setColorAt(k, col.set(greens[(rand() * greens.length) | 0])); }));

  const tblob = inst(new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2), blobM.material, trees.length, false, false);
  trees.forEach((t, k) => setI(tblob, k, t.x, LAWN_Y + 0.025, t.z, 5.5 * t.s, 1, 5.5 * t.s));

  // ---------- street lights with glow and light pools
  const lamps = [];
  roads.forEach((r) => { for (let a = 8; a < r.len - 4; a += 30) { const [x, z, tx, tz] = along(r, a), s = ((a / 30) | 0) % 2 ? 1 : -1, o = r.half + 2.0, X = x - tz * s * o, Z = z + tx * s * o; if (Math.hypot(X, Z) > LIM + 20 || edgeDist(X, Z, r) < 1 || !clearOfLens(X, Z, 4) || inCopy(X, Z, 7)) continue; lamps.push([X, Z, -tz * s, tx * s]); } });
  const poleL = inst(new THREE.CylinderGeometry(0.07, 0.1, 7, 6).translate(0, 3.5, 0), std({ color: 0x3a3f48, metalness: 0.6, roughness: 0.5 }), lamps.length, true, false);
  const headMat = std({ color: 0x2a2e36, emissive: 0xffd9a0, emissiveIntensity: 0, roughness: 0.4 });
  const headL = inst(box, headMat, lamps.length, false, false);
  const glowMat = new THREE.MeshBasicMaterial({ map: glowTex(), color: 0xffc27a, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending });
  const glowL = inst(new THREE.SphereGeometry(2.4, 10, 8), glowMat, lamps.length, false, false);
  const poolMat = new THREE.MeshBasicMaterial({ map: glowTex(), color: 0xffb86a, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending, polygonOffset: true, polygonOffsetFactor: -3 });
  const poolL = inst(new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2), poolMat, lamps.length, false, false);
  lamps.forEach(([x, z, nx, nz], k) => { setI(poleL, k, x, PAVE_Y, z, 1, 1, 1); const hx = x - nx * 0.6, hz = z - nz * 0.6; setI(headL, k, hx, PAVE_Y + 6.95, hz, 0.5, 0.1, 0.28); setI(glowL, k, hx, PAVE_Y + 6.7, hz, 1, 1, 1); setI(poolL, k, hx, PAVE_Y + 0.03, hz, 13, 1, 13); });
  glowL.visible = poolL.visible = false;

  // ---------- traffic (UK: keep left), only once the camera has lifted away
  const drive = roads.filter((r) => r.half >= 3.6), NC = 0, cars = [];
  const carCols = [0x1b2a4e, 0xe8e4da, 0x7a1f1a, 0x3b3f46, 0x161618, 0xa7a9ad, 0x23465e, 0xcfd2d6];
  for (let n = 0; n < NC; n++) cars.push({ r: drive[(rand() * drive.length) | 0], o: rand() * 2000, v: 7 + rand() * 5, dir: rand() < 0.5 ? 1 : -1, c: carCols[(rand() * carCols.length) | 0] });
  const carM = inst(box, std({ roughness: 0.28, metalness: 0.55, color: 0xffffff }), NC), cabM = inst(box, std({ color: 0x18202c, roughness: 0.08, metalness: 0.9 }), NC, false);
  const wheelM = inst(new THREE.CylinderGeometry(0.33, 0.33, 0.24, 10).rotateZ(Math.PI / 2), std({ color: 0x141414, roughness: 0.8 }), NC * 4, false, false);
  const lightM = inst(box, new THREE.MeshBasicMaterial({ color: 0xffffff }), NC * 2, false, false);
  cars.forEach((c, k) => { carM.setColorAt(k, col.set(c.c)); lightM.setColorAt(k * 2, col.set(0xfff3d6)); lightM.setColorAt(k * 2 + 1, col.set(0xff2a1a)); });
  let trafficOn = false;
  const placeCars = (t) => {
    cars.forEach((c, k) => {
      const len = c.r.len - 8, s = (((c.o + c.v * t) % len) + len) % len + 4, a = c.dir > 0 ? s : c.r.len - s;
      const [px, pz, tx0, tz0] = along(c.r, a), tx = tx0 * c.dir, tz = tz0 * c.dir, lo = c.r.half * 0.45;
      const x = px + tz * lo, z = pz - tx * lo, ry = Math.atan2(tx, tz), on = trafficOn ? 1 : 0, rx = Math.cos(ry), rz = -Math.sin(ry);
      setI(carM, k, x, ROAD_Y + 0.58, z, 1.8 * on, 0.62 * on, 4.3 * on, ry); setI(cabM, k, x - tx * 0.2, ROAD_Y + 1.14, z - tz * 0.2, 1.6 * on, 0.52 * on, 2.3 * on, ry);
      [[1, 1.35], [-1, 1.35], [1, -1.35], [-1, -1.35]].forEach(([sx, sf], w) => setI(wheelM, k * 4 + w, x + rx * sx * 0.82 + tx * sf, ROAD_Y + 0.33, z + rz * sx * 0.82 + tz * sf, on, on, on, ry));
      setI(lightM, k * 2, x + tx * 2.16, ROAD_Y + 0.66, z + tz * 2.16, 1.5 * on, 0.14 * on, 0.04 * on, ry); setI(lightM, k * 2 + 1, x - tx * 2.16, ROAD_Y + 0.7, z - tz * 2.16, 1.5 * on, 0.12 * on, 0.04 * on, ry);
    });
    carM.instanceMatrix.needsUpdate = cabM.instanceMatrix.needsUpdate = wheelM.instanceMatrix.needsUpdate = lightM.instanceMatrix.needsUpdate = true;
  };
  placeCars(0);

  // phones: the masterplan model is tinted on purpose (cool ivory walls, navy-slate roofs, sage lawns, gold accents), not bare clay
  const MC = (desk, phone) => (mobile ? phone : desk);
  [[wallMat, MC(0xf2ede4, 0xe8ebf2)], [slateMat, MC(0xe4ddd1, 0x3e5283)], [lawnMat, MC(0xb3bea4, 0xb9c4a8)], [paveMat, 0xe8e2d6], [concMat, 0xe8e2d6], [markM.material, 0xd49a3a],
   [capMat, 0xf2ede4], [shopMat, 0xc9d2dc], [plantMat, 0xe8e2d6], [crownMat, 0xd49a3a], [hedgeM.material, 0x9aa98c],
   [leafMat, 0xf6f3ec], [trunkM.material, 0xf0ece4], [poleL.material, 0xdcd6cb], [headMat, 0xf2ede4], [miscM.material, 0xcfc8bb]].forEach(([mt, hx]) => modelize(mt, hx));
  const GRID = 'mix(vec3(0.33, 0.37, 0.44), uModelCol, smoothstep(0.3, 0.6, texture2D(roughnessMap, vRoughnessMapUv).g))';
  modelize(towerMat, 0xf2ede4, GRID); modelize(heroTowerMat, 0xf4efe6, GRID);
  // phones: the dark parts of the facade atlas (roofs, glazing, doors) read as navy on the model, the walls as cool ivory
  modelize(houseMat, MC(0xf4efe6, 0xedf0f6), mobile ? 'mix(vec3(0.05, 0.09, 0.22), uModelCol, smoothstep(0.04, 0.16, dot(sdc.rgb, vec3(0.3, 0.59, 0.11))))' : 'uModelCol'); modelize(asphMat, 0x13275a, 'mix(uModelCol, vec3(0.807, 0.757, 0.672), step(0.58, abs(vLat)))');
  const posCurve = new THREE.CatmullRomCurve3(KEYS.map((k) => new THREE.Vector3(...k[1])), false, 'centripetal');
  const tgtCurve = new THREE.CatmullRomCurve3(KEYS.map((k) => new THREE.Vector3(...k[2])), false, 'centripetal');
  const keyT = (p) => { for (let i = 0; i < KEYS.length - 1; i++) if (p <= KEYS[i + 1][0]) { const a = KEYS[i][0], b = KEYS[i + 1][0], u = (p - a) / (b - a); return (i + smooth(0, 1, u) * 0.5 + u * 0.5) / (KEYS.length - 1); } return 1; };
  const wantPos = new THREE.Vector3(), wantTgt = new THREE.Vector3(), curTgt = new THREE.Vector3();

  // ---------- state per progress (stage 1: 0-.33 house, stage 2: .33-.67 tower, stage 3: the estate at golden hour)
  let P = 0, dirty = true;
  function apply(p) {
    const built = lerp(2.25, EAVES, smooth(0, 0.19, p));
    const c = Math.floor(built / BH + 1e-6), frac = built / BH - c, hq = c * BH;
    rects.forEach((r, k) => { const vis = clamp(hq - r.v0, 0, r.v1 - r.v0), [x, z, ry] = place(r.name, r.u); setI(wallM, k, x, HOUSE_Y + r.v0 + vis / 2, z, vis ? r.l : 0, vis, vis ? T : 0, ry); }); wallM.instanceMatrix.needsUpdate = true;
    const laying = built < EAVES - 1e-3, vy = hq + BH / 2, n = laying ? Math.floor(course.length * frac) : 0;
    course.forEach((b, k) => { const on = k < n && !inOpen(b.name, b.u, vy); const [x, z, ry] = place(b.name, b.u); setI(brickM, k, x, HOUSE_Y + vy, z, on ? 0.215 : 0, on ? 0.065 : 0, on ? T * 0.9 : 0, ry); }); brickM.instanceMatrix.needsUpdate = true;
    deck.visible = built > 3.05;
    showOpenings(built);
    const gIn = smooth(0.19, 0.22, p), rIn = smooth(0.215, 0.26, p);
    gables.forEach((g) => { g.scale.y = Math.max(1e-4, gIn); g.visible = gIn > 0; });
    slopes.visible = rIn > 0; slopes.position.y = (1 - rIn) * 5;
    const sOut = smooth(0.255, 0.29, p);
    scaff.visible = sOut < 1; scaff.scale.y = Math.max(1e-4, 1 - sOut);
    setScaffold(built < 2.6 ? 1 : built < 3.9 ? 2 : 3);
    props.visible = sOut < 1; props.scale.set(1 - sOut + 1e-4, 1 - sOut + 1e-4, 1 - sOut + 1e-4);
    const soilOut = smooth(0.26, 0.3, p); soil.visible = soilOut < 1; soil.scale.set(W + 6, 0.08, D + 5.5); soil.position.y = LAWN_Y - 0.03 - soilOut * 0.1;
    // the house and its two neighbours sink away cleanly, then the podium and tower rise on the cleared plot
    const sink = smooth(0.335, 0.39, p); hero.position.y = -sink * 12; hero.visible = sink < 1; placeHouses(sink);
    const pod = smooth(0.39, 0.45, p), tH = smooth(0.44, 0.6, p) * TFLOORS * FH;
    podium.visible = pod > 0; entry.visible = canopyE.visible = pod > 0.98;
    if (pod > 0) { const ph = PODH * pod; podium.scale.set(TW + 0.6, ph, TD + 0.6); podium.position.y = LAWN_Y + ph / 2; }
    body.visible = tcap.visible = plant.visible = crown.visible = tH > 0.05;
    if (body.visible) {
      body.scale.set(TW, tH, TD); body.position.y = LAWN_Y + PODH + tH / 2;
      tcap.scale.set(TW + 0.5, 0.9, TD + 0.5); tcap.position.y = LAWN_Y + PODH + tH + 0.45;
      crown.scale.set(TW + 0.3, 0.4, TD + 0.3); crown.position.y = LAWN_Y + PODH + tH - 0.5;
      plant.scale.set(6, 2.2 * smooth(0.58, 0.62, p) + 1e-4, 4); plant.position.set(2, LAWN_Y + PODH + tH + 0.9 + plant.scale.y / 2, -1);
    }
    growTowers(smooth(0.6, 0.9, p));
    // light: warm late afternoon -> golden hour, then the estate becomes a white card masterplan model (uniform crossfade)
    const m = smooth(0.38, 0.48, p), dusk = smooth(0.42, 0.62, p) * 0.6, lampOn = smooth(0.5, 0.62, p);
    uModel.value = m; outM.visible = m > 0.02; sky.material.uniforms.uModel.value = m; if (heroEl) heroEl.style.setProperty('--model', m.toFixed(3));
    glassMat.emissiveIntensity = lerp(0, 1.1, smooth(0.3, 0.6, p));
    heroTowerMat.emissiveIntensity = towerMat.emissiveIntensity = lerp(0, 2.4, smooth(0.5, 0.62, p));
    shopMat.emissiveIntensity = lerp(0, 1.6, smooth(0.5, 0.62, p));
    houseMat.emissiveIntensity = lerp(0, 3, smooth(0.52, 0.62, p));
    headMat.emissiveIntensity = lerp(0, 3, lampOn);
    glowL.visible = false; poolL.visible = lampOn > 0.01; poolMat.opacity = 0.3 * lampOn * (1 - 0.4 * m);
    sun.intensity = lerp(lerp(3.2, 2.4, dusk), 2.5, m); sun.color.setHex(0xffd0a0).lerp(col.setHex(0xff9a5c), dusk).lerp(col2.setHex(0xfff1e0), m);
    hemi.intensity = lerp(0.35, 1.25, m); hemi.color.setHex(0xc4d4f2).lerp(col.setHex(0xffffff), m); hemi.groundColor.setHex(0x5a4a3a).lerp(col.setHex(0xb4ab9c), m);
    envMats.forEach((mt) => { mt.envMapIntensity = (mt === glassMat ? 1.3 : 1) * lerp(1, 0.6, dusk) * lerp(1, 0.45, m); });
    sky.material.uniforms.uDusk.value = dusk;
    scene.fog.color.setHex(0xd2bfa6).lerp(col.setHex(0xc09a8c), dusk).lerp(col2.setHex(0xece6dc), m); sky.material.uniforms.uFog.value.copy(scene.fog.color);
    renderer.toneMappingExposure = lerp(lerp(1.0, 1.5, smooth(0.45, 0.6, p)), 0.92, m);
    scene.fog.density = lerp(0.0045, (mobile ? 0.0014 : 0.0012) * lerp(1, mobile ? 0.45 : 0.6, smooth(0.6, 1, p)), smooth(0.3, 0.5, p));
    const ct = keyT(p); posCurve.getPoint(ct, wantPos); tgtCurve.getPoint(ct, wantTgt);
    const sp = smooth(0.35, 1, p); setShadow(lerp(26, 240, smooth(0.3, 0.9, p)), lerp(0, 40, sp), lerp(HZ, -25, sp));
  }

  // ---------- copy panels: one stage at a time, with hysteresis at the boundaries
  const heroEl = canvas.closest('[data-hero]');
  const beatEls = heroEl ? [...heroEl.querySelectorAll('[data-beat]')] : [], railEls = heroEl ? [...heroEl.querySelectorAll('[data-rail] li')] : [];
  let stage = -1;
  const setStage = (p) => {
    const n = beatEls.length; if (!n) return;
    const raw = p * n, H = 0.06; let s = stage < 0 ? Math.min(n - 1, Math.floor(raw * 0.999)) : stage;
    while (s < n - 1 && raw >= s + 1 + H) s++; while (s > 0 && raw < s - H) s--;
    stage = s;
    beatEls.forEach((b, i) => { b.classList.toggle('is-on', i === s); b.setAttribute('aria-hidden', i === s ? 'false' : 'true'); });
    railEls.forEach((li, i) => li.classList.toggle('is-on', i === s));
  };

  // ---------- size, view offset: subject right of the copy on desktop, above it on phones
  let vw = 1, vh = 1;
  function resize() {
    const r = canvas.getBoundingClientRect(); vw = Math.max(1, r.width | 0); vh = Math.max(1, r.height | 0);
    renderer.setSize(vw, vh, false); camera.aspect = vw / vh;
    if (vw >= 800) camera.setViewOffset(vw * 1.45, vh, 0, 0, vw, vh); else camera.setViewOffset(vw, vh * 1.36, 0, vh * 0.36, vw, vh);
    camera.fov = vw < 800 ? 50 : 40; camera.updateProjectionMatrix(); dirty = true;
  }
  const ro = new ResizeObserver(resize); ro.observe(canvas); resize();

  let visible = true, raf = 0, last = performance.now(), firstDone;
  const t0 = performance.now();
  const ready = new Promise((r) => { firstDone = r; });
  const io = new IntersectionObserver((e) => { visible = e[0].isIntersecting; if (visible) loop(); }, { threshold: 0 }); io.observe(canvas);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) loop(); });
  let first = true;
  function frame(now) {
    raf = 0; if (!visible || document.hidden) return;
    const dt = Math.min(0.1, (now - last) / 1000); last = now;
    const k = still || first ? 1 : 1 - Math.exp(-dt * 7);
    camera.position.lerp(wantPos, k); curTgt.lerp(wantTgt, k); camera.lookAt(curTgt);
    const moving = camera.position.distanceToSquared(wantPos) > 0.0004;
    if (trafficOn) placeCars(still ? (window.__afvT || 40) : (now - t0) / 1000);
    if (dirty || moving || trafficOn) { renderer.render(scene, camera); dirty = false; if (first) { first = false; firstDone(); window.__afvHeroReady = true; } }
    if (!still && (moving || trafficOn)) loop();
  }
  function loop() { if (!raf) raf = requestAnimationFrame(frame); }

  return {
    ready,
    setProgress(p) { P = clamp(p); apply(P); setStage(P); dirty = true; loop(); },
    destroy() { cancelAnimationFrame(raf); ro.disconnect(); io.disconnect(); envRT.dispose(); renderer.dispose(); },
    info: () => ({ calls: renderer.info.render.calls, triangles: renderer.info.render.triangles, rows: rows.length, units: units.length, towers: towers.length + 1, trees: trees.length, lamps: lamps.length, cars: NC, p: P })
  };
}
