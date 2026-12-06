// D3 (6 Dec, evidence/b6_d3_2026-12-06/RESULTS.md): GA4 loaded on the sign-in-link pages and its page_view sent the
// full URL with the token. Every account page renders the no-tracking shell (htmlPage reqHost ''), so no response for
// a URL carrying t= may include the GA tag or analytics.js, even on the production hosts GA is enabled for.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeWorld, workerModule } from './helpers.mjs';

const TRACKING = /gj-ga4|googletagmanager|gtag\(|js\/analytics\.js/;
const HOSTS = { ie: 'www.greenjobs.ie', uk: 'www.greenjobs.co.uk' };
const T = 'eyJ2IjoxfQ.c2lnbmF0dXJl'; // any token-shaped value: valid or not, the page must not track

test('control: GA is enabled for the production hosts (so the checks below are meaningful)', async () => {
  const { analyticsCtx } = await workerModule('render/pages.js');
  for (const [site, h] of Object.entries(HOSTS)) assert.match(analyticsCtx(site, h).analytics_head, /gj-ga4/);
});

test('no response for an account URL carrying t= includes the GA tag or analytics.js', async () => {
  const w = await makeWorld({ ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: 'k'.repeat(48), EMPLOYER_POSTING_ENABLED: '1' });
  const paths = ['account/verify', 'account/register/verify', 'account/'];
  let checked = 0;
  for (const [site, h] of Object.entries(HOSTS)) {
    for (const p of paths) {
      const res = await w.fetch(new Request(`https://${h}/${site}/${p}?t=${encodeURIComponent(T)}`, { headers: { 'CF-Connecting-IP': '203.0.113.9' } }));
      const body = await res.text();
      assert.doesNotMatch(body, TRACKING, `${h}/${site}/${p}?t= (HTTP ${res.status}) carries analytics`);
      if ((res.headers.get('content-type') || '').includes('text/html')) checked += 1;
    }
  }
  assert.ok(checked >= 4, `expected the verify pages to render HTML, got ${checked}`);
});
