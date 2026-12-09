// 3 Dec cutover member UX (src/accounts/routes.js, core.js): an imported member whose CV is still at the old vendor
// is told it has not arrived yet and offered the upload (dashboard + one-click apply), a member who never had a CV
// keeps the plain wording, and the sign-in mail comes from the board's own sender (MAIL_FROM_IE / MAIL_FROM_UK,
// falling back to MAIL_FROM). Accounts come from the REAL importer, like accounts.test.mjs.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { makeWorld, PDF_BYTES, REPO, seedJob, workerModule } from './helpers.mjs';

const KEY = 'test-account-signing-key-0123456789abcdef';
const FX = resolve(REPO, 'tests/greenjobs_redesign/fixtures/strategies/accounts');
const IMPORT = resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/strategies_import.py');
const AWAITING = 'Your CV from the old GreenJobs site has not arrived yet. You can upload it again';

let sqlCache = null;
function importSql() {
  if (sqlCache) return sqlCache;
  const dir = mkdtempSync(join(tmpdir(), 'gj-ux-'));
  const run = (args, out) => {
    const r = spawnSync('python3', [IMPORT, '--report', 'accounts', ...args, '--emit-sql', join(dir, out)], { encoding: 'utf-8' });
    assert.equal(r.status, 0, r.stdout + r.stderr);
    return readFileSync(join(dir, out), 'utf8');
  };
  sqlCache = [
    run(['--site', 'ie', '--registration-csv', `${FX}/ie_registration.csv`, '--profiles-csv', `${FX}/ie_profiles.csv`, '--alerts-csv', `${FX}/ie_alerts.csv`,
      '--saved-jobs-csv', `${FX}/ie_saved_jobs.csv`, '--recruiters-csv', `${FX}/ie_recruiters.csv`, '--skip-cross-site-gate'], 'ie.sql'),
    run(['--site', 'uk', '--registration-csv', `${FX}/uk_registration.csv`], 'uk.sql'),
  ];
  return sqlCache;
}

async function world(env = {}) {
  const w = await makeWorld({ ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, ACCOUNT_CV_STORE: 'r2', DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ...env });
  seedJob(w, { id: 'ie:strat:1002', title: 'Wind Analyst', apply_email: 'hr@acme.example' });
  for (const sql of importSql()) w.db.sqlite.exec(sql);
  return w;
}

const host = (site) => (site === 'uk' ? 'greenjobs.co.uk' : 'greenjobs.ie');
function req(method, path, { site = 'ie', body, cookie, json = true, form } = {}) {
  const h = new Headers({ 'CF-Connecting-IP': '203.0.113.60' });
  if (json) h.set('Accept', 'application/json');
  if (cookie) h.set('Cookie', cookie);
  if (method !== 'GET') h.set('Origin', `https://${host(site)}`);
  let b = form;
  if (!form && body !== undefined) {
    h.set('Content-Type', 'application/json');
    b = JSON.stringify(body);
  }
  return new Request(`https://${host(site)}${path}`, { method, headers: h, body: b });
}

async function signIn(w, email, site = 'ie') {
  assert.equal((await w.fetch(req('POST', `/${site}/account/sign-in`, { site, body: { email } }))).status, 200);
  const mail = w.mail.calls.at(-1).payload;
  const t = decodeURIComponent(/verify\?t=([^\s]+)/.exec(mail.text)[1]);
  const v = await w.fetch(req('POST', `/${site}/account/verify`, { site, body: { t } }));
  assert.equal(v.status, 200);
  const cookie = (v.headers.get('Set-Cookie') || '').split(';')[0];
  const me = await (await w.fetch(req('GET', `/${site}/account/`, { site, cookie }))).json();
  return { cookie, me, mail };
}

