// Client answer of 3 Dec 2026: clicks on adverts and Apply, views per job by day, and a staff report per company (CSV).
// Migration 0023 daily_counts, src/clicks.js, src/routes/report.js, countClick() in the site's main.js.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import { adminRequest, makeWorld, seedJob, signToken, workerModule } from './helpers.mjs';

const ROOT = new URL('../../../', import.meta.url);
const D1 = new URL('deliverables/greenjobs_migration_2026-11-06/build/d1/', ROOT);
const UP = readFileSync(new URL('migrations/0023_daily_counts.sql', D1), 'utf8');
const DOWN = readFileSync(new URL('migrations_down/0023_daily_counts.down.sql', D1), 'utf8');
const { adverts } = await workerModule('clicks.js');
const { BRAND } = await workerModule('site_assets.gen.js');
const HUMAN = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36';
const TS = '2026-10-01T09:00:00Z';
const [AD, { tag: AD_TAG }] = [...adverts('ie')].find(([, a]) => a.type === 'Banner');

const count = (w, body, o = {}) => w.fetch(new Request('https://greenjobs.ie/api/count?site=ie', { method: 'POST',
  headers: { 'User-Agent': HUMAN, Origin: 'https://greenjobs.ie', 'CF-Connecting-IP': '203.0.113.77', 'Content-Type': 'text/plain;charset=UTF-8', ...o.headers },
  body: typeof body === 'string' ? body : JSON.stringify(body) }));
const rows = (w) => w.db.q('SELECT day, site, kind, ref, tag, n FROM daily_counts ORDER BY kind, ref, day');
const seedCount = (w, day, kind, ref, n, tag = '', site = 'ie') => w.db.sqlite.prepare('INSERT INTO daily_counts (day, site, kind, ref, tag, n) VALUES (?1,?2,?3,?4,?5,?6)').run(day, site, kind, ref, tag, n);
const employer = (w, key, name, site = 'ie') => {
  w.db.sqlite.prepare("INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES (?1,?2,'strategies',?3,?4,?5,?6,?6)").run(`${site}:strat:${key}`, site, key, name, name.toLowerCase(), TS);
  return `${site}:strat:${key}`;
};
const jobOf = (w, emp, o) => { const id = seedJob(w, { site: 'ie', ...o }); w.db.sqlite.prepare('UPDATE jobs SET employer_id = ?1 WHERE id = ?2').run(emp, id); return id; };
const get = async (w, path, o) => w.fetch(await adminRequest('GET', path, o));
const report = (company, o = {}) => `/api/admin/report?company=${encodeURIComponent(company)}&from=${o.from || '2026-11-01'}&to=${o.to || '2026-11-07'}${o.csv ? '&format=csv' : ''}`;

test('an advert click adds 1 to its day, a second click adds 1 more, and nothing about the visitor is stored', async () => {
  const w = await makeWorld();
  const r = await count(w, { kind: 'ad_click', ref: AD });
  assert.deepEqual([r.status, await r.text(), r.headers.get('set-cookie'), r.headers.get('location')], [204, '', null, null]);
  assert.deepEqual(rows(w).map((x) => ({ ...x })), [{ day: '2026-11-07', site: 'ie', kind: 'ad_click', ref: AD, tag: AD_TAG, n: 1 }]);
  await count(w, { kind: 'ad_click', ref: AD });
  assert.equal(rows(w)[0].n, 2);
  for (const { name } of w.db.q("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")) {
    const all = JSON.stringify(w.db.q(`SELECT * FROM "${name}"`));
    assert.ok(!all.includes('203.0.113.77') && !all.includes('Mozilla'), `${name} holds no visitor data`);
    if (/rate/i.test(name)) assert.equal(w.db.q(`SELECT * FROM "${name}"`).length, 0, `${name}: the limiter stores nothing`);
  }
});

