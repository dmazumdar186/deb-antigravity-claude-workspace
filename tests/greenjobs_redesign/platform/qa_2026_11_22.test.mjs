// QA 2026-11-22 fixes: Q-RL (shared rate counter across isolates), Q-HDR / P25 (security headers on every Worker
// response, CSP compatible with GA4 + self-hosted banners), Q-PERF-APPLY (apply defers audit + delivery to waitUntil).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { applyRequest, makeWorld, NOW, REPO, seedJob, workerModule } from './helpers.mjs';

const { RateCounter, sharedHit } = await workerModule('rate_counter.js');
const { createRateLimiter } = await workerModule('ratelimit.js');
const { htmlCsp, inlineScriptHashes, withSecurityHeaders, GA4_CSP } = await workerModule('security_headers.js');
const indexMod = await workerModule('index.js');

class FakeStorage {
  constructor() { this.m = new Map(); this.alarm = null; }
  async get(k) { return this.m.get(k); }
  async put(k, v) { this.m.set(k, structuredClone(v)); }
  async deleteAll() { this.m.clear(); }
  async setAlarm(t) { this.alarm = t; }
}

/** A Durable Object namespace: one RateCounter per name, shared by every caller (= every isolate). */
function fakeNamespace() {
  const objs = new Map();
  const ns = {
    objs, calls: 0, broken: false,
    idFromName: (n) => ({ name: n }),
    get: (id) => ({
      fetch: async (url, init) => {
        ns.calls++;
        if (ns.broken) throw new Error('do down');
        if (!objs.has(id.name)) objs.set(id.name, new RateCounter({ storage: new FakeStorage() }));
        return objs.get(id.name).fetch(new Request(url, init));
      },
    }),
  };
  return ns;
}

test('Q-RL: index.js exports the RateCounter class wrangler.toml binds', () => {
  assert.equal(indexMod.RateCounter, RateCounter);
  const toml = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml'), 'utf8');
  for (const env of ['staging', 'staging-uk', 'production']) {
    assert.match(toml, new RegExp(`\\[\\[env\\.${env}\\.durable_objects\\.bindings\\]\\]\\nname = "RATE_COUNTER"\\nclass_name = "RateCounter"`), env);
    assert.match(toml, new RegExp(`\\[\\[env\\.${env}\\.migrations\\]\\]\\ntag = "v1-rate-counter"\\nnew_sqlite_classes = \\["RateCounter"\\]`), env);
  }
});

test('Q-RL: RateCounter counts per bucket, resets on a new bucket, persists, and rejects bad input', async () => {
  const st = new FakeStorage();
  const c = new RateCounter({ storage: st });
  const hit = (bucket) => c.fetch(new Request('https://rate-counter/hit', { method: 'POST', body: JSON.stringify({ bucket, limit: 2, windowSec: 600 }) })).then((r) => r.json());
  assert.deepEqual(await hit(7), { n: 1, allowed: true });
  assert.ok(st.alarm > Date.now());
  assert.deepEqual(await hit(7), { n: 2, allowed: true });
  assert.deepEqual(await hit(7), { n: 3, allowed: false });
  // a fresh instance (eviction) reads the stored count
  const again = new RateCounter({ storage: st });
  assert.equal((await again.hit(7, 2, 600)).n, 4);
  assert.deepEqual(await hit(8), { n: 1, allowed: true });
  await c.alarm();
  assert.equal(st.m.size, 0);
  for (const body of ['nope', JSON.stringify({ bucket: -1, limit: 1, windowSec: 1 }), JSON.stringify({ bucket: 1, limit: 1, windowSec: 0 })]) {
    assert.equal((await c.fetch(new Request('https://rate-counter/hit', { method: 'POST', body }))).status, 400);
  }
  assert.equal((await c.fetch(new Request('https://rate-counter/hit'))).status, 405);
  assert.equal(await sharedHit(null, { scope: 's', key: 'k', bucket: 1, limit: 1, windowSec: 60 }), null);
});

