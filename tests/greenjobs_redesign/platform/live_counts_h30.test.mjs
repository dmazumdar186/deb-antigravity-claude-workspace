// H30 (follow-up to GRE-6), operator 28 Dec 2026: "Conservationjobs is showing no jobs on its board" and "a live
// counter of the jobs on all boards so that it auto updates". A short or old sector name in a link opened 0 of 169
// roles, and per-sector figures in pages read without scripts were those of the last build. The end-to-end part puts
// the real built pages behind the real Worker and lets the nightly guard (ops/board_counts.py) read them over HTTP.
// Synthetic jobs only.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { makeWorld, seedJob, workerModule } from './helpers.mjs';

const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const GJ = join(REPO, 'execution/gtm_client_workflows/greenjobs_redesign');
const { createHandler } = await workerModule('index.js');
const { resolveSector, sectorQuery } = await workerModule('routes/board.js');
const { stampPage } = await workerModule('live_stamp.js');
const { SECTOR_NAMES: NAMES } = await workerModule('routes/import.js');
const ECO = 'Ecology, nature recovery & biodiversity';
const params = (o) => new URLSearchParams(o);

test('resolveSector: short, old and slug names find their sector; unknown and hostile names find none', () => {
  for (const v of ['conservation', 'Conservation', 'conservation jobs', 'CONSERVATIONJOBS', 'Conservation, nature recovery & biodiversity', 'ecology', 'Ecology Jobs']) {
    assert.deepEqual(resolveSector(v), [ECO], v);
  }
  assert.deepEqual(resolveSector('wind'), ['Wind energy']);
  assert.deepEqual(resolveSector('solar'), ['Solar energy']);
  assert.deepEqual(resolveSector('renewable-energy'), ['Renewable energy & storage']);
  assert.deepEqual(resolveSector('renewableenergy'), ['Renewable energy & storage']);
  assert.deepEqual(resolveSector('hse'), ['Health, safety & environment']);
  assert.ok(resolveSector('energy').length > 1);
  for (const n of NAMES) assert.deepEqual(resolveSector(n), [n]);
  for (const v of ['', ' ', 'zzz', '__proto__', 'constructor', 'toString', '<script>', '%', '&', 'jobs', 'x'.repeat(5000)]) assert.deepEqual(resolveSector(v), [], v.slice(0, 20));
});

test('sectorQuery: a redirect target is never redirected again', () => {
  const inputs = ['conservation', 'ecology', 'energy', 'hse', 'zzz', 'wind|solar', 'wind|zzz', 'Conservation, nature recovery & biodiversity', '<script>', ...NAMES];
  for (const site of ['ie', 'uk']) {
    for (const v of inputs) {
      const q = sectorQuery(site, params({ sector: v, q: 'officer' }));
      if (!q) continue;
      const next = params(q.slice(1));
      assert.equal(next.get('q'), 'officer', `${site} ${v}`); // the visitor's other filters stay
      assert.equal(sectorQuery(site, next), '', `${site} ${v} -> ${q}`);
    }
  }
});

test('stampPage: missing or hostile figures leave the page as it was built', () => {
  const page = `<div class="seclist" data-live-rows="sectors"><b class="num">7</b></div><tbody data-live-rows="sector_pay"><tr><td>7</td></tr></tbody>`
    + `<a data-live-sector="Wind energy" href="x"><p class="n num">7<small>roles</small></p></a><span class="muted" data-live-landing="a">· 7 live</span>`;
  const base = { salary: { n_jobs: 3 } };
  for (const s of [null, {}, base, { ...base, sectors: 'x' }, { ...base, sectors: [], landings: null }, { ...base, sectors: [{ name: 'Wind energy', n: '<b>' }], landings: [{ slug: 'a', n: '<b>' }] }]) {
    assert.equal(stampPage(page, s, 'uk'), page, JSON.stringify(s));
  }
});

