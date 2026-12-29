// B12: a closed or edited job must leave the job page, the lists, the search and the JSON within seconds, in every
// data centre, without a D1 job query on every cached hit. Drives the real handler with a fake Cache API that
// honours s-maxage on the test clock. Real multi-data-centre behaviour is modelled as two separate caches.
import { afterEach, test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, seedJob, validJobBody, workerModule } from './helpers.mjs';

const { canonicalOrigin, employersIndexHtml, liveJobs } = await workerModule('routes/board.js');
const { LANDINGS } = await workerModule('site_assets.gen.js');

const HOST = { ie: 'https://greenjobs.ie', uk: 'https://greenjobs.co.uk' };
const EDGE_S = 15; // worst-case edge staleness the design promises
const realCaches = globalThis.caches;
const realError = console.error;
afterEach(() => {
  if (realCaches === undefined) delete globalThis.caches; else globalThis.caches = realCaches;
  console.error = realError;
});

class FakeCache {
  constructor(clock) { this.clock = clock; this.map = new Map(); this.hits = []; this.failDelete = false; }
  async match(req) {
    const e = this.map.get(req.url);
    if (!e || this.clock.now.getTime() >= e.until) return undefined;
    this.hits.push(req.url);
    return new Response(e.body, { status: e.status, headers: e.headers });
  }
  async put(req, res) {
    const cc = res.headers.get('Cache-Control') || '';
    const ttl = Number((/s-maxage=(\d+)/.exec(cc) || /max-age=(\d+)/.exec(cc) || [0, 0])[1]);
    if (/no-store|private/.test(cc) || !ttl) return;
    this.map.set(req.url, { body: await res.arrayBuffer(), status: res.status, headers: [...res.headers], until: this.clock.now.getTime() + ttl * 1000 });
  }
  async delete(req) {
    if (this.failDelete) throw new Error('purge down');
    return this.map.delete(req.url);
  }
}

/** A world whose requests run with a cache and a waitUntil that is drained, as on the edge. */
async function edge(env = {}) {
  const w = await makeWorld(env);
  const dcs = { a: new FakeCache(w.clock), b: new FakeCache(w.clock) };
  const send = async (req, dc = 'a') => {
    globalThis.caches = { default: dcs[dc] };
    const jobs = [];
    const res = await w.handler.fetch(req, w.env, { waitUntil: (p) => jobs.push(p) });
    const settled = await Promise.allSettled(jobs);
    assert.deepEqual(settled.filter((s) => s.status === 'rejected'), [], 'background work never rejects');
    return res;
  };
  const get = async (url, dc = 'a') => {
    const res = await send(new Request(url), dc);
    return { status: res.status, text: await res.text() };
  };
  const write = async (method, path, body, o = {}) => {
    const { dc = 'a', ...rest } = o;
    const res = await send(await adminRequest(method, path, { ...rest, body }), dc);
    return { status: res.status, body: await res.json() };
  };
  const version = (id) => w.db.q('SELECT version FROM jobs WHERE id = ?1', id)[0].version;
  return { w, dcs, send, get, write, version };
}
/** Every public view that can show the job. */
const views = (site, ref, word) => ({
  list: `${HOST[site]}/${site}/jobs/`,
  search: `${HOST[site]}/${site}/jobs/?q=${word}`,
  json: `${HOST[site]}/api/jobs?view=board&site=${site}`,
  sitemap: `${HOST[site]}/sitemap-jobs.xml`,
  job: `${HOST[site]}/${site}/jobs/${ref}/`,
});
const needle = (view, ref, title) => (view === 'sitemap' ? `/jobs/${ref}/` : title);
async function assertShown(e, site, ref, word, title, dc) {
  for (const [name, url] of Object.entries(views(site, ref, word))) {
    const r = await e.get(url, dc);
    assert.equal(r.status, 200, `${name} status`);
    assert.ok(r.text.includes(needle(name, ref, title)), `${name} shows the job`);
  }
}
async function assertGone(e, site, ref, word, title, dc) {
  for (const [name, url] of Object.entries(views(site, ref, word))) {
    const r = await e.get(url, dc);
    if (name === 'job') assert.equal(r.status, 410, 'job page is 410');
    else {
      assert.equal(r.status, 200, `${name} status`);
      assert.ok(!r.text.includes(needle(name, ref, title)), `${name} no longer shows the job`);
    }
  }
}
const heavy = (w) => w.db.log.filter((s) => /FROM jobs j LEFT JOIN employers/.test(s)).length;

for (const site of ['ie', 'uk']) {
  test(`B12 ${site}: a staff close clears the job page, list, search, JSON and sitemap at once here, within ${EDGE_S} s elsewhere`, async () => {
    const e = await edge();
    const host = new URL(HOST[site]).hostname;
    const id = seedJob(e.w, { id: `${site}:strat:9001`, site, title: 'Zebrafish Ecologist' });
    seedJob(e.w, { id: `${site}:strat:9002`, site, title: 'Peatland Officer' });
    for (const dc of ['a', 'b']) await assertShown(e, site, '9001', 'zebrafish', 'Zebrafish Ecologist', dc);
    e.w.advance(1000);
    const r = await e.write('POST', `/api/admin/jobs/${id}/close`, { version: e.version(id) }, { host });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    await assertGone(e, site, '9001', 'zebrafish', 'Zebrafish Ecologist', 'a');
    e.w.advance(EDGE_S * 1000);
    await assertGone(e, site, '9001', 'zebrafish', 'Zebrafish Ecologist', 'b'); // never purged: the key changed
    assert.ok((await e.get(`${HOST[site]}/${site}/jobs/`, 'b')).text.includes('Peatland Officer'));
  });
}

