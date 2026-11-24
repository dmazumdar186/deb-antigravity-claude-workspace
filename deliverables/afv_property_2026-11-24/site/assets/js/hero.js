/* AFV hero: a plot becomes a brick house, the house becomes a tower, the camera cranes out over a lit
   neighbourhood. Procedural geometry only, instanced meshes, rendered on demand. three.js r160 (cdnjs). */
import * as THREE from 'https://cdnjs.cloudflare.com/ajax/libs/three.js/0.160.0/three.module.min.js';

const C = {
  navy: 0x13275a, navyDeep: 0x0a1634, gold: 0xd49a3a, brick: 0xb5532f, white: 0xf4f1ea,
  asphalt: 0x2b2f38, pave: 0x8d8c88, lawn: 0x4d5f3c, soil: 0x6b5340, slab: 0xa9a59c
};
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const smooth = (a, b, v) => { const t = clamp((v - a) / (b - a)); return t * t * (3 - 2 * t); };
const lerp = (a, b, t) => a + (b - a) * t;
function rng(seed) { return () => { seed |= 0; seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }

// ---------- canvas textures
function canvasTex(w, h, draw, { srgb = true, repeat = true } = {}) {
  const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d'); draw(g, w, h);
  const t = new THREE.CanvasTexture(c); if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  if (repeat) t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = 4; return t;
}
const R0 = rng(7);
function brickPattern(g, x0, y0, w, h, bw, bh, base = [168, 76, 46]) {
  for (let r = 0, y = y0; y < y0 + h; r++, y += bh) {
    for (let x = x0 - (r % 2 ? bw / 2 : 0); x < x0 + w; x += bw) {
      const v = 0.82 + R0() * 0.3;
      g.fillStyle = `rgb(${base[0] * v | 0},${base[1] * v | 0},${base[2] * v | 0})`;
      g.fillRect(x + 1, y + 1, bw - 2, bh - 2);
    }
  }
}
const texBrickData = () => canvasTex(64, 32, (g, w, h) => { // R: brick shade, G: mortar mask
  g.fillStyle = 'rgb(0,255,0)'; g.fillRect(0, 0, w, h);
  const im = g.getImageData(0, 0, w, h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = (y * w + x) * 4; const edge = x < 2 || x > w - 3 || y < 2 || y > h - 3;
    im.data[i] = edge ? 200 : 205 + (R0() * 50 | 0); im.data[i + 1] = edge ? 255 : 0; im.data[i + 2] = 0;
  }
  g.putImageData(im, 0, 0);
}, { srgb: false, repeat: false });
const texBrickWall = () => canvasTex(128, 128, (g, w, h) => { g.fillStyle = '#b8b0a4'; g.fillRect(0, 0, w, h); brickPattern(g, 0, 0, w, h, 32, 12); });
const texSlate = () => canvasTex(128, 128, (g, w, h) => {
  g.fillStyle = '#2a3140'; g.fillRect(0, 0, w, h);
  for (let r = 0, y = 0; y < h; r++, y += 10) for (let x = -(r % 2) * 8; x < w; x += 16) {
    const v = 38 + R0() * 22 | 0; g.fillStyle = `rgb(${v},${v + 6},${v + 18})`; g.fillRect(x + 1, y + 1, 14, 9);
  }
});
function houseFacade() { // 256x256 = one two-storey front: brick, white windows, navy door
  const lit = [];
  const draw = (emissive) => (g, w, h) => {
    if (emissive) { g.fillStyle = '#000'; g.fillRect(0, 0, w, h); } else { g.fillStyle = '#b8b0a4'; g.fillRect(0, 0, w, h); brickPattern(g, 0, 0, w, h, 16, 7); }
    const wins = [[28, 40, 70, 64], [158, 40, 70, 64], [28, 150, 70, 64], [150, 150, 42, 96]];
    wins.forEach(([x, y, ww, hh], i) => {
      if (emissive) { if (lit[i]) { g.fillStyle = '#ffcf8a'; g.fillRect(x + 6, y + 6, ww - 12, hh - 12); } return; }
      if (i === 3) { g.fillStyle = '#f2eee6'; g.fillRect(x - 4, y - 4, ww + 8, hh + 4); g.fillStyle = '#13275a'; g.fillRect(x, y, ww, hh); g.fillStyle = '#d49a3a'; g.fillRect(x + ww - 10, y + hh / 2, 4, 4); return; }
      g.fillStyle = '#f2eee6'; g.fillRect(x, y, ww, hh); g.fillStyle = '#1d2a44'; g.fillRect(x + 6, y + 6, ww - 12, hh - 12);
      g.fillStyle = '#f2eee6'; g.fillRect(x + ww / 2 - 2, y, 4, hh); g.fillRect(x, y + hh / 2 - 2, ww, 4);
      g.fillStyle = '#d8d2c6'; g.fillRect(x - 4, y + hh, ww + 8, 6);
    });
  };
  [1, 0, 1, 0].forEach((v, i) => { lit[i] = v; });
  return { map: canvasTex(256, 256, draw(false)), emissive: canvasTex(256, 256, draw(true)) };
}
function towerFacade() { // 256x256 = 4 floors x 4 bays of glass over brick spandrels
  const L = []; for (let i = 0; i < 16; i++) L.push(R0() < 0.4);
  const draw = (emissive) => (g, w, h) => {
    g.fillStyle = emissive ? '#000' : '#9a4a2e'; g.fillRect(0, 0, w, h);
    for (let f = 0; f < 4; f++) for (let b = 0; b < 4; b++) {
      const x = b * 64, y = f * 64;
      if (!emissive) { brickPattern(g, x, y + 46, 64, 18, 12, 6, [150, 70, 44]); g.fillStyle = '#c9ccd2'; g.fillRect(x, y, 64, 46); }
      const gl = g.createLinearGradient(0, y, 0, y + 46);
      if (emissive) { if (!L[f * 4 + b]) continue; gl.addColorStop(0, '#f6c27e'); gl.addColorStop(1, '#d9893f'); }
      else { gl.addColorStop(0, '#3c5684'); gl.addColorStop(1, '#16223d'); }
      g.fillStyle = gl; g.fillRect(x + 4, y + 4, 56, 40);
      if (!emissive) { g.fillStyle = '#c9ccd2'; g.fillRect(x + 31, y + 4, 2, 40); }
    }
  };
  return { map: canvasTex(256, 256, draw(false)), emissive: canvasTex(256, 256, draw(true)) };
}
const texRadial = () => canvasTex(64, 64, (g, w) => { const r = g.createRadialGradient(w / 2, w / 2, 2, w / 2, w / 2, w / 2); r.addColorStop(0, 'rgba(0,0,0,0.85)'); r.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = r; g.fillRect(0, 0, w, w); }, { repeat: false });

// per-instance UV repeat for instanced facades
function withRepeat(mat) {
  mat.onBeforeCompile = (sh) => {
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nattribute vec2 aRep;')
      .replace('#include <uv_vertex>', '#include <uv_vertex>\n#ifdef USE_MAP\nvMapUv *= aRep;\n#endif\n#ifdef USE_EMISSIVEMAP\nvEmissiveMapUv *= aRep;\n#endif');
  };
  return mat;
}
function prismGeometry() { // unit gable roof: x in [-.5,.5], z in [-.5,.5], y 0..1, ridge along x
  const p = [];
  const A = [-0.5, 0, -0.5], B = [0.5, 0, -0.5], Cc = [0.5, 0, 0.5], D = [-0.5, 0, 0.5], E = [-0.5, 1, 0], F = [0.5, 1, 0];
  const tri = (a, b, c) => p.push(...a, ...b, ...c);
  tri(D, Cc, F); tri(D, F, E); tri(B, A, E); tri(B, E, F); tri(A, D, E); tri(Cc, B, F);
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(p, 3));
  const uv = []; for (let i = 0; i < p.length / 9; i++) uv.push(0, 0, 1, 0, 1, 1); g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.computeVertexNormals(); return g;
}

