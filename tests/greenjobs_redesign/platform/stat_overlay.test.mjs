// P0 9 Dec 2026: the home and KPI dashboard figures come from live D1 at request time (src/stat_overlay.js), so the
// release smoke's stats_parity (every data-stat slot on home, dashboard and jobs page == /api/stats read WITH an
// Origin header) holds after a job is added or closed. Fixture D1 (SQLite), the real built pages as the origin, the
// smoke's own regex from deploy/environments.json, and build_site.apply_stats_overlay as the reference rules.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import test from 'node:test';
import { FakeD1, FakeR2, NOW, REPO, adminRequest, baseEnv, seedJob, testKeys, validJobBody, workerModule } from './helpers.mjs';

const SITE = resolve(REPO, 'deliverables/greenjobs_redesign_2026-09-22/site');
const BUILD_DIR = resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign');
const HOST = { ie: 'www.greenjobs.ie', uk: 'www.greenjobs.co.uk' };
const PAGES = ['index.html', 'dashboard/index.html'];
const built = (ed, page) => readFileSync(resolve(SITE, ed, page), 'utf8');

function findKey(o, key) {
  if (!o || typeof o !== 'object') return undefined;
  if (Object.prototype.hasOwnProperty.call(o, key)) return o[key];
  for (const v of Object.values(o)) {
    const hit = findKey(v, key);
    if (hit !== undefined) return hit;
  }
  return undefined;
}
// the smoke's slot regex, read from its config (never a copy)
const SMOKE_RE = findKey(JSON.parse(readFileSync(resolve(BUILD_DIR, 'deploy/environments.json'), 'utf8')), 'dashboard_stat_regex');

/** smoke.py compare_figures for one page: [compared, differences]. */
function compareFigures(html, stats) {
  const bad = [];
  let n = 0;
  for (const [, , key, text] of html.matchAll(new RegExp(SMOKE_RE, 'g'))) {
    n += 1;
    let cur = stats;
    let found = true;
    for (const p of key.split('.')) {
      if (cur && typeof cur === 'object' && !Array.isArray(cur) && p in cur) cur = cur[p];
      else found = false;
    }
    const got = text.trim().replace(/,/g, '');
    const want = cur === null ? 'n/a' : cur === true ? 'True' : cur === false ? 'False' : String(cur).replace(/,/g, '');
    if (!found || (cur !== null && typeof cur === 'object')) bad.push(`${key}=${text.trim()} vs stats: no such figure`);
    else if (got.replace(/%$/, '') !== want) bad.push(`${key}=${text.trim()} vs stats ${want}`);
  }
  return [n, bad];
}

function origin(over = {}) {
  const o = { calls: [], down: false, ...over };
  o.fetch = async (req) => {
    o.calls.push({ url: req.url, method: req.method, headers: Object.fromEntries(req.headers) });
    if (o.down) throw new TypeError('network');
    const m = /^\/(ie|uk)\/(dashboard\/)?$/.exec(new URL(req.url).pathname);
    if (!m) return new Response('not found', { status: 404 });
    const text = built(m[1], m[2] ? 'dashboard/index.html' : 'index.html');
    return new Response(req.method === 'HEAD' ? null : text, {
      status: 200,
      headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'public, max-age=0, must-revalidate', ETag: '"built"', 'Content-Length': String(Buffer.byteLength(text)) },
    });
  };
  return o;
}

async function world(envOver = {}, originOver = {}) {
  const { createHandler } = await workerModule('index.js');
  const keys = await testKeys();
  const db = new FakeD1();
  const env = baseEnv({ DB: db, CVS: new FakeR2(), ...envOver });
  const org = origin(originOver);
  const handler = createHandler({
    jwksFetcher: () => async () => keys.jwks,
    mailTransport: async () => ({ ok: true, status: 200 }),
    now: () => new Date(NOW),
    originFetch: (req) => org.fetch(req),
  });
  const w = { env, db, org, waits: [] };
  w.fetch = async (req) => {
    const ctx = { waitUntil: (p) => w.waits.push(p) };
    const res = await handler.fetch(req, env, ctx);
    await Promise.all(w.waits.splice(0));
    return res;
  };
  return w;
}

