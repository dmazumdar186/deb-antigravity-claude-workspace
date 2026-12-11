// Routing (USER_IMPACT_DIFF 2026-11-21 GAP 1 + GAP 2).
//   GAP 2  every [env.production] route on the apex has its www. twin (the live sites are canonical on www), the apex
//          catch-all exists and www has none; the non-canonical twin 301s (308 for writes) to CANONICAL_ORIGIN.
//   GAP 1  staging's board host (pages.dev, through the Pages service binding) is Worker-rendered like production:
//          job pages carry x-gj-render: worker, a closed job 410s there, the static sectors overview is excluded.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { REPO, makeWorld, seedJob } from './helpers.mjs';

const TOML = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml'), 'utf8');
const ZONES = ['greenjobs.ie', 'greenjobs.co.uk'];

/** [env.production] route patterns, read from the file as wrangler reads it (the routes array of that section). */
function productionRoutes(toml = TOML) {
  const sec = toml.split(/^\[env\.production\]\s*$/m)[1].split(/^\[/m)[0];
  const arr = /^routes\s*=\s*\[([\s\S]*?)^\]/m.exec(sec);
  assert.ok(arr, '[env.production] has a routes array');
  return [...arr[1].matchAll(/^\s*\{\s*pattern\s*=\s*"([^"]+)"\s*,\s*zone_name\s*=\s*"([^"]+)"\s*\}/gm)].map((m) => ({ pattern: m[1], zone: m[2] }));
}

/** Problems with the www./apex twins of a route list (empty = ok). */
function twinProblems(routes) {
  const set = new Set(routes.map((r) => r.pattern));
  const out = [];
  for (const { pattern, zone } of routes) {
    const host = pattern.split('/')[0];
    const path = pattern.slice(host.length);
    if (host !== zone && host !== `www.${zone}`) out.push(`${pattern}: host is not ${zone} or www.${zone}`);
    if (host === `www.${zone}` && path === '/*') out.push(`${pattern}: a www catch-all would shadow Pages`);
    if (host === zone && path !== '/*' && !set.has(`www.${zone}${path}`)) out.push(`${pattern}: no www twin`);
    if (host === `www.${zone}` && !set.has(`${zone}${path}`) && !set.has(`${zone}/*`)) out.push(`${pattern}: no apex twin`);
  }
  for (const zone of ZONES) if (!set.has(`${zone}/*`)) out.push(`${zone}/*: apex catch-all missing (the apex must 301 to www)`);
  return out;
}

test('GAP 2: every production route has its www. twin; apex catch-all present, no www catch-all', () => {
  const routes = productionRoutes();
  assert.ok(routes.length >= 16, `${routes.length} routes`);
  assert.deepEqual(twinProblems(routes), []);
  for (const ed of ['ie', 'uk']) {
    const zone = ed === 'ie' ? 'greenjobs.ie' : 'greenjobs.co.uk';
    for (const p of ['/api/*', `/${ed}/jobs*`, `/${ed}/sectors/*`, '/sitemap-jobs.xml']) assert.ok(routes.some((r) => r.pattern === `www.${zone}${p}`), `www.${zone}${p}`);
  }
});

test('GAP 2: the twin check fails a route without its www twin', () => {
  const routes = productionRoutes().filter((r) => r.pattern !== 'www.greenjobs.co.uk/uk/jobs*');
  assert.deepEqual(twinProblems(routes), ['greenjobs.co.uk/uk/jobs*: no www twin']);
  assert.match(twinProblems([...productionRoutes(), { pattern: 'www.greenjobs.ie/*', zone: 'greenjobs.ie' }]).join(), /www catch-all/);
});

test('GAP 2: production canonical is www; HOST_SITE_MAP knows both hosts', () => {
  const sec = TOML.split(/^\[env\.production\.vars\]\s*$/m)[1].split(/^\[/m)[0];
  assert.match(sec, /^CANONICAL_ORIGIN_IE = "https:\/\/www\.greenjobs\.ie"/m);
  assert.match(sec, /^CANONICAL_ORIGIN_UK = "https:\/\/www\.greenjobs\.co\.uk"/m);
  const map = JSON.parse(/^HOST_SITE_MAP = '([^']+)'/m.exec(sec)[1]);
  for (const z of ZONES) { assert.ok(map[z]); assert.equal(map[`www.${z}`], map[z]); }
});

const PROD = { CANONICAL_ORIGIN_IE: 'https://www.greenjobs.ie', CANONICAL_ORIGIN_UK: 'https://www.greenjobs.co.uk' };

test('GAP 2: the apex 301s to the www twin, same path and query; writes get 308; www renders', async () => {
  const w = await makeWorld(PROD);
  seedJob(w, { id: 'ie:strat:1' });
  for (const [host, canon] of [['greenjobs.ie', 'https://www.greenjobs.ie'], ['greenjobs.co.uk', 'https://www.greenjobs.co.uk']]) {
    for (const path of ['/', '/ie/jobs/1/?q=x', '/about/', '/api/jobs']) {
      const r = await w.fetch(new Request(`https://${host}${path}`));
      assert.equal(r.status, 301, `${host}${path}`);
      assert.equal(r.headers.get('Location'), `${canon}${path}`);
    }
    const post = await w.fetch(new Request(`https://${host}/api/apply`, { method: 'POST', body: 'x' }));
    assert.equal(post.status, 308);
    assert.equal(post.headers.get('Location'), `${canon}/api/apply`);
  }
  const page = await w.fetch(new Request('https://www.greenjobs.ie/ie/jobs/1/'));
  assert.equal(page.status, 200);
  assert.equal(page.headers.get('x-gj-render'), 'worker');
  assert.equal((await w.fetch(new Request('https://greenjobs.ie/api/health'))).status, 200, 'health answers on any host');
});

test('GAP 2: without a canonical origin nothing redirects (a host is its own board)', async () => {
  const w = await makeWorld();
  seedJob(w, { id: 'ie:strat:1' });
  assert.equal((await w.fetch(new Request('https://greenjobs.ie/ie/jobs/1/'))).status, 200);
});

const WORKERS = 'greenjobs-platform-staging.debanjan186.workers.dev';
const BOARD_IE = 'https://greenjobs-stg-ie.pages.dev';
const BOARD_UK = 'https://greenjobs-stg-uk.pages.dev';

test('GAP 1: staging board host (via the Pages binding) is Worker-rendered: 200 live, 410 closed, x-gj-render', async () => {
  const w = await makeWorld({
    HOST_SITE_MAP: JSON.stringify({ [WORKERS]: 'ie', 'greenjobs-stg-ie.pages.dev': 'ie' }),
    CANONICAL_ORIGIN_IE: BOARD_IE, CANONICAL_ORIGIN_UK: BOARD_UK, ALLOWED_ORIGINS: `${BOARD_IE},${BOARD_UK}`,
  });
  seedJob(w, { id: 'ie:strat:7' });
  seedJob(w, { id: 'ie:strat:8', status: 'closed' });
  const live = await w.fetch(new Request(`${BOARD_IE}/ie/jobs/7/`));
  assert.equal(live.status, 200);
  assert.equal(live.headers.get('x-gj-render'), 'worker');
  assert.match(await live.text(), /"JobPosting"/);
  const gone = await w.fetch(new Request(`${BOARD_IE}/ie/jobs/8/`));
  assert.equal(gone.status, 410);
  assert.equal(gone.headers.get('x-gj-render'), 'worker');
  const list = await w.fetch(new Request(`${BOARD_IE}/ie/jobs/`));
  assert.equal(list.status, 200);
  assert.equal(list.headers.get('x-gj-render'), 'worker');
  // the workers.dev host still 301s HTML to the board (eye r3 R3-2), the API stays
  const hop = await w.fetch(new Request(`https://${WORKERS}/ie/jobs/7/`));
  assert.equal(hop.status, 301);
  assert.equal(hop.headers.get('Location'), `${BOARD_IE}/ie/jobs/7/`);
});

test('GAP 1: the Pages proxy forwards the request unchanged through GJ_WORKER and fails loud unbound', async () => {
  const { default: proxy } = await import(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/deploy/pages_proxy/_worker.js'));
  let seen = null;
  const env = { GJ_WORKER: { fetch: async (req) => { seen = req; return new Response('ok', { headers: { 'x-gj-render': 'worker' } }); } } };
  const req = new Request(`${BOARD_IE}/api/apply?site=ie`, { method: 'POST', body: 'a=1', headers: { 'X-Test': 'y' } });
  const r = await proxy.fetch(req, env);
  assert.equal(r.headers.get('x-gj-render'), 'worker');
  assert.equal(seen, req, 'same Request object: method, body, headers and the board host intact');
  const unbound = await proxy.fetch(new Request(`${BOARD_IE}/ie/jobs/`), {});
  assert.equal(unbound.status, 502);
  assert.equal(unbound.headers.get('x-gj-render'), 'proxy-unbound');
});

test('GAP 1: staging Workers map their own pages.dev board host', () => {
  for (const [env, host, site] of [['staging', 'greenjobs-stg-ie.pages.dev', 'ie'], ['staging-uk', 'greenjobs-stg-uk.pages.dev', 'uk']]) {
    const sec = TOML.split(new RegExp(`^\\[env\\.${env}\\.vars\\]\\s*$`, 'm'))[1].split(/^\[/m)[0];
    const map = JSON.parse(/^HOST_SITE_MAP = '([^']+)'/m.exec(sec)[1]);
    assert.equal(map[host], site, `${env}: ${host}`);
  }
});

test('GAP 1: the staging Pages _routes.json is exactly the production route paths of the edition', async () => {
  const { execFileSync } = await import('node:child_process');
  const code = [
    'import json, sys, tomllib; sys.path.insert(0, "execution/gtm_client_workflows/greenjobs_redesign/deploy")',
    'import release as R',
    'd = tomllib.loads(open("execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml", encoding="utf-8").read())',
    'print(json.dumps({s: R.pages_routes_json(d, s) for s in ("ie", "uk")}))',
  ].join('\n');
  const got = JSON.parse(execFileSync('python3', ['-c', code], { cwd: REPO, encoding: 'utf8' }));
  for (const [ed, zone] of [['ie', 'greenjobs.ie'], ['uk', 'greenjobs.co.uk']]) {
    const all = [...new Set(productionRoutes().filter((r) => r.zone === zone && !r.pattern.endsWith(`${zone}/*`)).map((r) => r.pattern.slice(r.pattern.indexOf('/'))))];
    // 11 Dec live counter: /{ed}/* is a production route; Pages refuses a rule covered by a broader splat,
    // so every path under it collapses into that one rule. Every production path must still be covered.
    assert.ok(all.includes(`/${ed}/*`), `${ed}: the page route is a production route`);
    const want = all.filter((p) => p === `/${ed}/*` || !p.startsWith(`/${ed}/`));
    assert.deepEqual([...got[ed].include].sort(), want.sort(), ed);
    for (const p of all) assert.ok(got[ed].include.some((i) => i === p || (i.endsWith('/*') && p.startsWith(i.slice(0, -1)))), `${ed}: ${p} covered`);
    assert.deepEqual(got[ed].exclude, []);
    assert.ok(!got[ed].include.includes('/*'), 'never the catch-all: the board home stays on Pages');
  }
});

test('GAP 1 finding: old /jobs/<n>/<title>.asp URLs (routed to the Worker) 301 like the Pages rules', async () => {
  const w = await makeWorld();
  seedJob(w, { id: 'ie:strat:11' });
  seedJob(w, { id: 'ie:strat:12', status: 'closed' });
  for (const [path, want] of [['/jobs/11/ecologist.asp', '/ie/jobs/11/'], ['/jobs/12/old-role.asp', '/ie/jobs/'], ['/jobs/99/unknown.ASP', '/ie/jobs/']]) {
    const r = await w.fetch(new Request(`https://greenjobs.ie${path}`));
    assert.equal(r.status, 301, path);
    assert.equal(r.headers.get('Location'), want, path);
  }
});

test('test-site Workers reach their static pages through the front door; production never does', () => {
  const FLAG = /^compatibility_flags\s*=\s*\[\s*"global_fetch_strictly_public"\s*\]\s*$/m;
  const section = (env) => TOML.split(new RegExp(`^\\[env\\.${env}\\]\\s*$`, 'm'))[1].split(/^\[/m)[0];
  for (const env of ['staging', 'staging-uk', 'staging-gj', 'staging-gj-uk']) assert.match(section(env), FLAG, `[env.${env}] carries the flag`);
  assert.doesNotMatch(section('production'), /^compatibility_flags/m, '[env.production] sets no compatibility flags');
  assert.doesNotMatch(TOML.split(/^\[/m)[0], /^compatibility_flags/m, 'no top-level compatibility flags (production would inherit them)');
});