test('an Apply click counts only for a live job of this board whose Apply button leaves for the employer website', async () => {
  const w = await makeWorld();
  const link = seedJob(w, { site: 'ie' });
  const mail = seedJob(w, { site: 'ie' });
  const uk = seedJob(w, { site: 'uk' });
  const closed = seedJob(w, { site: 'ie' });
  w.db.sqlite.prepare("UPDATE jobs SET apply_mode = 'link', apply_url = 'https://employer.example/apply' WHERE id IN (?1, ?2, ?3)").run(link, uk, closed);
  w.db.sqlite.prepare("UPDATE jobs SET apply_mode = 'email', apply_url = NULL WHERE id = ?1").run(mail);
  w.db.sqlite.prepare("UPDATE jobs SET closing_at = '2026-11-01T00:00:00Z' WHERE id = ?1").run(closed);
  for (const ref of [link, mail, uk, closed, 'ie:strat:424242', 'https://evil.example/']) assert.equal((await count(w, { kind: 'apply_click', ref })).status, 204, ref);
  assert.deepEqual(rows(w).map((x) => [x.kind, x.ref, x.n]), [['apply_click', link, 1]]);
});

test('refused quietly: unknown advert, bad body, too large, bot, prefetch, no Origin; a foreign site gets 403', async () => {
  const w = await makeWorld();
  const ok = { kind: 'ad_click', ref: AD };
  const ukOnly = [...adverts('uk').keys()].find((id) => !adverts('ie').has(id));
  for (const [body, headers] of [[{ kind: 'ad_click', ref: 'nope' }], [{ kind: 'ad_click', ref: ukOnly }], [{ kind: 'view', ref: AD }], [{ kind: 'ad_click', ref: 7 }], ['{'], ['null'], [''],
    [{ ...ok, pad: 'x'.repeat(600) }], [ok, { 'User-Agent': 'Googlebot/2.1' }], [ok, { 'User-Agent': '' }], [ok, { 'Sec-Purpose': 'prefetch' }], [ok, { Origin: '' }]]) {
    assert.equal((await count(w, body, { headers })).status, 204, JSON.stringify([body, headers]).slice(0, 80));
  }
  assert.equal((await count(w, ok, { headers: { Origin: 'https://evil.example' } })).status, 403);
  assert.equal((await w.fetch(new Request(`https://greenjobs.ie/api/count?ref=${AD}&url=https://evil.example/`))).status, 405);
  assert.deepEqual(rows(w), []);
});

test('one visitor can not blow up a number: 120 in 10 minutes, then still 204 but not counted', async () => {
  const w = await makeWorld();
  for (let i = 0; i < 125; i++) assert.equal((await count(w, { kind: 'ad_click', ref: AD })).status, 204);
  assert.equal(rows(w)[0].n, 120);
});