test('stampPage: the region list, the map and its note follow the live counts; bad figures change nothing', () => {
  const g = (name, n, lvl) => `<g class="gmap__r${n ? '' : ' is-zero'}" data-region="${name}" tabindex="0" data-n="${n}" data-lvl="${lvl}" role="link"><path d="M0"/><text x="1" y="2"${n ? '' : ' class="is-zero"'}>${n}</text></g>`;
  const page = `<div data-home-map data-counts="{&quot;London&quot;:9,&quot;Wales&quot;:0}"><div data-live-map><svg>${g('London', 9, 3)}${g('Wales', 0, 0)}</svg></div>`
    + `<div class="maplist" data-live-rows="regions"><a><span>London</span><b class="num">9</b></a></div><span data-live-rows="off_map"> 5 roles are not on the map</span></div>`;
  const stats = (regions) => ({ salary: { n_jobs: 3 }, regions });
  for (const bad of [undefined, null, 'x', {}, [], [null], [{ name: 'London', n: '<b>', on_map: true }], [{ name: 7, n: 1, on_map: true }], [{ name: 'London', n: -1, on_map: true }]]) {
    assert.equal(stampPage(page, stats(bad), 'uk'), page, JSON.stringify(bad));
  }
  const out = stampPage(page, stats([{ name: 'Wales', n: 10, on_map: true }, { name: 'London', n: 0, on_map: true }, { name: 'UK-wide <i>"', n: 1, on_map: false }]), 'uk');
  assert.ok(out.includes(g('London', 0, 0)) && out.includes(g('Wales', 10, 3)), out);
  assert.deepEqual(JSON.parse(/data-counts="([^"]*)"/.exec(out)[1].replaceAll('&quot;', '"')), { Wales: 10, London: 0 });
  assert.match(out, /<span>Wales<\/span><b class="num">10<\/b>/);
  assert.match(out, /1 role is not on the map/);
  assert.doesNotMatch(out, /<i>/);
});

// ------------------------------------------------------------------ real pages, real Worker, real guard
mkdirSync(join(REPO, '.tmp'), { recursive: true });
const TMP = mkdtempSync(join(REPO, '.tmp/h30-'));
const OUT = join(TMP, 'site');
const built = spawnSync('python3', [join(GJ, 'build_site.py'), '--src', join(REPO, 'deliverables/greenjobs_redesign_2026-09-22/src'), '--out', OUT, '--live-api'], { encoding: 'utf8' });
test.after(() => rmSync(TMP, { recursive: true, force: true }));

const HOST = { ie: 'https://www.greenjobs.ie', uk: 'https://www.greenjobs.co.uk' };
/** A world with jobs, its Worker in front of the built pages, and an HTTP port the guard can read. */
async function serve({ freeze = null } = {}) {
  const w = await makeWorld({});
  const originFetch = async (req) => {
    const u = new URL(req.url);
    const f = join(OUT, u.pathname, u.pathname.endsWith('/') ? 'index.html' : '');
    if (!existsSync(f)) return new Response('no', { status: 404 });
    return new Response(readFileSync(f), { status: 200, headers: { 'Content-Type': f.endsWith('.html') ? 'text/html; charset=utf-8' : 'application/octet-stream' } });
  };
  const h = createHandler({ now: () => new Date(w.clock.now), originFetch });
  w.page = (site, path) => h.fetch(new Request(`${HOST[site]}${path}`, { redirect: 'manual' }), w.env, { waitUntil() {} });
  const srv = createServer(async (req, res) => {
    const site = req.url.startsWith('/uk/') || req.url.includes('site=uk') ? 'uk' : 'ie';
    const frozen = freeze && freeze(req.url);
    if (frozen) return res.writeHead(200, { 'Content-Type': 'text/html' }).end(frozen);
    const r = await w.page(site, req.url);
    const head = {};
    for (const k of ['content-type', 'location']) if (r.headers.get(k)) head[k] = r.headers.get(k).replace(HOST[site], '');
    res.writeHead(r.status, head).end(Buffer.from(await r.arrayBuffer()));
  });
  await new Promise((ok) => srv.listen(0, '127.0.0.1', ok));
  w.base = `http://127.0.0.1:${srv.address().port}`;
  w.close = () => new Promise((ok) => srv.close(ok));
  return w;
}
const guard = (site, base) => new Promise((ok) => {
  const p = spawn('python3', [join(GJ, 'ops/board_counts.py'), '--site', site, '--base', base, '--settle', '0'], { env: { ...process.env, no_proxy: '127.0.0.1', NO_PROXY: '127.0.0.1' } });
  let out = '';
  p.stdout.on('data', (d) => (out += d));
  p.stderr.on('data', (d) => (out += d));
  p.on('close', (code) => ok({ code, out }));
});
/** A live job with the facet row the importer writes. */
function add(w, site, sector, title) {
  const id = seedJob(w, { site, title, location: site === 'ie' ? 'Cork' : 'London', sal_text: `${site === 'ie' ? 'EUR' : 'GBP'} 40,000 - 50,000`, sectors: [sector] });
  w.db.sqlite.prepare(`INSERT OR REPLACE INTO job_facets (job_id, sectors_json, regions_json, workplace, contract_json, loc_class, is_agency, unverified_cur, taxonomy_version, set_by, updated_at)
    VALUES (?1, ?2, ?3, 'unspecified', '[]', ?4, 0, 0, 1, 'import', 't')`).run(id, JSON.stringify([sector]), site === 'ie' ? '["Cork"]' : '["London"]', site);
  return id;
}
function seed(w) {
  for (const site of ['ie', 'uk']) {
    for (const [sector, n] of [[ECO, 4], ['Wind energy', 2], ['Solar energy', 1], ['Water & flood', 3], ['Environmental science & consulting', 2]]) {
      for (let i = 0; i < n; i++) add(w, site, sector, `Test role ${sector} ${i}`);
    }
  }
}