const get = (ed, path, headers = {}) => new Request(`https://${HOST[ed]}${path}`, { headers });
/** The smoke's /api/stats read: Origin = the board, so the edge cache is bypassed. */
const smokeStats = async (w, ed) => (await w.fetch(get(ed, `/api/stats?site=${ed}`, { Origin: `https://${HOST[ed]}` }))).json();

async function assertParity(w, ed, label) {
  const stats = await smokeStats(w, ed);
  let total = 0;
  for (const path of [`/${ed}/`, `/${ed}/dashboard/`, `/${ed}/jobs/`]) {
    const r = await w.fetch(get(ed, path));
    assert.equal(r.status, 200, `${label} ${path}`);
    const html = await r.text();
    if (path !== `/${ed}/jobs/`) {
      assert.equal(r.headers.get('x-gj-render'), 'worker', `${label} ${path}`);
      assert.equal(r.headers.get('x-gj-stats'), 'live', `${label} ${path}`);
    }
    const [n, bad] = compareFigures(html, stats);
    assert.ok(n > 0, `${label} ${path}: no data-stat slot`);
    assert.deepEqual(bad, [], `${label} ${path}`);
    total += n;
    if (path.endsWith('/dashboard/')) {
      const dash = JSON.parse(/<script type="application\/json" id="gj-dash">([\s\S]*?)<\/script>/.exec(html)[1]);
      for (const [k, v] of Object.entries(stats.kpis)) assert.deepEqual(dash[k], v, `${label} gj-dash ${k}`);
    }
  }
  return { stats, total };
}

test('home salary.n_jobs (and every slot on home, dashboard, jobs) == the smoke\'s /api/stats after a job is added and closed', async () => {
  const w = await world();
  for (let i = 0; i < 3; i++) seedJob(w, { site: 'ie', title: `Wind Engineer ${i}`, sal_text: `EUR ${50 + i * 5},000` });
  for (let i = 0; i < 2; i++) seedJob(w, { site: 'uk', title: `Solar Lead ${i}`, sal_text: `GBP ${40 + i * 5},000` });
  // the built pages carry release-time figures that differ from this D1: the overlay, not the file, must match
  for (const ed of ['ie', 'uk']) {
    const [, stale] = compareFigures(built(ed, 'index.html'), await smokeStats(w, ed));
    assert.ok(stale.some((b) => b.startsWith('salary.n_jobs=')), `${ed}: built home already equals fixture stats`);
  }
  let { stats } = await assertParity(w, 'ie', 'seeded');
  assert.equal(stats.live_jobs, 3);
  assert.equal(stats.salary.n_jobs, 3);
  assert.equal((await assertParity(w, 'uk', 'seeded')).stats.salary.n_jobs, 2);

  const add = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { host: HOST.ie, body: validJobBody() }));
  assert.equal(add.status, 201, await add.clone().text());
  const { id } = await add.json();
  ({ stats } = await assertParity(w, 'ie', 'after add'));
  assert.equal(stats.live_jobs, 4);
  assert.equal(stats.salary.n_jobs, 4);

  const close = await w.fetch(await adminRequest('POST', `/api/admin/jobs/${encodeURIComponent(id)}/close`, { host: HOST.ie }));
  assert.equal(close.status, 200, await close.clone().text());
  ({ stats } = await assertParity(w, 'ie', 'after close'));
  assert.equal(stats.live_jobs, 3);
  assert.equal(stats.salary.n_jobs, 3);
  assert.equal((await assertParity(w, 'uk', 'uk untouched')).stats.salary.n_jobs, 2);
});

