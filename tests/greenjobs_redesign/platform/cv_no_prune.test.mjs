// GreenJobs P0 CV (10 Dec): an upload must never delete an imported (Strategies) CV; the account page lists every
// live CV with its source site; each edition shows its own site's CVs first. Schema fact: account_cvs has no site
// column, so the tag lives in account_cv_sites (account_id, version, site).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeWorld, seedJob, PDF_BYTES } from './helpers.mjs';

const KEY = 'test-account-signing-key-0123456789abcdef';
const host = (site) => (site === 'uk' ? 'greenjobs.co.uk' : 'greenjobs.ie');
function req(method, path, { site = 'ie', body, cookie, form } = {}) {
  const h = new Headers({ 'CF-Connecting-IP': '203.0.113.50', Accept: 'application/json' });
  if (cookie) h.set('Cookie', cookie);
  if (method !== 'GET') h.set('Origin', `https://${host(site)}`);
  let b;
  if (form) b = form;
  else if (body !== undefined) { h.set('Content-Type', 'application/json'); b = JSON.stringify(body); }
  return new Request(`https://${host(site)}${path}`, { method, headers: h, body: b });
}
async function signIn(w, email, site = 'ie') {
  await w.fetch(req('POST', `/${site}/account/sign-in`, { site, body: { email } }));
  const text = w.mail.calls.at(-1).payload.text;
  const t = decodeURIComponent(/verify\?t=([^\s]+)/.exec(text)[1]);
  const v = await w.fetch(req('POST', `/${site}/account/verify`, { site, body: { t } }));
  const cookie = (v.headers.get('Set-Cookie') || '').split(';')[0];
  const me = await (await w.fetch(req('GET', `/${site}/account/`, { site, cookie }))).json();
  return { cookie, me };
}
const sha = (n) => String(n).repeat(64).slice(0, 64);

// An account on both editions: 3 imported CVs (v1 IE previous, v2 UK previous, v3 IE current).
async function world() {
  const w = await makeWorld({ ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, ACCOUNT_CV_STORE: 'r2', DRY_RUN: '0', LIVE_CONFIRM: 'send-applications' });
  seedJob(w, { id: 'ie:strat:1001', title: 'Ecologist' });
  const t = '2026-11-01T09:00:00Z';
  w.db.sqlite.prepare("INSERT INTO accounts (id, email_norm, status, created_at, updated_at) VALUES ('acct:both', 'both@example.com', 'active', ?1, ?1)").run(t);
  const rows = [[1, 'previous', 'ie'], [2, 'previous', 'uk'], [3, 'current', 'ie']];
  const hasTags = w.db.sqlite.prepare("SELECT 1 FROM sqlite_master WHERE name = 'account_cv_sites'").get();
  for (const [v, status, site] of rows) {
    const key = `accounts/acct:both/cv/import-${v}.pdf`;
    w.db.sqlite.prepare(`INSERT INTO account_cvs (account_id, version, store_key, sha256, bytes, ext, content_type, origin, status, uploaded_at, updated_at)
      VALUES ('acct:both', ?1, ?2, ?3, 100, 'pdf', 'application/pdf', 'import', ?4, ?5, ?5)`).run(v, key, sha(v), status, t);
    await w.r2.put(key, PDF_BYTES, {});
    if (hasTags) w.db.sqlite.prepare("INSERT INTO account_cv_sites (account_id, version, site) VALUES ('acct:both', ?1, ?2)").run(v, site);
  }
  return w;
}
function upload(w, s, site = 'ie') {
  const fd = new FormData();
  fd.append('csrf', s.me.csrf);
  fd.append('cv', new File([PDF_BYTES], 'cv.pdf'));
  return w.fetch(req('POST', `/${site}/account/cv`, { site, cookie: s.cookie, form: fd }));
}

test('(a) upload never deletes an imported CV (three uploads, ACCOUNT_CV_KEEP_VERSIONS=2)', async () => {
  const w = await world();
  const s = await signIn(w, 'both@example.com');
  for (let i = 0; i < 3; i++) assert.equal((await upload(w, s)).status, 200);
  const imp = w.db.q("SELECT version, status, store_key FROM account_cvs WHERE origin = 'import' ORDER BY version");
  assert.deepEqual(imp.map((r) => r.status === 'deleted'), [false, false, false], 'imported rows stay live');
  for (const r of imp) assert.ok(w.r2.objects.has(r.store_key), 'imported object stays in R2');
  // user uploads are still pruned to the limit (current + 1 previous)
  const ups = w.db.q("SELECT status FROM account_cvs WHERE origin = 'upload' ORDER BY version").map((r) => r.status);
  assert.deepEqual(ups, ['deleted', 'previous', 'current']);
});

test('(b) the account page lists every live CV with its source site', async () => {
  const w = await world();
  const s = await signIn(w, 'both@example.com');
  assert.ok(Array.isArray(s.me.cvs), 'summary.cvs exists');
  assert.deepEqual(s.me.cvs.map((c) => [c.version, c.site]).sort(), [[1, 'ie'], [2, 'uk'], [3, 'ie']]);
  assert.equal(s.me.cv_versions, 3);
  const html = await (await w.fetch(new Request('https://greenjobs.ie/ie/account/', { headers: { Cookie: s.cookie, Accept: 'text/html' } }))).text();
  assert.equal((html.match(/\/ie\/account\/cv\?v=\d/g) || []).length, 3, 'one download link per CV');
});

test('(c) each edition shows its own CVs first; unknown-site CVs never outrank the edition match', async () => {
  const w = await world();
  const uk = await signIn(w, 'both@example.com', 'uk');
  assert.equal(uk.me.cvs[0].site, 'uk');
  assert.equal(uk.me.cv.version, 2, 'UK headline CV is the UK one');
  const ie = await signIn(w, 'both@example.com', 'ie');
  assert.deepEqual(ie.me.cvs.map((c) => c.site), ['ie', 'ie', 'uk']);
  assert.equal(ie.me.cv.version, 3);
  // a specific version downloads, and only for the owner
  const dl = await w.fetch(req('GET', '/uk/account/cv?v=2', { site: 'uk', cookie: uk.cookie }));
  assert.equal(dl.status, 200);
  assert.equal((await w.fetch(req('GET', '/uk/account/cv?v=2', { site: 'uk' }))).status, 401);
  assert.equal((await w.fetch(req('GET', '/uk/account/cv?v=99', { site: 'uk', cookie: uk.cookie }))).status, 404);
});
