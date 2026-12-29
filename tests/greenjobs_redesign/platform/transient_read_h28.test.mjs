// H28 (28 Dec): one failed D1 read on a public job page answered {"error":"internal"} 500. Now the read is retried, then
// the last good copy is served (marked, never a job closed more than 5 minutes ago), then a 503 page; and a board that
// runs on stored pages still fails the uptime check. Drives the real handler with a fake Cache API on the test clock.
import { afterEach, beforeEach, test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const HOST = { ie: 'https://greenjobs.ie', uk: 'https://greenjobs.co.uk' };
const UUID = '11111111-2222-4333-8444-555555555555';
const realCaches = globalThis.caches;
const realError = console.error;
let logs;
beforeEach(() => { logs = []; console.error = (...a) => logs.push(a.join(' ')); });
afterEach(() => {
  if (realCaches === undefined) delete globalThis.caches; else globalThis.caches = realCaches;
  console.error = realError;
});

class FakeCache {
  constructor(clock) { this.clock = clock; this.map = new Map(); this.down = false; }
  async match(req) {
    if (this.down) throw new Error('cache down');
    const e = this.map.get(req.url);
    return e && this.clock.now.getTime() < e.until ? new Response(e.body, { status: e.status, headers: e.headers }) : undefined;
  }
  async put(req, res) {
    const cc = res.headers.get('Cache-Control') || '';
    const ttl = Number((/s-maxage=(\d+)/.exec(cc) || /max-age=(\d+)/.exec(cc) || [0, 0])[1]);
    assert.ok(res.status < 500, 'a 5xx is never put in the cache');
    assert.ok(!/no-store|private/.test(cc) && ttl, `not cacheable: ${cc}`);
    this.map.set(req.url, { body: await res.arrayBuffer(), status: res.status, headers: [...res.headers], until: this.clock.now.getTime() + ttl * 1000 });
  }
  async delete(req) { return this.map.delete(req.url); }
}

/** The handler with two data centres and a D1 whose reads fail while `fail()` is true (`n` counts the failed reads). */
async function edge({ cache = true, originFetch } = {}) {
  const w = await makeWorld();
  const { createHandler } = await workerModule('index.js');
  const handler = originFetch ? createHandler({ now: () => new Date(w.clock.now), originFetch }) : w.handler;
  const dcs = { a: new FakeCache(w.clock), b: new FakeCache(w.clock) };
  const db = w.env.DB;
  const d1 = { n: 0, fail: () => false };
  const boom = () => { d1.n++; throw new Error('D1_ERROR: D1 DB is overloaded. Requests queued for too long.'); };
  w.env.DB = new Proxy(db, {
    get(t, k) {
      if (k === 'prepare') return (sql) => (d1.fail(sql) ? { bind() { return this; }, all: async () => boom(), first: async () => boom(), run: async () => boom() } : t.prepare(sql));
      if (k === 'batch') return async (x) => (d1.fail('batch') ? boom() : t.batch(x));
      return typeof t[k] === 'function' ? t[k].bind(t) : t[k];
    },
  });
  const send = async (req, dc = 'a') => {
    if (cache) globalThis.caches = { default: dcs[dc] }; else delete globalThis.caches;
    const jobs = [];
    const res = await handler.fetch(req, w.env, { waitUntil: (p) => jobs.push(p) });
    assert.deepEqual((await Promise.allSettled(jobs)).filter((s) => s.status === 'rejected'), [], 'background work never rejects');
    return res;
  };
  const get = async (url, { dc, ...init } = {}) => {
    const res = await send(new Request(url, init), dc);
    return { status: res.status, headers: res.headers, render: res.headers.get('x-gj-render'), text: await res.text() };
  };
  const close = async (id, dc) => (await send(await adminRequest('POST', `/api/admin/jobs/${id}/close`, { host: new URL(HOST[id.slice(0, 2)]).hostname, body: { version: 1 } }), dc)).status;
  return { w, d1, dcs, get, close };
}
/** Fails the first `n` job queries, then answers. */
const firstJobReads = (n) => { let k = 0; return (sql) => /FROM jobs j LEFT JOIN employers/.test(sql) && k++ < n; };
const isDown = () => true;
const jobIn = (e, site, title = 'Zebrafish Ecologist') => {
  const id = `${site}:gj:${UUID}`;
  seedJob(e.w, { id, site, source: 'console', title });
  return { id, url: `${HOST[site]}/${site}/jobs/gj-${UUID}/`, list: `${HOST[site]}/${site}/jobs/` };
};
function assert503(r, name) {
  assert.equal(r.status, 503, name);
  assert.equal(r.headers.get('retry-after'), '60', name);
  assert.equal(r.headers.get('cache-control'), 'no-store', name);
  assert.ok(!r.text.includes('"error"'), `${name}: not JSON`);
}

for (const site of ['ie', 'uk']) {
  test(`${site}: one or two failed reads, then an answer: the visitor gets the live page, the failure is logged`, async () => {
    for (const cache of [true, false]) {
      const e = await edge({ cache });
      const j = jobIn(e, site);
      for (const n of [1, 2]) {
        for (const url of [j.url, j.list]) {
          e.w.advance(3600 * 1000);
          e.d1.fail = firstJobReads(n);
          logs.length = 0;
          const t0 = Date.now();
          const r = await e.get(url);
          assert.equal(r.status, 200, `${url} after ${n}`);
          assert.equal(r.render, 'worker');
          assert.ok(r.text.includes('Zebrafish Ecologist'));
          assert.ok(Date.now() - t0 < 1500, 'bounded wait');
          assert.equal(logs.filter((l) => /answered on retry/.test(l) && /D1_ERROR/.test(l)).length, 1, logs.join('\n'));
        }
      }
    }
  });

  test(`${site}: D1 down, a stored copy: same page, marked, short cache, one log line, back to live after`, async () => {
    const e = await edge();
    const j = jobIn(e, site);
    const live = {};
    for (const url of [j.url, j.list]) live[url] = await e.get(url);
    e.w.advance(3 * 3600 * 1000); // long after the 5-minute entry has ended
    // D1 confirms that no job changed; the Origin header leaves no shared job rows, which would answer first
    await e.get(`${HOST[site]}/api/jobs?limit=7`, { headers: { Origin: HOST[site] } });
    e.w.advance(120 * 1000);
    e.d1.fail = isDown;
    for (const url of [j.url, j.list]) {
      logs.length = 0;
      const r = await e.get(url);
      assert.equal(r.status, 200, url);
      assert.equal(r.render, 'stale-copy');
      assert.equal(r.headers.get('cache-control'), 'public, max-age=30');
      assert.equal(r.text, live[url].text);
      assert.equal(logs.filter((l) => /last good copy served/.test(l) && /D1_ERROR/.test(l)).length, 1);
    }
    e.d1.fail = () => false;
    e.w.advance(16 * 1000);
    assert.equal((await e.get(j.url)).render, 'worker', 'the copy is not stored again as the live page');
  });

  test(`${site}: D1 down, no stored copy: a 503 page with Retry-After, at most three reads, nothing stored`, async () => {
    const e = await edge();
    const j = jobIn(e, site);
    e.d1.fail = isDown;
    const r = await e.get(j.url);
    assert503(r, 'job page');
    assert.match(r.headers.get('content-type'), /text\/html/);
    assert.match(r.text, /<h1>This page is not available right now<\/h1>/);
    assert.ok(r.text.includes(`href="/${site}/jobs/gj-${UUID}/"`), 'a link to try again');
    assert.ok(r.text.includes('<meta name="robots" content="noindex,nofollow">'));
    assert.ok(!/live roles on|>0<\/span>/.test(r.text), 'no false "0 live roles"');
    assert.equal(e.d1.n, 4, 'the version read once, the page read three times');
    assert.ok(logs.some((l) => /no good copy, 503/.test(l) && /D1_ERROR/.test(l)));
    assert.ok(![...e.dcs.a.map.keys()].some((k) => k.includes('/jobs/')), 'the 503 is not cached');
    for (const url of [j.list, `${HOST[site]}/sitemap-jobs.xml`, `${HOST[site]}/jobs/123/old-title.asp`]) assert503(await e.get(url), url);
    const head = await e.get(j.url, { method: 'HEAD' });
    assert503(head, 'HEAD');
    assert.equal(head.text, '');
    const xss = await e.get(`${j.list}?q="><script>alert(1)</script>`);
    assert503(xss, 'hostile query');
    assert.ok(!xss.text.includes('<script>alert(1)'));
    e.d1.fail = () => false;
    e.w.advance(16 * 1000);
    assert.equal((await e.get(j.url)).status, 200);
  });

  test(`${site}: a job closed while D1 fails is never shown open from the copy: at once here, within 5 minutes elsewhere`, async () => {
    const e = await edge();
    const j = jobIn(e, site);
    for (const dc of ['a', 'b']) assert.equal((await e.get(j.url, { dc })).status, 200);
    assert.equal(await e.close(j.id, 'a'), 200);
    e.d1.fail = isDown;
    assert503(await e.get(j.url, { dc: 'a' }), 'where the close was handled');
    let last = 0;
    for (let s = 20; s <= 1200; s += 20) { // steady traffic all through the outage must not extend the limit
      e.w.advance(20 * 1000);
      const r = await e.get(j.url, { dc: 'b' });
      if (r.status === 200) last = s; else assert503(r, `${s} s`);
      if (s > 320) s += 280, e.w.advance(280 * 1000);
    }
    assert.ok(last <= 300, `shown open until ${last} s after the close`);
    e.d1.fail = () => false;
    e.w.advance(16 * 1000);
    assert.equal((await e.get(j.url, { dc: 'b' })).status, 410);
    // the closed state itself is a good copy: it stays closed when D1 fails
    e.w.advance(400 * 1000);
    await e.get(j.list, { dc: 'b' });
    e.d1.fail = isDown;
    const gone = await e.get(j.url, { dc: 'b' });
    assert.equal(gone.status, 410);
    assert.equal(gone.render, 'stale-copy');
  });

  test(`${site}: a close that D1 has confirmed anywhere here retires the open copy, also when only the page read fails`, async () => {
    const e = await edge();
    const j = jobIn(e, site);
    await e.get(j.url, { dc: 'b' });
    assert.equal(await e.close(j.id, 'a'), 200);
    e.w.advance(20 * 1000);
    e.d1.fail = (sql) => /FROM jobs j LEFT JOIN employers/.test(sql); // the small version query still answers
    assert503(await e.get(j.url, { dc: 'b' }), 'version changed: no copy');
  });

  test(`${site}: a signed-in visitor gets and leaves only the public page`, async () => {
    const e = await edge();
    const j = jobIn(e, site);
    const cookie = { headers: { Cookie: '__Host-gj_session=secret-session-value', Authorization: 'Bearer secret-token-value' } };
    const mine = await e.get(j.url, cookie);
    e.w.advance(3600 * 1000);
    await e.get(j.list);
    e.d1.fail = isDown;
    const other = await e.get(j.url);
    assert.equal(other.render, 'stale-copy');
    assert.equal(other.text, mine.text);
    assert.equal(other.headers.get('set-cookie'), null);
    const stored = [...e.dcs.a.map].map(([k, v]) => k + JSON.stringify(v.headers) + new TextDecoder().decode(v.body)).join('\n');
    assert.ok(!/secret-(session|token)-value/.test(stored));
    const acct = await e.get(`${HOST[site]}/${site}/account/`, cookie);
    assert.notEqual(acct.render, 'stale-copy');
    assert.ok(![...e.dcs.a.map.keys()].some((k) => k.includes('_last-good') && k.includes('account')), 'account pages are never kept');
  });

  test(`${site}: home on a D1 failure: still the static 200, now marked and logged`, async () => {
    const e = await edge({ originFetch: async () => new Response('<html><body>built</body></html>', { headers: { 'Content-Type': 'text/html' } }) });
    jobIn(e, site);
    e.d1.fail = isDown;
    const r = await e.get(`${HOST[site]}/${site}/`);
    assert.equal(r.status, 200);
    assert.equal(r.render, 'static-unstamped');
    assert.ok(r.text.includes('built'));
    assert.equal(logs.filter((l) => /page served as built/.test(l) && l.includes('D1_ERROR') && l.includes(`/${site}/`)).length, 1);
    e.d1.fail = () => false;
    e.w.advance(16 * 1000);
    assert.equal((await e.get(`${HOST[site]}/${site}/`)).render, 'static-stamped');
  });
}

test('a page with Set-Cookie, private or no-store is never kept as a copy; a cache that throws on the copy gives the 503', async () => {
  const { cached } = await workerModule('edge_cache.js');
  const e = await edge();
  const j = jobIn(e, 'ie');
  globalThis.caches = { default: e.dcs.a };
  const o = { env: e.w.env, site: 'ie', now: e.w.clock.now, lastGood: true };
  const run = (path, headers) => {
    const jobs = [];
    return cached(new Request(`${HOST.ie}${path}`), { waitUntil: (p) => jobs.push(p) }, o, async () => new Response('x', { headers })).then(() => Promise.allSettled(jobs));
  };
  console.error = () => {};
  await run('/ie/jobs/?a=1', { 'Cache-Control': 'public, max-age=60', 'Set-Cookie': 'a=b' });
  await run('/ie/jobs/?a=2', { 'Cache-Control': 'private, max-age=60' });
  await run('/ie/jobs/?a=3', { 'Cache-Control': 'no-store' });
  await run('/ie/jobs/?a=4', {});
  assert.equal([...e.dcs.a.map.keys()].filter((k) => k.includes('_last-good')).length, 0);
  await run('/ie/jobs/?a=5', { 'Cache-Control': 'public, max-age=60' });
  assert.equal([...e.dcs.a.map.keys()].filter((k) => k.includes('_last-good')).length, 1, 'the check itself can store');
  const match = e.dcs.a.match.bind(e.dcs.a);
  await e.get(j.url);
  e.w.advance(200 * 1000 + 101 * 1000);
  await e.get(j.list);
  e.dcs.a.match = async (r) => { if (r.url.includes('_last-good')) throw new Error('cache down'); return match(r); };
  e.d1.fail = isDown;
  assert503(await e.get(j.url), 'cache down');
  assert.equal((await e.get(`${HOST.ie}/api/_last-good?gjv=x&u=y`)).status, 404, 'the copies have no public address');
});

test('the uptime check counts a board on stored or as-built pages as failed: logged at once, one alert from the second check', async () => {
  const { runUptime } = await workerModule('uptime.js');
  for (const render of ['stale-copy', 'static-fallback', 'static-unstamped', 'worker', 'static-stamped']) {
    const w = await makeWorld({ UPTIME_ENABLED: '1', UPTIME_TARGETS: 'https://board.example/ie/' });
    const alerts = [];
    const mailer = { opsAlert: async (env, db, a) => (alerts.push(a), true) };
    const fetchImpl = async () => new Response('', { status: 200, headers: { 'x-gj-render': render } });
    const bad = !['worker', 'static-stamped'].includes(render);
    const first = await runUptime(w.env, { fetchImpl, mailer, now: new Date('2026-12-28T09:30:00Z') });
    assert.deepEqual([first.down.length, first.alerted], [bad ? 1 : 0, 0], render);
    const second = await runUptime(w.env, { fetchImpl, mailer, now: new Date('2026-12-28T09:40:00Z') });
    assert.equal(second.alerted, bad ? 1 : 0, render);
    if (bad) assert.match(alerts[0].email.subject, new RegExp(`cannot read its live jobs \\(${render}\\)`));
  }
});

test('no copy to serve: a feed or sitemap address under a board gets plain text, a page address gets the page', async () => {
  const { unavailable } = await import('../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/page_fallback.js');
  const at = (path, method = 'GET') => unavailable(new Request(`https://www.greenjobs.ie${path}`, { method }), new URL(`https://www.greenjobs.ie${path}`), new Date());
  for (const path of ['/ie/feeds/jobs.xml', '/uk/jobs.json', '/ie/robots.txt', '/sitemap-jobs.xml']) {
    const r = at(path);
    assert.equal(r.status, 503, path);
    assert.match(r.headers.get('content-type'), /^text\/plain/, path);
    assert.equal(r.headers.get('retry-after'), '60', path);
    assert.ok(!(await r.text()).includes('<'), path);
  }
  for (const path of ['/ie/jobs/', '/uk/jobs/gj-1.5-role/', '/uk/jobs/?q=a.xml']) assert.match(at(path).headers.get('content-type'), /^text\/html/, path);
});
