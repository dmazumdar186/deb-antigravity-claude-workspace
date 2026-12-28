// B12: a closed or edited job must leave the job page, the lists, the search and the JSON within seconds, in every
// data centre, without a D1 job query on every cached hit. Drives the real handler with a fake Cache API that
// honours s-maxage on the test clock. Real multi-data-centre behaviour is modelled as two separate caches.
import { afterEach, test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, seedJob, validJobBody } from './helpers.mjs';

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
