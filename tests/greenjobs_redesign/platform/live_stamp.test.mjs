// Operator 11 Dec 2026: "Number of live jobs need to be counted and shown. Anything gets added or removed, the
// counter moves." The static pages carried the count of the moment they were built (138 in the source while 143 were
// live). The Worker now stamps the live figures into every static page under /{site}/ as it serves it. Synthetic data.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { adminRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const { createHandler } = await workerModule('index.js');
const { liveValues, stampLive } = await workerModule('live_stamp.js');
const IE = 'https://greenjobs.ie';
const slot = (k, v, extra = '') => `<span${extra} data-live="${k}" data-stat="salary.${k}">${v}</span>`;
const PAGE = (n) => `<!doctype html><html><head><title>GreenJobs Ireland: ${n} live green jobs</title>
<meta name="description" content="Browse ${n} live roles. Founded 2008, 1${n} live? no.">
<meta property="og:description" content="${n} live roles in Ireland"></head><body>
<p class="hero">${slot('n_jobs', n)} live green roles</p><b class="num">${slot('n_jobs', n)}</b>
<span class="insight__n num" data-count="7" data-live="n_disc" data-stat="salary.n_disc">7</span>
<p>Since 2008. ${n} live in body text stays. <span data-live="unknown">x</span></p></body></html>`;

test('stampLive: every slot, data-count, title and description carry the live figure; other numbers stay', () => {
  const out = stampLive(PAGE(138), { n_jobs: '143', n_disc: '9', disc_pct: '6', median: '55,000' });
  assert.equal((out.match(/data-live="n_jobs" data-stat="salary.n_jobs">143</g) || []).length, 2);
  assert.match(out, /<title>GreenJobs Ireland: 143 live green jobs<\/title>/);
  assert.match(out, /content="Browse 143 live roles\. Founded 2008, 1138 live\? no\."/); // 1138 is another number
  assert.match(out, /og:description" content="143 live roles/);
  assert.match(out, /data-count="9" data-live="n_disc" data-stat="salary.n_disc">9</);
  assert.match(out, /Since 2008\. 138 live in body text stays/); // only slots change in the body
  assert.match(out, /data-live="unknown">x</);
  assert.doesNotMatch(out.split('</head>')[0], /\b138 live/);
});

test('stampLive: boundaries: same figure, 0 jobs, no slot, no values, hostile value', () => {
  assert.equal(stampLive(PAGE(143), { n_jobs: '143', n_disc: '7' }), PAGE(143));
  assert.match(stampLive(PAGE(138), { n_jobs: '0' }), /<title>GreenJobs Ireland: 0 live green jobs/);
  assert.equal(stampLive('<html><head><title>138 live</title></head><body>no slot</body></html>', { n_jobs: '1' }), '<html><head><title>138 live</title></head><body>no slot</body></html>');
  assert.equal(stampLive(PAGE(138), null), PAGE(138));
  assert.equal(liveValues(null), null);
  assert.equal(liveValues({ salary: { n_jobs: '5' } }), null);
  assert.equal(liveValues({ salary: { n_jobs: -1 } }), null);
  const v = liveValues({ salary: { n_jobs: 4, n_disc: '<script>', disc_pct: 50, median: '€55,000' } });
  assert.deepEqual(v, { n_jobs: '4', disc_pct: '50', median: '€55,000' }); // the hostile one is never written
});