test('same source as the gate: a stale edge-cached /api/stats never reaches the page; the page refreshes that entry', async () => {
  const store = new Map();
  const prev = globalThis.caches;
  globalThis.caches = {
    default: {
      match: async (req) => (store.has(req.url) ? store.get(req.url).clone() : undefined),
      put: async (req, res) => void store.set(req.url, res),
    },
  };
  try {
    const w = await world();
    for (let i = 0; i < 3; i++) seedJob(w, { site: 'ie', title: `Grid Analyst ${i}` });
    const key = `https://${HOST.ie}/api/stats?site=ie`; // the URL live.js reads (same-origin, no Origin header)
    assert.equal((await (await w.fetch(get('ie', '/api/stats?site=ie'))).json()).live_jobs, 3);
    assert.ok(store.has(key));
    const add = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { host: HOST.ie, body: validJobBody() }));
    assert.equal(add.status, 201);
    assert.equal((await store.get(key).clone().json()).live_jobs, 3, 'edge entry is stale before the page render');
    // the gate's read (Origin) and the page agree on the fresh 4, not the cached 3
    const { stats } = await assertParity(w, 'ie', 'stale cache');
    assert.equal(stats.live_jobs, 4);
    // and the page render rewrote the entry live.js reads
    assert.equal((await (await w.fetch(get('ie', '/api/stats?site=ie'))).json()).live_jobs, 4);
  } finally {
    if (prev === undefined) delete globalThis.caches;
    else globalThis.caches = prev;
  }
});