export function init(canvas, opts = {}) {
  const mobile = !!opts.mobile, still = opts.still != null;
  const lowPower = mobile || (navigator.hardwareConcurrency || 8) <= 4;
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: !mobile, powerPreference: 'high-performance', preserveDrawingBuffer: still });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, mobile ? 1.5 : 1.75));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
  renderer.shadowMap.enabled = !lowPower; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog(0x3a4672, 140, mobile ? 420 : 560);
  const camera = new THREE.PerspectiveCamera(40, 1, 0.5, 2000);
  const rand = rng(20261124);

  // sky dome: navy overhead to a warm gold horizon
  const sunDir = new THREE.Vector3(-0.62, 0.2, 0.76).normalize();
  const sky = new THREE.Mesh(new THREE.SphereGeometry(1200, 32, 16), new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, fog: false,
    uniforms: { uFog: { value: new THREE.Color(0x3a4672) }, uTop: { value: new THREE.Color(0x0a1634) }, uMid: { value: new THREE.Color(0x2c3f72) }, uHor: { value: new THREE.Color(0xe4a464) }, uSun: { value: sunDir }, uDusk: { value: 0 } },
    vertexShader: 'varying vec3 vW; void main(){ vW = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
    fragmentShader: 'uniform vec3 uTop,uMid,uHor,uSun,uFog; uniform float uDusk; varying vec3 vW; void main(){ float h = max(vW.y, -0.05); vec3 c = mix(uHor, uMid, smoothstep(0.04, 0.24, h)); c = mix(uFog, c, smoothstep(-0.01, 0.05, h)); c = mix(c, uTop, smoothstep(0.2, 0.75, h)); float s = pow(max(dot(vW, uSun), 0.0), 18.0); c += vec3(1.0,0.72,0.38) * s * (0.55 - 0.3*uDusk); c = mix(c, c*0.78, uDusk); gl_FragColor = vec4(c, 1.0); }'
  }));
  scene.add(sky);

  const hemi = new THREE.HemisphereLight(0xa8b6dc, 0x3b2b22, 0.75); scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xffc38a, 2.6);
  sun.position.copy(sunDir).multiplyScalar(120); sun.target.position.set(0, 0, 0); scene.add(sun, sun.target);
  if (renderer.shadowMap.enabled) {
    sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.04;
    Object.assign(sun.shadow.camera, { left: -34, right: 34, top: 44, bottom: -14, near: 10, far: 260 }); sun.shadow.camera.updateProjectionMatrix();
  }

  // ---------- town layout
  const PX = 48, PZ = 40, ROAD = 9, PAVE = 2.4;
  const NI = mobile ? 4 : 6, NJ = mobile ? 5 : 7;
  const EX = (NI + 0.5) * PX, EZ = (NJ + 0.5) * PZ;
  const LAWN_Y = 0.2, HOUSE_Y = 0.48;
  const box = new THREE.BoxGeometry(1, 1, 1);
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), v3 = new THREE.Vector3(), s3 = new THREE.Vector3(), col = new THREE.Color();
  const Y = new THREE.Vector3(0, 1, 0);
  const setI = (mesh, i, x, y, z, sx, sy, sz, ry = 0) => { q.setFromAxisAngle(Y, ry); m4.compose(v3.set(x, y, z), q, s3.set(sx, sy, sz)); mesh.setMatrixAt(i, m4); };
  const std = (o) => new THREE.MeshStandardMaterial(Object.assign({ roughness: 0.9, metalness: 0 }, o));

  const grass = new THREE.Mesh(new THREE.PlaneGeometry(4000, 4000), std({ color: 0x3e4c33 })); grass.rotation.x = -Math.PI / 2; grass.position.y = -0.05; grass.receiveShadow = true; scene.add(grass);
  const asphalt = new THREE.Mesh(new THREE.PlaneGeometry(EX * 2 + ROAD, EZ * 2 + ROAD), std({ color: C.asphalt, roughness: 0.95 })); asphalt.rotation.x = -Math.PI / 2; asphalt.position.y = 0; asphalt.receiveShadow = true; scene.add(asphalt);

  const blocks = []; for (let i = -NI; i <= NI; i++) for (let j = -NJ; j <= NJ; j++) blocks.push({ i, j, x: i * PX, z: j * PZ, d: Math.hypot(i * PX, j * PZ) });
  const BW = PX - ROAD, BD = PZ - ROAD;
  const pave = new THREE.InstancedMesh(box, std({ color: C.pave }), blocks.length);
  const lawn = new THREE.InstancedMesh(box, std({ color: C.lawn }), blocks.length);
  blocks.forEach((b, k) => { setI(pave, k, b.x, 0.075, b.z, BW, 0.15, BD); setI(lawn, k, b.x, 0.1, b.z, BW - PAVE * 2, LAWN_Y, BD - PAVE * 2); });
  pave.receiveShadow = lawn.receiveShadow = true; scene.add(pave, lawn);
  // lane markings
  const dashes = []; const DL = 3, GAP = 4;
  for (let j = -NJ - 1; j <= NJ; j++) for (let x = -EX; x < EX; x += DL + GAP) dashes.push([x, (j + 0.5) * PZ, 0]);
  for (let i = -NI - 1; i <= NI; i++) for (let z = -EZ; z < EZ; z += DL + GAP) dashes.push([(i + 0.5) * PX, z, 1]);
  const dash = new THREE.InstancedMesh(box, new THREE.MeshBasicMaterial({ color: 0xd9d4c4 }), dashes.length);
  dashes.forEach(([a, b, vert], k) => vert ? setI(dash, k, a, 0.02, b, 0.18, 0.02, DL) : setI(dash, k, a, 0.02, b, DL, 0.02, 0.18));
  scene.add(dash);

  // ---------- the hero plot
  const W = 8, D = 6.6, EAVES = 5.4, RIDGE = 3.0, T = 0.24, BH = 0.15, BL = 0.46, COURSES = Math.round(EAVES / BH);
  const hero = new THREE.Group(); hero.position.set(0, 0, 1); scene.add(hero);
  const soil = new THREE.Mesh(box, std({ color: C.soil })); soil.scale.set(16, 0.1, 14); soil.position.set(0, LAWN_Y + 0.02, 0); soil.receiveShadow = true; hero.add(soil);
  const slab = new THREE.Mesh(box, std({ color: C.slab })); slab.scale.set(W + 0.8, HOUSE_Y - LAWN_Y, D + 0.8); slab.position.y = (HOUSE_Y + LAWN_Y) / 2; slab.receiveShadow = slab.castShadow = true; hero.add(slab);
  const openings = { // [u0, u1, v0, v1] along each wall
    front: [[-0.55, 0.55, 0, 2.25], [-3.1, -1.5, 0.9, 2.3], [1.5, 3.1, 0.9, 2.3], [-3.1, -1.5, 3.2, 4.6], [-0.5, 0.5, 3.4, 4.6], [1.5, 3.1, 3.2, 4.6]],
    back: [[-2.8, -0.9, 0.9, 2.3], [0.9, 2.8, 0.9, 2.3], [-2.6, -1.2, 3.2, 4.5], [1.2, 2.6, 3.2, 4.5]],
    left: [[-0.6, 0.6, 3.3, 4.4]], right: [[-0.6, 0.6, 3.3, 4.4]]
  };
  const inOpen = (list, u0, u1, v) => list.some(([a, b, c, d]) => v > c && v < d && u1 > a + 0.02 && u0 < b - 0.02);
  const bricks = [];
  for (let c = 0; c < COURSES; c++) {
    const v = c * BH + BH / 2, off = c % 2 ? BL / 2 : 0;
    const run = (name, len, place) => {
      for (let u = -len / 2 - off; u < len / 2; u += BL) {
        const u0 = Math.max(u, -len / 2), u1 = Math.min(u + BL, len / 2); if (u1 - u0 < 0.05) continue;
        if (inOpen(openings[name], u0, u1, v)) continue;
        bricks.push({ c, ...place((u0 + u1) / 2, u1 - u0, v) });
      }
    };
    run('front', W, (u, l, y) => ({ x: u, z: D / 2 - T / 2, y, l, rot: 0 }));
    run('back', W, (u, l, y) => ({ x: -u, z: -D / 2 + T / 2, y, l, rot: 0 }));
    run('left', D - 2 * T, (u, l, y) => ({ x: -W / 2 + T / 2, z: -u, y, l, rot: Math.PI / 2 }));
    run('right', D - 2 * T, (u, l, y) => ({ x: W / 2 - T / 2, z: u, y, l, rot: Math.PI / 2 }));
  }
  const brickMat = std({ map: texBrickData(), roughness: 0.92 });
  brickMat.onBeforeCompile = (sh) => {
    sh.fragmentShader = sh.fragmentShader.replace('#include <map_fragment>', 'vec4 bt = texture2D(map, vMapUv); vec3 bc = vColor * (0.55 + 0.45 * bt.r); diffuseColor.rgb = mix(bc, vec3(0.62,0.59,0.55), bt.g);').replace('#include <color_fragment>', '');
  };
  const brickMesh = new THREE.InstancedMesh(box, brickMat, bricks.length);
  const reds = [0x9e4a2c, 0xb5532f, 0xa8482a, 0x8c3f26, 0xc0623b, 0x9a3c22, 0xb04a2a];
  const courseStart = []; bricks.forEach((b, k) => { if (courseStart[b.c] === undefined) courseStart[b.c] = k; setI(brickMesh, k, b.x, HOUSE_Y + b.y, b.z, b.l - 0.01, BH - 0.012, T, b.rot); brickMesh.setColorAt(k, col.set(reds[(rand() * reds.length) | 0])); });
  courseStart[COURSES] = bricks.length;
  brickMesh.castShadow = brickMesh.receiveShadow = true; brickMesh.count = 0; hero.add(brickMesh);
  // inner walls so openings read as rooms, not holes
  const inner = new THREE.Mesh(box, std({ color: 0x3a3430 })); inner.scale.set(W - 2 * T - 0.02, EAVES, D - 2 * T - 0.02); inner.position.y = HOUSE_Y + EAVES / 2; hero.add(inner);
  // windows: frames, glass, door
  const frames = [], glass = [];
  const wallPlace = (name, u, v) => name === 'front' ? [u, D / 2 - 0.06, 0] : name === 'back' ? [-u, -D / 2 + 0.06, 0] : name === 'left' ? [-W / 2 + 0.06, -u, Math.PI / 2] : [W / 2 - 0.06, u, Math.PI / 2];
  for (const [name, list] of Object.entries(openings)) list.forEach(([a, b, c, d], idx) => {
    const door = name === 'front' && idx === 0; const u = (a + b) / 2, w = b - a, h = d - c;
    const [x, z, r] = wallPlace(name, u, 0); const top = d;
    const fr = (du, dv, sw, sh) => { const [fx, fz] = wallPlace(name, u + du, 0); frames.push({ x: fx, y: HOUSE_Y + c + h / 2 + dv, z: fz, sx: sw, sy: sh, r, top }); };
    fr(-w / 2 + 0.05, 0, 0.1, h); fr(w / 2 - 0.05, 0, 0.1, h); fr(0, h / 2 - 0.05, w, 0.1);
    if (!door) { fr(0, -h / 2 + 0.05, w + 0.2, 0.12); fr(0, 0, 0.07, h); fr(0, 0.1, w, 0.06); }
    glass.push({ x, z, y: HOUSE_Y + c + h / 2, sx: w - 0.1, sy: h - 0.1, r, top, door });
  });
  const frameMesh = new THREE.InstancedMesh(box, std({ color: C.white, roughness: 0.6 }), frames.length);
  const glassMat = std({ color: 0x1c2a48, roughness: 0.15, metalness: 0.3, emissive: 0xffc27a, emissiveIntensity: 0 });
  const doorMat = std({ color: C.navy, roughness: 0.5 });
  const winGlass = glass.filter((g) => !g.door), doorG = glass.find((g) => g.door);
  const glassMesh = new THREE.InstancedMesh(box, glassMat, winGlass.length);
  const doorMesh = new THREE.Mesh(box, doorMat); doorMesh.scale.set(doorG.sx, doorG.sy, 0.08); doorMesh.position.set(doorG.x, doorG.y, doorG.z + 0.02);
  const knob = new THREE.Mesh(box, std({ color: C.gold, metalness: 0.8, roughness: 0.3 })); knob.scale.set(0.08, 0.08, 0.06); knob.position.set(doorG.x + 0.3, doorG.y, doorG.z + 0.08);
  hero.add(frameMesh, glassMesh, doorMesh, knob);
  const showOpenings = (built) => {
    frames.forEach((f, k) => setI(frameMesh, k, f.x, f.y, f.z, built >= f.top ? f.sx : 0, built >= f.top ? f.sy : 0, 0.14, f.r)); frameMesh.instanceMatrix.needsUpdate = true;
    winGlass.forEach((g2, k) => setI(glassMesh, k, g2.x, g2.y, g2.z - (g2.r ? 0 : 0.03) * Math.sign(g2.z), built >= g2.top ? g2.sx : 0, built >= g2.top ? g2.sy : 0, 0.04, g2.r)); glassMesh.instanceMatrix.needsUpdate = true;
    doorMesh.visible = knob.visible = built >= doorG.top;
  };

  // roof group: gables, slate slopes, ridge, chimney
  const roof = new THREE.Group(); hero.add(roof);
  const gableShape = new THREE.Shape([new THREE.Vector2(-D / 2, 0), new THREE.Vector2(D / 2, 0), new THREE.Vector2(0, RIDGE)]);
  const gableGeo = new THREE.ExtrudeGeometry(gableShape, { depth: T, bevelEnabled: false });
  const wallTex = texBrickWall(); wallTex.repeat.set(0.35, 0.35);
  const gableMat = std({ map: wallTex });
  [-1, 1].forEach((s) => { const g = new THREE.Mesh(gableGeo, gableMat); g.rotation.y = Math.PI / 2; g.position.set(s * (W / 2) - (s > 0 ? T : 0), 0, 0); g.castShadow = true; roof.add(g); });
  const slateTex = texSlate(); slateTex.repeat.set(3, 2);
  const slateMat = std({ map: slateTex, roughness: 0.7, color: 0xb8c0d0 });
  const slopeLen = Math.hypot(D / 2 + 0.45, RIDGE + 0.3), ang = Math.atan2(RIDGE, D / 2);
  [-1, 1].forEach((s) => { const sl = new THREE.Mesh(box, slateMat); sl.scale.set(W + 0.6, 0.14, slopeLen); sl.rotation.x = s * ang; sl.position.set(0, RIDGE / 2 + 0.05, s * (D / 4 + 0.05)); sl.castShadow = sl.receiveShadow = true; roof.add(sl); });
  const ridge = new THREE.Mesh(box, std({ color: 0x5b3a2e })); ridge.scale.set(W + 0.6, 0.22, 0.3); ridge.position.set(0, RIDGE + 0.12, 0); roof.add(ridge);
  const chimTex = wallTex.clone(); chimTex.repeat.set(0.3, 0.5); const chim = new THREE.Mesh(box, std({ map: chimTex })); chim.scale.set(0.8, 1.8, 0.8); chim.position.set(W / 2 - 1.2, RIDGE - 0.2, -0.8); chim.castShadow = true; roof.add(chim);
  const crown = new THREE.Mesh(box, std({ color: C.gold, emissive: C.gold, emissiveIntensity: 0.25, metalness: 0.6, roughness: 0.35 })); crown.scale.set(W + 0.7, 0.35, D + 0.7); crown.visible = false; hero.add(crown);

  // hero tower floors (instanced facade with per-instance repeat)
  const tf = towerFacade();
  const towerMat = withRepeat(std({ map: tf.map, emissiveMap: tf.emissive, emissive: 0xffffff, emissiveIntensity: 0.2, roughness: 0.35, metalness: 0.25 }));
  const heroTower = new THREE.InstancedMesh(box, towerMat, 1);
  const heroRep = new THREE.InstancedBufferAttribute(new Float32Array([2, 1]), 2);
  heroTower.geometry = box.clone(); heroTower.geometry.setAttribute('aRep', heroRep); heroTower.castShadow = true; heroTower.visible = false; hero.add(heroTower);
  const FLOORS = 11, FH = 3.2;

  // ---------- community
  const hf = houseFacade();
  const houseMat = withRepeat(std({ map: hf.map, emissiveMap: hf.emissive, emissive: 0xffffff, emissiveIntensity: 0 }));
  const houses = [], towers = [], trees = [];
  const parkK = blocks.findIndex((b) => b.i === 1 && b.j === 1);
  const towerBlocks = new Set([[-1, -1], [2, -1], [-2, 1], [1, -2], [-1, 2], [3, 1]].map(([i, j]) => `${i},${j}`));
  blocks.forEach((b, k) => {
    if (b.i === 0 && b.j === 0) return;
    if (k === parkK) return;
    if (towerBlocks.has(`${b.i},${b.j}`)) {
      [-9, 9].forEach((dx, n) => towers.push({ x: b.x + dx, z: b.z + (n ? 4 : -4), w: 13, d: 12, f: 7 + ((rand() * 10) | 0), d0: b.d }));
      return;
    }
    const perRow = mobile ? 2 : 3;
    [1, -1].forEach((side) => {
      for (let n = 0; n < perRow; n++) {
        if (rand() < 0.08) continue;
        const w = 7 + rand() * 2.4, h = 4.8 + rand() * 1.1, dd = 6 + rand() * 1.2;
        const x = b.x + (perRow === 3 ? (n - 1) * 11.5 : (n - 0.5) * 14) + (rand() - 0.5) * 1.5;
        const z = b.z + side * (BD / 2 - PAVE - 6.5);
        houses.push({ x, z, w, h, d: dd, ry: side > 0 ? 0 : Math.PI, d0: Math.hypot(x, z), tint: rand() });
        if (rand() < 0.7) trees.push({ x: x + (rand() - 0.5) * 8, z: b.z + side * 1.5 + (rand() - 0.5) * 3, s: 0.8 + rand() * 0.7, d0: Math.hypot(x, z) });
      }
    });
    for (let n = 0; n < 2; n++) if (rand() < 0.6) trees.push({ x: b.x + (rand() - 0.5) * (BW - 4), z: b.z + (rand() < 0.5 ? 1 : -1) * (BD / 2 - 1.2), s: 0.7 + rand() * 0.5, d0: b.d });
  });
  // park: lawn, paths, pond, trees
  const park = blocks[parkK];
  const parkG = new THREE.Group(); scene.add(parkG);
  const path1 = new THREE.Mesh(box, std({ color: 0xc8bba2 })); path1.scale.set(BW - PAVE * 2, 0.06, 2); path1.position.set(park.x, LAWN_Y + 0.03, park.z);
  const path2 = path1.clone(); path2.scale.set(2, 0.06, BD - PAVE * 2); path2.position.set(park.x, LAWN_Y + 0.03, park.z);
  const pond = new THREE.Mesh(new THREE.CircleGeometry(5, 32), std({ color: 0x2c4c7a, roughness: 0.1, metalness: 0.4 })); pond.rotation.x = -Math.PI / 2; pond.position.set(park.x + 9, LAWN_Y + 0.07, park.z - 6);
  parkG.add(path1, path2, pond);
  for (let n = 0; n < (mobile ? 12 : 26); n++) { const a = rand() * Math.PI * 2, r = 6 + rand() * 12; const x = park.x + Math.cos(a) * r * 1.3, z = park.z + Math.sin(a) * r * 0.8; if (Math.abs(x - park.x) < 1.6 || Math.abs(z - park.z) < 1.6) continue; trees.push({ x, z, s: 0.9 + rand() * 0.8, d0: park.d }); }
  // trees around the hero plot
  [[-7, -4.5], [6.5, -5.5], [-7.5, 3]].forEach(([x, z]) => trees.push({ x, z: z + 1, s: 1.1, d0: 0, hero: true }));

  const houseMesh = new THREE.InstancedMesh(box.clone(), houseMat, houses.length);
  const hRep = new Float32Array(houses.length * 2).fill(1); houseMesh.geometry.setAttribute('aRep', new THREE.InstancedBufferAttribute(hRep, 2));
  const roofMesh = new THREE.InstancedMesh(prismGeometry(), std({ map: (() => { const t = texSlate(); t.repeat.set(2, 1); return t; })(), color: 0xaab3c6, roughness: 0.75, side: THREE.DoubleSide }), houses.length);
  const aoMesh = new THREE.InstancedMesh(new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ map: texRadial(), transparent: true, depthWrite: false, opacity: 0.55, color: 0x000000 }), houses.length + towers.length);
  const towerMesh = new THREE.InstancedMesh(box.clone(), towerMat, towers.length);
  const tRep = new Float32Array(towers.length * 2); towers.forEach((t, k) => { tRep[k * 2] = 3; tRep[k * 2 + 1] = t.f / 4; });
  towerMesh.geometry.setAttribute('aRep', new THREE.InstancedBufferAttribute(tRep, 2));
  const tint = [0xffffff, 0xf3e3d6, 0xe8d0c0, 0xfff4e6];
  houses.forEach((h, k) => houseMesh.setColorAt(k, col.set(h.tint < 0.15 ? 0xf2efe6 : tint[(h.tint * 4) | 0])));
  const trunkMesh = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.12, 0.18, 1, 6), std({ color: 0x4a3626 }), trees.length);
  const crownMesh = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(1, 1), std({ color: 0xffffff, flatShading: true, roughness: 1 }), trees.length);
  const greens = [0x3f5a32, 0x4b6a36, 0x35502e, 0x56703c, 0x6b6a35];
  trees.forEach((t, k) => crownMesh.setColorAt(k, col.set(greens[(rand() * greens.length) | 0])));
  crownMesh.castShadow = true;
  scene.add(houseMesh, roofMesh, aoMesh, towerMesh, trunkMesh, crownMesh);

  // street lamps near the centre
  const lamps = [];
  for (let i = -3; i <= 3; i++) for (let j = -3; j <= 3; j++) { const b = { x: i * PX, z: j * PZ }; for (let x = -BW / 2 + 4; x < BW / 2; x += 14) { lamps.push([b.x + x, b.z + BD / 2 - 0.6]); lamps.push([b.x + x + 7, b.z - BD / 2 + 0.6]); } }
  const poleMesh = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.06, 0.08, 1, 5), std({ color: 0x2a2f3a }), lamps.length);
  const lampMat = new THREE.MeshBasicMaterial({ color: 0xffd9a0 });
  const lampMesh = new THREE.InstancedMesh(new THREE.SphereGeometry(0.28, 8, 6), lampMat, lamps.length);
  lamps.forEach(([x, z], k) => { setI(poleMesh, k, x, 2.6, z, 1, 5.2, 1); setI(lampMesh, k, x, 5.25, z, 1, 1, 1); });
  scene.add(poleMesh, lampMesh);

  // cars on the lanes (UK: keep left)
  const NC = mobile ? 34 : 90; const cars = [];
  for (let n = 0; n < NC; n++) {
    const vert = rand() < 0.5, dir = rand() < 0.5 ? 1 : -1;
    const lane = vert ? (((rand() * (NI * 2 + 1)) | 0) - NI - 0.5) * PX : (((rand() * (NJ * 2 + 1)) | 0) - NJ - 0.5) * PZ;
    cars.push({ vert, dir, lane: lane + (vert ? -dir : dir) * 2.2, o: rand() * 1000, v: 7 + rand() * 6, c: [0x1b2a4e, 0xe8e4da, 0x8a1f1a, 0x3b3f46, 0x1d1d1f, 0xa7a9ad, 0x23465e][(rand() * 7) | 0] });
  }
  const carMesh = new THREE.InstancedMesh(box, std({ roughness: 0.35, metalness: 0.5, color: 0xffffff }), NC);
  const cabMesh = new THREE.InstancedMesh(box, std({ color: 0x141a26, roughness: 0.2, metalness: 0.6 }), NC);
  const lightMesh = new THREE.InstancedMesh(box, new THREE.MeshBasicMaterial({ color: 0xffffff }), NC * 2);
  cars.forEach((c, k) => { carMesh.setColorAt(k, col.set(c.c)); lightMesh.setColorAt(k * 2, col.set(0xfff3d6)); lightMesh.setColorAt(k * 2 + 1, col.set(0xff2a1a)); });
  scene.add(carMesh, cabMesh, lightMesh);
  const placeCars = (t) => {
    cars.forEach((c, k) => {
      const span = c.vert ? EZ * 2 : EX * 2; let s = ((c.o + c.v * t) % span + span) % span - span / 2; s *= c.dir;
      const x = c.vert ? c.lane : s, z = c.vert ? s : c.lane, ry = c.vert ? (c.dir > 0 ? 0 : Math.PI) : (c.dir > 0 ? Math.PI / 2 : -Math.PI / 2);
      setI(carMesh, k, x, 0.55, z, 1.8, 0.7, 4.2, ry); setI(cabMesh, k, x, 1.15, z - 0, 1.6, 0.55, 2.2, ry);
      const fx = Math.sin(ry), fz = Math.cos(ry);
      setI(lightMesh, k * 2, x + fx * 2.12, 0.6, z + fz * 2.12, 1.5, 0.16, 0.06, ry); setI(lightMesh, k * 2 + 1, x - fx * 2.12, 0.65, z - fz * 2.12, 1.5, 0.12, 0.06, ry);
    });
    carMesh.instanceMatrix.needsUpdate = cabMesh.instanceMatrix.needsUpdate = lightMesh.instanceMatrix.needsUpdate = true;
  };

  // ---------- growth by progress
  let grownAt = -1;
  const grow = (reach) => {
    if (Math.abs(reach - grownAt) < 0.01) return; grownAt = reach;
    const g = (d0) => clamp((reach - d0) / 22);
    houses.forEach((h, k) => {
      const s = smooth(0, 1, g(h.d0)), bh = Math.max(0.0001, h.h * s);
      setI(houseMesh, k, h.x, LAWN_Y + bh / 2, h.z, h.w, bh, h.d, h.ry);
      setI(roofMesh, k, h.x, LAWN_Y + bh, h.z, h.w + 0.5, Math.max(0.0001, 2.4 * s), h.d + 0.6, h.ry);
      setI(aoMesh, k, h.x, LAWN_Y + 0.02, h.z, (h.w + 4) * s + 0.0001, 1, (h.d + 4) * s + 0.0001);
    });
    towers.forEach((t, k) => {
      const s = smooth(0, 1, g(t.d0)), th = Math.max(0.0001, t.f * FH * s);
      setI(towerMesh, k, t.x, LAWN_Y + th / 2, t.z, t.w, th, t.d); setI(aoMesh, houses.length + k, t.x, LAWN_Y + 0.02, t.z, (t.w + 8) * s + 0.0001, 1, (t.d + 8) * s + 0.0001);
    });
    trees.forEach((t, k) => {
      const s = t.hero ? 1 : smooth(0, 1, g(t.d0 + 6)) , sz = Math.max(0.0001, t.s * s);
      setI(trunkMesh, k, t.x, LAWN_Y + 1.1 * sz, t.z, sz, 2.2 * sz, sz); setI(crownMesh, k, t.x, LAWN_Y + 3.1 * sz, t.z, 1.8 * sz, 2.2 * sz, 1.8 * sz);
    });
    [houseMesh, roofMesh, aoMesh, towerMesh, trunkMesh, crownMesh].forEach((m) => { m.instanceMatrix.needsUpdate = true; });
  };

  // ---------- camera path
  const KEYS = [
    [0.00, [12.5, 3.6, 15.5], [0, 2.3, 1]], [0.14, [14.5, 5.0, 13.5], [0, 2.8, 1]], [0.30, [17, 7.5, 17], [0, 4.2, 1]],
    [0.38, [21, 11, 24], [0, 7, 1]], [0.50, [30, 22, 36], [0, 15, 1]], [0.62, [42, 34, 52], [0, 20, 0]],
    [0.78, [95, 86, 125], [0, 8, -4]], [1.00, [170, 150, 215], [0, 0, -16]]
  ];
  const posCurve = new THREE.CatmullRomCurve3(KEYS.map((k) => new THREE.Vector3(...k[1])), false, 'centripetal');
  const tgtCurve = new THREE.CatmullRomCurve3(KEYS.map((k) => new THREE.Vector3(...k[2])), false, 'centripetal');
  const keyT = (p) => { for (let i = 0; i < KEYS.length - 1; i++) if (p <= KEYS[i + 1][0]) { const a = KEYS[i][0], b = KEYS[i + 1][0]; const t = smooth(0, 1, (p - a) / (b - a)) * 0.5 + ((p - a) / (b - a)) * 0.5; return (i + t) / (KEYS.length - 1); } return 1; };
  const wantPos = new THREE.Vector3(), wantTgt = new THREE.Vector3(), curTgt = new THREE.Vector3();

  // ---------- state per progress
  let P = 0, dirty = true;
  function apply(p) {
    const built = smooth(0.015, 0.25, p) * EAVES;
    const courses = built / BH;
    const full = Math.floor(courses);
    const part = courses - full;
    brickMesh.count = full >= COURSES ? bricks.length : courseStart[full] + Math.floor((courseStart[Math.min(full + 1, COURSES)] - courseStart[full]) * part);
    inner.visible = built > 0.6; inner.scale.y = Math.max(0.001, built - 0.3); inner.position.y = HOUSE_Y + inner.scale.y / 2;
    showOpenings(built + 0.001);
    const rIn = smooth(0.24, 0.31, p);
    const tH = smooth(0.36, 0.6, p) * FLOORS * FH;
    roof.visible = rIn > 0.001;
    roof.position.y = HOUSE_Y + EAVES + tH + (1 - rIn) * 7;
    roof.scale.set(1, lerp(1, 0.3, smooth(0.44, 0.6, p)), 1);
    heroTower.visible = tH > 0.05;
    if (heroTower.visible) {
      setI(heroTower, 0, 0, HOUSE_Y + EAVES + tH / 2, 0, W + 0.2, tH, D + 0.2); heroTower.instanceMatrix.needsUpdate = true;
      heroRep.array[0] = 2; heroRep.array[1] = (tH / FH) / 4; heroRep.needsUpdate = true;
    }
    crown.visible = p > 0.56; crown.position.y = HOUSE_Y + EAVES + tH + 0.1;
    const dusk = smooth(0.28, 1, p);
    glassMat.emissiveIntensity = lerp(0.05, 1.4, smooth(0.3, 0.5, p));
    towerMat.emissiveIntensity = lerp(0.2, 0.85, dusk);
    houseMat.emissiveIntensity = lerp(0, 1.0, smooth(0.62, 0.9, p));
    lampMat.color.setHex(0xffd9a0).multiplyScalar(lerp(0.15, 1, smooth(0.6, 0.85, p)));
    sun.intensity = lerp(2.6, 1.25, dusk); hemi.intensity = lerp(0.75, 0.42, dusk);
    sky.material.uniforms.uDusk.value = dusk;
    scene.fog.color.setHex(0x3a4672).lerp(col.setHex(0x232f55), dusk); sky.material.uniforms.uFog.value.copy(scene.fog.color);
    grow(smooth(0.6, 0.96, p) * 420);
    const ct = keyT(p); posCurve.getPoint(ct, wantPos); tgtCurve.getPoint(ct, wantTgt);
    const show = p > 0.62; carMesh.visible = cabMesh.visible = lightMesh.visible = show;
  }

  // ---------- size, view offset (subject sits right of the copy on desktop, below it on phones)
  let vw = 1, vh = 1;
  function resize() {
    const r = canvas.getBoundingClientRect(); vw = Math.max(1, r.width | 0); vh = Math.max(1, r.height | 0);
    renderer.setSize(vw, vh, false); camera.aspect = vw / vh;
    if (vw >= 800) camera.setViewOffset(vw * 1.4, vh, 0, 0, vw, vh); else camera.setViewOffset(vw, vh * 1.5, 0, 0, vw, vh);
    camera.fov = vw < 800 ? 52 : 40; camera.updateProjectionMatrix(); dirty = true;
  }
  const ro = new ResizeObserver(resize); ro.observe(canvas); resize();

  let visible = true, raf = 0, last = performance.now(), t0 = performance.now(), firstDone;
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
    const traffic = P > 0.62;
    if (traffic) placeCars(still ? (window.__afvT || 40) : (now - t0) / 1000);
    if (dirty || moving || traffic) { renderer.render(scene, camera); dirty = false; if (first) { first = false; firstDone(); window.__afvHeroReady = true; } }
    if (!still && (moving || traffic)) loop();
  }
  function loop() { if (!raf) raf = requestAnimationFrame(frame); }

  return {
    ready,
    setProgress(p) { P = clamp(p); apply(P); dirty = true; loop(); },
    destroy() { cancelAnimationFrame(raf); ro.disconnect(); io.disconnect(); renderer.dispose(); },
    info: () => ({ calls: renderer.info.render.calls, triangles: renderer.info.render.triangles, bricks: bricks.length, houses: houses.length, trees: trees.length, cars: NC })
  };
}