async function world(originFetch) {
  const w = await makeWorld({});
  const h = createHandler({ now: () => new Date(w.clock.now), originFetch });
  w.page = (path, init = {}) => h.fetch(new Request(`${IE}${path}`, init), w.env, {});
  return w;
}
const origin = (n, seen = []) => async (req) => {
  seen.push(req);
  return new Response(PAGE(n), { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8', ETag: '"built"', 'X-Robots-Tag': 'noindex' } });
};
const count = (html) => Number(/data-live="n_jobs"[^>]*>(\d+)</.exec(html)?.[1] ?? NaN);

test('a static page is served with the count of live jobs; adding and closing a job moves it', async () => {
  const seen = [];
  const w = await world(origin(138, seen));
  seedJob(w, { site: 'ie' });
  seedJob(w, { site: 'ie' });
  seedJob(w, { site: 'uk' });
  for (const path of ['/ie/', '/ie/insights/', '/ie/guides/salary-guide/', '/ie/sectors/']) {
    const r = await w.page(path);
    assert.equal(r.status, 200, path);
    assert.equal(r.headers.get('x-gj-render'), 'static-stamped', path);
    assert.equal(r.headers.get('ETag'), null);
    assert.equal(r.headers.get('X-Robots-Tag'), 'noindex'); // origin headers kept
    const html = await r.text();
    assert.equal(count(html), 2, path);
    assert.match(html, /<title>GreenJobs Ireland: 2 live green jobs/);
  }
  assert.equal(seen[0].headers.get('x-gj-fallback'), '1');
  seedJob(w, { site: 'ie' });
  assert.equal(count(await (await w.page('/ie/')).text()), 3);
  const list = await (await w.fetch(await adminRequest('GET', '/api/admin/jobs'))).json();
  const id = (list.jobs || list.items || list)[0].id;
  const closed = await w.fetch(await adminRequest('POST', `/api/admin/jobs/${encodeURIComponent(id)}/close`, { body: {} }));
  assert.ok(closed.status < 300, `close ${closed.status} ${await closed.clone().text()}`);
  const after = await (await w.page('/ie/')).text();
  const stats = await (await w.page('/api/stats?site=ie')).json();
  assert.equal(count(after), stats.live_jobs);
  assert.equal(stats.live_jobs, 2);
});

test('fail open and loop guard: origin not HTML / not 200 passes through, stats failing serves the page as built, own subrequest answers 503', async () => {
  const w = await world(async () => new Response('{"a":1}', { status: 200, headers: { 'Content-Type': 'application/json' } }));
  assert.equal(await (await w.page('/ie/data.json')).text(), '{"a":1}');
  const w404 = await world(async () => new Response('<html>gone</html>', { status: 404, headers: { 'Content-Type': 'text/html' } }));
  const r404 = await w404.page('/ie/nope/');
  assert.equal(r404.status, 404);
  assert.equal(r404.headers.get('x-gj-render'), null);
  const down = await world(origin(138));
  down.env.DB = { prepare() { throw new Error('D1_ERROR: down'); }, batch() { throw new Error('D1_ERROR: down'); } };
  const built = await down.page('/ie/insights/');
  assert.equal(built.status, 200);
  assert.equal(count(await built.text()), 138);
  const loop = await (await world(origin(138))).page('/ie/', { headers: { 'x-gj-fallback': '1' } });
  assert.equal(loop.status, 503);
  const dead = await world(async () => { throw new Error('origin down'); });
  assert.equal((await dead.page('/ie/')).status, 503);
  const head = await (await world(origin(138))).page('/ie/', { method: 'HEAD' });
  assert.equal(head.status, 200);
  assert.equal(await head.text(), '');
});

test('staging proxy and routes: the proxy answers the Worker\'s own static request from ASSETS; /{site}/* is routed on www and apex', async () => {
  const root = new URL('../../../execution/gtm_client_workflows/greenjobs_redesign/', import.meta.url);
  const src = readFileSync(new URL('deploy/pages_proxy/_worker.js', root), 'utf8');
  const proxy = (await import(`data:text/javascript;base64,${Buffer.from(src).toString('base64')}`)).default;
  const env = { GJ_WORKER: { fetch: async () => new Response('worker') }, ASSETS: { fetch: async () => new Response('static') } };
  assert.equal(await (await proxy.fetch(new Request(`${IE}/ie/`), env)).text(), 'worker');
  assert.equal(await (await proxy.fetch(new Request(`${IE}/ie/`, { headers: { 'x-gj-fallback': '1' } }), env)).text(), 'static');
  assert.equal((await proxy.fetch(new Request(`${IE}/ie/`), {})).status, 502);
  const toml = readFileSync(new URL('platform_worker/wrangler.toml', root), 'utf8');
  for (const p of ['www.greenjobs.ie/ie/*', 'greenjobs.ie/ie/*', 'www.greenjobs.co.uk/uk/*', 'greenjobs.co.uk/uk/*']) assert.ok(toml.includes(`pattern = "${p}"`), p);
});