test('every count on every page equals the live jobs, and follows when jobs are added and closed', async () => {
  assert.equal(built.status, 0, `${built.stdout}${built.stderr}`.slice(-600));
  const w = await serve();
  try {
    seed(w);
    for (const site of ['ie', 'uk']) {
      const r = await guard(site, w.base);
      assert.equal(r.code, 0, r.out);
      assert.match(r.out, new RegExp(`PASS ${site}: (\\d+) of \\1 counts`));
    }
    const tile = async () => Number(/data-secrow="Wind energy"[\s\S]*?<b class="num">(\d+)</.exec(await (await w.page('uk', '/uk/sectors/')).text())?.[1]);
    const before = await tile();
    const id = add(w, 'uk', 'Wind energy', 'Turbine technician');
    w.clock.now = new Date(new Date(w.clock.now).getTime() + 10 * 60e3).toISOString();
    assert.equal(await tile(), before + 1);
    w.db.sqlite.prepare("UPDATE jobs SET status = 'closed' WHERE id = ?1").run(id);
    w.clock.now = new Date(new Date(w.clock.now).getTime() + 10 * 60e3).toISOString();
    assert.equal(await tile(), before);
    assert.equal((await guard('uk', w.base)).code, 0);
  } finally { await w.close(); }
});

test('the guard fires: an empty board while its jobs exist, and a page left as it was built', async () => {
  const empty = await serve({ freeze: (u) => /sector=(conservation|Ecology)/.test(u) && '<main><h1>Jobs</h1><p>0 roles of 12</p></main>' });
  const stale = await serve({ freeze: (u) => ['/uk/', '/uk/sectors/'].includes(u) && readFileSync(join(OUT, u, 'index.html')) });
  try {
    seed(empty);
    seed(stale);
    const [a, b] = await Promise.all([guard('uk', empty.base), guard('uk', stale.base)]);
    assert.equal(a.code, 1, a.out);
    assert.match(a.out, /FAIL uk \| link: conservation \| shows 0, live \d/);
    assert.match(a.out, /FAIL uk \| board: Ecology/);
    assert.equal(b.code, 1, b.out);
    assert.match(b.out, /FAIL uk \| sectors: /);
    for (const part of ['map', 'map list', 'map note']) assert.match(b.out, new RegExp(`FAIL uk \\| home: ${part} \\|`));
    assert.doesNotMatch(b.out, /\| board: /);
  } finally { await empty.close(); await stale.close(); }
});

test('only=1 lists the same roles as the market page it came from', async () => {
  const w = await serve();
  try {
    seed(w);
    const stats = await (await w.page('uk', '/api/stats?site=uk')).json();
    assert.ok(stats.landings.length >= 4);
    let compared = 0;
    for (const l of stats.landings) {
      const html = await (await w.page('uk', `/uk/${l.slug}/`)).text();
      const more = /href="([^"]*only=1[^"]*)"/.exec(html);
      if (!more) continue;
      const list = await (await w.page('uk', new URL(more[1].replace(/&amp;/g, '&'), `${HOST.uk}/uk/${l.slug}/`).pathname.replace('index.html', '') + new URL(more[1].replace(/&amp;/g, '&'), `${HOST.uk}/uk/${l.slug}/`).search)).text();
      assert.equal(Number(/([\d,]+)\s+roles?\b/.exec(list.split('<main')[1].replace(/<[^>]+>/g, ' '))[1]), l.n, l.slug);
      assert.match(list, /id="f-only"[^>]*checked/);
      compared++;
    }
    assert.ok(compared > 0);
  } finally { await w.close(); }
});
