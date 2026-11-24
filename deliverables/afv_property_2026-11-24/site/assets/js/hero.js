/* AFV hero: a brick house rises course by course on a real street, becomes a tower, then the camera cranes out
   over a whole neighbourhood at dusk. Procedural PBR (canvas textures + normal maps, sky-built PMREM env),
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
function houseFacade() { // 256x256 = one two-storey frontage
  const [c, g] = cnv(256, 256), [ce, ge] = cnv(256, 256);
  g.fillStyle = '#7f7268'; g.fillRect(0, 0, 256, 256);
  for (let r = 0, y = 0; y < 256; r++, y += 5) for (let x = -(r % 2) * 6; x < 256; x += 12) { const v = 0.8 + R0() * 0.3; g.fillStyle = `rgb(${158 * v | 0},${72 * v | 0},${48 * v | 0})`; g.fillRect(x + 1, y + 1, 11, 4); }
  ge.fillStyle = '#000'; ge.fillRect(0, 0, 256, 256);
  const wins = [[26, 34, 64, 62, 1], [166, 34, 64, 62, 0], [26, 150, 64, 70, 0], [156, 142, 40, 104, 2]];
  wins.forEach(([x, y, w, h, lit]) => {
    if (lit === 2) { g.fillStyle = '#efece5'; g.fillRect(x - 5, y - 6, w + 10, h + 6); g.fillStyle = '#1c2c52'; g.fillRect(x, y, w, h); g.fillStyle = '#8fa4bd'; g.fillRect(x + 8, y + 10, w - 16, 18); return; }
    g.fillStyle = '#d6ccb8'; g.fillRect(x - 6, y - 8, w + 12, 8); g.fillRect(x - 6, y + h, w + 12, 7);
    g.fillStyle = '#f1efe9'; g.fillRect(x, y, w, h);
    const gr = g.createLinearGradient(0, y, 0, y + h); gr.addColorStop(0, '#a9bccf'); gr.addColorStop(0.5, '#4a5d78'); gr.addColorStop(1, '#1c2638');
    g.fillStyle = gr; g.fillRect(x + 5, y + 5, w - 10, h - 10); g.fillStyle = '#f1efe9'; g.fillRect(x + w / 2 - 2, y, 4, h); g.fillRect(x, y + h * 0.38, w, 4);
    ge.fillStyle = lit ? '#ffc98a' : '#e0a060'; ge.fillRect(x + 5, y + 5, w - 10, h - 10);
  });
  return { map: toTex(c), emissive: toTex(ce) };
}
function towerFacade() { // 512px = 12.8 m square: 4 bays x 4 floors, brick spandrels, stone slab edges, aluminium glazing
  const [c, g] = cnv(512, 512), [ce, ge] = cnv(512, 512), [cr, gr] = cnv(512, 512);
  g.fillStyle = '#8a4430'; g.fillRect(0, 0, 512, 512); ge.fillStyle = '#000'; ge.fillRect(0, 0, 512, 512); gr.fillStyle = 'rgb(0,225,0)'; gr.fillRect(0, 0, 512, 512);
  for (let r = 0, y = 0; y < 512; r++, y += 6) for (let x = -(r % 2) * 7; x < 512; x += 14) { const v = 0.8 + R0() * 0.3; g.fillStyle = `rgb(${150 * v | 0},${66 * v | 0},${44 * v | 0})`; g.fillRect(x + 1, y + 1, 13, 5); }
  for (let f = 0; f < 4; f++) {
    const y = f * 128; g.fillStyle = '#d8d1c2'; g.fillRect(0, y, 512, 10);
    for (let b = 0; b < 4; b++) {
      const x = b * 128 + 10, w = 108, gy = y + 18, gh = 72;
      g.fillStyle = '#4b5059'; g.fillRect(x - 3, gy - 3, w + 6, gh + 6);
      const gl = g.createLinearGradient(0, gy, 0, gy + gh); gl.addColorStop(0, '#b3c3d4'); gl.addColorStop(0.55, '#55688a'); gl.addColorStop(1, '#253248');
      g.fillStyle = gl; g.fillRect(x, gy, w, gh); g.fillStyle = '#4b5059'; g.fillRect(x + w / 2 - 2, gy, 4, gh);
      gr.fillStyle = 'rgb(0,30,170)'; gr.fillRect(x, gy, w, gh);
      if (R0() < 0.45) { const t = 0.75 + R0() * 0.25; ge.fillStyle = `rgb(${255 * t | 0},${196 * t | 0},${128 * t | 0})`; ge.fillRect(x, gy, w, gh); }
    }
  }
  return { map: toTex(c), emissive: toTex(ce), rm: toTex(cr, false) };
}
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
const nz = (x, y, z) => (Math.sin(x * 1.7 + y * 2.3) + Math.sin(y * 2.9 + z * 1.3) + Math.sin(z * 2.1 + x * 3.1) + 0.6 * Math.sin(x * 5.3 + z * 4.7 + y * 3.9) + 0.4 * Math.sin(x * 9.1 - y * 7.7 + z * 8.3)) / 3.9;
function canopyGeo(mobile) { // clustered, noise-displaced lobes, two-tone vertex colour (shadowed underside, sunlit crown)
  const lobes = [[0, 5.0, 0, 2.2], [1.3, 5.5, 0.5, 1.6], [-1.2, 5.3, -0.6, 1.7], [0.3, 6.6, -0.5, 1.5], [-0.4, 4.4, 1.2, 1.4], [0.8, 4.3, -1.2, 1.3]];
  const parts = lobes.map(([cx, cy, cz, r], li) => {
    const g = new THREE.SphereGeometry(1, mobile ? 10 : 14, mobile ? 7 : 10), p = g.attributes.position, v = new THREE.Vector3(), cols = [];
    for (let i = 0; i < p.count; i++) {
      v.fromBufferAttribute(p, i); const d = 1 + 0.2 * nz(v.x * 2.2 + li, v.y * 2.2, v.z * 2.2);
      v.multiplyScalar(r * d).add(new THREE.Vector3(cx, cy, cz)); p.setXYZ(i, v.x, v.y, v.z);
      const t = clamp((v.y - 3.2) / 4.4), k = 0.08 * nz(v.x * 4, v.y * 4, v.z * 4);
      cols.push(lerp(0.42, 1.1, t) + k, lerp(0.5, 1.06, t) + k, lerp(0.46, 0.78, t) + k);
    }
    g.setAttribute('color', new THREE.Float32BufferAttribute(cols, 3)); g.computeVertexNormals(); return g;
  });
  return mergeGeos(parts);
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
  const lowPower = mobile || (navigator.hardwareConcurrency || 8) <= 4;
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: !mobile, powerPreference: 'high-performance', preserveDrawingBuffer: still });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, mobile ? 1.5 : 1.75));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.0;
  renderer.shadowMap.enabled = !lowPower; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(40, 1, 0.5, 2500);
  const rand = rng(20261124);
  const col = new THREE.Color();

  // ---------- sky (late afternoon -> dusk) and an environment map baked from it
  const sunDir = new THREE.Vector3(-0.62, 0.3, 0.72).normalize();
  const skyMat = (dusk) => new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, fog: false,
    uniforms: {
      uTop: { value: new THREE.Color(0x2e4f86) }, uMid: { value: new THREE.Color(0x86a3c6) }, uHor: { value: new THREE.Color(0xf0c79a) },
      uTopD: { value: new THREE.Color(0x0c1838) }, uMidD: { value: new THREE.Color(0x33426e) }, uHorD: { value: new THREE.Color(0xd88f62) },
      uFog: { value: new THREE.Color(0xc9b8a2) }, uSun: { value: sunDir }, uDusk: { value: dusk }
    },
    vertexShader: 'varying vec3 vW; void main(){ vW = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
    fragmentShader: `uniform vec3 uTop,uMid,uHor,uTopD,uMidD,uHorD,uSun,uFog; uniform float uDusk; varying vec3 vW;
      void main(){ float h = max(vW.y, -0.1);
        vec3 top = mix(uTop, uTopD, uDusk), mid = mix(uMid, uMidD, uDusk), hor = mix(uHor, uHorD, uDusk);
        float sd = max(dot(normalize(vec3(vW.x, 0.0, vW.z)), normalize(vec3(uSun.x, 0.0, uSun.z))), 0.0);
        vec3 c = mix(hor, mid, smoothstep(0.0, 0.28, h)); c = mix(c, top, smoothstep(0.25, 0.9, h));
        c += vec3(1.0, 0.6, 0.3) * pow(sd, 3.0) * (1.0 - smoothstep(0.0, 0.35, h)) * 0.35;
        c += vec3(1.0, 0.8, 0.55) * pow(max(dot(vW, uSun), 0.0), 64.0) * 1.5;
        c = mix(uFog, c, smoothstep(-0.02, 0.06, h));
        gl_FragColor = vec4(c, 1.0);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`
  });
  const sky = new THREE.Mesh(new THREE.SphereGeometry(1800, 32, 16), skyMat(0)); scene.add(sky);
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new THREE.Scene(); envScene.add(new THREE.Mesh(new THREE.SphereGeometry(100, 32, 16), skyMat(0)));
  const ground = new THREE.Mesh(new THREE.CircleGeometry(100, 24), new THREE.MeshBasicMaterial({ color: 0x4a4f44 })); ground.rotation.x = -Math.PI / 2; ground.position.y = -1; envScene.add(ground);
  const envRT = pmrem.fromScene(envScene, 0.02); scene.environment = envRT.texture; pmrem.dispose();
  scene.fog = new THREE.FogExp2(0xc9b8a2, mobile ? 0.0019 : 0.0015);

  const hemi = new THREE.HemisphereLight(0xc4d4f2, 0x5a4a3a, 0.35); scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xffd0a0, 3.2); scene.add(sun, sun.target);
  if (renderer.shadowMap.enabled) { sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -0.0003; sun.shadow.normalBias = 0.03; sun.shadow.radius = 3; }
  let shadowExt = -1;
  const setShadow = (ext, cx, cz) => {
    sun.target.position.set(cx, 0, cz); sun.position.copy(sunDir).multiplyScalar(400).add(sun.target.position);
    if (!sun.castShadow || Math.abs(ext - shadowExt) < 1) return; shadowExt = ext;
    Object.assign(sun.shadow.camera, { left: -ext, right: ext, top: ext, bottom: -ext, near: 50, far: 900 }); sun.shadow.camera.updateProjectionMatrix();
  };

  // ---------- materials
  const envMats = [];
  const std = (o) => { const m = new THREE.MeshStandardMaterial(Object.assign({ roughness: 0.9, metalness: 0 }, o)); envMats.push(m); return m; };
  const PX = 48, PZ = 40, ROAD = 9, PAVE = 2.4, KERB = 0.15, LAWN_Y = 0.25, HOUSE_Y = 0.5;
  const bt = brickTex();
  const wallMat = worldUV(std({ map: bt.map, normalMap: normalTex(bt, 2.2), normalScale: new THREE.Vector2(0.8, 0.8), roughness: 0.88 }), 1.8, 1.2, 0, -HOUSE_Y);
  const st = slateTex();
  const slateMat = worldUV(std({ map: st.map, normalMap: normalTex(st, 2.5), roughness: 0.55, metalness: 0.05 }), 1.2, 0.9);
  const lt = noiseTex([70, 98, 48], 0.32);
  const lawnMat = worldUV(std({ map: lt.map, normalMap: normalTex(lt, 1.2), roughness: 1 }), 4, 4);
  const pv = paveTex(); const paveMat = worldUV(std({ map: pv.map, normalMap: normalTex(pv, 1.5), roughness: 0.85 }), 1.8, 1.8);
  const at = noiseTex([58, 60, 64], 0.38); const asphMat = worldUV(std({ map: at.map, normalMap: normalTex(at, 1.4), roughness: 0.92 }), 3, 3);
  const ct = noiseTex([176, 172, 164], 0.16, 128); const concMat = worldUV(std({ map: ct.map, roughness: 0.9 }), 2, 2);
  const box = new THREE.BoxGeometry(1, 1, 1);
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), v3 = new THREE.Vector3(), s3 = new THREE.Vector3(), Y = new THREE.Vector3(0, 1, 0);
  const setI = (mesh, i, x, y, z, sx, sy, sz, ry = 0) => { q.setFromAxisAngle(Y, ry); m4.compose(v3.set(x, y, z), q, s3.set(sx || 1e-4, sy || 1e-4, sz || 1e-4)); mesh.setMatrixAt(i, m4); };
  const inst = (geo, mat, n, cast = true, recv = true) => { const m = new THREE.InstancedMesh(geo, mat, Math.max(1, n)); m.castShadow = cast; m.receiveShadow = recv; m.count = n; scene.add(m); return m; };

  // ---------- town layout
  const NI = mobile ? 3 : 5, NJ = mobile ? 4 : 6;
  const EX = (NI + 0.5) * PX, EZ = (NJ + 0.5) * PZ, BW = PX - ROAD, BD = PZ - ROAD;
  const HZ = BD / 2 - PAVE - 6.5; // hero house sits in the front row of the centre block, facing +z onto the street
  const fields = new THREE.Mesh(new THREE.PlaneGeometry(5000, 5000), lawnMat); fields.rotation.x = -Math.PI / 2; fields.position.y = -0.03; fields.receiveShadow = true; scene.add(fields);
  const asph = new THREE.Mesh(new THREE.PlaneGeometry(EX * 2 + ROAD, EZ * 2 + ROAD), asphMat); asph.rotation.x = -Math.PI / 2; asph.receiveShadow = true; scene.add(asph);
  const blocks = []; for (let i = -NI; i <= NI; i++) for (let j = -NJ; j <= NJ; j++) blocks.push({ i, j, x: i * PX, z: j * PZ, d: Math.hypot(i * PX, j * PZ) });
  const kerbM = inst(box, concMat, blocks.length, false), paveM = inst(box, paveMat, blocks.length, false), lawnM = inst(box, lawnMat, blocks.length, false);
  blocks.forEach((b, k) => { setI(kerbM, k, b.x, KERB / 2, b.z, BW, KERB, BD); setI(paveM, k, b.x, KERB + 0.01, b.z, BW - 0.3, 0.02, BD - 0.3); setI(lawnM, k, b.x, (KERB + LAWN_Y) / 2 + 0.01, b.z, BW - PAVE * 2, LAWN_Y - KERB, BD - PAVE * 2); });
  // lane markings: dashed centre lines, broken at junctions, plus give-way bars
  const marks = []; const DL = 3, GAP = 6;
  for (let j = -NJ - 1; j <= NJ; j++) for (let x = -EX + ROAD; x < EX - ROAD; x += DL + GAP) { const ix = ((x / PX) % 1 + 1) % 1; if (Math.abs(ix - 0.5) < (ROAD / 2 + 2) / PX) continue; marks.push([x, (j + 0.5) * PZ, DL, 0.14]); }
  for (let i = -NI - 1; i <= NI; i++) for (let z = -EZ + ROAD; z < EZ - ROAD; z += DL + GAP) { const iz = ((z / PZ) % 1 + 1) % 1; if (Math.abs(iz - 0.5) < (ROAD / 2 + 2) / PZ) continue; marks.push([(i + 0.5) * PX, z, 0.14, DL]); }
  const markM = inst(box, std({ color: 0xe9e6dc, roughness: 0.6 }), marks.length, false);
  marks.forEach(([x, z, sx, sz], k) => setI(markM, k, x, 0.012, z, sx, 0.02, sz));

  // ---------- camera path (needed early so street furniture keeps clear of the lens)
  const KEYS = [
    [0.00, [13.5, 3.9, 27.5], [-3.0, 1.9, HZ]], [0.10, [14.5, 4.6, 27.5], [-2.6, 2.8, HZ]], [0.20, [15.5, 5.6, 28.5], [-2.4, 3.9, HZ]],
    [0.30, [16.5, 6.6, 30.0], [-2.4, 4.6, HZ]], [0.40, [23, 12, 38], [-2, 10, HZ]], [0.52, [35, 22, 54], [-2, 18, HZ]],
    [0.64, [54, 36, 80], [-3, 22, HZ - 2]], [0.80, [108, 84, 142], [-6, 10, -4]], [1.00, [192, 162, 240], [-16, 0, -22]]
  ].map(([p, a, b], n) => { const k = mobile ? (n < 4 ? 1.75 : n < 7 ? 1.45 : 1.2) : 1; return [p, [b[0] + (a[0] - b[0]) * k, b[1] + (a[1] - b[1]) * k, b[2] + (a[2] - b[2]) * k], b]; });
  const segs = KEYS.slice(0, 5).map((k) => [k[1][0], k[1][2], k[2][0], k[2][2]]);
  const clearOfLens = (x, z, r) => segs.every(([ax, az, bx, bz]) => { const dx = bx - ax, dz = bz - az, t = clamp(((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz)); return Math.hypot(x - ax - dx * t, z - az - dz * t) > r; });

  // ---------- the hero plot: foundations, brick walls course by course, windows, roof
  const W = 8, D = 6.6, EAVES = 5.4, RIDGE = 3.1, T = 0.28, BH = 0.075;
  const hero = new THREE.Group(); hero.position.set(0, 0, HZ); scene.add(hero);
  const soil = new THREE.Mesh(box, std({ color: 0x5e4a38, roughness: 1 })); soil.position.set(0, LAWN_Y - 0.03, 0); soil.receiveShadow = true; hero.add(soil);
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
  // the course being laid: individual bricks walk round the perimeter
  const course = [];
  ['front', 'right', 'back', 'left'].forEach((name) => { const L = lenOf(name); for (let u = -L / 2 + 0.1125; u < L / 2; u += 0.225) course.push({ name, u }); });
  const brickM = new THREE.InstancedMesh(box, std({ color: 0xffffff, roughness: 0.85 }), course.length); brickM.castShadow = true; hero.add(brickM);
  const reds = [0x9e4a2c, 0xa8482a, 0x8c3f26, 0xb0603a, 0x96442a];
  course.forEach((b, k) => brickM.setColorAt(k, col.set(reds[(rand() * reds.length) | 0])));
  const inOpen = (name, u, v) => openings[name].some(([a, b, c, d]) => v > c && v < d && u > a - 0.05 && u < b + 0.05);
  // first-floor deck (appears once walls pass it)
  const deck = new THREE.Mesh(box, std({ color: 0xa98e68, roughness: 0.8 })); deck.scale.set(W - 2 * T, 0.22, D - 2 * T); deck.position.y = HOUSE_Y + 2.8; deck.receiveShadow = true; hero.add(deck);
  // joinery: frames + sills/lintels (one instanced mesh, two colours), glass, door
  const frames = [], glass = [];
  for (const [name, list] of Object.entries(openings)) list.forEach(([a, b, c, d], idx) => {
    const door = name === 'front' && idx === 0, u = (a + b) / 2, w = b - a, h = d - c, [, , r] = place(name, u);
    const out = (name === 'front' || name === 'right') ? 1 : -1;
    const at = (du, dz) => { const [x, z] = place(name, u + du); const nx = r ? out : 0, nzv = r ? 0 : out; return [x + nx * dz, z + nzv * dz]; };
    const fr = (du, dv, sw, sh, dz, depth, stone) => { const [x, z] = at(du, dz); frames.push({ x, z, y: HOUSE_Y + c + h / 2 + dv, sw, sh, depth, r, top: d, stone }); };
    fr(-w / 2 + 0.04, 0, 0.08, h, 0.02, 0.14); fr(w / 2 - 0.04, 0, 0.08, h, 0.02, 0.14); fr(0, h / 2 - 0.04, w, 0.08, 0.02, 0.14);
    if (!door) { fr(0, -h / 2 + 0.04, w, 0.08, 0.02, 0.14); fr(0, 0, 0.06, h, 0.02, 0.1); fr(0, h * 0.12, w, 0.06, 0.02, 0.1); fr(0, -h / 2 - 0.05, w + 0.24, 0.1, 0.1, 0.12, true); }
    fr(0, h / 2 + 0.11, w + 0.3, 0.22, 0.12, 0.06, true);
    if (door) fr(0, h / 2 + 0.36, w + 0.8, 0.08, 0.45, 0.9, false);
    const [gx, gz] = at(0, -0.02); glass.push({ x: gx, z: gz, y: HOUSE_Y + c + h / 2, sx: w - 0.08, sy: h - 0.08, r, top: d, door });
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

  // roof: brick gables grow, then slate slopes, ridge, fascias and a chimney settle on
  const roof = new THREE.Group(); roof.position.y = HOUSE_Y + EAVES; hero.add(roof);
  const gableShape = new THREE.Shape([new THREE.Vector2(-D / 2, 0), new THREE.Vector2(D / 2, 0), new THREE.Vector2(0, RIDGE)]);
  const gableGeo = new THREE.ExtrudeGeometry(gableShape, { depth: T, bevelEnabled: false });
  const gables = [-1, 1].map((s) => { const g = new THREE.Mesh(gableGeo, wallMat); g.rotation.y = Math.PI / 2; g.position.set(s * (W / 2) - (s > 0 ? T : 0), 0, 0); g.castShadow = g.receiveShadow = true; roof.add(g); return g; });
  const slopes = new THREE.Group(); roof.add(slopes);
  const slopeLen = Math.hypot(D / 2 + 0.4, RIDGE + 0.3), ang = Math.atan2(RIDGE, D / 2);
  [-1, 1].forEach((s) => {
    const sl = new THREE.Mesh(box, slateMat); sl.scale.set(W + 0.5, 0.12, slopeLen); sl.rotation.x = s * ang; sl.position.set(0, RIDGE / 2 + 0.06, s * (D / 4 + 0.02)); sl.castShadow = sl.receiveShadow = true; slopes.add(sl);
    const fa = new THREE.Mesh(box, std({ color: 0xf2f0ea, roughness: 0.5 })); fa.scale.set(W + 0.55, 0.22, 0.05); fa.position.set(0, -0.08, s * (D / 2 + 0.42)); slopes.add(fa);
  });
  const ridgeT = new THREE.Mesh(new THREE.CylinderGeometry(0.13, 0.13, W + 0.5, 10, 1, false, 0, Math.PI), std({ color: 0x3a2e2a, roughness: 0.7 })); ridgeT.rotation.z = Math.PI / 2; ridgeT.rotation.y = 0; ridgeT.position.y = RIDGE + 0.08; slopes.add(ridgeT);
  const chim = new THREE.Mesh(box, wallMat); chim.scale.set(0.9, 2.2, 0.7); chim.position.set(W / 2 - 1.4, RIDGE - 0.1, -1.0); chim.castShadow = true; slopes.add(chim);
  const pots = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.15, 0.45, 10), std({ color: 0x9a5a3a })); pots.position.set(W / 2 - 1.4, RIDGE + 1.15, -1.0); slopes.add(pots);

  // scaffold: galvanised standards, ledgers, timber boards
  const IN = 0.3, OUT = 1.3, LIFTS = [1.5, 3.4, 5.3];
  const rectPts = (o) => { const hx = W / 2 + o, hz = D / 2 + o, pts = []; const nX = 4, nZ = 3; for (let i = 0; i <= nX; i++) { pts.push([-hx + 2 * hx * i / nX, hz], [-hx + 2 * hx * i / nX, -hz]); } for (let i = 1; i < nZ; i++) { pts.push([-hx, -hz + 2 * hz * i / nZ], [hx, -hz + 2 * hz * i / nZ]); } return pts; };
  const stds = [...rectPts(IN), ...rectPts(OUT)];
  const scaff = new THREE.Group(); hero.add(scaff);
  const poleM = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.03, 0.03, 1, 6), std({ color: 0xa4aab0, metalness: 0.75, roughness: 0.38 }), stds.length); poleM.castShadow = true; scaff.add(poleM);
  const sides = (o) => { const hx = W / 2 + o, hz = D / 2 + o; return [[0, hz, 2 * hx, 0], [0, -hz, 2 * hx, 0], [-hx, 0, 2 * hz, 1], [hx, 0, 2 * hz, 1]]; };
  const bars = [];
  LIFTS.forEach((L, li) => {
    sides(IN).forEach((s) => bars.push({ li, s, y: L, t: 'ledger' }));
    sides(OUT).forEach((s) => { bars.push({ li, s, y: L, t: 'ledger' }); bars.push({ li, s, y: L + 1.0, t: 'ledger' }); bars.push({ li, s, y: L + 0.08, t: 'toe' }); });
    sides((IN + OUT) / 2).forEach((s) => bars.push({ li, s, y: L + 0.03, t: 'board' }));
  });
  const barM = new THREE.InstancedMesh(box, std({ color: 0xffffff, roughness: 0.7 }), bars.length); barM.castShadow = barM.receiveShadow = true; scaff.add(barM);
  bars.forEach((b, k) => barM.setColorAt(k, col.set(b.t === 'ledger' ? 0x9aa0a6 : 0x9c7a50)));
  const setScaffold = (lifts) => {
    const top = LIFTS[Math.max(0, lifts - 1)] + 1.1;
    stds.forEach(([x, z], k) => setI(poleM, k, x, HOUSE_Y + top / 2 - 0.25, z, 1, top + 0.5, 1)); poleM.instanceMatrix.needsUpdate = true;
    bars.forEach((b, k) => {
      const on = b.li < lifts, [cx, cz, len, rot] = b.s;
      const th = b.t === 'board' ? [len + 0.2, 0.05, OUT - IN + 0.1] : b.t === 'toe' ? [len, 0.15, 0.03] : [len + 0.1, 0.05, 0.05];
      setI(barM, k, cx, HOUSE_Y + b.y, cz, on ? th[0] : 0, on ? th[1] : 0, on ? th[2] : 0, rot ? Math.PI / 2 : 0);
    }); barM.instanceMatrix.needsUpdate = true;
  };
  // site materials: brick pallets, sand
  const props = new THREE.Group(); hero.add(props);
  [[-2.6, 5.4], [-1.5, 5.6]].forEach(([x, z]) => { const p = new THREE.Mesh(box, wallMat); p.scale.set(1.0, 0.75, 0.9); p.position.set(x, LAWN_Y + 0.5, z); p.castShadow = p.receiveShadow = true; props.add(p); const pal = new THREE.Mesh(box, std({ color: 0x8a6a46 })); pal.scale.set(1.05, 0.12, 0.95); pal.position.set(x, LAWN_Y + 0.06, z); props.add(pal); });
  const sand = new THREE.Mesh(new THREE.SphereGeometry(1, 20, 10, 0, Math.PI * 2, 0, Math.PI / 2), std({ color: 0xc9a86e, roughness: 1 })); sand.scale.set(1.2, 0.6, 1.0); sand.position.set(2.9, LAWN_Y - 0.02, 5.3); sand.castShadow = true; props.add(sand);

  // hero tower: grows from the eaves once the roof has gone; parapet and a gold crown
  const tf = towerFacade();
  const towerMatFor = (oy) => worldUV(std({ map: tf.map, emissiveMap: tf.emissive, emissive: 0xffffff, emissiveIntensity: 0.05, roughnessMap: tf.rm, metalnessMap: tf.rm, roughness: 1, metalness: 1 }), 12.8, 12.8, 0, oy);
  const heroTowerMat = towerMatFor(-(HOUSE_Y + EAVES) - 12.8 * 4);
  const heroTower = new THREE.Mesh(box, heroTowerMat); heroTower.castShadow = heroTower.receiveShadow = true; heroTower.visible = false; hero.add(heroTower);
  const capMat = std({ color: 0xd8d0c0, roughness: 0.7 });
  const heroCap = new THREE.Mesh(box, capMat); heroCap.visible = false; heroCap.castShadow = true; hero.add(heroCap);
  const crown = new THREE.Mesh(box, std({ color: 0xd49a3a, emissive: 0xd49a3a, emissiveIntensity: 0.2, metalness: 0.85, roughness: 0.3 })); crown.visible = false; hero.add(crown);
  const FLOORS = 11, FH = 3.2;

  // ---------- neighbourhood
  const hf = houseFacade();
  const houseMat = std({ map: hf.map, emissiveMap: hf.emissive, emissive: 0xffffff, emissiveIntensity: 0, roughness: 0.85 }); houseMat.userData.litVar = true;
  houseMat.onBeforeCompile = litVariation; houseMat.customProgramCacheKey = () => 'houseLit';
  const towerMat = towerMatFor(-LAWN_Y); towerMat.userData.litVar = true;
  const houses = [], towers = [], trees = [], hedges = [], paths = [], lamps = [];
  const R = new THREE.Vector3(KEYS[KEYS.length - 1][2][0] - KEYS[KEYS.length - 1][1][0], 0, KEYS[KEYS.length - 1][2][2] - KEYS[KEYS.length - 1][1][2]);
  const right = (x, z) => (-R.z * x + R.x * z) / Math.hypot(R.x, R.z); // >0: right of frame centre in the final shot
  const parkB = blocks.find((b) => b.i === -1 && b.j === 1);
  const towerB = blocks.filter((b) => (b.i || b.j) && b !== parkB && Math.abs(b.i) <= 3 && Math.abs(b.j) <= 3 && right(b.x, b.z) > 55 && rand() < 0.75).slice(0, mobile ? 3 : 6);
  blocks.forEach((b) => {
    if (b === parkB) return;
    if (towerB.includes(b)) { [-9.5, 9.5].forEach((dx, n) => towers.push({ x: b.x + dx, z: b.z + (n ? 3.5 : -3.5), w: 13, d: 11, f: 6 + ((rand() * 8) | 0), d0: b.d })); return; }
    const centre = !b.i && !b.j, perRow = centre || !mobile ? 3 : 2;
    [1, -1].forEach((side) => {
      for (let n = 0; n < perRow; n++) {
        if (centre && side > 0 && n === 1) continue; // the hero plot
        if (!centre && rand() < 0.06) continue;
        const w = 7.2 + rand() * 2, h = 4.9 + rand() * 0.8, dd = 6.2 + rand() * 1;
        const x = b.x + (perRow === 3 ? (n - 1) * 12 : (n - 0.5) * 15) + (centre ? 0 : (rand() - 0.5) * 1.2), z = b.z + side * HZ;
        houses.push({ x, z, w, h, d: dd, ry: side > 0 ? 0 : Math.PI, tint: rand() });
        const fz = b.z + side * (BD / 2 - PAVE), hz2 = z + side * dd / 2;
        paths.push([x, (fz + hz2) / 2, 1.2, Math.abs(fz - hz2)]);
        hedges.push([x - w / 2 - 0.6, fz - side * 0.4, w / 2 - 0.1, 0.6], [x + w / 2 + 0.6, fz - side * 0.4, w / 2 - 0.1, 0.6]);
        hedges[hedges.length - 2][0] += (w / 2 - 0.1) / 2 + 0.6 - 0.6; hedges[hedges.length - 1][0] -= 0;
      }
      for (let n = 0; n < (mobile ? 2 : 3); n++) { const x = b.x + (n - (mobile ? 0.5 : 1)) * 13 + 6 + (rand() - 0.5) * 2, z = b.z + side * (BD / 2 - 1.1); if (clearOfLens(x, z, 5.5)) trees.push({ x, z, s: 0.85 + rand() * 0.3, r: rand() * 6 }); }
    });
    if (rand() < 0.7) { const x = b.x + (rand() - 0.5) * (BW - 10), z = b.z + (rand() - 0.5) * 3; if (clearOfLens(x, z, 5.5)) trees.push({ x, z, s: 1.0 + rand() * 0.35, r: rand() * 6 }); }
    for (let x = -BW / 2 + 6; x < BW / 2; x += 20) [1, -1].forEach((side) => { const lx = b.x + x + (side > 0 ? 0 : 10), lz = b.z + side * (BD / 2 - 0.5); if (clearOfLens(lx, lz, 4)) lamps.push([lx, lz, side]); });
  });
  // tidy hedge geometry: two runs either side of each front path
  const hedgeRuns = []; houses.forEach((h, k) => { const p = paths[k], side = h.ry ? -1 : 1, fz = p[1] + side * p[3] / 2 - side * 0.45, half = 6; hedgeRuns.push([h.x - 0.6 - half / 2, fz, half, 0.55], [h.x + 0.6 + half / 2, fz, half, 0.55]); });
  // park: lawn paths, pond, trees
  const parkPaths = [[parkB.x, parkB.z, BW - PAVE * 2, 2], [parkB.x, parkB.z, 2, BD - PAVE * 2]];
  for (let n = 0; n < (mobile ? 8 : 16); n++) { const a = rand() * Math.PI * 2, r = 5 + rand() * 11, x = parkB.x + Math.cos(a) * r * 1.4, z = parkB.z + Math.sin(a) * r * 0.75; if (Math.abs(x - parkB.x) < 2.5 || Math.abs(z - parkB.z) < 2.5) continue; if (clearOfLens(x, z, 5.5)) trees.push({ x, z, s: 1.0 + rand() * 0.5, r: rand() * 6 }); }
  const pond = new THREE.Mesh(new THREE.CircleGeometry(4.5, 40), std({ color: 0x3a5468, roughness: 0.04, metalness: 0.6 })); pond.rotation.x = -Math.PI / 2; pond.position.set(parkB.x - 9, LAWN_Y + 0.01, parkB.z + 5.5); scene.add(pond);
  // trees framing the hero plot (kept out of the camera's line)
  [[-6.3, HZ - 6.5, 1.15], [7.0, HZ - 7.5, 1.05], [-17.5, HZ + 5.2, 1.0]].forEach(([x, z, s]) => trees.push({ x, z, s, r: rand() * 6 }));

  const houseM = inst(box, houseMat, houses.length);
  const roofM = inst(prismGeometry(), slateMat, houses.length);
  const gableM = inst(gableTriGeometry(), wallMat, houses.length);
  const chimM = inst(box, wallMat, houses.length);
  const blobM = inst(new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ map: blobTex(), transparent: true, depthWrite: false, opacity: renderer.shadowMap.enabled ? 0.35 : 0.6, color: 0x000000, polygonOffset: true, polygonOffsetFactor: -2 }), houses.length + towers.length + 1, false, false);
  const tint = [0xffffff, 0xf4e6da, 0xeadacb, 0xfff6ea];
  houses.forEach((h, k) => {
    houseM.setColorAt(k, col.set(tint[(h.tint * 4) | 0]));
    setI(houseM, k, h.x, LAWN_Y + h.h / 2, h.z, h.w, h.h, h.d, h.ry);
    setI(roofM, k, h.x, LAWN_Y + h.h, h.z, h.w + 0.4, 2.5, h.d + 0.6, h.ry);
    setI(gableM, k, h.x, LAWN_Y + h.h, h.z, h.w - 0.01, 2.5, h.d - 0.02, h.ry);
    setI(chimM, k, h.x + (h.tint > 0.5 ? 1 : -1) * (h.w / 2 - 1.2), LAWN_Y + h.h + 2.0, h.z - 0.8 * (h.ry ? -1 : 1), 0.7, 1.8, 0.6, h.ry);
    setI(blobM, k, h.x, LAWN_Y + 0.02, h.z, h.w + 3.5, 1, h.d + 3.5);
  });
  setI(blobM, houses.length + towers.length, 0, LAWN_Y + 0.02, HZ, W + 4, 1, D + 4);
  const pathM = inst(box, paveMat, paths.length + parkPaths.length, false);
  [...paths, ...parkPaths].forEach(([x, z, sx, sz], k) => setI(pathM, k, x, LAWN_Y + 0.01, z, sx, 0.03, sz));
  const hedgeM = inst(box, std({ color: 0x3f5a2c, roughness: 0.95, normalMap: normalTex(lt, 3) }), hedgeRuns.length);
  hedgeRuns.forEach(([x, z, sx, sz], k) => setI(hedgeM, k, x, LAWN_Y + 0.45, z, sx, 0.9, sz));
  const towerM = inst(box, towerMat, towers.length);
  const tcapM = inst(box, capMat, towers.length * 2);
  const trunkM = inst(new THREE.CylinderGeometry(0.16, 0.28, 4.6, 7).translate(0, 2.3, 0), std({ color: 0x5b4a3c, roughness: 0.95 }), trees.length);
  const canopyM = inst(canopyGeo(mobile), std({ color: 0xffffff, vertexColors: true, roughness: 0.82 }), trees.length);
  const greens = [0x4b6a33, 0x557538, 0x3f5c2e, 0x62783a, 0x4a6440, 0x6d7a3a];
  trees.forEach((t, k) => {
    const tall = rand() < 0.3; q.setFromAxisAngle(Y, t.r); m4.compose(v3.set(t.x, LAWN_Y, t.z), q, s3.set(t.s * (tall ? 0.8 : 1), t.s * (tall ? 1.25 : 1), t.s * (tall ? 0.8 : 1)));
    trunkM.setMatrixAt(k, m4); canopyM.setMatrixAt(k, m4); canopyM.setColorAt(k, col.set(greens[(rand() * greens.length) | 0]));
  });
  // street lights
  const poleL = inst(new THREE.CylinderGeometry(0.07, 0.1, 7, 6).translate(0, 3.5, 0), std({ color: 0x3a3f48, metalness: 0.6, roughness: 0.5 }), lamps.length, true, false);
  const headMat = std({ color: 0x2a2e36, emissive: 0xffd9a0, emissiveIntensity: 0, roughness: 0.4 });
  const headL = inst(box, headMat, lamps.length, false, false);
  lamps.forEach(([x, z, side], k) => { setI(poleL, k, x, KERB, z, 1, 1, 1); setI(headL, k, x, KERB + 6.95, z + side * 0.5, 0.25, 0.12, 0.9); });

  // cars: two parked on the hero street from the start, traffic (UK: keep left) at dusk
  const NC = mobile ? 24 : 60; const cars = [];
  const carCols = [0x1b2a4e, 0xe8e4da, 0x7a1f1a, 0x3b3f46, 0x161618, 0xa7a9ad, 0x23465e, 0xcfd2d6];
  cars.push({ park: [-15.5, HZ + BD / 2 - PAVE + 4.6, Math.PI / 2], c: 0xcfd2d6 }, { park: [24, HZ + BD / 2 - PAVE + 4.6, Math.PI / 2], c: 0x1b2a4e });
  for (let n = 0; n < NC; n++) {
    const vert = rand() < 0.5, dir = rand() < 0.5 ? 1 : -1;
    const lane = vert ? (((rand() * (NI * 2 + 1)) | 0) - NI - 0.5) * PX : (((rand() * (NJ * 2 + 1)) | 0) - NJ - 0.5) * PZ;
    cars.push({ vert, dir, lane: lane + (vert ? -dir : dir) * 2.2, o: rand() * 1000, v: 7 + rand() * 6, c: carCols[(rand() * carCols.length) | 0] });
  }
  const carM = inst(box, std({ roughness: 0.28, metalness: 0.55, color: 0xffffff }), cars.length);
  const cabM = inst(box, std({ color: 0x18202c, roughness: 0.08, metalness: 0.9 }), cars.length, false);
  const wheelM = inst(new THREE.CylinderGeometry(0.33, 0.33, 0.24, 10).rotateZ(Math.PI / 2), std({ color: 0x141414, roughness: 0.8 }), cars.length * 4, false, false);
  const lightM = inst(box, new THREE.MeshBasicMaterial({ color: 0xffffff }), cars.length * 2, false, false);
  cars.forEach((c, k) => { carM.setColorAt(k, col.set(c.c)); lightM.setColorAt(k * 2, col.set(0xfff3d6)); lightM.setColorAt(k * 2 + 1, col.set(0xff2a1a)); });
  let trafficOn = false;
  const placeCars = (t) => {
    cars.forEach((c, k) => {
      let x, z, ry;
      if (c.park) [x, z, ry] = c.park;
      else {
        const span = c.vert ? EZ * 2 : EX * 2; let s = ((c.o + c.v * t) % span + span) % span - span / 2; s *= c.dir;
        x = c.vert ? c.lane : s; z = c.vert ? s : c.lane; ry = c.vert ? (c.dir > 0 ? 0 : Math.PI) : (c.dir > 0 ? Math.PI / 2 : -Math.PI / 2);
      }
      const on = c.park || trafficOn ? 1 : 0, fx = Math.sin(ry), fz = Math.cos(ry), rx = Math.cos(ry), rz = -Math.sin(ry);
      setI(carM, k, x, 0.62, z, 1.8 * on, 0.62 * on, 4.3 * on, ry); setI(cabM, k, x - fx * 0.2, 1.18, z - fz * 0.2, 1.6 * on, 0.52 * on, 2.3 * on, ry);
      [[1, 1.35], [-1, 1.35], [1, -1.35], [-1, -1.35]].forEach(([sx, sf], w) => setI(wheelM, k * 4 + w, x + rx * sx * 0.82 + fx * sf, 0.33, z + rz * sx * 0.82 + fz * sf, on, on, on, ry));
      const lit = on && !c.park ? 1 : 0;
      setI(lightM, k * 2, x + fx * 2.16, 0.7, z + fz * 2.16, 1.5 * lit, 0.14 * lit, 0.04 * lit, ry); setI(lightM, k * 2 + 1, x - fx * 2.16, 0.75, z - fz * 2.16, 1.5 * lit, 0.12 * lit, 0.04 * lit, ry);
    });
    carM.instanceMatrix.needsUpdate = cabM.instanceMatrix.needsUpdate = wheelM.instanceMatrix.needsUpdate = lightM.instanceMatrix.needsUpdate = true;
  };
  placeCars(0);

  // ---------- towers rise outward from the hero
  let grownAt = -1;
  const grow = (reach) => {
    if (Math.abs(reach - grownAt) < 0.5) return; grownAt = reach;
    towers.forEach((t, k) => {
      const s = smooth(0, 1, clamp((reach - t.d0) / 60)), th = t.f * FH * s;
      setI(towerM, k, t.x, LAWN_Y + th / 2, t.z, t.w, th, t.d);
      setI(tcapM, k * 2, t.x, LAWN_Y + th + 0.35, t.z, s ? t.w + 0.3 : 0, s ? 0.7 : 0, s ? t.d + 0.3 : 0);
      setI(tcapM, k * 2 + 1, t.x + 2, LAWN_Y + th + 1.2, t.z - 1, s ? 4 : 0, s ? 1.8 : 0, s ? 3 : 0);
      setI(blobM, houses.length + k, t.x, LAWN_Y + 0.02, t.z, (t.w + 8) * s, 1, (t.d + 8) * s);
    });
    towerM.instanceMatrix.needsUpdate = tcapM.instanceMatrix.needsUpdate = blobM.instanceMatrix.needsUpdate = true;
  };

  const posCurve = new THREE.CatmullRomCurve3(KEYS.map((k) => new THREE.Vector3(...k[1])), false, 'centripetal');
  const tgtCurve = new THREE.CatmullRomCurve3(KEYS.map((k) => new THREE.Vector3(...k[2])), false, 'centripetal');
  const keyT = (p) => { for (let i = 0; i < KEYS.length - 1; i++) if (p <= KEYS[i + 1][0]) { const a = KEYS[i][0], b = KEYS[i + 1][0], u = (p - a) / (b - a); return (i + smooth(0, 1, u) * 0.5 + u * 0.5) / (KEYS.length - 1); } return 1; };
  const wantPos = new THREE.Vector3(), wantTgt = new THREE.Vector3(), curTgt = new THREE.Vector3();

  // ---------- state per progress (stage 1: 0-.33 house, stage 2: .33-.67 tower, stage 3: community at dusk)
  let P = 0, dirty = true;
  function apply(p) {
    const built = lerp(0.86, EAVES, smooth(0, 0.19, p));
    const c = Math.floor(built / BH + 1e-6), frac = built / BH - c, hq = c * BH;
    rects.forEach((r, k) => { const vis = clamp(hq - r.v0, 0, r.v1 - r.v0), [x, z, ry] = place(r.name, r.u); setI(wallM, k, x, HOUSE_Y + r.v0 + vis / 2, z, vis ? r.l : 0, vis, vis ? T : 0, ry); }); wallM.instanceMatrix.needsUpdate = true;
    const laying = built < EAVES - 1e-3, vy = hq + BH / 2, n = laying ? Math.floor(course.length * frac) : 0, off = c % 2 ? 0.1125 : 0;
    course.forEach((b, k) => { const on = k < n && !inOpen(b.name, b.u, vy); const [x, z, ry] = place(b.name, b.u + off * 0 ); setI(brickM, k, x, HOUSE_Y + vy, z, on ? 0.215 : 0, on ? 0.065 : 0, on ? T * 0.9 : 0, ry); }); brickM.instanceMatrix.needsUpdate = true;
    deck.visible = built > 3.05;
    showOpenings(built);
    // roof in, scaffold and site tidy away, garden laid
    const gIn = smooth(0.19, 0.22, p), rIn = smooth(0.215, 0.26, p);
    const rOut = smooth(0.34, 0.385, p);
    gables.forEach((g) => { g.scale.y = Math.max(1e-4, gIn); g.visible = gIn > 0 && rOut < 1; });
    slopes.visible = rIn > 0 && rOut < 1; slopes.position.y = (1 - rIn) * 5;
    roof.scale.set(1 - rOut + 1e-4, 1 - rOut + 1e-4, 1 - rOut + 1e-4);
    const sOut = smooth(0.255, 0.29, p);
    scaff.visible = sOut < 1; scaff.scale.y = Math.max(1e-4, 1 - sOut);
    setScaffold(built < 1.2 ? 1 : built < 3.1 ? 2 : 3);
    props.visible = sOut < 1; props.scale.set(1 - sOut + 1e-4, 1 - sOut + 1e-4, 1 - sOut + 1e-4);
    const soilOut = smooth(0.26, 0.3, p); soil.visible = soilOut < 1; soil.scale.set(W + 6, 0.08, D + 5.5); soil.position.y = LAWN_Y - 0.03 - soilOut * 0.1;
    // tower
    const tH = smooth(0.385, 0.6, p) * FLOORS * FH;
    heroTower.visible = heroCap.visible = crown.visible = tH > 0.05;
    if (heroTower.visible) {
      heroTower.scale.set(W + 0.3, tH, D + 0.3); heroTower.position.y = HOUSE_Y + EAVES + tH / 2;
      heroCap.scale.set(W + 0.6, 0.6, D + 0.6); heroCap.position.y = HOUSE_Y + EAVES + tH + 0.3;
      crown.scale.set(W + 0.45, 0.3, D + 0.45); crown.position.y = HOUSE_Y + EAVES + tH - 0.4;
    }
    // light: warm late afternoon -> dusk
    const dusk = smooth(0.42, 1, p);
    glassMat.emissiveIntensity = lerp(0, 1.1, smooth(0.3, 0.6, p));
    heroTowerMat.emissiveIntensity = towerMat.emissiveIntensity = lerp(0.05, 1.6, smooth(0.45, 0.85, p));
    houseMat.emissiveIntensity = lerp(0, 1.4, smooth(0.6, 0.9, p));
    headMat.emissiveIntensity = lerp(0, 3, smooth(0.6, 0.85, p));
    sun.intensity = lerp(3.2, 1.1, dusk); sun.color.setHex(0xffd0a0).lerp(col.setHex(0xff9a62), dusk);
    hemi.intensity = lerp(0.35, 0.25, dusk);
    envMats.forEach((m) => { m.envMapIntensity = (m === glassMat ? 1.3 : 1) * lerp(1, 0.45, dusk); });
    sky.material.uniforms.uDusk.value = dusk;
    scene.fog.color.setHex(0xc9b8a2).lerp(col.setHex(0x3c4268), dusk); sky.material.uniforms.uFog.value.copy(scene.fog.color);
    renderer.toneMappingExposure = lerp(1.0, 1.15, dusk);
    grow(smooth(0.58, 0.92, p) * 260);
    trafficOn = p > 0.62;
    const ct = keyT(p); posCurve.getPoint(ct, wantPos); tgtCurve.getPoint(ct, wantTgt);
    setShadow(lerp(24, 260, smooth(0.3, 0.9, p)), lerp(0, -10, p), lerp(HZ, -10, p));
  }

  // ---------- size, view offset: subject right of the copy on desktop, above it on phones
  let vw = 1, vh = 1;
  function resize() {
    const r = canvas.getBoundingClientRect(); vw = Math.max(1, r.width | 0); vh = Math.max(1, r.height | 0);
    renderer.setSize(vw, vh, false); camera.aspect = vw / vh;
    if (vw >= 800) camera.setViewOffset(vw * 1.45, vh, 0, 0, vw, vh); else camera.setViewOffset(vw, vh * 1.44, 0, vh * 0.44, vw, vh);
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
    setProgress(p) { P = clamp(p); apply(P); dirty = true; loop(); },
    destroy() { cancelAnimationFrame(raf); ro.disconnect(); io.disconnect(); envRT.dispose(); renderer.dispose(); },
    info: () => ({ calls: renderer.info.render.calls, triangles: renderer.info.render.triangles, houses: houses.length, towers: towers.length, trees: trees.length, lamps: lamps.length, cars: cars.length, p: P })
  };
}