test('Q-RL: the limit holds across isolates (two limiter instances, one shared counter)', async () => {
  const ns = fakeNamespace();
  const env = { RATE_COUNTER: ns };
  const isolates = [createRateLimiter(), createRateLimiter(), createRateLimiter()];
  const out = [];
  for (let i = 0; i < 7; i++) out.push(await isolates[i % 3](env, { scope: 'apply-email', key: 'h1', limit: 5, windowSec: 600, nowMs: NOW.getTime() }));
  assert.deepEqual(out, [true, true, true, true, true, false, false]);
  // per-isolate Maps alone would have allowed all 7 (3 isolates x limit 5)
  const mem = [createRateLimiter(), createRateLimiter(), createRateLimiter()];
  const loose = [];
  for (let i = 0; i < 7; i++) loose.push(await mem[i % 3]({}, { scope: 'apply-email', key: 'h1', limit: 5, windowSec: 600, nowMs: NOW.getTime() }));
  assert.ok(loose.every(Boolean));
  // the next window starts again
  assert.equal(await isolates[0](env, { scope: 'apply-email', key: 'h1', limit: 5, windowSec: 600, nowMs: NOW.getTime() + 600_000 }), true);
  assert.ok([...ns.objs.keys()].every((k) => k.startsWith('apply-email:')));
});

test('Q-RL: a shared-counter outage degrades to the per-isolate window (never blocks, never throws)', async () => {
  const ns = fakeNamespace();
  ns.broken = true;
  const rate = createRateLimiter();
  const res = [];
  const err = console.error;
  console.error = () => {};
  try {
    for (let i = 0; i < 3; i++) res.push(await rate({ RATE_COUNTER: ns }, { scope: 's', key: 'k', limit: 2, windowSec: 60, nowMs: 0 }));
  } finally {
    console.error = err;
  }
  assert.deepEqual(res, [true, true, false]);
});

test('Q-RL: apply, sign-in and alert limits use the shared counter through the Worker (two isolates)', async () => {
  const ns = fakeNamespace();
  const a = await makeWorld({ RATE_COUNTER: ns, ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: 'k'.repeat(40) });
  const b = await makeWorld({ RATE_COUNTER: ns });
  b.db = a.db;
  b.env.DB = a.db;
  for (let i = 1; i <= 7; i++) seedJob(a, { id: `ie:strat:${i}` });
  const codes = [];
  for (let i = 1; i <= 7; i++) {
    const w = i % 2 ? a : b; // alternate isolates; rotate the IP so only the per-address (email) window can bite
    codes.push((await w.fetch(applyRequest({ job_id: `ie:strat:${i}`, email: 'same@example.ie' }, { ip: `198.51.100.${i}` }))).status);
  }
  assert.deepEqual(codes, [201, 201, 201, 201, 201, 429, 429]);
  assert.ok(ns.calls >= 14, 'every apply asked the shared counter twice (ip + email)');
  const signin = [];
  for (let i = 0; i < 7; i++) {
    const w = i % 2 ? a : b;
    w.env.ACCOUNTS_ENABLED = '1';
    w.env.ACCOUNT_SIGNING_KEY = 'k'.repeat(40);
    const fd = new FormData();
    fd.append('email', `x${i}@example.ie`);
    signin.push((await w.fetch(new Request('https://greenjobs.ie/ie/account/sign-in', { method: 'POST', body: fd, headers: { Origin: 'https://greenjobs.ie', 'CF-Connecting-IP': '192.0.2.50', Accept: 'application/json' } }))).status);
  }
  assert.equal(signin.filter((s) => s === 429).length, 2, `signin codes ${signin}`);
  assert.ok([...ns.objs.keys()].some((k) => k.startsWith('signin-ip:')));
});

