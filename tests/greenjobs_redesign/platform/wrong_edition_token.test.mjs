// 17 Dec 2026 review of the sign-in 405 fix: the wrong-edition redirect must never carry a sign-in / verify link
// token (?t=) across origins in a cacheable 301. A token request on the other edition's path answers 302, no-store,
// no referrer, with the token dropped (the visitor lands on that edition's account page and asks for a fresh link).
// Both directions (IE host -> UK, UK host -> IE); token-free requests keep their 301 (wrong_edition_redirect.test.mjs).

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeWorld } from './helpers.mjs';

const ORIGINS = { CANONICAL_ORIGIN_IE: 'https://www.greenjobs.ie', CANONICAL_ORIGIN_UK: 'https://www.greenjobs.co.uk' };
const DIRS = [
  ['www.greenjobs.ie', 'uk', 'https://www.greenjobs.co.uk'],
  ['www.greenjobs.co.uk', 'ie', 'https://www.greenjobs.ie'],
];
const TOKEN = 'tok_SECRET_0123456789abcdef';

test('token-bearing GET/HEAD on the other edition: 302 no-store, token never in Location (both directions)', async () => {
  const w = await makeWorld({ ...ORIGINS, ACCOUNTS_ENABLED: '1' });
  for (const [host, seg, origin] of DIRS) {
    for (const p of [`/${seg}/account/verify`, `/${seg}/account/register/verify`, `/${seg}/account/`, `/${seg}/jobs/`]) {
      for (const method of ['GET', 'HEAD']) {
        const r = await w.fetch(new Request(`https://${host}${p}?t=${TOKEN}&x=1`, { method, redirect: 'manual' }));
        const loc = r.headers.get('Location') || '';
        assert.equal(r.status, 302, `${method} ${host}${p}`);
        assert.ok(!loc.includes(TOKEN) && !loc.includes('?'), `${method} ${host}${p}: no query in ${loc}`);
        assert.equal(loc, `${origin}/${seg}/${p.startsWith(`/${seg}/account`) ? 'account/' : ''}`, `${method} ${host}${p}`);
        assert.equal(r.headers.get('Cache-Control'), 'no-store', `${method} ${host}${p}`);
        assert.equal(r.headers.get('Referrer-Policy'), 'no-referrer', `${method} ${host}${p}`);
      }
    }
  }
  assert.equal(w.mail.calls.length, 0, 'no mail sent');
});

test('the own edition\'s verify link is untouched: renders its button page, no-store, no redirect', async () => {
  const w = await makeWorld({ ...ORIGINS, ACCOUNTS_ENABLED: '1' });
  for (const [host, site] of [['www.greenjobs.ie', 'ie'], ['www.greenjobs.co.uk', 'uk']]) {
    const r = await w.fetch(new Request(`https://${host}/${site}/account/verify?t=${TOKEN}`, { redirect: 'manual' }));
    assert.equal(r.status, 200, `${host}/${site}/account/verify`);
    assert.equal(r.headers.get('Cache-Control'), 'no-store');
  }
});