test('JS overlay == build_site.apply_stats_overlay on the real built pages (same stats)', async () => {
  const w = await world();
  for (let i = 0; i < 4; i++) seedJob(w, { site: 'ie', title: `Retrofit Assessor ${i}`, sal_text: `EUR ${45 + i},000`, location: i % 2 ? 'Cork' : 'Dublin' });
  for (let i = 0; i < 3; i++) seedJob(w, { site: 'uk', title: `Ecologist ${i}`, sal_text: `GBP ${35 + i},000`, location: 'Leeds' });
  const stats = { ie: await smokeStats(w, 'ie'), uk: await smokeStats(w, 'uk') };
  const dir = mkdtempSync(join(tmpdir(), 'gj-stat-overlay-'));
  try {
    for (const ed of ['ie', 'uk']) {
      for (const page of PAGES) {
        mkdirSync(resolve(dir, ed, page, '..'), { recursive: true });
        writeFileSync(resolve(dir, ed, page), built(ed, page));
      }
    }
    writeFileSync(resolve(dir, 'stats.json'), JSON.stringify(stats));
    const PY = 'import json, sys\nfrom pathlib import Path\nsys.path.insert(0, sys.argv[2])\nimport build_site\nout = Path(sys.argv[1])\nprint(json.dumps(build_site.apply_stats_overlay(out, json.loads((out / "stats.json").read_text(encoding="utf-8")))))\n';
    const py = spawnSync('python3', ['-c', PY, dir, BUILD_DIR], { encoding: 'utf8' });
    assert.equal(py.status, 0, py.stderr);
    assert.deepEqual(JSON.parse(py.stdout.trim().split('\n').pop()), []);
    const GJ = /(<script type="application\/json" id="gj-dash">)([\s\S]*?)(<\/script>)/;
    for (const ed of ['ie', 'uk']) {
      for (const page of PAGES) {
        const want = readFileSync(resolve(dir, ed, page), 'utf8').replace(/\r\n/g, '\n');
        const r = await w.fetch(get(ed, page === 'index.html' ? `/${ed}/` : `/${ed}/dashboard/`));
        const got = (await r.text()).replace(/\r\n/g, '\n');
        assert.notEqual(got, built(ed, page).replace(/\r\n/g, '\n'), `${ed}/${page}: overlay changed nothing`);
        const gm = GJ.exec(got);
        const wm = GJ.exec(want);
        assert.equal(Boolean(gm), Boolean(wm));
        if (gm) assert.deepEqual(JSON.parse(gm[2]), JSON.parse(wm[2]), `${ed}/${page} gj-dash`);
        assert.equal(got.replace(GJ, ''), want.replace(GJ, ''), `${ed}/${page}`);
      }
    }
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('fail open: stats non-200, a read over 1.5 s, a missing key, another site or a throw = the static page untouched', async () => {
  const { statPage, STATS_TIMEOUT_MS } = await workerModule('stat_overlay.js');
  assert.equal(STATS_TIMEOUT_MS, 1500);
  const org = origin();
  const page = (statsFn, o = {}) => statPage(get('ie', '/ie/'), { env: {}, now: NOW, ctx: {}, originFetch: org.fetch, statsFn, ...o });
  const asJson = (body, status = 200) => async () => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  const good = { site: 'ie', live_jobs: 7, salary: { n_jobs: 7 } };
  const untouched = async (res, why) => {
    assert.equal(res.status, 200, why);
    assert.equal(await res.text(), built('ie', 'index.html'), why);
    assert.equal(res.headers.get('x-gj-stats'), 'build', why);
    assert.equal(res.headers.get('ETag'), '"built"', why);
  };
  await untouched(await page(asJson({ error: 'x' }, 503)), 'stats 503');
  await untouched(await page(asJson({ error: 'x' }, 404)), 'stats 404');
  await untouched(await page(asJson({ ...good, salary: undefined })), 'missing key salary.n_jobs');
  await untouched(await page(asJson({ ...good, site: 'uk' })), 'stats for another site');
  await untouched(await page(async () => { throw new Error('D1 down'); }), 'statsRoute throws');
  await untouched(await page(async () => new Response('not json', { status: 200 })), 'body is not JSON');
  const t0 = Date.now();
  await untouched(await page(() => new Promise(() => {})), 'stats never answers');
  const waited = Date.now() - t0;
  assert.ok(waited >= 1450 && waited < 3000, `timeout after ${waited} ms`);
  // through the whole Worker: D1 throwing and D1 hanging
  const throwing = await world({ DB: { prepare() { throw new Error('D1 down'); } } });
  await untouched(await throwing.fetch(get('ie', '/ie/')), 'D1 throws (Worker)');
  const hanging = await world({ DB: { prepare: () => ({ bind() { return this; }, all: () => new Promise(() => {}), first: () => new Promise(() => {}) }) } });
  const t1 = Date.now();
  await untouched(await hanging.fetch(get('ie', '/ie/')), 'D1 hangs (Worker)');
  assert.ok(Date.now() - t1 >= 1450);
  // control: the same call with a full /api/stats body overlays
  const full = await world();
  seedJob(full, { site: 'ie', title: 'Heat Pump Installer' });
  const live = await page(asJson(await smokeStats(full, 'ie')));
  assert.equal(live.headers.get('x-gj-stats'), 'live');
  assert.equal(live.headers.get('ETag'), null);
  assert.equal(live.headers.get('Content-Length'), null);
  assert.equal(live.headers.get('Cache-Control'), 'public, max-age=0, must-revalidate');
});

test('origin handling: down = 503, loop = 503, HEAD / 404 / non-HTML pass through, conditional and range never forwarded', async () => {
  const { statPage, STAT_PAGE } = await workerModule('stat_overlay.js');
  for (const p of ['/ie/', '/uk/', '/ie/dashboard/', '/uk/dashboard/']) assert.ok(STAT_PAGE.test(p), p);
  for (const p of ['/ie', '/ie/index.html', '/ie/dashboard', '/ie/jobs/', '/fr/', '/ie/dashboard/x/', '/']) assert.ok(!STAT_PAGE.test(p), p);
  const w = await world({}, { down: true });
  const down = await w.fetch(get('ie', '/ie/'));
  assert.equal(down.status, 503);
  assert.equal(down.headers.get('Cache-Control'), 'no-store');
  const ok = await world();
  const loop = await ok.fetch(get('ie', '/ie/', { 'x-gj-origin': 'static' }));
  assert.equal(loop.status, 503);
  assert.equal(ok.org.calls.length, 0);
  const head = await ok.fetch(new Request(`https://${HOST.ie}/ie/`, { method: 'HEAD' }));
  assert.equal(head.status, 200);
  assert.equal(head.headers.get('ETag'), '"built"');
  await ok.fetch(get('uk', '/uk/dashboard/', { 'If-None-Match': '"built"', Range: 'bytes=0-10', 'If-Modified-Since': 'x' }));
  const sent = ok.org.calls.at(-1).headers;
  assert.equal(sent['x-gj-origin'], 'static');
  for (const h of ['if-none-match', 'range', 'if-modified-since']) assert.equal(sent[h], undefined, h);
  const post = await ok.fetch(new Request(`https://${HOST.ie}/ie/`, { method: 'POST', body: 'x' }));
  assert.notEqual(post.headers.get('x-gj-render'), 'worker');
  assert.equal(ok.org.calls.at(-1).method, 'GET');
  const odd = async (res) => statPage(get('ie', '/ie/'), { env: {}, now: NOW, ctx: {}, originFetch: async () => res, statsFn: () => assert.fail('stats read') });
  const nf = await odd(new Response('gone', { status: 404, headers: { 'Content-Type': 'text/html' } }));
  assert.equal(nf.status, 404);
  assert.equal(await nf.text(), 'gone');
  const txt = await odd(new Response('plain', { status: 200, headers: { 'Content-Type': 'text/plain' } }));
  assert.equal(await txt.text(), 'plain');
});

test('staging board proxy: the Worker\'s x-gj-origin read is served from the Pages files, everything else still goes to the Worker', async () => {
  const proxy = (await import(resolve(BUILD_DIR, 'deploy/pages_proxy/_worker.js'))).default;
  const hits = [];
  const env = {
    ASSETS: { fetch: async (req) => (hits.push(['assets', req.method]), new Response('file')) },
    GJ_WORKER: { fetch: async (req) => (hits.push(['worker', req.method]), new Response('worker')) },
  };
  const at = (method, headers = {}) => new Request('https://greenjobs-stg-ie.pages.dev/ie/', { method, headers, body: method === 'POST' ? 'x' : undefined });
  assert.equal(await (await proxy.fetch(at('GET', { 'x-gj-origin': 'static' }), env)).text(), 'file');
  assert.equal(await (await proxy.fetch(at('GET'), env)).text(), 'worker');
  assert.equal(await (await proxy.fetch(at('POST', { 'x-gj-origin': 'static' }), env)).text(), 'worker');
  assert.equal(await (await proxy.fetch(at('GET', { 'x-gj-origin': 'other' }), env)).text(), 'worker');
  assert.deepEqual(hits, [['assets', 'GET'], ['worker', 'GET'], ['worker', 'POST'], ['worker', 'GET']]);
  assert.equal((await proxy.fetch(at('GET', { 'x-gj-origin': 'static' }), { ASSETS: env.ASSETS })).status, 502);
});

test('wrangler.toml: /<ed>/ and /<ed>/dashboard/ are routed on www and apex for both editions', () => {
  const toml = readFileSync(resolve(BUILD_DIR, 'platform_worker/wrangler.toml'), 'utf8');
  const prod = toml.slice(toml.indexOf('[env.production]'), toml.indexOf('[env.production.triggers]'));
  for (const [zone, ed] of [['greenjobs.ie', 'ie'], ['greenjobs.co.uk', 'uk']]) {
    for (const host of [`www.${zone}`, zone]) {
      for (const p of [`/${ed}/`, `/${ed}/dashboard/`]) {
        assert.ok(prod.includes(`{ pattern = "${host}${p}", zone_name = "${zone}" }`), `${host}${p}`);
      }
    }
  }
});