test('Q-PERF-APPLY: with waitUntil the answer does not wait on audit + delivery; the deferred work completes', async () => {
  const w = await makeWorld({ DRY_RUN: '1' });
  seedJob(w, { id: 'ie:strat:1' });
  const pending = [];
  const res = await w.handler.fetch(applyRequest({ job_id: 'ie:strat:1' }), w.env, { waitUntil: (p) => pending.push(p) });
  assert.equal(res.status, 201);
  assert.deepEqual(await res.json(), { ok: true, status: 'received', delivery: 'dry_run' });
  assert.equal(pending.length, 1);
  await Promise.all(pending);
  const row = w.db.sqlite.prepare("SELECT delivery_status FROM applications WHERE job_id = 'ie:strat:1'").get();
  assert.equal(row.delivery_status, 'dry_run');
  assert.equal(w.db.sqlite.prepare("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'application.create'").get().n, 1);
});

test('Q-PERF-APPLY: live mail with a STORED CV is deferred (queued -> sent); a live in-request CV stays synchronous', async () => {
  const live = { DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', MAIL_PROVIDER: 'resend' };
  // CV required (4 Dec): every apply carries a CV; with CV_STORAGE r2 it is stored, so delivery can be deferred.
  const w = await makeWorld({ ...live, CV_STORAGE: 'r2' });
  seedJob(w, { id: 'ie:strat:1' });
  seedJob(w, { id: 'ie:strat:2' });
  const pending = [];
  const ctx = { waitUntil: (p) => pending.push(p) };
  const r1 = await w.handler.fetch(applyRequest({ job_id: 'ie:strat:1' }), w.env, ctx);
  assert.deepEqual(await r1.json(), { ok: true, status: 'received', delivery: 'queued' });
  await Promise.all(pending);
  assert.equal(w.mail.calls.length, 1);
  assert.equal(w.db.sqlite.prepare("SELECT delivery_status FROM applications WHERE job_id = 'ie:strat:1'").get().delivery_status, 'sent');
  // CV attached and not stored: the send must succeed before we answer (cron cannot re-attach it)
  pending.length = 0;
  w.mail.ok = false;
  w.env.CV_STORAGE = 'attach';
  const pdf = new TextEncoder().encode('%PDF-1.7\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF');
  const r2 = await w.handler.fetch(applyRequest({ job_id: 'ie:strat:2', email: 'cv@example.ie' }, { cv: pdf }), w.env, ctx);
  assert.equal(r2.status, 502);
  assert.equal(pending.length, 0);
});

test('Q-HDR: every Worker response carries HSTS, framing, referrer, permissions and a CSP', async () => {
  const w = await makeWorld();
  seedJob(w, { id: 'ie:strat:1' });
  const reqs = [
    new Request('https://greenjobs.ie/ie/jobs/'),
    new Request('https://greenjobs.ie/api/jobs'),
    new Request('https://greenjobs.ie/api/health'),
    new Request('https://greenjobs.ie/nope-not-a-route'),
    new Request('https://unknown.example/'),
    new Request('https://greenjobs.ie/admin/'),
    applyRequest({ job_id: 'ie:strat:1' }),
  ];
  for (const r of reqs) {
    const res = await w.fetch(r);
    const h = res.headers;
    for (const k of ['Strict-Transport-Security', 'X-Frame-Options', 'Referrer-Policy', 'Permissions-Policy', 'Content-Security-Policy', 'X-Content-Type-Options']) {
      assert.ok(h.get(k), `${r.url} ${res.status}: ${k}`);
    }
    assert.match(h.get('Content-Security-Policy'), /frame-ancestors 'none'/, r.url);
  }
});

test('Q-HDR: the HTML CSP allows the page shell, GA4 and the self-hosted banners, and nothing inline that is not hashed', async () => {
  const w = await makeWorld();
  seedJob(w, { id: 'ie:strat:1' });
  const res = await w.fetch(new Request('https://www.greenjobs.ie/ie/jobs/'));
  const html = await res.text();
  const csp = res.headers.get('Content-Security-Policy');
  assert.equal(res.status, 200);
  assert.match(res.headers.get('Content-Type'), /text\/html/);
  for (const h of await inlineScriptHashes(html)) assert.ok(csp.includes(h), `inline script hash ${h} in CSP`);
  assert.ok((await inlineScriptHashes(html)).length >= 1, 'the theme bootstrap is inline and hashed');
  assert.doesNotMatch(csp, /script-src[^;]*'unsafe-inline'/);
  for (const [d, hosts] of Object.entries(GA4_CSP)) for (const h of hosts) assert.match(csp, new RegExp(`${d} [^;]*${h.replace(/[.]/g, '\\.')}`));
  assert.match(csp, /img-src 'self' data:/);
  // every image the page references is same-origin (banners + logos are self-hosted)
  for (const m of html.matchAll(/<img[^>]+src="([^"]+)"/g)) assert.ok(!/^https?:/.test(m[1]) || m[1].startsWith('https://www.greenjobs.ie'), m[1]);
  // no inline event handlers (they would need 'unsafe-inline' / 'unsafe-hashes')
  assert.doesNotMatch(html, /<[a-z]+[^>]*\son(click|load|error|submit|change|input)=/i);
});

test('Q-HDR: a header a route already set is kept (console CSP, no-referrer)', async () => {
  const res = await withSecurityHeaders(new Response('<p>x</p>', { headers: { 'Content-Type': 'text/html', 'Content-Security-Policy': "default-src 'none'", 'Referrer-Policy': 'no-referrer' } }));
  assert.equal(res.headers.get('Content-Security-Policy'), "default-src 'none'");
  assert.equal(res.headers.get('Referrer-Policy'), 'no-referrer');
  assert.equal(await res.text(), '<p>x</p>');
  const redirect = await withSecurityHeaders(new Response(null, { status: 301, headers: { Location: '/x' } }));
  assert.equal(redirect.status, 301);
  assert.match(redirect.headers.get('Content-Security-Policy'), /default-src 'none'/);
  // 13 Dec 2026: a 304 to a refresh carries no stamped header: the browser merges its headers into the cached page
  // (a CSP of default-src 'none' blanked every refreshed Worker page; a Referrer-Policy would loosen no-referrer)
  const notModified = await withSecurityHeaders(new Response(null, { status: 304, headers: { 'Last-Modified': 'Sun, 13 Dec 2026 13:51:41 GMT' } }));
  assert.equal(notModified.status, 304);
  assert.equal(notModified.headers.get('Content-Security-Policy'), null);
  assert.equal(notModified.headers.get('Referrer-Policy'), null);
  assert.equal(notModified.headers.get('Last-Modified'), 'Sun, 13 Dec 2026 13:51:41 GMT');
  // B3 R2-01: only a template's own inline script is hashed (the _shell theme bootstrap); any other inline script is not
  const boot = /<script>([\s\S]*?)<\/script>/.exec((await workerModule('site_assets.gen.js')).TEMPLATES._shell)[1];
  assert.match(await htmlCsp(`<script>${boot}</script><script type="application/ld+json">{}</script><script src="/x.js"></script>`), /script-src 'self' https:\/\/www\.googletagmanager\.com 'sha256-[^']+'; /);
  assert.match(await htmlCsp('<script>a()</script>'), /script-src 'self' https:\/\/www\.googletagmanager\.com; /);
});

test('P25: the staging Pages proxy 502 carries the security headers too', async () => {
  const mod = await import(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/deploy/pages_proxy/_worker.js'));
  const res = await mod.default.fetch(new Request('https://greenjobs-stg-ie.pages.dev/ie/jobs/'), {});
  assert.equal(res.status, 502);
  for (const k of ['Strict-Transport-Security', 'X-Frame-Options', 'Content-Security-Policy', 'Referrer-Policy', 'Permissions-Policy']) assert.ok(res.headers.get(k), k);
});
