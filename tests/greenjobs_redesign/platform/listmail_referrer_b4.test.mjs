// B4 (production row-12 test, 3 Dec): "Confirm your GreenJobs.co.uk job alert" -> "Yes, send me job alerts" answered
// 403 {"error":"origin_not_allowed"}. The confirm page was served with Referrer-Policy: no-referrer, so Chromium sent
// `Origin: null` on the form POST and corsHeaders() refused it. Every list-mail page (alerts confirm, re-confirm,
// newsletter confirm, unsubscribe) now carries 'same-origin'; corsHeaders() is unchanged, so Origin: null stays refused.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { REPO, makeWorld, workerModule } from './helpers.mjs';

const MIGRATION = readFileSync(resolve(REPO, 'deliverables/greenjobs_migration_2026-11-06/build/d1/migrations/0004_job_alerts_newsletter.sql'), 'utf8');
const { signLink, LIST_PAGE_REFERRER_POLICY } = await workerModule('listmail/core.js');
const KEY = 'test-signing-key-0123456789abcdef-not-real';
const LIVE = {
  DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ALERTS_ENABLED: '1', NEWSLETTER_ENABLED: '1', ALERT_RECONFIRM_ENABLED: '1',
  LIST_MAIL_SIGNING_KEY: KEY, LIST_FROM_IE: 'GreenJobs.ie <alerts@mail.greenjobs.ie>', LIST_FROM_UK: 'GreenJobs.co.uk <alerts@mail.greenjobs.co.uk>',
};

async function world() {
  const w = await makeWorld(LIVE);
  w.db.sqlite.exec(MIGRATION);
  return w;
}

/** The Origin a browser sends on a same-origin <form method="post"> navigation (Fetch: for a non-CORS POST the
 *  referrer policy decides; no-referrer -> "null"). Same model as golive_audit_2026_12_01.test.mjs B1. */
function browserFormOrigin(policy, pageOrigin) {
  if (!policy || policy === 'no-referrer') return 'null';
  return pageOrigin;
}

const signupReq = (host, path, body, ip) => new Request(`https://${host}${path}`, {
  method: 'POST', headers: { 'Content-Type': 'application/json', 'CF-Connecting-IP': ip }, body: JSON.stringify({ consent: true, ...body }),
});
const formPost = (url, t, origin, ip) => new Request(url, {
  method: 'POST', body: new URLSearchParams({ t }).toString(),
  headers: { 'Content-Type': 'application/x-www-form-urlencoded', Origin: origin, 'CF-Connecting-IP': ip },
});
const linkFrom = (mail, channel) => {
  const m = new RegExp(`(https://[^\\s]+/api/${channel}/confirm\\?t=[A-Za-z0-9_.-]+)`).exec(mail.payload.text);
  assert.ok(m, `no ${channel} confirm link in mail`);
  return m[1];
};

for (const [channel, host, body, button] of [
  ['alerts', 'greenjobs.co.uk', { email: 'row12@example.co.uk', keywords: 'solar' }, /Yes, send me job alerts/],
  ['newsletter', 'greenjobs.ie', { email: 'reader@example.ie' }, /Yes, send me the newsletter/],
]) {
  test(`${channel}: the confirm page's referrer policy lets the browser's same-origin POST through; null/foreign origins refused`, async () => {
    const w = await world();
    const before = w.mail.calls.length;
    assert.equal((await w.fetch(signupReq(host, `/api/${channel}`, body, '203.0.113.71'))).status, 202);
    const link = linkFrom(w.mail.calls[before], channel);
    const page = await w.fetch(new Request(link, { headers: { 'CF-Connecting-IP': '203.0.113.72' } }));
    assert.equal(page.status, 200);
    const policy = page.headers.get('Referrer-Policy');
    assert.equal(policy, 'same-origin', 'never no-referrer: Chromium would send Origin: null on the form POST');
    assert.equal(policy, LIST_PAGE_REFERRER_POLICY);
    const html = await page.text();
    assert.match(html, button);
    assert.match(html, new RegExp(`<form method="post" action="/api/${channel}/confirm">`));
    const pageOrigin = new URL(link).origin;
    const t = new URL(link).searchParams.get('t');
    const postUrl = `${pageOrigin}/api/${channel}/confirm`;
    // corsHeaders() is not relaxed: Origin null and a foreign origin are refused before the token is used
    for (const [origin, ip] of [['null', '203.0.113.73'], ['https://evil.example', '203.0.113.74']]) {
      const bad = await w.fetch(formPost(postUrl, t, origin, ip));
      assert.equal(bad.status, 403, origin);
      assert.equal((await bad.json()).error, 'origin_not_allowed');
    }
    const ok = await w.fetch(formPost(postUrl, t, browserFormOrigin(policy, pageOrigin), '203.0.113.75'));
    assert.equal(ok.status, 200, 'the browser-equivalent POST confirms');
    assert.equal(ok.headers.get('Referrer-Policy'), 'same-origin');
  });
}

test('control: under the old no-referrer the same POST carries Origin: null and is refused (the production bug)', async () => {
  const w = await world();
  assert.equal((await w.fetch(signupReq('greenjobs.co.uk', '/api/alerts', { email: 'ctl@example.co.uk', keywords: 'wind' }, '203.0.113.81'))).status, 202);
  const link = linkFrom(w.mail.calls.at(-1), 'alerts');
  const r = await w.fetch(formPost(`${new URL(link).origin}/api/alerts/confirm`, new URL(link).searchParams.get('t'), browserFormOrigin('no-referrer', new URL(link).origin), '203.0.113.82'));
  assert.equal(r.status, 403);
});

test('re-confirm and unsubscribe pages carry the same policy (every list-mail page)', async () => {
  const w = await world();
  const exp = Math.floor(w.clock.now.getTime() / 1000) + 3600;
  const ar = await signLink(KEY, ['ar', 1, exp]);
  const re = await w.fetch(new Request(`https://greenjobs.ie/api/alerts/confirm?t=${ar}`, { headers: { 'CF-Connecting-IP': '203.0.113.91' } }));
  assert.equal(re.status, 200);
  assert.equal(re.headers.get('Referrer-Policy'), 'same-origin');
  for (const [path, kind] of [['/api/alerts/unsubscribe', 'au'], ['/api/newsletter/unsubscribe', 'nu']]) {
    const t = await signLink(KEY, [kind, 1]);
    const r = await w.fetch(new Request(`https://greenjobs.ie${path}?t=${t}`, { headers: { 'CF-Connecting-IP': '203.0.113.92' } }));
    assert.ok([200, 400].includes(r.status), `${path} ${r.status}`);
    assert.equal(r.headers.get('Referrer-Policy'), 'same-origin', path);
  }
});