const accountId = (w, email) => w.db.q('SELECT id FROM accounts WHERE email_norm = ?1', email)[0].id;
const setCvRef = (w, email, name) => w.db.sqlite.prepare("UPDATE account_sources SET cv_filename = ?2 WHERE account_id = ?1 AND kind = 'candidate'").run(accountId(w, email), name);
const html = async (w, path, s, method = 'GET', body) => w.fetch(req(method, path, {
  cookie: s.cookie, json: false, ...(body ? { form: new URLSearchParams({ csrf: s.me.csrf, ...body }) } : {}),
}));

test('imported member with a CV at the old vendor: "not arrived yet" with the upload, on the dashboard and on apply', async () => {
  const w = await world();
  setCvRef(w, 'old.timer@example.org', 'old-cv.pdf');
  const s = await signIn(w, 'old.timer@example.org');
  assert.equal(s.me.cv, null);
  assert.equal(s.me.cv_awaiting, true);
  const page = await (await html(w, '/ie/account/', s)).text();
  assert.match(page, /<h2 id="cv">CV<\/h2>/);
  assert.ok(page.includes(`${AWAITING} <a href="#ac-cv">here</a>.`), 'awaiting copy with the upload link');
  assert.ok(!page.includes('No CV stored.'));
  assert.ok(page.includes('id="ac-cv"'), 'the upload field the link points at');
  // one-click apply: JSON says where to upload; HTML offers the upload, not a dead end
  const j = await w.fetch(req('POST', '/ie/account/apply', { cookie: s.cookie, body: { csrf: s.me.csrf, job_id: 'ie:strat:1002', consent: 'yes' } }));
  assert.equal(j.status, 409);
  assert.deepEqual(await j.json(), { error: 'cv_missing', cv_awaiting: true, upload_url: '/ie/account/#cv' });
  const h = await html(w, '/ie/account/apply', s, 'POST', { job_id: 'ie:strat:1002', consent: 'yes' });
  assert.equal(h.status, 409);
  const t = await h.text();
  assert.ok(t.includes(AWAITING + ' here.'));
  assert.match(t, /<a class="btn btn--lime" href="\/ie\/account\/#cv">Upload your CV<\/a>/);
  assert.ok(!t.includes('Store a CV first'));
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM applications')[0].n, 0, 'nothing sent');
});

test('once a CV is stored (or was ever stored here), the awaiting copy is gone, even after a delete', async () => {
  const w = await world();
  setCvRef(w, 'old.timer@example.org', 'old-cv.pdf');
  const s = await signIn(w, 'old.timer@example.org');
  const fd = new FormData();
  fd.append('csrf', s.me.csrf);
  fd.append('cv', new File([PDF_BYTES], 'cv.pdf'));
  assert.equal((await w.fetch(req('POST', '/ie/account/cv', { cookie: s.cookie, form: fd }))).status, 200);
  let me = await (await w.fetch(req('GET', '/ie/account/', { cookie: s.cookie }))).json();
  assert.equal(me.cv_awaiting, false);
  assert.ok(me.cv);
  assert.equal((await w.fetch(req('POST', '/ie/account/cv/delete', { cookie: s.cookie, body: { csrf: s.me.csrf } }))).status, 200);
  me = await (await w.fetch(req('GET', '/ie/account/', { cookie: s.cookie }))).json();
  assert.equal(me.cv, null);
  assert.equal(me.cv_awaiting, false, 'the member deleted it: never "has not arrived"');
  assert.ok((await (await html(w, '/ie/account/', s)).text()).includes('No CV stored.'));
});

test('member who never had a CV: plain wording; apply offers the upload too', async () => {
  const w = await world();
  setCvRef(w, 'old.timer@example.org', null);
  const s = await signIn(w, 'old.timer@example.org');
  assert.equal(s.me.cv_awaiting, false);
  const page = await (await html(w, '/ie/account/', s)).text();
  assert.ok(page.includes('No CV stored.'));
  assert.ok(!page.includes('has not arrived'));
  const j = await w.fetch(req('POST', '/ie/account/apply', { cookie: s.cookie, body: { csrf: s.me.csrf, job_id: 'ie:strat:1002', consent: 'yes' } }));
  assert.deepEqual(await j.json(), { error: 'cv_missing', cv_awaiting: false, upload_url: '/ie/account/#cv' });
  const t = await (await html(w, '/ie/account/apply', s, 'POST', { job_id: 'ie:strat:1002', consent: 'yes' })).text();
  assert.ok(t.includes('upload your CV first') && !t.includes('has not arrived'));
  assert.match(t, /href="\/ie\/account\/#cv"/);
});

