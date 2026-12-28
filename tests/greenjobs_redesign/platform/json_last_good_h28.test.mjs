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
  /** Long after every ordinary entry has ended, D1 confirms that no job changed; two minutes later it fails. */
  const outage = async (read) => {
    w.advance(3 * 3600 * 1000);
    await get('/api/jobs?limit=7');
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
