// F24 / GRE-6 (live sweep 9 Dec 2026) in REAL Chromium: after jobs.js runs, the board never lists fewer roles than the
// Worker rendered for the same filter.
//   1. every sector page (/{site}/sectors/<slug>/): server count == post-JS count, and the URL keeps the sector path
//      (before: jobs.js ignored the page's sector and re-rendered the whole board)
//   2. ?q= with a word only in the description: server count == post-JS count (before: the client haystack had no text)
//   3. ?q= of stopword / 1-char words, ?type= whose contract tag is missing: server count == post-JS count
// The Worker (createHandler over the offline fakes) and the static build (assets) share one local origin, as on the
// board host. Skips (one skipped test) when Playwright or its Chromium is not installed.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createReadStream, existsSync, mkdirSync, mkdtempSync, rmSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { extname, join, normalize } from 'node:path';
import { makeWorld, REPO, seedJob } from './helpers.mjs';
import { TAXONOMY } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/lib.js';
import { applyFilters } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/board.js';
import { slim } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/pages.js';

const require = createRequire(import.meta.url);
const GJ = require('../../../deliverables/greenjobs_redesign_2026-09-22/src/js/lib.js');
let pw = null;
for (const mod of ['playwright', '/opt/node-tools/node_modules/playwright', '/opt/node22/lib/node_modules/playwright']) {
  try { pw = require(mod); break; } catch { /* next */ }
}
let browser = null;
if (pw) {
  try { browser = await pw.chromium.launch({ args: ['--no-sandbox', '--disable-gpu'] }); } catch { browser = null; }
}
const SKIP = browser ? false : 'Playwright Chromium not available';

const SRC = join(REPO, 'deliverables', 'greenjobs_redesign_2026-09-22', 'src');
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json', '.svg': 'image/svg+xml', '.webp': 'image/webp', '.woff2': 'font/woff2', '.png': 'image/png', '.jpg': 'image/jpeg' };
const WORKER_PATH = /^\/(ie|uk)\/(jobs\/|sectors\/[^/]+\/)/;
const CLOSE = '2099-12-31T23:59:59Z';

let scratch = null;
let server = null;
let base = '';
let world = null;

// No contract tag on purpose: the server's ?type= rule falls back to the scraped type, the client must too.
function facet(id, sectors, type = 'Permanent') {
  world.db.sqlite.prepare(`INSERT INTO job_facets (job_id, sectors_json, regions_json, loc_class, job_type, contract_json, taxonomy_version, set_by, updated_at)
    VALUES (?1, ?2, '[]', 'ie', ?3, '[]', 1, 'import', 't')`).run(id, JSON.stringify(sectors), type);
}