test('saved live job with no CV: an upload link instead of a disabled Apply button', async () => {
  const w = await world();
  w.db.sqlite.prepare("INSERT OR IGNORE INTO account_saved_jobs (account_id, job_id, origin, saved_at) VALUES (?1, 'ie:strat:1002', 'account', '2026-11-01T00:00:00Z')")
    .run(accountId(w, 'old.timer@example.org'));
  const s = await signIn(w, 'old.timer@example.org');
  assert.ok(s.me.saved_jobs.some((j) => j.job_id === 'ie:strat:1002' && j.live));
  const page = await (await html(w, '/ie/account/', s)).text();
  assert.ok(!/<button[^>]*disabled/.test(page), 'no disabled apply button');
  assert.ok(!page.includes('Apply with my CV'));
  assert.match(page, /<a class="btn btn--small" href="\/ie\/account\/#cv">Upload your CV to apply<\/a>/);
});

test('sign-in mail: the board\'s own sender, falling back to MAIL_FROM', async () => {
  const both = await world({ MAIL_FROM_IE: 'GreenJobs IE <signin@greenjobs.ie>', MAIL_FROM_UK: 'GreenJobs UK <signin@greenjobs.co.uk>' });
  assert.equal((await signIn(both, 'shared@example.com', 'ie')).mail.from, 'GreenJobs IE <signin@greenjobs.ie>');
  assert.equal((await signIn(both, 'shared@example.com', 'uk')).mail.from, 'GreenJobs UK <signin@greenjobs.co.uk>');
  const ieOnly = await world({ MAIL_FROM_IE: 'GreenJobs IE <signin@greenjobs.ie>', MAIL_FROM_UK: '  ' });
  assert.equal((await signIn(ieOnly, 'shared@example.com', 'uk')).mail.from, 'GreenJobs <applications@greenjobs.ie>', 'blank -> MAIL_FROM');
  const none = await world();
  assert.equal((await signIn(none, 'shared@example.com', 'uk')).mail.from, 'GreenJobs <applications@greenjobs.ie>');
});

test('signInEmail: site from the caller, else from the link (staff recovery / add-colleague callers)', async () => {
  const { signInEmail, mailFromFor } = await workerModule('accounts/core.js');
  const env = { MAIL_FROM: 'A <a@x.ie>', MAIL_FROM_IE: 'IE <ie@x.ie>', MAIL_FROM_UK: 'UK <uk@x.uk>' };
  assert.equal(signInEmail(env, { to: 'm@example.com', link: 'https://x/uk/account/verify?t=1', recover: true }).from, 'UK <uk@x.uk>');
  assert.equal(signInEmail(env, { to: 'm@example.com', link: 'https://x/ie/account/verify?t=1' }).from, 'IE <ie@x.ie>');
  assert.equal(signInEmail(env, { to: 'm@example.com', link: 'https://x/other', site: 'uk' }).from, 'UK <uk@x.uk>');
  assert.equal(signInEmail(env, { to: 'm@example.com', link: 'https://x/other' }).from, 'A <a@x.ie>');
  assert.equal(mailFromFor(env, 'zz'), 'A <a@x.ie>');
  assert.equal(mailFromFor({ MAIL_FROM: 'A <a@x.ie>', MAIL_FROM_UK: 'B\r\nBcc: evil@x' }, 'uk').includes('\n'), true, 'raw value; headerSafe strips it');
  assert.ok(!signInEmail({ MAIL_FROM: 'A <a@x.ie>', MAIL_FROM_UK: 'B\r\nBcc: e@x' }, { to: 'm@example.com', link: 'https://x/uk/account/verify' }).from.includes('\n'));
});