test('B12: an employer close does the same', async () => {
  const e = await edge({ EMPLOYER_POSTING_ENABLED: '1' });
  const id = seedJob(e.w, { id: 'ie:strat:9011', title: 'Zebrafish Ecologist' });
  const emp = e.w.db.q('SELECT employer_id FROM jobs WHERE id = ?1', id)[0].employer_id;
  e.w.db.sqlite.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at)
    VALUES ('jobs@recruiter.example', ?1, 'active', NULL, 'import', '2026-11-01T09:00:00Z', '2026-11-01T09:00:00Z')`).run(emp);
  for (const dc of ['a', 'b']) await assertShown(e, 'ie', '9011', 'zebrafish', 'Zebrafish Ecologist', dc);
  const r = await e.write('POST', `/api/employer/jobs/${id}/close`, { version: e.version(id) }, { claims: { email: 'jobs@recruiter.example' } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  await assertGone(e, 'ie', '9011', 'zebrafish', 'Zebrafish Ecologist', 'a');
  e.w.advance(EDGE_S * 1000);
  await assertGone(e, 'ie', '9011', 'zebrafish', 'Zebrafish Ecologist', 'b');
});

test('B12: an edit, a close and a reopen each show; a job on both boards changes on both', async () => {
  const e = await edge();
  const made = await e.write('POST', '/api/admin/jobs', validJobBody({ title: 'Zebrafish Ecologist', sites: ['ie', 'uk'] }));
  assert.equal(made.status, 201, JSON.stringify(made.body));
  const rows = e.w.db.q('SELECT id, site FROM jobs ORDER BY site');
  assert.deepEqual(rows.map((r) => r.site), ['ie', 'uk']);
  const ref = Object.fromEntries(rows.map((r) => [r.site, `gj-${r.id.split(':')[2]}`]));
  const id = rows[0].id;
  const both = async (fn, title) => {
    e.w.advance(EDGE_S * 1000);
    for (const site of ['ie', 'uk']) for (const dc of ['a', 'b']) await fn(e, site, ref[site], 'ecologist', title, dc);
  };
  await both(assertShown, 'Zebrafish Ecologist');
  const put = (over) => e.write('PUT', `/api/admin/jobs/${id}`, { version: e.version(id), ...over });
  const ed = await put({ title: 'Pangolin Ecologist' });
  assert.equal(ed.status, 200, JSON.stringify(ed.body));
  await both(assertShown, 'Pangolin Ecologist');
  for (const s of ['ie', 'uk']) assert.ok(!(await e.get(`${HOST[s]}/${s}/jobs/`)).text.includes('Zebrafish'), `${s}: old title gone`);
  assert.equal((await e.write('POST', `/api/admin/jobs/${id}/close`, { version: e.version(id) })).status, 200);
  await both(assertGone, 'Pangolin Ecologist');
  const re = await put({ status: 'live' });
  assert.equal(re.status, 200, JSON.stringify(re.body));
  await both(assertShown, 'Pangolin Ecologist');
});

test('B12: disabling a company takes its jobs off, enabling it brings them back', async () => {
  const e = await edge();
  const id = seedJob(e.w, { id: 'ie:strat:9015', title: 'Zebrafish Ecologist' });
  const emp = e.w.db.q('SELECT employer_id FROM jobs WHERE id = ?1', id)[0].employer_id;
  await assertShown(e, 'ie', '9015', 'zebrafish', 'Zebrafish Ecologist');
  const off = await e.write('POST', `/api/admin/companies/${emp}/disable`, {});
  assert.equal(off.body.jobs_closed, 1, JSON.stringify(off.body));
  await assertGone(e, 'ie', '9015', 'zebrafish', 'Zebrafish Ecologist');
  e.w.advance(1000);
  const on = await e.write('POST', `/api/admin/companies/${emp}/enable`, { reopen: true });
  assert.equal(on.body.reopened, 1, JSON.stringify(on.body));
  await assertShown(e, 'ie', '9015', 'zebrafish', 'Zebrafish Ecologist');
});

test('B12: two closes in the same second both show (updated_at has 1 s resolution)', async () => {
  const e = await edge();
  const ids = ['ie:strat:9021', 'ie:strat:9022'].map((id, i) => seedJob(e.w, { id, title: ['Zebrafish Ecologist', 'Pangolin Ecologist'][i] }));
  await e.get(`${HOST.ie}/ie/jobs/`);
  for (const [i, id] of ids.entries()) {
    assert.equal((await e.write('POST', `/api/admin/jobs/${id}/close`, { version: e.version(id) })).status, 200);
    const list = (await e.get(`${HOST.ie}/ie/jobs/`)).text;
    assert.ok(!list.includes(['Zebrafish Ecologist', 'Pangolin Ecologist'][i]), `close ${i + 1} shows`);
  }
});

test('B12: a job whose closing time passes leaves the lists without any write', async () => {
  const e = await edge();
  seedJob(e.w, { id: 'ie:strat:9031', title: 'Zebrafish Ecologist', closing_at: '2026-11-07T10:01:00Z' }); // clock starts 10:00:00
  await assertShown(e, 'ie', '9031', 'zebrafish', 'Zebrafish Ecologist');
  e.w.advance(76 * 1000);
  await assertGone(e, 'ie', '9031', 'zebrafish', 'Zebrafish Ecologist');
});

test('B12: a date-only closing date ends at midnight, not up to 5 minutes later', async () => {
  const e = await edge();
  e.w.clock.now = new Date('2026-11-07T23:59:30Z');
  seedJob(e.w, { id: 'ie:strat:9032', title: 'Zebrafish Ecologist', closing_at: '2026-11-07' });
  await assertShown(e, 'ie', '9032', 'zebrafish', 'Zebrafish Ecologist');
  e.w.clock.now = new Date('2026-11-08T00:00:05Z');
  e.w.advance(EDGE_S * 1000);
  await assertGone(e, 'ie', '9032', 'zebrafish', 'Zebrafish Ecologist');
});

test('B12: a failing purge never breaks the close, and the job still leaves within the version lifetime', async () => {
  const e = await edge();
  const logs = [];
  console.error = (...a) => logs.push(a.join(' '));
  const id = seedJob(e.w, { id: 'ie:strat:9041', title: 'Zebrafish Ecologist' });
  await assertShown(e, 'ie', '9041', 'zebrafish', 'Zebrafish Ecologist');
  e.dcs.a.failDelete = true;
  const r = await e.write('POST', `/api/admin/jobs/${id}/close`, { version: e.version(id) });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal(e.w.db.q('SELECT status FROM jobs WHERE id = ?1', id)[0].status, 'closed');
  assert.ok(logs.some((l) => /edge cache/.test(l)), 'the failure is logged');
  e.w.advance(EDGE_S * 1000);
  await assertGone(e, 'ie', '9041', 'zebrafish', 'Zebrafish Ecologist');
  // no usable Cache API at all: the write still answers
  const id2 = seedJob(e.w, { id: 'ie:strat:9042' });
  globalThis.caches = { get default() { throw new Error('no cache'); } };
  const res = await e.w.handler.fetch(await adminRequest('POST', `/api/admin/jobs/${id2}/close`, { body: { version: 1 } }), e.w.env, {});
  assert.equal(res.status, 200);
});

test('B12: an untouched board is still served from the cache: no job query, one small version query per 15 s', async () => {
  const e = await edge();
  seedJob(e.w, { id: 'ie:strat:9051', title: 'Zebrafish Ecologist' });
  const urls = Object.values(views('ie', '9051', 'zebrafish'));
  for (const u of urls) await e.get(u);
  e.w.db.log.length = 0;
  for (let s = 0; s < 14; s++) {
    e.w.advance(1000);
    for (const u of urls) assert.equal((await e.get(u)).status, 200);
  }
  assert.equal(e.w.db.log.length, 0, `70 cached hits inside 15 s cost D1 nothing: ${e.w.db.log[0]}`);
  for (let s = 0; s < 240; s += 5) {
    e.w.advance(5000);
    for (const u of urls) await e.get(u);
  }
  assert.equal(heavy(e.w), 0, 'no page is rendered again inside its 300 s');
  assert.ok(e.w.db.log.length <= 17, `240 s of traffic = at most 17 small queries, got ${e.w.db.log.length}`);
  // the other board's writes do not empty this board's entries
  const uk = seedJob(e.w, { id: 'uk:strat:9052', site: 'uk' });
  assert.equal((await e.write('POST', `/api/admin/jobs/${uk}/close`, { version: 1 }, { host: 'greenjobs.co.uk' })).status, 200);
  e.w.db.log.length = 0;
  await e.get(urls[0]);
  assert.equal(heavy(e.w), 0, 'a UK close leaves the IE cache in place');
});

test('B12: the version query uses the existing indexes and never walks the jobs table', async () => {
  const e = await edge();
  for (let i = 0; i < 5; i++) seedJob(e.w, { id: `ie:strat:${9060 + i}` });
  e.w.db.log.length = 0;
  await e.get(`${HOST.ie}/ie/jobs/`);
  const sql = e.w.db.log.find((s) => /MAX\(updated_at\)/.test(s));
  assert.ok(sql, 'the version query ran');
  const plan = e.w.db.sqlite.prepare(`EXPLAIN QUERY PLAN ${sql}`).all('ie', '2026-11-07T10:00:00Z').map((r) => r.detail).filter((d) => /\bjobs\b/.test(d));
  assert.equal(plan.length, 3, plan.join(' | '));
  for (const d of plan) assert.match(d, /^SEARCH jobs USING (COVERING )?INDEX (jobs_site_updated|jobs_live) /, d);
});

test('B12: D1 failing keeps cached pages up, does not retry on every hit, and recovers', async () => {
  const e = await edge();
  console.error = () => {};
  const id = seedJob(e.w, { id: 'ie:strat:9071', title: 'Zebrafish Ecologist' });
  const list = `${HOST.ie}/ie/jobs/`;
  await e.get(list);
  const db = e.w.env.DB;
  let tries = 0;
  e.w.env.DB = { prepare() { tries++; throw new Error('D1_ERROR: 429'); } };
  e.w.advance(20 * 1000);
  for (let i = 0; i < 10; i++) {
    const r = await e.get(list);
    assert.equal(r.status, 200);
    assert.ok(r.text.includes('Zebrafish Ecologist'));
  }
  assert.equal(tries, 1, 'one attempt, then a 15 s pause');
  e.w.env.DB = db;
  assert.equal((await e.write('POST', `/api/admin/jobs/${id}/close`, { version: 1 })).status, 200);
  await assertGone(e, 'ie', '9071', 'zebrafish', 'Zebrafish Ecologist');
});

test('B12: a visitor cannot choose the version, and the version address is not public', async () => {
  const e = await edge();
  const id = seedJob(e.w, { id: 'ie:strat:9081', title: 'Zebrafish Ecologist' });
  await e.get(`${HOST.ie}/ie/jobs/`);
  const old = [...e.dcs.a.map.keys()].find((k) => k.includes('/ie/jobs/'));
  assert.equal((await e.write('POST', `/api/admin/jobs/${id}/close`, { version: 1 })).status, 200);
  assert.ok(!(await e.get(old)).text.includes('Zebrafish Ecologist'), 'asking for an old key renders the live state');
  assert.equal((await e.get(`${HOST.ie}/api/_jobs-version?site=ie`)).status, 404);
});

// ---- shared live job rows, lists without descriptions, a slow D1 (perf, 29 Dec 2026) -----------------------------

const never = () => new Promise(() => {});
const until = (ms) => new Promise((ok) => { setTimeout(ok, ms); });
const TAIL = 'Last line of the full advert.';
const long = (word) => `${word} ${'Survey peatland habitats across Munster. '.repeat(60)} ${TAIL}`;
const isRows = (k) => k.includes('/api/_jobs-rows');
const isVersion = (k) => k.includes('/api/_jobs-version');

function facet(w, id, { text, sectors = ['Wind energy'], regions = ['Dublin'], loc = 'ie' }) {
  w.db.sqlite.prepare(`INSERT INTO job_facets (job_id, sectors_json, regions_json, loc_class, search_text, taxonomy_version, set_by, updated_at)
    VALUES (?1, ?2, ?3, ?4, ?5, 1, 'import', 't')`).run(id, JSON.stringify(sectors), JSON.stringify(regions), loc, text);
}
/** Every kind of row: stored text (short, and at the 1500 cap with astral characters), hidden contacts, no facets, no summary, no closing date.
 *  The Worker remembers sanitised descriptions per job id and updated_at for the whole process: each board gets its own
 *  time of day, so one test (or the other side of a comparison) can never supply a description another one lost. */
let boardN = 0;
function mixedBoard(w) {
  const dub = LANDINGS.ie.find((l) => l.region === 'Dublin' || l.kind !== 'sector');
  const f = { regions: [dub.region] };
  const secret = 'Call Jane on 087 123 4567 or jane.doe@acme.example.com.';
  const add = (n, o) => seedJob(w, { id: `ie:strat:${n}`, employer: `Employer ${n % 3}`, posted_at: `2026-11-0${(n % 6) + 1}T09:00:00Z`, ...o });
  const noSummary = (id) => w.db.sqlite.prepare("UPDATE jobs SET summary = '' WHERE id = ?1").run(id);
  facet(w, add(9201, { title: 'Stored text', description: long('Alpha') }), { ...f, text: 'Alpha stored text' });
  facet(w, add(9202, { title: 'Long text', description: long('Beta') }), { ...f, text: `${'\u{1F33F} leaf '.repeat(214)}en` });
  const hidden = add(9203, { title: 'Hidden contacts', description: `${secret} ${long('Gamma')}`, summary: secret });
  facet(w, hidden, { ...f, text: `${secret} stored` });
  noSummary(add(9204, { title: 'No facets row', description: long('Delta') }));
  const both = add(9205, { title: 'Hidden, no summary', description: `${secret} ${long('Epsilon')}` });
  noSummary(both);
  facet(w, both, { ...f, text: `${secret} stored` });
  const bare = add(9206, { title: 'Stored text, no summary', description: long('Zeta'), closing_at: null });
  noSummary(bare);
  facet(w, bare, { ...f, text: 'Zeta stored text' });
  facet(w, add(9207, { title: 'Facets without text', description: long('Eta') }), { ...f, text: null });
  for (const id of [hidden, both]) {
    w.db.sqlite.prepare(`INSERT INTO job_promotions (job_id, premium, feature_score, hide_contact, source, updated_at)
      VALUES (?1, 0, NULL, 1, 'import', '2026-11-01T09:00:00Z')`).run(id);
  }
  w.db.sqlite.prepare('UPDATE jobs SET updated_at = ?1').run(`2026-11-01T09:00:${String(++boardN).padStart(2, '0')}Z`);
  return { landing: dub.slug, secret, refs: [9201, 9202, 9203, 9204, 9205, 9206, 9207].map(String) };
}
/** The same database, whose list query reads the whole row, as before the change. */
function fullReads(db, seen) {
  return {
    batch: (x) => db.batch(x),
    prepare(sql) {
      const whole = sql.replace(/CASE WHEN .*? END AS description/, 'j.description AS description')
        .replace('substr(f.search_text, 1, 1500) AS f_text', 'f.search_text AS f_text');
      if (whole !== sql) seen.push(whole);
      return db.prepare(whole);
    },
  };
}

test('PERF A: lists without the descriptions print exactly what the full rows print', async () => {
  const w = await makeWorld();
  const { landing } = mixedBoard(w);
  const old = await makeWorld();
  mixedBoard(old);
  const seen = [];
  const full = { ...old.env, DB: fullReads(old.db, seen) };
  const paths = ['/ie/jobs/', '/ie/jobs/?q=survey', '/ie/jobs/?q=leaf', '/ie/jobs/?q=stored', '/ie/employers/employer-0/', '/api/jobs?view=board&site=ie',
    '/api/jobs?view=board&site=ie&text=0', '/api/stats?site=ie', '/api/home?site=ie', '/sitemap-jobs.xml', '/jobboard/xmlfeeds/jobfeed.asp?type=RSS'];
  const ask = async (env, path) => {
    const res = await w.handler.fetch(new Request(`${HOST.ie}${path}`), env, {});
    return { status: res.status, text: await res.text() };
  };
  for (const path of paths) {
    const before = seen.length;
    const want = await ask(full, path);
    assert.ok(seen.length > before, `${path}: the comparison really read full rows`);
    const got = await ask(w.env, path);
    assert.equal(got.status, 200, path);
    assert.deepEqual(got, want, path);
  }
  const at = new Date('2026-11-07T10:00:00Z');
  const ix = (env) => employersIndexHtml(env, 'ie', at, new URL(`${HOST.ie}/ie/employers/`));
  assert.equal(await ix(w.env), await ix(full));
  assert.match(await ix(w.env), /employer-0/);
  // pages that print descriptions still have them
  const land = await ask(w.env, `/ie/${landing}/`);
  assert.equal(land.status, 200);
  const ld = land.text.split(TAIL).length - 1;
  assert.ok(ld >= 6, `landing JSON-LD carries the full adverts, got ${ld}`);
});

test('PERF A: a list query brings back a description only for the rows that need one', async () => {
  const w = await makeWorld();
  mixedBoard(w);
  await w.handler.fetch(new Request(`${HOST.ie}/ie/jobs/`), w.env, {});
  const sql = w.db.log.find((s) => /FROM jobs j LEFT JOIN employers/.test(s));
  const rows = w.db.q(sql, 'ie', '2026-11-07T10:00:00Z', 5000);
  assert.deepEqual(rows.filter((r) => r.description != null).map((r) => r.id).sort(), ['ie:strat:9203', 'ie:strat:9204', 'ie:strat:9205', 'ie:strat:9207']);
  assert.equal([...rows.find((r) => r.id === 'ie:strat:9202').f_text].length, 1500);
});

test('PERF A: job pages keep the full description after a list was rendered, and hidden contacts stay hidden', async () => {
  const e = await edge();
  const { refs, secret } = mixedBoard(e.w);
  await e.get(`${HOST.ie}/ie/jobs/`);
  // even a list row whose description is asked for must not leave a blank behind for the job page
  const origin = canonicalOrigin(e.w.env, 'ie', new URL(HOST.ie)); // as the job page's
  for (const j of await liveJobs(e.w.env, 'ie', '2026-11-07T10:00:00Z', origin)) assert.equal(typeof j.description_html, 'string');
  for (const ref of refs) {
    const r = await e.get(`${HOST.ie}/ie/jobs/${ref}/`);
    assert.equal(r.status, 200, ref);
    assert.ok(r.text.split(TAIL).length > 2, `${ref}: body and JSON-LD carry the whole advert`);
    if (['9203', '9205'].includes(ref)) for (const x of ['087 123 4567', 'jane.doe@acme.example.com']) assert.ok(!r.text.includes(x), `${ref} hides ${x}`);
  }
  assert.ok(secret.includes('087 123 4567'));
});

test('PERF B: a second, different address of the board reads no job rows; a job page still reads its own', async () => {
  const e = await edge();
  mixedBoard(e.w);
  await e.get(`${HOST.ie}/ie/jobs/`);
  assert.equal(heavy(e.w), 1);
  const at = (re) => e.w.db.log.findIndex((s) => re.test(s));
  assert.ok(at(/MAX\(updated_at\)/) < at(/FROM jobs j LEFT JOIN employers/), 'the version is read before the rows filed under it');
  const others = ['/ie/jobs/?q=alpha', '/ie/jobs/?page=1', '/ie/employers/employer-1/', '/api/jobs?view=board&site=ie', '/api/stats?site=ie', '/api/home?site=ie', '/sitemap-jobs.xml'];
  for (const p of others) assert.equal((await e.get(`${HOST.ie}${p}`)).status, 200, p);
  assert.equal(heavy(e.w), 1, 'seven more addresses, no job list read');
  assert.ok((await e.get(`${HOST.ie}/ie/jobs/?q=stored`)).text.includes('Stored text'));
  await e.get(`${HOST.ie}/ie/jobs/9201/`);
  assert.equal(heavy(e.w), 2, 'the job page needs the full row');
  await e.get(`${HOST.ie}/ie/jobs/?q=alpha`, 'b');
  assert.equal(heavy(e.w), 3, 'another data centre has its own');
  e.w.advance(331 * 1000);
  await e.get(`${HOST.ie}/ie/jobs/?q=beta`);
  assert.equal(heavy(e.w), 4, 'the rows live 330 s');
});

test('PERF B: a job write makes the page and the shared rows unused; the other board keeps its own', async () => {
  const e = await edge();
  const id = seedJob(e.w, { id: 'ie:strat:9211', title: 'Zebrafish Ecologist' });
  seedJob(e.w, { id: 'uk:strat:9212', site: 'uk', title: 'Peatland Officer' });
  await e.get(`${HOST.ie}/ie/jobs/`);
  await e.get(`${HOST.uk}/uk/jobs/`);
  const old = [...e.dcs.a.map.keys()].filter((k) => isRows(k) && k.includes('site=ie'));
  assert.equal(old.length, 1);
  e.w.advance(1000);
  assert.equal((await e.write('POST', `/api/admin/jobs/${id}/close`, { version: 1 })).status, 200);
  e.w.db.log.length = 0;
  e.dcs.a.hits.length = 0;
  for (const p of ['/ie/jobs/', '/ie/jobs/?q=zebrafish', '/api/jobs?view=board&site=ie']) {
    assert.ok(!(await e.get(`${HOST.ie}${p}`)).text.includes('Zebrafish Ecologist'), `${p}: closed job gone`);
  }
  assert.equal(heavy(e.w), 1, 'read once under the new version, then shared');
  assert.ok(!e.dcs.a.hits.includes(old[0]), 'the old rows entry is never read again');
  const uk = (await e.get(`${HOST.uk}/uk/jobs/?q=peatland`)).text;
  assert.ok(uk.includes('Peatland Officer') && heavy(e.w) === 1, 'the UK rows are still shared');
});

test('PERF B: a job that closes while its rows are shared is not shown from them', async () => {
  const e = await edge();
  seedJob(e.w, { id: 'ie:strat:9221', title: 'Zebrafish Ecologist', closing_at: '2026-11-07T10:00:10Z' });
  assert.ok((await e.get(`${HOST.ie}/ie/jobs/`)).text.includes('Zebrafish Ecologist'));
  e.w.advance(12 * 1000); // the version is still trusted (< 15 s)
  assert.ok(!(await e.get(`${HOST.ie}/ie/jobs/?sort=x`)).text.includes('Zebrafish Ecologist'));
  assert.equal(heavy(e.w), 1, 'served from the shared rows');
});

test('PERF B: a broken, foreign or silent rows entry means D1 is asked', async () => {
  const e = await edge();
  console.error = () => {};
  seedJob(e.w, { id: 'ie:strat:9231', title: 'Zebrafish Ecologist' });
  await e.get(`${HOST.ie}/ie/jobs/`);
  const key = [...e.dcs.a.map.keys()].find(isRows);
  let n = 0;
  const shows = async (why) => {
    const before = heavy(e.w);
    const r = await e.get(`${HOST.ie}/ie/jobs/?n=${++n}`);
    assert.equal(r.status, 200, why);
    assert.ok(r.text.includes('Zebrafish Ecologist'), why);
    assert.equal(heavy(e.w), before + 1, `${why}: D1 asked`);
  };
  const { t: at, rows } = JSON.parse(new TextDecoder().decode(e.dcs.a.map.get(key).body));
  assert.ok(Number.isFinite(at) && rows.length === 1);
  const entry = (o) => JSON.stringify({ t: at, rows, ...o });
  for (const body of ['not json', '', '{}', 'null', '[null]', JSON.stringify(rows), entry({ rows: undefined }), entry({ rows: {} }), entry({ rows: [null] }),
    entry({ rows: [{ site: 'ie' }] }), entry({ rows: [{ id: 'uk:strat:1', site: 'uk', status: 'live' }] }), entry({ t: undefined }), entry({ t: null }),
    entry({ t: String(at) }), entry({ t: at + 1000 })]) {
    e.dcs.a.map.set(key, { ...e.dcs.a.map.get(key), body });
    await shows(JSON.stringify(body));
  }
  const match = e.dcs.a.match.bind(e.dcs.a);
  e.dcs.a.match = (req) => (isRows(req.url) ? never() : match(req));
  const t = Date.now();
  await shows('no answer');
  assert.ok(Date.now() - t < 800, `a silent cache costs 300 ms, took ${Date.now() - t}`);
  e.dcs.a.match = async (req) => { if (isRows(req.url)) throw new Error('cache down'); return match(req); };
  await shows('cache error');
});

/** A board whose shared rows are in the cache, and whose job list query can be held back or fail. `visit` answers
 *  before the background work is done; `settle` waits for that work. */
async function sharedRows(job = {}) {
  const e = await edge();
  console.error = () => {};
  const id = seedJob(e.w, { id: 'ie:strat:9261', title: 'Zebrafish Ecologist', ...job });
  await e.get(`${HOST.ie}/ie/jobs/`);
  const s = { e, id, mode: 'ok', asked: 0 }; // mode: ok, hold (read, then answer on release), hang, fail
  const gate = new Promise((ok) => { s.release = ok; });
  const wrap = (st) => {
    const { bind, all } = st;
    st.bind = (...p) => wrap(bind.apply(st, p));
    st.all = async () => {
      const { mode } = s;
      s.asked++;
      if (mode === 'fail') throw new Error('D1_ERROR');
      if (mode === 'hang') return never();
      const rows = await all.call(st);
      if (mode === 'hold') await gate;
      return rows;
    };
    return st;
  };
  const db = e.w.env.DB;
  e.w.env.DB = { batch: (x) => db.batch(x), prepare: (sql) => (/FROM jobs j LEFT JOIN employers/.test(sql) ? wrap(db.prepare(sql)) : db.prepare(sql)) };
  const jobs = [];
  let n = 0;
  s.visit = async () => { // a new address every time, so the page itself is never in the cache
    globalThis.caches = { default: e.dcs.a };
    const t = Date.now();
    const res = await e.w.handler.fetch(new Request(`${HOST.ie}/ie/jobs/?n=${++n}`), e.w.env, { waitUntil: (p) => jobs.push(p) });
    assert.equal(res.status, 200);
    return { shown: (await res.text()).includes('Zebrafish Ecologist'), ms: Date.now() - t };
  };
  s.settle = async () => {
    const done = await Promise.allSettled(jobs.splice(0));
    assert.deepEqual(done.filter((x) => x.status === 'rejected'), [], 'background work never rejects');
  };
  s.entry = () => [...e.dcs.a.map].find(([k]) => isRows(k))[1];
  s.age = () => (e.w.clock.now.getTime() - JSON.parse(new TextDecoder().decode(s.entry().body)).t) / 1000;
  return s;
}

test('PERF D: rows under 15 s old cost no D1 read; from 15 s they are served at once and read again after the answer', async () => {
  const s = await sharedRows();
  s.e.w.advance(14999);
  assert.ok((await s.visit()).shown);
  await s.settle();
  assert.equal(s.asked, 0, 'fresh rows: D1 not asked');
  assert.equal(s.age(), 14.999);
  s.e.w.advance(1);
  s.mode = 'hold';
  const a = await s.visit();
  assert.ok(a.shown && a.ms < 500, `answered in ${a.ms} ms while D1 was silent`);
  assert.equal(s.asked, 1);
  assert.equal(s.age(), 15, 'not stored yet');
  s.e.w.advance(2000);
  s.release();
  await s.settle();
  assert.equal(s.age(), 2, 'stored with the time the read was started');
  await s.visit();
  assert.equal(s.asked, 1, 'fresh again');
});

test('PERF D: a page made from 250 s old rows leaves rows that another address finds 200 s later', async () => {
  const s = await sharedRows();
  s.e.w.advance(250 * 1000);
  assert.ok((await s.visit()).shown);
  await s.settle();
  assert.equal(s.asked, 1, 'read again once');
  s.e.w.advance(200 * 1000);
  s.mode = 'hold'; // a read on the visitor's time would now be seen as a wait
  const b = await s.visit();
  assert.ok(b.shown && b.ms < 500, `no wait for D1: ${b.ms} ms`);
  assert.equal(s.asked, 2, 'only the read after the answer');
  s.release();
  await s.settle();
  assert.equal(s.age(), 0);
});

test('PERF D: the rows outlive a page made from 14.999 s old rows, even when that page is stored 14 s later', async () => {
  const s = await sharedRows();
  s.e.w.advance(14999);
  const put = s.e.dcs.a.put.bind(s.e.dcs.a);
  s.e.dcs.a.put = (req, res) => { if (req.url.includes('?n=1')) s.e.w.advance(14000); return put(req, res); };
  assert.ok((await s.visit()).shown);
  await s.settle();
  s.e.dcs.a.put = put;
  assert.equal(s.asked, 0, 'fresh rows: not read again');
  assert.equal(s.age(), 28.999, 'the page was stored 14 s after its request');
  const page = [...s.e.dcs.a.map].find(([k]) => k.includes('?n=1'))[1];
  s.e.w.advance(page.until - s.e.w.clock.now.getTime() - 1); // the last moment the page is in the cache
  s.mode = 'hold';
  const b = await s.visit();
  assert.ok(b.shown && b.ms < 500, `no wait for D1: ${b.ms} ms`);
  assert.equal(s.asked, 1, 'only the read after the answer');
  s.release();
  await s.settle();
  assert.equal(s.age(), 0);
});

test('PERF D: rows of 330 s are never used, even when the cache still hands them out', async () => {
  const s = await sharedRows();
  s.entry().until = Infinity;
  s.e.w.advance(329 * 1000);
  s.mode = 'fail';
  assert.ok((await s.visit()).shown, '329 s: still served');
  await s.settle();
  s.mode = 'ok';
  s.e.w.db.sqlite.prepare('UPDATE jobs SET title = ?1').run('Pangolin Ecologist'); // not a job write: same version
  s.e.w.advance(1000);
  assert.ok(!(await s.visit()).shown, '330 s: D1 asked before the answer');
  await s.settle();
  assert.equal(s.age(), 0);
});

test('PERF D: a failed read after the answer keeps the old rows, and the next visit tries again', async () => {
  const s = await sharedRows();
  s.e.w.advance(100 * 1000);
  s.mode = 'fail';
  for (let i = 1; i <= 2; i++) {
    assert.ok((await s.visit()).shown);
    await s.settle();
    assert.equal(s.asked, i);
    assert.equal(s.age(), 100, 'the old entry is still there');
  }
  s.mode = 'ok';
  await s.visit();
  await s.settle();
  assert.equal(s.age(), 0);
});

test('PERF D: a burst of 10 visitors reads the rows again once', async () => {
  const s = await sharedRows();
  s.e.w.advance(100 * 1000);
  s.mode = 'hold';
  const all = await Promise.all(Array.from({ length: 10 }, () => s.visit()));
  assert.ok(all.every((x) => x.shown));
  assert.equal(s.asked, 1);
  s.release();
  await s.settle();
  assert.equal(s.asked, 1);
  assert.equal(s.age(), 0);
});

test('PERF D: a D1 or a cache write that never answers does not block later reads', async (t) => {
  const s = await sharedRows();
  s.e.w.advance(100 * 1000);
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const pass = async (ms) => { t.mock.timers.tick(ms); for (let i = 0; i < 5; i++) await new Promise((ok) => { setImmediate(ok); }); };
  s.mode = 'hang';
  assert.ok((await s.visit()).shown);
  await pass(3000);
  assert.ok((await s.visit()).shown);
  assert.equal(s.asked, 2, 'the two tries of within.js; the second visit started none');
  await pass(11500);
  assert.ok((await s.visit()).shown);
  assert.equal(s.asked, 2, '14.5 s: the second try may still answer, so no other read is started');
  await pass(500);
  await s.settle();
  s.mode = 'ok';
  const put = s.e.dcs.a.put.bind(s.e.dcs.a);
  s.e.dcs.a.put = (req, res) => (isRows(req.url) ? never() : put(req, res));
  assert.ok((await s.visit()).shown);
  assert.equal(s.asked, 3, 'asked again after the D1 limit');
  await pass(20000);
  await s.settle();
  s.e.dcs.a.put = put;
  assert.equal(s.age(), 100);
  await s.visit();
  await s.settle();
  assert.equal(s.asked, 4, 'asked again after the write limit');
  assert.equal(s.age(), 0);
});

test('PERF D: a job whose closing date passes is not shown from old rows', async () => {
  const s = await sharedRows({ closing_at: '2026-11-07T10:01:45Z' });
  s.mode = 'fail'; // the rows stay the ones of 10:00:00
  s.e.w.advance(100 * 1000);
  assert.ok((await s.visit()).shown);
  s.e.w.advance(12 * 1000); // the version is still trusted (< 15 s)
  assert.ok(!(await s.visit()).shown);
  await s.settle();
  assert.equal(s.age(), 112, 'served from the old rows');
});

test('PERF D: a new version never uses the old rows, not even when their read ends after the close', async () => {
  const s = await sharedRows();
  s.e.w.advance(100 * 1000);
  s.mode = 'hold';
  assert.ok((await s.visit()).shown); // has the rows with the job read again; they arrive late
  s.mode = 'ok';
  assert.equal((await s.e.write('POST', `/api/admin/jobs/${s.id}/close`, { version: 1 })).status, 200);
  assert.ok(!(await s.visit()).shown);
  s.release();
  await s.settle();
  for (const ms of [0, 20 * 1000]) {
    s.e.w.advance(ms);
    assert.ok(!(await s.visit()).shown);
    await s.settle();
  }
});

test('PERF B: no shared rows without a version, without ctx, with an Origin header, or without a Cache API', async () => {
  const e = await edge({ ALLOWED_ORIGINS: 'https://greenjobs.ie' });
  console.error = () => {};
  seedJob(e.w, { id: 'ie:strat:9241', title: 'Zebrafish Ecologist' });
  const url = `${HOST.ie}/api/jobs?view=board&site=ie`;
  const reads = async (why, req, env, ctx) => {
    const before = heavy(e.w);
    e.dcs.a.hits.length = 0;
    const jobs = [];
    globalThis.caches = why === 'no Cache API' ? undefined : { default: e.dcs.a };
    const res = await e.w.handler.fetch(req, env, ctx ? { waitUntil: (p) => jobs.push(p) } : {});
    assert.equal(res.status, 200, why);
    assert.ok((await res.text()).includes('Zebrafish Ecologist'), why);
    await Promise.all(jobs);
    assert.equal(heavy(e.w), before + 1, `${why}: D1 asked`);
    assert.equal(e.dcs.a.hits.filter(isRows).length, 0, `${why}: rows not read`);
  };
  const db = e.w.env.DB;
  const noVersion = { ...e.w.env, DB: { batch: (x) => db.batch(x), prepare(sql) { if (/MAX\(updated_at\)/.test(sql)) throw new Error('D1_ERROR'); return db.prepare(sql); } } };
  await reads('no version', new Request(url), noVersion, true);
  await reads('no ctx', new Request(`${url}&limit=9`), e.w.env, false);
  assert.equal([...e.dcs.a.map.keys()].filter(isRows).length, 0, 'nothing filed so far');
  e.dcs.a.map.clear();
  await e.get(`${HOST.ie}/ie/jobs/`); // now the rows are there
  assert.equal([...e.dcs.a.map.keys()].filter(isRows).length, 1);
  await reads('Origin header', new Request(url, { headers: { Origin: 'https://greenjobs.ie' } }), e.w.env, true);
  await reads('no Cache API', new Request(url), e.w.env, true);
  await reads('no ctx, rows there', new Request(url), e.w.env, false);
});

test('PERF B: the shared rows and the version are not addresses a visitor can open', async () => {
  const e = await edge();
  seedJob(e.w, { id: 'ie:strat:9251', title: 'Zebrafish Ecologist' });
  await e.get(`${HOST.ie}/ie/jobs/`);
  const keys = [...e.dcs.a.map.keys()].filter((k) => isRows(k) || isVersion(k));
  assert.equal(keys.length, 2, keys.join(' '));
  for (const u of [...keys, `${HOST.ie}/api/_jobs-rows`, `${HOST.ie}/api/_jobs-version`]) {
    const r = await e.get(u);
    assert.equal(r.status, 404, u);
    assert.ok(!r.text.includes('Zebrafish'), u);
  }
});

/** A board in the cache under a known version, whose job was then closed elsewhere, with a D1 that holds back the
 *  version query until release(). `visit` answers before the background work is done; `settle` waits for that work. */
async function slowVersion({ known = true } = {}) {
  const e = await edge();
  console.error = () => {};
  const id = seedJob(e.w, { id: 'ie:strat:9301', title: 'Zebrafish Ecologist' });
  const list = `${HOST.ie}/ie/jobs/`;
  if (known) await e.get(list);
  e.w.advance(20 * 1000);
  e.w.db.sqlite.prepare("UPDATE jobs SET status = 'closed', version = version + 1, updated_at = '2026-11-07T10:00:15Z' WHERE id = ?1").run(id);
  const db = e.w.env.DB;
  let release;
  let asked = 0;
  const gate = new Promise((ok) => { release = ok; });
  const hold = (st) => {
    const { bind, first } = st;
    st.bind = (...p) => hold(bind.apply(st, p));
    st.first = async () => { asked++; const err = await gate; if (err) throw err; return first.call(st); };
    return st;
  };
  e.w.env.DB = { batch: (x) => db.batch(x), prepare: (sql) => (/MAX\(updated_at\)/.test(sql) ? hold(db.prepare(sql)) : db.prepare(sql)) };
  const jobs = [];
  const visit = async (url = list) => {
    globalThis.caches = { default: e.dcs.a };
    const t = Date.now();
    const res = await e.w.handler.fetch(new Request(url), e.w.env, { waitUntil: (p) => jobs.push(p) });
    return { status: res.status, text: await res.text(), ms: Date.now() - t };
  };
  const stored = () => JSON.parse(new TextDecoder().decode([...e.dcs.a.map].find(([k]) => isVersion(k))[1].body));
  return { e, visit, release, stored, asked: () => asked, settle: () => Promise.all(jobs) };
}

test('PERF C: a silent D1 with a known version: the cached page within 600 ms, then the late version is used', async () => {
  const s = await slowVersion();
  const old = s.stored().v;
  const a = await s.visit();
  assert.ok(a.ms < 600, `answered in ${a.ms} ms`);
  assert.ok(a.text.includes('Zebrafish Ecologist'), 'the last known copy');
  const b = await s.visit();
  assert.ok(b.ms < 200 && s.asked() === 1, 'the next visitor does not wait or ask again');
  s.release();
  await s.settle();
  assert.notEqual(s.stored().v, old, 'the late version is stored');
  s.e.w.advance(1000);
  const c = await s.visit();
  assert.ok(!c.text.includes('Zebrafish Ecologist'), 'the next request uses it');
  assert.equal(s.asked(), 1, 'without asking D1 again');
});

test('PERF C: a slow write of the old version cannot replace the late one', async () => {
  const s = await slowVersion();
  const old = s.stored().v;
  const put = s.e.dcs.a.put.bind(s.e.dcs.a);
  let writes = 0;
  s.e.dcs.a.put = async (req, res) => { if (isVersion(req.url) && ++writes === 1) await until(120); return put(req, res); };
  await s.visit();
  s.release();
  await s.settle();
  await until(200); // past the slow write, whether or not the background work waited for it
  assert.equal(writes, 2);
  assert.notEqual(s.stored().v, old);
});

test('PERF C: a late D1 error keeps the last known version and never surfaces', async () => {
  const s = await slowVersion();
  const old = s.stored().v;
  assert.equal((await s.visit()).status, 200);
  s.release(new Error('D1_ERROR: late'));
  await s.settle();
  assert.equal(s.stored().v, old);
  assert.ok((await s.visit()).text.includes('Zebrafish Ecologist'));
});

test('PERF C: with no known version D1 still gets its full second', async () => {
  const s = await slowVersion({ known: false });
  // a stored "none" is not a known version either
  s.e.dcs.a.map.set(`${HOST.ie}/api/_jobs-version?site=ie`, { body: JSON.stringify({ v: 'none', t: s.e.w.clock.now.getTime() - 20000 }), status: 200, headers: [], until: Infinity });
  setTimeout(s.release, 650);
  const a = await s.visit();
  assert.ok(a.ms >= 600 && a.ms < 1000, `waited for the answer: ${a.ms} ms`);
  await s.settle();
  assert.match(s.stored().v, /^2026-11-07\./);
  assert.ok([...s.e.dcs.a.map.keys()].some((k) => /\/ie\/jobs\/\?gjv=2026-11-07\./.test(k)), 'filed under the real version');
});