async function setup() {
  // build_site.py only writes under deliverables/ or .tmp/ (gitignored scratch)
  mkdirSync(join(REPO, '.tmp'), { recursive: true });
  scratch = mkdtempSync(join(REPO, '.tmp', 'gj_f24_'));
  const site = join(scratch, 'site');
  const b = spawnSync('python3', [join(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/build_site.py'), '--src', SRC, '--out', site, '--edition', 'both', '--data-fixture', join(SRC, 'data', '_fixture.json')], { encoding: 'utf8' });
  assert.equal(b.status, 0, b.stdout + b.stderr);
  world = await makeWorld({ HOST_SITE_MAP: JSON.stringify({ '127.0.0.1': 'ie' }) });
  // 1..4 roles per sector, every third role in a second sector too (a sector page counts it once).
  let n = 0;
  TAXONOMY.sectors.forEach((s, i) => {
    for (let k = 0; k <= i % 4; k++) {
      const id = seedJob(world, { id: `ie:strat:${7000 + n}`, title: `Role ${n}`, closing_at: CLOSE, sectors: [s.name] });
      facet(id, n % 3 === 0 ? [s.name, TAXONOMY.sectors[(i + 5) % TAXONOMY.sectors.length].name] : [s.name]);
      n++;
    }
  });
  // Description-only word; scraped type with no contract tag; a 1-char/stopword query.
  facet(seedJob(world, { id: 'ie:strat:7900', title: 'Field Officer', closing_at: CLOSE, description: 'Monitoring of zebrafish populations in upland lakes.' }), ['Water & flood']);
  facet(seedJob(world, { id: 'ie:strat:7901', title: 'Site Lead', closing_at: CLOSE, job_type: 'Home Based' }), ['Wind energy'], 'Home Based');
  server = createServer(async (req, res) => {
    const url = new URL(req.url, base);
    if (WORKER_PATH.test(url.pathname)) {
      const r = await world.handler.fetch(new Request(url, { method: req.method, headers: { 'CF-Connecting-IP': '203.0.113.77' } }), world.env, {});
      res.writeHead(r.status, Object.fromEntries(r.headers));
      res.end(Buffer.from(await r.arrayBuffer()));
      return;
    }
    let p = normalize(decodeURIComponent(url.pathname));
    if (p.endsWith('/')) p += 'index.html';
    const f = join(site, p);
    if (!f.startsWith(site) || !existsSync(f) || !statSync(f).isFile()) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { 'Content-Type': TYPES[extname(f)] || 'application/octet-stream' });
    createReadStream(f).pipe(res);
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
}

/** The count the Worker rendered (no JS) for a path. */
async function serverCount(path) {
  const r = await world.handler.fetch(new Request(base + path, { headers: { 'CF-Connecting-IP': '203.0.113.77' } }), world.env, {});
  assert.equal(r.status, 200, path);
  const m = /data-count[^>]*><b>(\d+)<\/b>/.exec(await r.text());
  assert.ok(m, `${path}: no server count`);
  return Number(m[1]);
}

/** The rows listed and the count shown once jobs.js has run, plus the URL it left. */
async function clientView(page, path) {
  const errors = [];
  const onErr = (e) => errors.push(String(e));
  page.on('pageerror', onErr);
  await page.goto(base + path, { waitUntil: 'load' });
  await page.waitForFunction(() => document.querySelector('nav.pager') === null || document.querySelector('nav.pager').hidden, null, { timeout: 10000 });
  const v = await page.evaluate(() => ({
    rows: document.querySelectorAll('[data-list] article.row').length,
    count: Number((document.querySelector('[data-count] b') || {}).textContent),
    url: location.pathname + location.search,
  }));
  page.off('pageerror', onErr);
  return { ...v, errors };
}

// Review of the F24 WIP (10 Dec): the client must list EXACTLY the server's ids (never more, never fewer). Each case runs
// the Worker's applyFilters (filters read from the query as boardRoute reads them) and lib.js filterJobs (over the
// slim() rows #gj-data embeds, state from parseState) on the same jobs and compares the id sets.
const J = (id, o = {}) => ({ id, title: 'Role', employer: 'Acme', location: 'Cork', regions: ['Cork'], type: 'Permanent', sectors: ['Wind energy'],
  summary: '', text: '', contract: [], workplace: 'unspecified', loc_class: 'ie', level: '', agency: false, ...o });
function idSets(jobs, qs) {
  const u = new URL(`http://board.test/ie/jobs/${qs}`).searchParams;
  const f = { q: (u.get('q') || '').slice(0, 200), sector: (u.get('sector') || '').slice(0, 200), loc: (u.get('loc') || u.get('region') || '').slice(0, 120), type: (u.get('type') || '').slice(0, 60) };
  const server = applyFilters(jobs, f).map((j) => j.id).sort();
  const client = GJ.filterJobs(jobs.map((j) => slim(j)), GJ.parseState(qs), {}).map((j) => j.id).sort();
  return { server, client };
}
function assertParity(jobs, cases) {
  const bad = [];
  for (const qs of cases) {
    const { server, client } = idSets(jobs, qs);
    if (JSON.stringify(server) !== JSON.stringify(client)) bad.push(`${qs}: server [${server}] client [${client}]`);
  }
  assert.deepEqual(bad, []);
}

test('F24 parity bug 1: ?type= is the server rule only (scraped type or contract tag), never the aliased workplace / contract facet', () => {
  const jobs = [
    J('remote-perm', { type: 'Permanent', workplace: 'remote', contract: ['permanent'] }), // server drops it for Home Based / remote
    J('home-based', { type: 'Home Based', workplace: 'onsite' }),
    J('contract-tag', { type: 'Contract', contract: ['contract', 'full-time'] }),
    J('perm-untagged', { type: 'Permanent', contract: [] }),
    J('tag-perm-type-other', { type: 'Temporary', contract: ['permanent'] }),
  ];
  assertParity(jobs, ['?type=Home%20Based', '?type=remote', '?type=home-based', '?type=Permanent', '?type=Full%20time', '?type=Contract', '?type=Temporary']);
  assert.deepEqual(idSets(jobs, '?type=Home%20Based').server, ['home-based'], 'the check is not vacuous');
});

test('F24 parity bug 2: ?q= is every whitespace word as given (lower-cased), stopwords, punctuation and accents included', () => {
  const jobs = [
    J('ops-the', { title: 'Ops Lead', summary: 'Join the team.' }),
    J('ops-only', { title: 'Ops Manager' }),
    J('devops', { title: 'DevOps Engineer', employer: 'Thermo Ltd' }),
    J('cafe', { title: 'Café Supervisor', text: 'Co-op garden cafe.' }),
    J('coop', { title: 'Co op Officer' }),
    J('accent', { title: 'Ecologist', location: 'Dún Laoghaire' }),
  ];
  assertParity(jobs, ['?q=the%20ops', '?q=OPS%20', '?q=a%20e', '?q=of', '?q=Caf%C3%A9', '?q=cafe', '?q=co-op', '?q=dun', '?q=D%C3%BAn', '?q=%20%20ops%20%20lead%20']);
  assert.deepEqual(idSets(jobs, '?q=the%20ops').server, ['devops', 'ops-the'], 'the check is not vacuous');
});

test('F24 parity bug 4: ?type= is trimmed and whitespace-collapsed as on the server', () => {
  const jobs = [J('perm', { type: 'Permanent' }), J('fixed', { type: 'Fixed Term', contract: ['fixed-term'] }), J('home', { type: 'Home Based' })];
  assertParity(jobs, ['?type=Permanent%20', '?type=%20Permanent', '?type=Fixed%20%20Term', '?type=%20Home%20Based%20']);
  assert.deepEqual(idSets(jobs, '?type=Permanent%20').server, ['perm'], 'the check is not vacuous');
});

test('F24: client never lists fewer roles than the server rendered (real Chromium)', { skip: SKIP }, async (t) => {
  let page = null;
  try {
    await setup();
    page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    await t.test('every sector page: server count == post-JS count, URL keeps the sector path', async () => {
      const bad = [];
      let nonEmpty = 0;
      for (const s of TAXONOMY.sectors) {
        const path = `/ie/sectors/${s.slug}/`;
        const want = await serverCount(path);
        if (want) nonEmpty++;
        const got = await clientView(page, path);
        if (got.rows !== want || got.count !== want || got.url !== path || got.errors.length) bad.push(`${s.slug}: server ${want}, client rows ${got.rows} count ${got.count} url ${got.url} errors ${got.errors.length}`);
      }
      assert.equal(nonEmpty, TAXONOMY.sectors.length, 'every sector page has roles (the check is not vacuous)');
      assert.deepEqual(bad, []);
    });

    await t.test('changing the sector moves the URL to the jobs list, which the server renders the same', async () => {
      await clientView(page, '/ie/sectors/wind-energy/');
      await page.selectOption('#f-sector', 'Solar energy');
      await page.waitForFunction(() => location.pathname === '/ie/jobs/', null, { timeout: 5000 });
      const v = await page.evaluate(() => ({ rows: document.querySelectorAll('[data-list] article.row').length, url: location.pathname + location.search }));
      assert.equal(v.url, '/ie/jobs/?sector=Solar%20energy');
      assert.equal(v.rows, await serverCount(v.url));
    });

    await t.test('?q= and ?type= on the list and a sector page: server count == post-JS count', async () => {
      const bad = [];
      for (const path of ['/ie/jobs/?q=zebrafish', '/ie/jobs/?q=upland%20lakes', '/ie/sectors/water-flood/?q=zebrafish', '/ie/jobs/?q=a%20e',
        '/ie/jobs/?q=of', '/ie/jobs/?type=Permanent', '/ie/jobs/?type=Home%20Based', '/ie/sectors/wind-energy/?type=Home%20Based']) {
        const want = await serverCount(path);
        const got = await clientView(page, path);
        if (!want || got.rows !== want || got.count !== want || got.errors.length) bad.push(`${path}: server ${want}, client rows ${got.rows} count ${got.count} errors ${got.errors.length}`);
      }
      assert.deepEqual(bad, []);
    });

    // Review LOW note (10 Dec): the filter init must not throw on a sector page whose form has no #f-sector.
    await t.test('a sector page without #f-sector: jobs.js initialises without an error and lists the server count', async () => {
      const path = '/ie/sectors/wind-energy/';
      const want = await serverCount(path);
      const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
      await ctx.route(`${base}${path}`, async (route) => {
        const r = await route.fetch();
        const html = await r.text();
        const stripped = html.replace(/<select[^>]*\bid="f-sector"[\s\S]*?<\/select>/, '');
        assert.notEqual(stripped, html, 'the page had a #f-sector to remove (the check is not vacuous)');
        await route.fulfill({ response: r, body: stripped });
      });
      const p3 = await ctx.newPage();
      const got = await clientView(p3, path);
      const hasSelect = await p3.evaluate(() => !!document.querySelector('#f-sector'));
      await ctx.close();
      assert.equal(hasSelect, false);
      assert.deepEqual(got.errors, []);
      assert.ok(want > 0);
      assert.equal(got.rows, want);
    });

    // Bug 3 (last: closes every role of one sector). A sector page with 0 live roles has no <option> for its sector;
    // changing any filter must keep the sector (URL stays on the sector path) and list the server's ids for that URL.
    await t.test('a 0-job sector page keeps its sector when another filter changes', async () => {
      const sec = TAXONOMY.sectors.find((s) => s.slug === 'solar-energy') || TAXONOMY.sectors[1];
      const path = `/ie/sectors/${sec.slug}/`;
      world.db.sqlite.prepare(`UPDATE jobs SET closing_at = '2000-01-01T00:00:00Z' WHERE id IN (SELECT job_id FROM job_facets WHERE sectors_json LIKE ?1)`).run(`%${JSON.stringify(sec.name)}%`);
      assert.equal(await serverCount(path), 0, 'the sector page is empty (the check is not vacuous)');
      // a fresh context: the first subtest's copy of this page (with roles) sits in the HTTP cache (max-age=60)
      const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
      const p2 = await ctx.newPage();
      const before = await clientView(p2, path);
      assert.equal(before.rows, 0);
      await p2.fill('#f-q', 'role');
      await p2.waitForFunction(() => /[?&]q=role/.test(location.search), null, { timeout: 5000 });
      const v = await p2.evaluate(() => ({ ids: Array.from(document.querySelectorAll('[data-list] article.row')).map((a) => a.getAttribute('data-id')).sort(), url: location.pathname + location.search }));
      assert.equal(v.url, `${path}?q=role`);
      const html = await (await world.handler.fetch(new Request(base + v.url, { headers: { 'CF-Connecting-IP': '203.0.113.77' } }), world.env, {})).text();
      const serverIds = Array.from(html.matchAll(/<article class="row[^"]*" data-id="([^"]+)"/g), (m) => m[1]).sort();
      await ctx.close();
      assert.deepEqual(v.ids, serverIds);
    });
  } finally {
    if (page) await page.close();
    await browser.close();
    if (server) server.close();
    if (scratch) rmSync(scratch, { recursive: true, force: true });
  }
});
