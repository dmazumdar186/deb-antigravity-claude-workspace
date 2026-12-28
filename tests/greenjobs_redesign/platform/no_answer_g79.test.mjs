/**
 * A Cloudflare service that never answers must not hold a page or a form (G79, found on staging 28 Dec 2026).
 * Stand-ins here never settle, as the real calls did; without the limits every one of these tests would hang.
 */
import { afterEach, beforeEach, test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const { TimeLimit, askTwice, guardReads, within } = await workerModule('within.js');
const { sharedHit, COUNTER_WAIT_MS } = await workerModule('rate_counter.js');
const { createRateLimiter } = await workerModule('ratelimit.js');
const { defaultJwksFetcher } = await workerModule('auth.js');

const never = () => new Promise(() => {});
const realFetch = globalThis.fetch;
const realError = console.error;
let logged;
beforeEach(() => { logged = []; console.error = (...a) => logged.push(a.join(' ')); });
afterEach(() => { console.error = realError; globalThis.fetch = realFetch; delete globalThis.caches; });
// Keeps Node alive while only a never-settling promise and our limit are pending.
const took = async (fn) => { const t = Date.now(); const out = await fn(); return [out, Date.now() - t]; };

test('within: the answer, the real error, or a named limit', async () => {
  assert.equal(await within(Promise.resolve(7), 20, 'x'), 7);
  await assert.rejects(within(Promise.reject(new Error('real')), 20, 'x'), /real/);
  await assert.rejects(within(never(), 20, 'x'), (e) => e instanceof TimeLimit && e.message === 'x did not answer in 20 ms');
});

test('askTwice: asked again only when there was no answer', async () => {
  let n = 0;
  assert.equal(await askTwice(() => (++n === 1 ? never() : Promise.resolve('ok')), 'x', 20, 20), 'ok');
  assert.equal(n, 2);
  assert.match(logged.join('\n'), /no answer, asked again x did not answer/);
  n = 0;
  await assert.rejects(askTwice(() => { n++; return Promise.reject(new Error('D1_ERROR')); }, 'x', 20, 20), /D1_ERROR/);
  assert.equal(n, 1, 'a real error is not repeated');
  n = 0;
  await assert.rejects(askTwice(() => { n++; return never(); }, 'x', 20, 20), TimeLimit);
  assert.equal(n, 2, 'never more than two tries');
});

/** A database that loses the first `lose` calls of `method` on statements matching `re`, and counts every call. */
function losing(db, { re, method, lose = 1 }) {
  const calls = { [method]: 0, batch: 0 };
  const wrap = (st, sql) => {
    if (!re.test(sql)) return st;
    const bind = st.bind.bind(st);
    const real = st[method].bind(st);
    st.bind = (...p) => wrap(bind(...p), sql);
    st[method] = (...a) => (++calls[method] <= lose ? never() : real(...a));
    return st;
  };
  return { calls, prepare: (sql) => wrap(db.prepare(sql), sql), batch: (s) => { calls.batch++; return db.batch(s); } };
}

test('guardReads: a lost SELECT is read again; first(), all() and bind() behave as before', async () => {
  const w = await makeWorld();
  seedJob(w, {});
  for (const method of ['first', 'all']) {
    const db = losing(w.db, { re: /FROM jobs/, method });
    const g = guardReads({ DB: db, X: 1 }, { firstMs: 20, secondMs: 500 });
    assert.equal(g.X, 1);
    const st = g.DB.prepare('SELECT count(1) AS n FROM jobs WHERE status = ?1').bind('live');
    const n = method === 'first' ? (await st.first()).n : (await st.all()).results[0].n;
    assert.equal(n, 1);
    assert.equal(db.calls[method], 2);
  }
  assert.equal(await guardReads({ DB: w.db }).DB.prepare('SELECT 5 AS n').first('n'), 5);
});

test('guardReads: a write is never cut off and never repeated, also when it returns rows or starts with WITH', async () => {
  const w = await makeWorld();
  const seen = [];
  const slow = {
    prepare: (sql) => {
      const st = { bind: () => st, run: () => done('run'), first: () => done('first'), all: () => done('all') };
      const done = (m) => { seen.push(m); return new Promise((ok) => setTimeout(() => ok({ m, sql }), 60)); };
      return st;
    },
    batch: (s) => w.db.batch(s),
  };
  const g = guardReads({ DB: slow }, { firstMs: 10, secondMs: 10 }).DB;
  assert.equal((await g.prepare('UPDATE jobs SET title = title RETURNING id').bind().first()).m, 'first');
  assert.equal((await g.prepare('INSERT INTO x VALUES (1) RETURNING id').all()).m, 'all');
  assert.equal((await g.prepare('WITH a AS (SELECT 1) DELETE FROM x RETURNING id').all()).m, 'all');
  assert.equal((await g.prepare('SELECT 1').run()).m, 'run');
  assert.deepEqual(seen, ['first', 'all', 'all', 'run']);
  await assert.rejects(g.prepare('  select 1').first(), TimeLimit);
  await assert.rejects(g.prepare('WITH a AS (SELECT 1) SELECT * FROM a').all(), TimeLimit);
});

test('guardReads: batch still takes guarded and plain statements together', async () => {
  const w = await makeWorld();
  const id = seedJob(w, {});
  const { DB } = guardReads(w.env);
  const out = await DB.batch([
    DB.prepare('UPDATE jobs SET location = ?1').bind('Galway'),
    DB.prepare('SELECT location FROM jobs LIMIT ?1').bind(1),
  ]);
  assert.equal(out.length, 2);
  assert.equal(w.db.q('SELECT location FROM jobs LIMIT 1')[0].location, 'Galway', String(id));
});

const silent = { idFromName: (n) => n, get: () => ({ fetch: never }) };

test('rate counter without an answer: the per-isolate limit takes over and still limits', async () => {
  const hit = { scope: 's', key: 'k', limit: 1, windowSec: 60 };
  await assert.rejects(sharedHit(silent, { ...hit, bucket: 1 }), TimeLimit);
  const rate = createRateLimiter();
  const [out, ms] = await took(() => Promise.all([1, 2].map(() => rate({ RATE_COUNTER: silent }, { ...hit, nowMs: 0 }))));
  assert.deepEqual(out.sort(), [false, true]);
  assert.ok(ms < COUNTER_WAIT_MS + 900, `${ms} ms`);
  assert.match(logged.join('\n'), /rate counter did not answer/);
  assert.equal(await rate({}, { scope: 'b', key: 'k', limit: 1, windowSec: 60, nowMs: 0, binding: { limit: never } }), true);
});

test('a counter that is too slow leaves only a quarter of the limit, one that fails at once leaves the full limit', async () => {
  const run = async (ns) => (await Promise.all(Array.from({ length: 12 }, () => hitOnce(ns)))).filter(Boolean).length;
  let rate = createRateLimiter();
  const hitOnce = (ns) => rate({ RATE_COUNTER: ns }, { scope: 'q', key: 'k', limit: 8, windowSec: 60, nowMs: 0 });
  assert.equal(await run(silent), 2);
  rate = createRateLimiter();
  assert.equal(await run({ idFromName: (n) => n, get: () => ({ fetch: async () => { throw new Error('down'); } }) }), 8);
});

test('Access keys without an answer are asked for once more', async () => {
  let n = 0;
  globalThis.fetch = async () => (++n === 1 ? never() : Response.json({ keys: [] }));
  assert.deepEqual(await defaultJwksFetcher('team.example')(), { keys: [] });
  assert.equal(n, 2);
});

test('through the Worker: a search page is served although its first read and the cache never answer', async () => {
  const w = await makeWorld();
  seedJob(w, { title: 'Peatland Ranger' });
  w.env.DB = losing(w.db, { re: /^\s*SELECT[\s\S]*FROM jobs/, method: 'all' });
  globalThis.caches = { default: { match: never, put: async () => {}, delete: async () => true } };
  const [res, ms] = await took(() => w.handler.fetch(new Request('https://greenjobs.ie/ie/jobs/?q=peatland'), w.env, { waitUntil: () => {} }));
  assert.equal(res.status, 200);
  assert.match(await res.text(), /Peatland Ranger/);
  assert.ok(ms < 8000, `${ms} ms`);
  assert.ok(logged.length > 0, 'the lost call is in the log');
});

test('through the Worker: a staff page works although the counter never answers', async () => {
  const w = await makeWorld({ RATE_COUNTER: silent });
  const [res, ms] = await took(async () => w.handler.fetch(await adminRequest('GET', '/api/admin/jobs'), w.env, {}));
  assert.equal(res.status, 200);
  assert.ok(ms < 5000, `${ms} ms`);
});
