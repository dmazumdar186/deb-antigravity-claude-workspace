// H28 follow-on: the public JSON reads answered 500 after about 15 s while D1 did not answer. Now they give the last good
// copy under the same rules as the pages (transient_read_h28.test.mjs), else 503 {"error":"unavailable"}; a fault in our
// own code stays 500. Drives the real handler with a fake Cache API on the test clock; real waits run 100 times faster.
import { afterEach, beforeEach, test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const HOST = { ie: 'https://greenjobs.ie', uk: 'https://greenjobs.co.uk' };
const UUID = '11111111-2222-4333-8444-555555555555';
const TITLE = 'Zebrafish Ecologist';
const real = { caches: globalThis.caches, error: console.error, setTimeout: globalThis.setTimeout };
let logs;
beforeEach(() => {
  logs = [];
  console.error = (...a) => logs.push(a.join(' '));
  globalThis.setTimeout = (fn, ms, ...a) => real.setTimeout(fn, ms / 100, ...a);
});
afterEach(() => {
  if (real.caches === undefined) delete globalThis.caches; else globalThis.caches = real.caches;
  console.error = real.error;
  globalThis.setTimeout = real.setTimeout;
});

class FakeCache {
  constructor(clock) { this.clock = clock; this.map = new Map(); }
  async match(req) {
    const e = this.map.get(req.url);
    return e && this.clock.now.getTime() < e.until ? new Response(e.body, { status: e.status, headers: e.headers }) : undefined;
  }
  async put(req, res) {
    const cc = res.headers.get('Cache-Control') || '';
    const ttl = Number((/s-maxage=(\d+)/.exec(cc) || /max-age=(\d+)/.exec(cc) || [0, 0])[1]);
    assert.ok(res.status < 500, 'a 5xx is never put in the cache');
    this.map.set(req.url, { body: await res.arrayBuffer(), status: res.status, headers: [...res.headers], until: this.clock.now.getTime() + ttl * 1000 });
  }
  async delete(req) { return this.map.delete(req.url); }
}

const d1Error = () => { throw new Error('D1_ERROR: D1 DB is overloaded. Requests queued for too long.'); };
const silent = () => new Promise(() => {});

/** The handler with two data centres; while `d1.read` is set, every database read runs it instead. */
async function edge(site) {
  const w = await makeWorld({ ALLOWED_ORIGINS: 'https://one.example,https://two.example' });
  const dcs = { a: new FakeCache(w.clock), b: new FakeCache(w.clock) };
  const db = w.env.DB;
  const d1 = { read: null };
  w.env.DB = {
    prepare: (sql) => (d1.read ? { bind() { return this; }, all: async () => d1.read(sql), first: async () => d1.read(sql), run: async () => d1.read(sql) } : db.prepare(sql)),
    batch: (x) => (d1.read ? d1.read('batch') : db.batch(x)),
  };
  const send = async (req, dc = 'a') => {
    globalThis.caches = { default: dcs[dc] };
    const jobs = [];
    const res = await w.handler.fetch(req, w.env, { waitUntil: (p) => jobs.push(p) });
    const text = await res.text();
    await Promise.all(jobs);
    return { status: res.status, headers: res.headers, render: res.headers.get('x-gj-render'), text };
  };
  const get = (path, { dc, ...headers } = {}) => send(new Request(HOST[site] + path, { headers }), dc);
  const id = `${site}:gj:${UUID}`;
  seedJob(w, { id, site, source: 'console', title: TITLE });
  const paths = ['/api/jobs', '/api/jobs?view=board', `/api/jobs/${encodeURIComponent(id)}`, '/api/home', '/api/stats'];
  /** Long after every ordinary entry has ended, D1 confirms that no job changed; two minutes later it fails. The visits
   *  carry an Origin header, so they leave no shared job rows (jobRows): what is served is the last good copy. */
  const outage = async (read, { bothEditions = false } = {}) => {
    w.advance(3 * 3600 * 1000);
    const cross = { Origin: 'https://one.example' };
    await get('/api/jobs?limit=7', cross);
    if (bothEditions) await get('/api/jobs?view=board&limit=7&site=uk', cross); // each edition has its own job version
    w.advance(120 * 1000);
    d1.read = read;
    logs.length = 0;
  };
  const close = async (dc) => (await send(await adminRequest('POST', `/api/admin/jobs/${id}/close`, { host: new URL(HOST[site]).hostname, body: { version: 1 } }), dc)).status;
  return { w, d1, dcs, send, get, paths, outage, close };
}
function assert503(r, name) {
  assert.equal(r.status, 503, name);
  assert.deepEqual(JSON.parse(r.text), { error: 'unavailable' }, name);
  assert.match(r.headers.get('content-type'), /application\/json/, name);
  assert.equal(r.headers.get('retry-after'), '60', name);
  assert.equal(r.headers.get('cache-control'), 'no-store', name);
}
const copies = (cache) => [...cache.map.keys()].filter((k) => k.includes('/api/_last-good'));

for (const site of ['ie', 'uk']) {
  for (const [name, read] of [['does not answer', silent], ['answers with an error', d1Error]]) {
    test(`${site}: D1 ${name}: every public JSON read gives its last good copy, marked and logged`, async () => {
      const e = await edge(site);
      const live = {};
      for (const p of e.paths) {
        live[p] = await e.get(p);
        assert.equal(live[p].status, 200, p);
        assert.equal(live[p].render, null, p);
      }
      await e.outage(read);
      for (const p of e.paths) {
        const r = await e.get(p);
        assert.equal(r.status, 200, p);
        assert.equal(r.render, 'stale-copy', p); // what src/uptime.js counts as a failed check
        assert.equal(r.headers.get('cache-control'), 'public, max-age=30', p);
        assert.equal(r.text, live[p].text, p);
        assert.ok(p === '/api/stats' || r.text.includes(TITLE), p);
      }
      assert.equal(logs.filter((l) => /last good copy served/.test(l)).length, e.paths.length);
      e.d1.read = null;
      e.w.advance(16 * 1000);
      for (const p of e.paths) assert.equal((await e.get(p)).render, null, `${p}: live again`);
    });

    test(`${site}: D1 ${name} and there is no copy: 503 JSON, never cached`, async () => {
      const e = await edge(site);
      e.d1.read = read;
      for (const p of e.paths) assert503(await e.get(p), p);
      assert.equal(logs.filter((l) => /no good copy, 503/.test(l)).length, e.paths.length);
      assert.deepEqual([...e.dcs.a.map.keys()].filter((k) => !k.includes('_jobs-version')), []);
      const cross = await e.get('/api/jobs', { Origin: 'https://one.example' });
      assert503(cross, 'cross-origin');
      assert.equal(cross.headers.get('access-control-allow-origin'), 'https://one.example', 'the page there can read the 503');
      delete globalThis.caches; // no Cache API at all
      const res = await e.w.handler.fetch(new Request(`${HOST[site]}/api/home`), e.w.env, {});
      assert.equal(res.status, 503);
    });
  }

  test(`${site}: a copy carries the CORS header of the request it answers, never the one it was made for`, async () => {
    const e = await edge(site);
    const from = (o) => (o ? { Origin: o } : {});
    for (const p of e.paths) {
      const r = await e.get(p, from('https://one.example'));
      assert.equal(r.headers.get('access-control-allow-origin'), 'https://one.example', p);
    }
    for (const [k, v] of e.dcs.a.map) assert.ok(!v.headers.some(([h]) => /^(access-control-|vary)/i.test(h)), k);
    await e.outage(d1Error);
    for (const p of e.paths) {
      for (const o of ['https://two.example', null, 'https://one.example']) {
        const r = await e.get(p, from(o));
        assert.equal(r.render, 'stale-copy', `${p} from ${o}`);
        assert.equal(r.headers.get('access-control-allow-origin'), o, `${p} from ${o}`);
        assert.equal(r.headers.get('vary'), o ? 'Origin' : null, `${p} from ${o}`);
      }
      const r = await e.get(p, from('https://evil.example'));
      assert.equal(r.status, 403, p);
      assert.equal(r.headers.get('access-control-allow-origin'), null, p);
    }
  });

  test(`${site}: a job closed before D1 fails does not come back as open: at once here, within 5 minutes elsewhere`, async () => {
    const e = await edge(site);
    for (const dc of ['a', 'b']) for (const p of e.paths) assert.equal((await e.get(p, { dc })).status, 200);
    e.w.advance(1000);
    assert.equal(await e.close('a'), 200);
    e.d1.read = d1Error;
    for (const p of e.paths) assert503(await e.get(p, { dc: 'a' }), `${p} where the close was handled`);
    const last = {};
    for (let s = 20; s <= 400; s += 20) { // steady traffic during the outage must not extend the limit
      e.w.advance(20 * 1000);
      for (const p of e.paths) {
        const r = await e.get(p, { dc: 'b' });
        if (r.status === 200) last[p] = s; else assert503(r, `${p} ${s} s`);
      }
    }
    for (const p of e.paths) assert.ok(last[p] >= 200 && last[p] <= 300, `${p}: shown until ${last[p]} s after the close`);
    e.d1.read = null;
    e.w.advance(16 * 1000);
    assert.equal((await e.get(e.paths[2], { dc: 'b' })).status, 410);
    for (const p of e.paths) assert.ok(!(await e.get(p, { dc: 'b' })).text.includes(TITLE), p);
    // D1 confirmed the close here: the open copies are retired although they are still in the cache
    await e.outage(d1Error);
    for (const p of e.paths) assert.ok(!(await e.get(p, { dc: 'b' })).text.includes(TITLE), `${p} in the next outage`);
  });

  test(`${site}: in an outage the shared job rows answer for 5 minutes after D1 last confirmed them, and a page made from them ends with them`, async () => {
    const e = await edge(site);
    await e.get('/api/jobs?view=board&limit=7');
    e.d1.read = d1Error;
    const last = {};
    const lists = ['/api/jobs?view=board&limit=6', '/api/stats', `/${site}/jobs/?q=Zebrafish`]; // never asked before the outage
    for (let s = 20; s <= 700; s += 20) {
      e.w.advance(20 * 1000);
      for (const p of lists) {
        const r = await e.get(p);
        if (r.status !== 200) { assert.equal(r.status, 503, `${p} ${s} s`); continue; }
        if (p !== '/api/stats') assert.ok(r.text.includes(TITLE), p);
        last[p] = s;
      }
    }
    for (const p of lists) assert.equal(last[p], 300, `${p}: shown until ${last[p]} s`);
    e.d1.read = null;
    e.w.advance(16 * 1000);
    for (const p of lists) assert.equal((await e.get(p)).status, 200, `${p} after the outage`);
    const page = [...e.dcs.a.map].find(([k]) => /limit=6&gjv/.test(k))[1];
    assert.equal(page.until - e.w.clock.now.getTime(), 300 * 1000, 'stored for its full time once D1 confirms');
  });

  test(`${site}: job versions that are not read cost no extra job query, and pages are still stored`, async () => {
    const e = await edge(site);
    const asked = { rows: 0 };
    const { prepare } = e.w.env.DB;
    e.w.env.DB.prepare = (sql) => {
      if (/MAX\(updated_at\)/.test(sql)) return { bind() { return this; }, first: async () => d1Error() };
      if (/FROM jobs j LEFT JOIN employers/.test(sql)) asked.rows += 1;
      return prepare(sql);
    };
    const failing = e.w.env.DB.prepare;
    e.w.env.DB.prepare = prepare;
    await e.get('/api/jobs?view=board&limit=7'); // D1 confirms the version once
    e.w.env.DB.prepare = failing;
    e.w.advance(400 * 1000); // longer ago than the 5 minutes, and the shared rows have ended
    for (let i = 1; i <= 20; i++) assert.equal((await e.get(`/${site}/jobs/?q=word${i}`)).status, 200);
    assert.equal(asked.rows, 1, '20 new addresses share one read');
    e.w.advance(100 * 1000);
    await e.get(`/${site}/jobs/?q=late`);
    const page = [...e.dcs.a.map].find(([k]) => /q=late&gjv/.test(k))[1];
    assert.equal(page.until - e.w.clock.now.getTime(), 200 * 1000, 'stored for what is left of the 5 minutes after the rows were read');
  });

  test(`${site}: a signed-in visitor leaves nothing of the session behind, and signed-in routes get no copy`, async () => {
    const e = await edge(site);
    const session = { Cookie: '__Host-gj_session=secret-session-value', Authorization: 'Bearer secret-token-value' };
    const mine = {};
    for (const p of e.paths) mine[p] = await e.get(p, session);
    const priv = [`/${site}/account/`, '/api/admin/jobs', '/api/employer/jobs', '/admin/', '/employer/', '/api/config'];
    const host = new URL(HOST[site]).hostname;
    const staff = () => adminRequest('GET', '/api/admin/jobs', { host, claims: { exp: e.w.clock.now.getTime() / 1000 + 600 } }).then((r) => e.send(r));
    for (const p of priv) await e.get(p, session);
    assert.equal((await staff()).status, 200);
    for (const k of copies(e.dcs.a)) assert.ok(e.paths.includes(new URL(k).searchParams.get('u')), k);
    await e.outage(d1Error);
    for (const p of e.paths) {
      const r = await e.get(p);
      assert.equal(r.render, 'stale-copy', p);
      assert.equal(r.text, mine[p].text, p);
      assert.equal(r.headers.get('set-cookie'), null, p);
    }
    const stored = [...e.dcs.a.map].map(([k, v]) => k + JSON.stringify(v.headers) + new TextDecoder().decode(v.body)).join('\n');
    assert.ok(!/secret-(session|token)-value/.test(stored));
    for (const p of priv) assert.notEqual((await e.get(p, session)).render, 'stale-copy', p);
    const s = await staff();
    assert.deepEqual([s.status, JSON.parse(s.text).error], [503, 'auth_unavailable'], 'staff routes answer as before (auth.js)');
    assert.equal(s.render, null);
  });
}

test('a fault in our own code stays 500, also when a good copy exists', async () => {
  const e = await edge('ie');
  for (const p of e.paths) await e.get(p);
  await e.outage(d1Error);
  for (const p of e.paths) assert.equal((await e.get(p)).render, 'stale-copy', `${p}: there is a copy`);
  for (const bug of [
    () => { throw new TypeError("Cannot read properties of undefined (reading 'x')"); },
    () => { throw new Error('D1_ERROR: no such column: j.titel at offset 7: SQLITE_ERROR'); },
    () => { throw new Error('D1_ERROR: near "FORM": syntax error at offset 9: SQLITE_ERROR'); },
    () => { throw new Error("D1_TYPE_ERROR: Type 'undefined' not supported for value 'undefined'"); },
  ]) {
    e.d1.read = bug;
    for (const p of e.paths) {
      const r = await e.get(p);
      assert.equal(r.status, 500, `${p} ${bug}`);
      assert.deepEqual(JSON.parse(r.text), { error: 'internal' });
    }
  }
});

test('what counts as a failed read; a wrong request is still a 400 or 404, and is not kept', async () => {
  const { isReadFailure } = await workerModule('page_fallback.js');
  const { TimeLimit } = await workerModule('within.js');
  assert.ok(isReadFailure(new TimeLimit('database read', 12000)));
  for (const m of ['D1 DB is overloaded.', 'Network connection lost.', 'D1 DB storage operation exceeded timeout which caused object to be reset.']) assert.ok(isReadFailure(new Error(`D1_ERROR: ${m}`)), m);
  for (const x of [undefined, null, 'D1_ERROR: x', new Error('x'), new Error('about D1_ERROR')]) assert.equal(isReadFailure(x), false);
  const e = await edge('ie');
  assert.equal((await e.get('/api/jobs?after=%00')).status, 400);
  assert.equal((await e.get('/api/stats?site=xx')).status, 400);
  assert.equal((await e.get('/api/jobs/ie%3Agj%3Anone')).status, 404);
  assert.deepEqual(copies(e.dcs.a), []);
});

test('an ordinary /api/jobs answer is still read live each time: only the copy is new', async () => {
  const e = await edge('ie');
  await e.get('/api/jobs');
  e.w.db.q("UPDATE jobs SET title = 'Peatland Officer'"); // no version change: an edge-cached answer would hide it
  assert.ok((await e.get('/api/jobs')).text.includes('Peatland Officer'));
  assert.equal(copies(e.dcs.a).length, 1);
  assert.equal([...e.dcs.a.map.keys()].filter((k) => k.includes('/api/jobs?')).length, 0);
});

// ---- which answers are kept, how often they are written, and under which address ----

const PUB = { 'Cache-Control': 'public, max-age=60' };

test('an answer with Set-Cookie is never kept as a copy', async () => {
  const { cached } = await workerModule('edge_cache.js');
  const { isReadFailure } = await workerModule('page_fallback.js');
  const e = await edge('ie');
  globalThis.caches = { default: e.dcs.a };
  const run = async (path, headers) => {
    const jobs = [];
    const o = { env: e.w.env, site: 'ie', now: e.w.clock.now, cors: {}, lastGood: isReadFailure, entry: false, params: [] };
    const res = await cached(new Request(HOST.ie + path), { waitUntil: (p) => jobs.push(p) }, o, async () => new Response('{}', { headers }));
    await Promise.all(jobs);
    return res;
  };
  assert.equal((await run('/api/jobs/one', { ...PUB, 'Set-Cookie': 'a=b' })).headers.get('set-cookie'), 'a=b');
  assert.deepEqual(copies(e.dcs.a), []);
  await run('/api/jobs/one', PUB);
  assert.equal(copies(e.dcs.a).length, 1, 'the same answer without it is kept');
});

/** Counts what is written to the last good copies in data centre a. */
function countPuts(e) {
  const puts = [];
  const put = e.dcs.a.put.bind(e.dcs.a);
  e.dcs.a.put = async (req, res) => { if (req.url.includes('/api/_last-good')) puts.push(req.url); return put(req, res); };
  return puts;
}

test('a copy is written once a minute at most, and at once under a new job version', async () => {
  const e = await edge('ie');
  const puts = countPuts(e);
  for (const p of ['/api/jobs', e.paths[2]]) {
    puts.length = 0;
    await e.get(p);
    assert.equal(puts.length, 1, `${p}: the first request stores it`);
    for (let s = 0; s < 58; s += 2) { e.w.advance(2000); await e.get(p); }
    assert.equal(puts.length, 1, `${p}: 58 s later`);
    e.w.advance(2000);
    await e.get(p);
    assert.equal(puts.length, 2, `${p}: 60 s later`);
    await e.get(p);
    assert.equal(puts.length, 2, `${p}: the new copy counts again`);
    seedJob(e.w, { site: 'ie' });
    e.w.db.q(`UPDATE jobs SET updated_at = '${e.w.clock.now.toISOString()}'`);
    e.w.advance(16 * 1000);
    await e.get(p);
    assert.equal(puts.length, 3, `${p}: new job version`);
    assert.notEqual(new URL(puts[2]).searchParams.get('gjv'), new URL(puts[1]).searchParams.get('gjv'));
    e.w.advance(1000);
    await e.get(p);
    assert.equal(puts.length, 3, `${p}: again within the minute`);
  }
});

test('a copy that is not rewritten is still served: up to 5 minutes after D1 last confirmed it, not longer', async () => {
  for (const [wait, render] of [[299, 'stale-copy'], [301, null]]) {
    const e = await edge('ie');
    await e.get('/api/jobs');
    e.w.advance(50 * 1000);
    await e.get('/api/jobs'); // confirmed here, no new copy
    e.w.advance(wait * 1000);
    e.d1.read = d1Error;
    const r = await e.get('/api/jobs');
    assert.deepEqual([r.status, r.render, r.headers.get('x-gj-copied')], [render ? 200 : 503, render, null], `${wait} s`);
  }
});

test('the answer never waits for the copy', async () => {
  const e = await edge('ie');
  await e.get('/api/jobs?limit=9'); // the job version is known
  for (const slow of ['match', 'put']) {
    const own = e.dcs.a[slow].bind(e.dcs.a);
    e.dcs.a[slow] = (req, res) => (req.url.includes('/api/_last-good') ? silent() : own(req, res));
    let background = 0;
    const res = await e.w.handler.fetch(new Request(`${HOST.ie}/api/jobs`), e.w.env, { waitUntil: () => { background++; } });
    assert.equal(res.status, 200, slow);
    assert.ok((await res.text()).includes(TITLE), slow);
    assert.equal(background, 1, slow);
    e.dcs.a[slow] = own;
  }
});

/** More jobs, so that every parameter below changes the answer. */
async function manyJobs() {
  const e = await edge('ie');
  const { TAXONOMY } = await workerModule('render/lib.js');
  const [main, other] = TAXONOMY.sectors;
  for (let i = 0; i < 36; i++) {
    const job = seedJob(e.w, { site: 'ie', source: i % 9 ? 'strategies' : 'console', title: `Turbine Technician ${i}`, location: i % 2 ? 'Cork' : 'Galway' });
    e.w.db.q(`INSERT INTO job_facets (job_id, sectors_json, regions_json, job_type, contract_json, taxonomy_version, set_by, updated_at)
      VALUES ('${job}', '["${i % 6 ? main.name : other.name}"]', '[]', '${i % 3 ? 'Permanent' : 'Contract'}', '[]', 1, 'import', '2026-11-01T09:00:00Z')`);
  }
  seedJob(e.w, { site: 'uk', title: 'Kelp Farmer', location: 'Leeds' });
  const cursor = async (p) => encodeURIComponent(JSON.parse((await e.get(p)).text).next);
  const boardAfter = await cursor('/api/jobs?view=board&limit=2'); // the slug of a job
  return { ...e, jobPage: `/ie/jobs/${boardAfter}/`, after: await cursor('/api/jobs?limit=2'), boardAfter, sector: encodeURIComponent(other.name), sectorPage: `/ie/sectors/${main.slug}/` };
}

/** Per route: the parameters it reads, each with a value that is accepted. */
const routesOf = (e) => ({
  '/api/jobs': { after: e.after, limit: '3' },
  '/api/jobs?view=board': { after: e.boardAfter, limit: '3', site: 'uk', text: '0' },
  [e.paths[2]]: {},
  '/api/home': { site: 'uk' },
  '/api/stats': { site: 'uk' },
  '/ie/jobs/': { loc: 'Cork', only: '1', page: '2', q: 'Zebrafish', region: 'Galway', sector: e.sector, type: 'Contract' },
  [e.sectorPage]: { loc: 'Cork', only: '1', page: '2', q: 'Technician', region: 'Galway', type: 'Contract' },
  [e.jobPage]: {},
  '/sitemap-jobs.xml': {},
});
const plus = (p, q) => (q ? `${p}${p.includes('?') ? '&' : '?'}${q}` : p);

test('every query parameter a route reads is part of the address of its copy, and no other', async () => {
  const e = await manyJobs();
  const own = URLSearchParams.prototype.get;
  for (const [p, params] of Object.entries(routesOf(e))) {
    const read = new Set();
    URLSearchParams.prototype.get = function get(k) { read.add(k); return own.call(this, k); };
    try { await e.get(plus(p, 'zz=1')); } finally { URLSearchParams.prototype.get = own; }
    if (p.startsWith('/api/jobs')) read.delete('view'); // picks the route; only view=board is another one
    if (p === e.sectorPage) read.delete('sector'); // replaced by the sector of the page, see the next test
    assert.deepEqual([...read].filter((k) => !(k in params)), [], `${p} reads a parameter that is not listed`);
    for (const [k, v] of Object.entries({ ...params, zz: '1', view: 'x' })) {
      if (k === 'view' && p.startsWith('/api/jobs')) continue;
      e.dcs.a.map.clear();
      const r = await e.get(plus(p, `${k}=${v}`));
      assert.ok([200, 410].includes(r.status), `${p} ${k}=${v}: ${r.status}`);
      const [u] = copies(e.dcs.a).map((x) => new URL(new URL(x).searchParams.get('u'), HOST.ie).searchParams);
      assert.equal(u.has(k), k in params, `${p} ${k}`);
    }
  }
});

test('in an outage a parameter that changes the answer never gets the copy of another request', async () => {
  const e = await manyJobs();
  const live = {};
  for (const [p, params] of Object.entries(routesOf(e))) {
    live[p] = (await e.get(p)).text;
    for (const [k, v] of Object.entries(params)) {
      const q = plus(p, `${k}=${v}`);
      live[q] = (await e.get(q)).text;
      assert.notEqual(live[q], live[p], `${q} changes the answer`);
    }
  }
  live['/ie/jobs/?q=Technician&page=2'] = (await e.get('/ie/jobs/?q=Technician&page=2')).text;
  live[`${e.sectorPage}?sector=${e.sector}`] = live[e.sectorPage];
  await e.outage(d1Error, { bothEditions: true });
  for (const [q, text] of Object.entries(live)) {
    const r = await e.get(q);
    assert.deepEqual([r.status, r.render], [200, 'stale-copy'], q);
    assert.equal(r.text, text, q);
  }
  assert503(await e.get('/api/jobs?limit=4'), 'a request that was never answered has no copy');
});

test('an unknown parameter, another order or a repeat shares the copy of the same request', async () => {
  const e = await manyJobs();
  e.dcs.a.map.clear();
  const live = {};
  for (const p of ['/api/jobs', '/api/jobs?limit=3', '/api/jobs?view=board&limit=3&text=0', e.paths[2], '/api/home', '/api/stats?site=uk', '/ie/jobs/?q=Technician&page=2']) live[p] = (await e.get(p)).text;
  const n = copies(e.dcs.a).length;
  assert.equal(n, Object.keys(live).length);
  const same = {
    '/api/jobs?utm_source=x': '/api/jobs', '/api/jobs?q=wind&site=uk&view=other': '/api/jobs', '/api/jobs?x=1&limit=3&limit=5': '/api/jobs?limit=3',
    '/api/jobs?text=0&fbclid=1&limit=3&view=board': '/api/jobs?view=board&limit=3&text=0', [`${e.paths[2]}?limit=3`]: e.paths[2],
    '/api/home?limit=3': '/api/home', '/api/stats?a=1&site=uk&b=2': '/api/stats?site=uk', '/ie/jobs/?page=2&gclid=z&q=Technician': '/ie/jobs/?q=Technician&page=2',
  };
  for (const [q, p] of Object.entries(same)) assert.equal((await e.get(q)).text, live[p], `${q} live`);
  assert.equal((await e.get(`${e.sectorPage}?sector=${e.sector}`)).text, (await e.get(e.sectorPage)).text, 'a sector page ignores ?sector=');
  assert.equal(copies(e.dcs.a).length, n + 1, 'no copy of their own');
  await e.outage(d1Error, { bothEditions: true });
  for (const [q, p] of Object.entries(same)) {
    const r = await e.get(`${q}&never=seen`);
    assert.deepEqual([r.status, r.render], [200, 'stale-copy'], q);
    assert.equal(r.text, live[p], q);
  }
});

test('without a list of parameters the whole query is part of the address', async () => {
  const { cached } = await workerModule('edge_cache.js');
  const e = await edge('ie');
  globalThis.caches = { default: e.dcs.a };
  for (const q of ['', '?a=1', '?a=2']) {
    const jobs = [];
    await cached(new Request(`${HOST.ie}/x/${q}`), { waitUntil: (p) => jobs.push(p) }, { env: e.w.env, site: 'ie', now: e.w.clock.now, lastGood: true }, async () => new Response(q, { headers: PUB }));
    await Promise.all(jobs);
  }
  assert.equal(copies(e.dcs.a).length, 3);
});
