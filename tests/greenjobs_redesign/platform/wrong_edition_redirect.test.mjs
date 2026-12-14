// P0 14 Dec 2026 (sign-in 405), containment: the other edition's path on a host (www.greenjobs.ie/uk/...,
// www.greenjobs.co.uk/ie/...) was not routed to the Worker, so Pages served a stale static copy of that edition
// (its sign-in form POST answered an empty 405). Production now routes those paths to the Worker, which sends them
// to the edition's own host: GET/HEAD 301 same path; other methods 303 (as GET) to the account page or home, so a
// stale form never re-posts and no mail is sent.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { makeWorld } from './helpers.mjs';

const ORIGINS = { CANONICAL_ORIGIN_IE: 'https://www.greenjobs.ie', CANONICAL_ORIGIN_UK: 'https://www.greenjobs.co.uk' };
const DIRS = [
  // [host, wrong edition path segment, its own origin]
  ['www.greenjobs.ie', 'uk', 'https://www.greenjobs.co.uk'],
  ['www.greenjobs.co.uk', 'ie', 'https://www.greenjobs.ie'],
];
const FORM = { 'Content-Type': 'application/x-www-form-urlencoded', 'CF-Connecting-IP': '203.0.113.72' };

test('GET/HEAD of the other edition on a www host: 301 to the same path on that edition\'s host (both directions)', async () => {
  const w = await makeWorld({ ...ORIGINS, ACCOUNTS_ENABLED: '1' });
  for (const [host, seg, origin] of DIRS) {
    for (const p of [`/${seg}/account/`, `/${seg}/account/sign-in`, `/${seg}/index.html`, `/${seg}/`, `/${seg}`, `/${seg}/jobs/?q=ecology`, `/${seg}/guides/x.html`]) {
      for (const method of ['GET', 'HEAD']) {
        const r = await w.fetch(new Request(`https://${host}${p}`, { method, redirect: 'manual' }));
        assert.equal(r.status, 301, `${method} ${host}${p}`);
        assert.equal(r.headers.get('Location'), `${origin}${p}`, `${method} ${host}${p}`);
      }
    }
  }
});

test('POST (stale sign-in / register form) to the other edition: 303 to that edition\'s account page, never 405, no mail', async () => {
  const w = await makeWorld({ ...ORIGINS, ACCOUNTS_ENABLED: '1' });
  for (const [host, seg, origin] of DIRS) {
    for (const p of ['sign-in', 'verify', 'register', 'register-company']) {
      const r = await w.fetch(new Request(`https://${host}/${seg}/account/${p}`, { method: 'POST', headers: FORM, body: 'email=qa-405%40example.invalid', redirect: 'manual' }));
      assert.equal(r.status, 303, `POST ${host}/${seg}/account/${p}`);
      assert.equal(r.headers.get('Location'), `${origin}/${seg}/account/`);
    }
    const other = await w.fetch(new Request(`https://${host}/${seg}/newsletter`, { method: 'POST', headers: FORM, body: 'email=', redirect: 'manual' }));
    assert.equal(other.status, 303);
    assert.equal(other.headers.get('Location'), `${origin}/${seg}/`);
  }
  assert.equal(w.mail.calls.length, 0, 'no mail sent');
});

test('apex host: the twin hop to the same-zone www first (GAP 2, unchanged), then the other edition\'s host', async () => {
  const w = await makeWorld(ORIGINS);
  const a = await w.fetch(new Request('https://greenjobs.ie/uk/account/', { redirect: 'manual' }));
  assert.equal(a.status, 301);
  assert.equal(a.headers.get('Location'), 'https://www.greenjobs.ie/uk/account/');
  const b = await w.fetch(new Request(a.headers.get('Location'), { redirect: 'manual' }));
  assert.equal(b.status, 301);
  assert.equal(b.headers.get('Location'), 'https://www.greenjobs.co.uk/uk/account/');
  const u = await w.fetch(new Request('https://greenjobs.co.uk/ie/account/sign-in', { method: 'POST', headers: FORM, body: 'email=', redirect: 'manual' }));
  assert.equal(u.status, 308, 'twin keeps the method');
  const v = await w.fetch(new Request(u.headers.get('Location'), { method: 'POST', headers: FORM, body: 'email=', redirect: 'manual' }));
  assert.equal(v.status, 303);
  assert.equal(v.headers.get('Location'), 'https://www.greenjobs.ie/ie/account/');
  assert.equal(w.mail.calls.length, 0, 'no mail sent');
});

test('same edition is untouched: the own sign-in page renders on each www host', async () => {
  const w = await makeWorld({ ...ORIGINS, ACCOUNTS_ENABLED: '1' });
  for (const [host, site] of [['www.greenjobs.ie', 'ie'], ['www.greenjobs.co.uk', 'uk']]) {
    const r = await w.fetch(new Request(`https://${host}/${site}/account/`, { redirect: 'manual' }));
    assert.equal(r.status, 200, `${host}/${site}/account/`);
    const html = await r.text();
    assert.match(html, /<form[^>]*method="post"[^>]*action="[^"]*sign-in"|<form[^>]*action="[^"]*sign-in"[^>]*method="post"/i, `${site}: sign-in form`);
    // The page is this edition's own, never the other country's
    assert.ok(!html.includes(`/${site === 'ie' ? 'uk' : 'ie'}/account/sign-in`), `${site}: no other-edition sign-in form`);
  }
});

test('no CANONICAL_ORIGIN, or the target is this host: no redirect (no loop)', async () => {
  const bare = await makeWorld({ ACCOUNTS_ENABLED: '1' });
  const r = await bare.fetch(new Request('https://www.greenjobs.ie/uk/account/', { redirect: 'manual' }));
  assert.notEqual(r.status, 301);
  assert.notEqual(r.status, 303);
  // A host that serves both editions' paths: the uk origin is this host, so nothing redirects to itself.
  const { wrongEditionRedirect } = await import('../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/index.js');
  const env = { CANONICAL_ORIGIN_IE: 'https://both.example', CANONICAL_ORIGIN_UK: 'https://both.example' };
  assert.equal(wrongEditionRedirect(env, 'ie', new URL('https://both.example/uk/account/'), 'GET'), null);
  assert.equal(wrongEditionRedirect(env, 'ie', new URL('https://both.example/ukraine/'), 'GET'), null, 'only the exact segment');
  assert.equal(wrongEditionRedirect(ORIGINS, 'ie', new URL('https://www.greenjobs.ie/ie/account/'), 'POST'), null, 'own edition');
  assert.equal(wrongEditionRedirect(ORIGINS, 'ie', new URL('https://www.greenjobs.ie/api/newsletter'), 'POST'), null, 'API untouched');
});

test('production routes send the other edition\'s path on each www host to the Worker', () => {
  const toml = readFileSync(fileURLToPath(new URL('../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml', import.meta.url)), 'utf8');
  const sec = toml.split(/^\[env\.production\]\s*$/m)[1].split(/^\[/m)[0];
  for (const [pattern, zone] of [['www.greenjobs.ie/uk/*', 'greenjobs.ie'], ['www.greenjobs.co.uk/ie/*', 'greenjobs.co.uk'], ['greenjobs.ie/*', 'greenjobs.ie'], ['greenjobs.co.uk/*', 'greenjobs.co.uk']]) {
    assert.ok(sec.includes(`{ pattern = "${pattern}", zone_name = "${zone}" }`), `route ${pattern}`);
  }
});