test('advert links are untouched: every advert of every phase is known by id, and none goes through a counting redirect', async () => {
  for (const site of ['ie', 'uk']) {
    const html = [BRAND[site], ...(BRAND[site].phases || [])].map((p) => `${p.banner_top || ''}${p.banner_fea || ''}`).join('');
    const ids = new Set([...html.matchAll(/data-ad="([^"]+)"/g)].map((m) => m[1]));
    assert.ok(ids.size > 3);
    assert.deepEqual([...adverts(site).keys()].sort(), [...ids].sort(), site);
    for (const [, href] of html.matchAll(/<a class="ad [^>]*href="([^"]+)"/g)) assert.doesNotMatch(href, /\/go\/|\/api\//);
    for (const ad of adverts(site).values()) assert.ok(ad.name && ad.tag && ad.tag.length <= 120);
  }
});

test('a job page view goes to the day total and the old total alike, also when the page comes from the edge cache', async () => {
  const w = await makeWorld();
  const id = seedJob(w, { site: 'ie' });
  const store = new Map();
  const key = (k) => (typeof k === 'string' ? k : k.url);
  const had = Object.getOwnPropertyDescriptor(globalThis, 'caches');
  Object.defineProperty(globalThis, 'caches', { configurable: true, value: { default: {
    async match(k) { const r = store.get(key(k)); return r && r.clone(); }, async put(k, r) { store.set(key(k), r.clone()); }, async delete(k) { return store.delete(key(k)); } } } });
  try {
    for (let i = 1; i <= 3; i++) {
      const r = await w.fetch(new Request(`https://greenjobs.ie/ie/jobs/${id.split(':')[2]}/`, { headers: { 'User-Agent': HUMAN } }));
      assert.equal(r.status, 200);
      assert.equal(w.db.q('SELECT views FROM job_counters WHERE job_id = ?1', id)[0].views, i);
      assert.deepEqual(rows(w).map((x) => [x.kind, x.ref, x.n]), [['view', id, i]]);
    }
    assert.ok(store.size > 0, 'the page really was cached');
  } finally {
    if (had) Object.defineProperty(globalThis, 'caches', had); else delete globalThis.caches;
  }
});

async function reportWorld() {
  const w = await makeWorld({ ACCESS_SERVICE_TOKEN_IDS: 'smoke.access' });
  const a = employer(w, 'a1', 'Mattinson Partnership');
  const b = employer(w, 'b1', 'Other Company');
  const ukA = employer(w, 'a1', 'Mattinson Partnership', 'uk');
  const j1 = jobOf(w, a, { title: '=HYPERLINK("https://evil.example")' });
  const j2 = jobOf(w, a, { title: 'Ecologist' });
  const other = jobOf(w, b, { title: 'Secret Other Job' });
  const ukJob = seedJob(w, { site: 'uk', title: 'UK Only Job' });
  w.db.sqlite.prepare('UPDATE jobs SET employer_id = ?1 WHERE id = ?2').run(ukA, ukJob);
  w.db.sqlite.prepare('INSERT INTO job_strategies_meta (job_id, site, job_ref, imported_at) VALUES (?1, ?2, ?3, ?4)').run(j2, 'ie', 'REF-9', TS);
  seedCount(w, '2026-10-31', 'view', j1, 1000); // the day before the period
  seedCount(w, '2026-11-01', 'view', j1, 4);
  seedCount(w, '2026-11-07', 'view', j1, 3);
  seedCount(w, '2026-11-08', 'view', j1, 2000); // the day after it
  seedCount(w, '2026-11-02', 'apply_click', j1, 2);
  seedCount(w, '2026-11-03', 'view', j2, 10);
  seedCount(w, '2026-11-03', 'view', other, 555);
  seedCount(w, '2026-11-03', 'view', ukJob, 777, '', 'uk');
  const ad = [...adverts('ie')].find(([, x]) => x.tag === 'mattinson partnership')[0];
  seedCount(w, '2026-11-04', 'ad_click', ad, 6, 'mattinson partnership');
  seedCount(w, '2026-11-04', 'ad_click', 'x1', 444, 'other company');
  return { w, j1, j2, ad };
}

test('the report shows exactly the seeded numbers of the chosen days, and never another company or board', async () => {
  const { w, j1, j2, ad } = await reportWorld();
  const r = await get(w, report('mattinson partnership'));
  const body = await r.json();
  assert.equal(r.status, 200, JSON.stringify(body));
  const by = Object.fromEntries(body.jobs.map((j) => [j.id, [j.views, j.apply_clicks, j.applications, j.reference]]));
  assert.deepEqual(by, { [j1]: [7, 2, 0, ''], [j2]: [10, 0, 0, 'REF-9'] });
  assert.deepEqual(body.totals, { views: 17, apply_clicks: 2, applications: 0, advert_clicks: 6 });
  assert.equal(body.adverts.find((a) => a.advert.endsWith(` ${ad}`)).clicks, 6);
  assert.ok(!/Secret Other|UK Only|x1|444|555|777/.test(JSON.stringify(body)));
  const o = await (await get(w, report('other company'))).json();
  assert.deepEqual([o.jobs.length, o.totals.views, o.totals.advert_clicks], [1, 555, 444]);
  assert.ok(!JSON.stringify(o).toLowerCase().includes('mattinson'));
});

test('the CSV has the same numbers, opens safely in Excel and is a download', async () => {
  const { w, ad } = await reportWorld();
  const r = await get(w, report('mattinson partnership', { csv: true }));
  const bytes = new Uint8Array(await r.arrayBuffer());
  const text = new TextDecoder().decode(bytes);
  assert.deepEqual([...bytes.slice(0, 3)], [0xef, 0xbb, 0xbf]);
  assert.match(r.headers.get('content-type'), /^text\/csv/);
  assert.equal(r.headers.get('content-disposition'), 'attachment; filename="greenjobs-ie-mattinson-partnership-2026-11-01-to-2026-11-07.csv"');
  assert.ok(text.includes('\r\nTotal,,,,,17,2,0\r\n'), text);
  assert.ok(text.includes(` ${ad},6\r\n`) && text.endsWith('\r\nTotal,6\r\n'), text);
  assert.doesNotMatch(text, /(^|[\r\n,"])=HYPERLINK/, 'a title can not run as a formula');
  assert.ok(!/Secret|555|777/.test(text));
});

test('staff only: no sign-in, a forged sign-in and a service token get nothing, page or numbers', async () => {
  const { w } = await reportWorld();
  const service = await signToken({ email: undefined, common_name: 'smoke.access', sub: '' });
  for (const path of ['/admin/report', report('mattinson partnership'), report('mattinson partnership', { csv: true }), '/api/admin/report/companies?q=matt']) {
    for (const token of [null, 'a.b.c', service]) {
      const r = await get(w, path, { token });
      assert.ok([401, 403].includes(r.status), `${path} ${r.status}`);
      assert.ok(!/mattinson|Ecologist/i.test(await r.text()));
    }
  }
});

test('the staging smoke reads back its own made-up company only, and nothing at all where the smoke hook is off', async () => {
  const token = await signToken({ email: undefined, common_name: 'smoke.access', sub: '' });
  const own = report('greenjobs staging smoke');
  const world = async (env) => { const w = await makeWorld({ ACCESS_SERVICE_TOKEN_IDS: 'smoke.access', ...env }); employer(w, 's1', 'GreenJobs Staging Smoke'); employer(w, 'a1', 'Mattinson Partnership'); return w; };
  const on = await world({ ACCOUNT_DEBUG_HOOK: '1', DRY_RUN: '1', MAIL_PROVIDER: 'none' });
  const status = async (w, path) => (await get(w, path, { token })).status;
  assert.equal(await status(on, own), 200);
  for (const p of [report('mattinson partnership'), `${own}&company=mattinson+partnership`, '/admin/report', '/api/admin/report/companies?q=matt']) assert.equal(await status(on, p), 403, p);
  assert.equal(await status(await world({ ACCOUNT_DEBUG_HOOK: '0', DRY_RUN: '1', MAIL_PROVIDER: 'none' }), own), 403);
  assert.equal(await status(await world({ ACCOUNT_DEBUG_HOOK: '1', DRY_RUN: '0' }), own), 403);
});

test('the page and its company list: staff pick a company by part of its name; an advertiser without jobs is there too', async () => {
  const { w } = await reportWorld();
  const html = await (await get(w, '/admin/report')).text();
  assert.match(html, /<script src="\/admin\/report\.js" defer>/);
  assert.match(html, /id="from" type="date" value="2026-10-09"/);
  assert.match(html, /id="to" type="date" value="2026-11-07"/);
  const js = await get(w, '/admin/report.js');
  assert.match(js.headers.get('content-type'), /javascript/);
  new Function(await js.text()); // parses
  assert.ok((await (await get(w, '/admin/')).text()).includes('href="/admin/report"'));
  assert.deepEqual((await (await get(w, '/api/admin/report/companies?q=MATTIN')).json()).companies, [{ company: 'mattinson partnership', name: 'Mattinson Partnership', jobs: 2 }]);
  const own = [...adverts('ie').values()].find((a) => a.tag !== 'mattinson partnership');
  const found = (await (await get(w, `/api/admin/report/companies?q=${encodeURIComponent(own.name.slice(0, 8))}`)).json()).companies;
  assert.ok(found.some((c) => c.company === own.tag && c.jobs === 0));
  assert.equal((await get(w, report(own.tag))).status, 200);
});

test('wrong input: dates, period and company are refused by name; an unknown company is 404', async () => {
  const { w } = await reportWorld();
  const fields = async (p) => { const r = await get(w, p); return [r.status, (await r.json()).fields]; };
  assert.deepEqual(await fields('/api/admin/report'), [400, ['company', 'from', 'to']]);
  assert.deepEqual(await fields(report('a', { from: '2026-02-30' })), [400, ['from']]);
  assert.deepEqual(await fields(report('a', { from: '2026-11-08' })), [400, ['to']]);
  assert.deepEqual(await fields(report('a', { from: '2025-11-06' })), [400, ['range']]);
  assert.equal((await get(w, report("x' OR 1=1 --"))).status, 404);
});

test('without the table (released before the migration, or rolled back): clicks and views still work, the report shows 0', async () => {
  const { w, j1 } = await reportWorld();
  w.db.sqlite.exec(DOWN);
  assert.equal((await count(w, { kind: 'ad_click', ref: AD })).status, 204);
  const page = await w.fetch(new Request(`https://greenjobs.ie/ie/jobs/${j1.split(':')[2]}/`, { headers: { 'User-Agent': HUMAN } }));
  assert.equal(page.status, 200);
  assert.equal(w.db.q('SELECT views FROM job_counters WHERE job_id = ?1', j1)[0].views, 1, 'the old total does not need the new table');
  const body = await (await get(w, report('mattinson partnership'))).json();
  assert.deepEqual([body.counted, body.jobs.length, body.totals.views, body.totals.advert_clicks], [false, 2, 0, 0]);
  assert.equal((await get(w, report('mattinson partnership', { csv: true }))).status, 200);
});

test('migration 0023 is safe twice and over the table staging already has; the down script removes it', () => {
  const db = new DatabaseSync(':memory:');
  db.exec(UP);
  db.prepare("INSERT INTO daily_counts (day, site, kind, ref, n) VALUES ('2026-11-07','ie','view','ie:strat:1',5)").run();
  db.exec(UP);
  assert.equal(db.prepare('SELECT n FROM daily_counts').get().n, 5, 'a second run keeps the numbers');
  db.exec(DOWN);
  db.exec(DOWN);
  assert.equal(db.prepare("SELECT COUNT(*) AS n FROM sqlite_master WHERE name LIKE 'daily_counts%'").get().n, 0);
});

test('main.js: one message per real click, with the id only; the link is never touched and a fault never blocks it', () => {
  const src = readFileSync(new URL('deliverables/greenjobs_redesign_2026-09-22/src/js/main.js', ROOT), 'utf8');
  const code = src.slice(src.indexOf('  function countOf(a) {'), src.indexOf("  doc.addEventListener('click', countClick);"));
  const sent = [];
  const nav = { sendBeacon: (...a) => sent.push(a) };
  const make = (navigator, api = { apiBase: () => '' }) => new Function('navigator', 'window', 'body', 'ED', `${code}; return countClick;`)(navigator, { GJApi: api }, {}, 'ie');
  const link = (attrs) => { const a = { hasAttribute: (k) => k in attrs, getAttribute: (k) => (k in attrs ? attrs[k] : null) }; return { closest: () => a }; };
  const ad = link({ 'data-ad': '10565', href: 'https://x.example/' });
  const click = make(nav);
  click({ type: 'click', button: 0, target: ad });
  click({ type: 'auxclick', button: 1, target: ad });
  click({ type: 'auxclick', button: 2, target: ad }); // right click: a menu, not a visit
  click({ type: 'click', target: link({ 'data-apply': '', 'data-ev-job': 'ie:strat:1', href: 'https://e.example/' }) });
  click({ type: 'click', target: link({ 'data-apply': '', 'data-ev-job': 'ie:strat:2', href: '#apply' }) }); // on-site form: Applications counts it
  click({ type: 'click', target: { closest: () => null } });
  const msg = (kind, ref) => ['/api/count?site=ie', JSON.stringify({ kind, ref })];
  assert.deepEqual(sent, [msg('ad_click', '10565'), msg('ad_click', '10565'), msg('apply_click', 'ie:strat:1')]);
  make({ sendBeacon() { throw new Error('blocked'); } })({ type: 'click', target: ad });
  make({})({ type: 'click', target: ad });
  make(nav, { apiBase: () => null })({ type: 'click', target: ad });
  assert.equal(sent.length, 3);
  assert.doesNotMatch(code, /preventDefault|cookie\b(?!.*read)|localStorage|location/);
});
