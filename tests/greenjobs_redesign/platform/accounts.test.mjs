// Accounts (migration 0006, src/accounts/): email-link sign-in, account pages, CV versioning, one-click apply, delete,
// employer session, staff recovery and the staging smoke hook. Accounts come from the REAL importer: the synthetic
// export (tests/greenjobs_redesign/fixtures/strategies/accounts/, REAL header rows) -> accounts_import.py -> SQL -> D1.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { adminRequest, makeWorld, PDF_BYTES, docxBytes, REPO, seedJob, signToken } from './helpers.mjs';

const KEY = 'test-account-signing-key-0123456789abcdef';
const SVC = 'svc-smoke.access';
const FX = resolve(REPO, 'tests/greenjobs_redesign/fixtures/strategies/accounts');
const IMPORT = resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/strategies_import.py');

let sqlCache = null;
function importSql() {
  if (sqlCache) return sqlCache;
  const dir = mkdtempSync(join(tmpdir(), 'gj-acct-'));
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
  const w = await makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, ACCOUNT_CV_STORE: 'r2', EMPLOYER_POSTING_ENABLED: '1',
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ACCESS_SERVICE_TOKEN_IDS: SVC, ...env,
  });
  seedJob(w, { id: 'ie:strat:1001', title: 'Ecologist' });
  seedJob(w, { id: 'ie:strat:1002', title: 'Wind Analyst', apply_email: 'hr@acme.example' });
  seedJob(w, { id: 'uk:strat:3001', site: 'uk', title: 'UK Solar Lead' });
  for (const sql of importSql()) w.db.sqlite.exec(sql);
  return w;
}

const host = (site) => (site === 'uk' ? 'greenjobs.co.uk' : 'greenjobs.ie');
function req(method, path, { site = 'ie', body, cookie, origin, json = true, form, ip = '203.0.113.50' } = {}) {
  const h = new Headers({ 'CF-Connecting-IP': ip });
  if (json) h.set('Accept', 'application/json');
  if (cookie) h.set('Cookie', cookie);
  if (method !== 'GET') h.set('Origin', origin === undefined ? `https://${host(site)}` : origin);
  let b;
  if (form) b = form;
  else if (body !== undefined) {
    h.set('Content-Type', 'application/json');
    b = JSON.stringify(body);
  }
  if (origin === null) h.delete('Origin');
  return new Request(`https://${host(site)}${path}`, { method, headers: h, body: b });
}

const tokenFrom = (mail) => {
  const text = mail.calls.at(-1).payload.text;
  return decodeURIComponent(/verify\?t=([^\s]+)/.exec(text)[1]);
};
const cookieOf = (res) => (res.headers.get('Set-Cookie') || '').split(';')[0];

async function signIn(w, email, site = 'ie') {
  const n = w.mail.calls.length;
  const r = await w.fetch(req('POST', `/${site}/account/sign-in`, { site, body: { email } }));
  assert.equal(r.status, 200);
  assert.equal(w.mail.calls.length, n + 1, 'one sign-in mail');
  const v = await w.fetch(req('POST', `/${site}/account/verify`, { site, body: { t: tokenFrom(w.mail) } }));
  assert.equal(v.status, 200, await v.clone().text());
  const cookie = cookieOf(v);
  const me = await (await w.fetch(req('GET', `/${site}/account/`, { site, cookie }))).json();
  return { cookie, me };
}
const post = (w, path, body, s, site = 'ie') => w.fetch(req('POST', path, { site, cookie: s.cookie, body: { csrf: s.me.csrf, ...body } }));

test('accounts: flag off -> every account path is 404', async () => {
  const w = await world({ ACCOUNTS_ENABLED: '0' });
  assert.equal((await w.fetch(req('GET', '/ie/account/'))).status, 404);
  assert.equal((await w.fetch(req('POST', '/ie/account/sign-in', { body: { email: 'ana.test@example.com' } }))).status, 404);
});

test('sign-in link flow: mail, button page, session; token single-use, hashed at rest', async () => {
  const w = await world();
  const page = await w.fetch(req('GET', '/ie/account/', { json: false }));
  assert.equal(page.status, 200);
  assert.match(await page.text(), /Email me a sign-in link/);
  const r = await w.fetch(req('POST', '/ie/account/sign-in', { body: { email: 'ANA.test@example.com' } }));
  assert.equal(r.status, 200);
  const mail = w.mail.calls.at(-1).payload;
  assert.deepEqual(mail.to, ['ana.test@example.com']);
  const token = tokenFrom(w.mail);
  const stored = w.db.q('SELECT token_hash, used_at, expires_at FROM account_login_tokens');
  assert.equal(stored.length, 1);
  assert.notEqual(stored[0].token_hash, token);
  assert.ok(!JSON.stringify(w.db.q('SELECT * FROM account_login_tokens')).includes(token.split('.')[0]));
  assert.equal(stored[0].expires_at, '2026-11-07T10:15:00Z'); // 15 minutes
  // GET of the link never spends it (mail scanners)
  const g = await w.fetch(req('GET', `/ie/account/verify?t=${encodeURIComponent(token)}`, { json: false }));
  assert.match(await g.text(), /Sign in to GreenJobs/);
  assert.equal(w.db.q('SELECT used_at FROM account_login_tokens')[0].used_at, null);
  const v = await w.fetch(req('POST', '/ie/account/verify', { body: { t: token } }));
  assert.equal(v.status, 200);
  const sc = v.headers.get('Set-Cookie');
  assert.match(sc, /^__Host-gj_acct=[A-Za-z0-9_-]{40,};.*Secure.*HttpOnly.*SameSite=Lax/);
  const me = await (await w.fetch(req('GET', '/ie/account/', { cookie: cookieOf(v) }))).json();
  assert.equal(me.signed_in, true);
  assert.equal(me.account.email, 'ana.test@example.com');
  assert.equal(me.account.headline, 'Ecologist');
  assert.equal(me.saved_jobs.length, 2);
  assert.equal(me.alerts.length, 2);
  // reuse
  const again = await w.fetch(req('POST', '/ie/account/verify', { body: { t: token } }));
  assert.equal(again.status, 400);
  assert.equal((await again.json()).reason, 'used');
  // sessions are hashed at rest
  const sess = w.db.q('SELECT session_hash FROM account_sessions')[0].session_hash;
  assert.ok(!sc.includes(sess));
});

test('token expiry, tampering and a token for another key are refused', async () => {
  const w = await world();
  await w.fetch(req('POST', '/ie/account/sign-in', { body: { email: 'ana.test@example.com' } }));
  const token = tokenFrom(w.mail);
  const bad = token.slice(0, -2) + (token.endsWith('AA') ? 'BB' : 'AA');
  assert.equal((await (await w.fetch(req('POST', '/ie/account/verify', { body: { t: bad } }))).json()).reason, 'invalid');
  w.advance(16 * 60 * 1000);
  const r = await w.fetch(req('POST', '/ie/account/verify', { body: { t: token } }));
  assert.equal(r.status, 400);
  assert.equal((await r.json()).reason, 'expired');
  const html = await w.fetch(req('POST', '/ie/account/verify', { body: { t: token }, json: false }));
  assert.match(await html.text(), /not valid, has expired or was already used/);
});

test('no account enumeration: unknown, known and needs-recovery addresses get the same answer; every address is mailed, only a real account gets a link', async () => {
  const w = await world();
  const ans = [];
  for (const email of ['ana.test@example.com', 'nobody@example.com', 'jobs@acme-ecology.example']) {
    const r = await w.fetch(req('POST', '/ie/account/sign-in', { body: { email }, ip: `198.51.100.${ans.length + 1}` }));
    ans.push([r.status, await r.text()]);
  }
  assert.deepEqual(ans[0], ans[1]);
  assert.deepEqual(ans[1], ans[2]);
  const html = await Promise.all(['ana.test@example.com', 'nobody@example.com'].map(async (email, i) =>
    (await w.fetch(req('POST', '/ie/account/sign-in', { body: { email }, json: false, ip: `198.51.100.${20 + i}` }))).headers.get('Location')));
  assert.equal(html[0], html[1]);
  // B5 (operator 3 Dec): "we have emailed" is true for every address: nobody@ gets the create-an-account mail (twice:
  // two requests), never a usable link
  const nobody = w.mail.calls.filter((c) => c.payload.to[0] === 'nobody@example.com');
  assert.equal(nobody.length, 2);
  assert.ok(nobody.every((c) => c.payload.subject === 'Create your GreenJobs account' && !/verify\?t=/.test(c.payload.text)));
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM account_login_tokens WHERE account_id IS NULL')[0].n, 2); // same work, never usable
});

test('rate limits: 5 sign-in requests per IP per 10 min, 3 links per address per hour', async () => {
  const w = await world();
  for (let i = 0; i < 5; i++) assert.equal((await w.fetch(req('POST', '/ie/account/sign-in', { body: { email: 'ana.test@example.com' } }))).status, 200);
  assert.equal((await w.fetch(req('POST', '/ie/account/sign-in', { body: { email: 'ana.test@example.com' } }))).status, 429);
  assert.equal(w.mail.calls.length, 3); // per-address throttle: the 4th and 5th answer the same and send nothing
});

test('dry run: DRY_RUN="1" sends no sign-in mail (staging) but answers the same', async () => {
  const w = await world({ DRY_RUN: '1', LIVE_CONFIRM: '' });
  const r = await w.fetch(req('POST', '/ie/account/sign-in', { body: { email: 'ana.test@example.com' } }));
  assert.equal(r.status, 200);
  assert.equal(w.mail.calls.length, 0);
});

test('no signing key: sign-in fails closed (503)', async () => {
  const w = await world({ ACCOUNT_SIGNING_KEY: '' });
  assert.equal((await w.fetch(req('POST', '/ie/account/sign-in', { body: { email: 'ana.test@example.com' } }))).status, 503);
});

test('cross-site: the same email on IE and UK is one account, reachable from both boards', async () => {
  const w = await world();
  const ie = await signIn(w, 'shared@example.com', 'ie');
  const uk = await signIn(w, 'shared@example.com', 'uk');
  assert.equal(ie.me.account.id, uk.me.account.id);
  // save a UK job on the UK board: visible from the IE board too
  assert.equal((await post(w, '/uk/account/saved-jobs', { job_id: 'uk:strat:3001' }, uk, 'uk')).status, 200);
  const again = await (await w.fetch(req('GET', '/ie/account/', { cookie: ie.cookie }))).json();
  assert.deepEqual(again.saved_jobs.map((j) => j.job_id), ['uk:strat:3001']);
  // a session is per board host: the IE cookie on the UK path of the IE host is refused (site mismatch)
  assert.equal((await w.fetch(req('GET', '/uk/account/', { cookie: ie.cookie }))).status, 404);
});

test('CSRF: account forms need the session csrf field and a same-origin Origin', async () => {
  const w = await world();
  const s = await signIn(w, 'ana.test@example.com');
  const noCsrf = await w.fetch(req('POST', '/ie/account/profile', { cookie: s.cookie, body: { first_name: 'X' } }));
  assert.equal(noCsrf.status, 403);
  const evil = await w.fetch(req('POST', '/ie/account/profile', { cookie: s.cookie, origin: 'https://evil.example', body: { csrf: s.me.csrf, first_name: 'X' } }));
  assert.equal(evil.status, 403);
  const noOrigin = await w.fetch(req('POST', '/ie/account/profile', { cookie: s.cookie, origin: null, body: { csrf: s.me.csrf, first_name: 'X' } }));
  assert.equal(noOrigin.status, 403);
  const signInCsrf = await w.fetch(req('POST', '/ie/account/sign-in', { origin: 'https://evil.example', body: { email: 'ana.test@example.com' } }));
  assert.equal(signInCsrf.status, 403);
  const ok = await post(w, '/ie/account/profile', { first_name: 'Anna', last_name: 'Test', phone: '+353 1 234 5678', location: 'Cork', headline: 'Senior Ecologist' }, s);
  assert.equal(ok.status, 200);
  assert.equal(w.db.q("SELECT first_name FROM accounts WHERE email_norm = 'ana.test@example.com'")[0].first_name, 'Anna');
  const bad = await post(w, '/ie/account/profile', { first_name: '<script>' }, s);
  assert.equal(bad.status, 400);
});

test('saved jobs: save, list, remove; an unknown job is refused', async () => {
  const w = await world();
  const s = await signIn(w, 'old.timer@example.org');
  assert.equal(s.me.saved_jobs.length, 0);
  assert.equal((await post(w, '/ie/account/saved-jobs', { job_id: '1001' }, s)).status, 200); // a board slug works too
  assert.equal((await post(w, '/ie/account/saved-jobs', { job_id: 'ie:strat:1001' }, s)).status, 200); // idempotent
  assert.equal((await post(w, '/ie/account/saved-jobs', { job_id: 'ie:strat:999999' }, s)).status, 404);
  let me = await (await w.fetch(req('GET', '/ie/account/', { cookie: s.cookie }))).json();
  assert.deepEqual(me.saved_jobs.map((j) => [j.job_id, j.title, j.live]), [['ie:strat:1001', 'Ecologist', true]]);
  assert.equal((await post(w, '/ie/account/saved-jobs', { job_id: 'ie:strat:1001', action: 'remove' }, s)).status, 200);
  me = await (await w.fetch(req('GET', '/ie/account/', { cookie: s.cookie }))).json();
  assert.equal(me.saved_jobs.length, 0);
  const page = await (await w.fetch(req('GET', '/ie/account/', { cookie: s.cookie, json: false }))).text();
  assert.match(page, /name="csrf" value="[0-9a-f]{40}"/);
  assert.ok(!page.includes('<script>alert'));
});

test('alerts: consented imports stay active; an unconsented one confirms with the tick; unsubscribe stops one', async () => {
  const w = await world();
  const s = await signIn(w, 'ana.test@example.com');
  assert.deepEqual(s.me.alerts.map((a) => a.status), ['active', 'active'], 'recorded consent: no re-confirmation');
  const sh = await signIn(w, 'shared@example.com');
  assert.deepEqual(sh.me.alerts.map((a) => a.status), ['pending'], 'Consent=0: kept, waits for the holder');
  const id = sh.me.alerts[0].id;
  assert.equal((await post(w, '/ie/account/alerts', { alert_id: id, action: 'confirm' }, sh)).status, 400);
  assert.equal((await post(w, '/ie/account/alerts', { alert_id: id, action: 'confirm', consent: 'yes' }, sh)).status, 200);
  const row = w.db.q('SELECT status, consent_at FROM alert_subscriptions WHERE id = ?1', id)[0];
  assert.equal(row.status, 'active');
  assert.ok(row.consent_at);
  assert.equal(w.db.q('SELECT confirmed_at FROM alert_meta WHERE sub_id = ?1', id)[0].confirmed_at, row.consent_at);
  assert.equal((await post(w, '/ie/account/alerts', { alert_id: s.me.alerts[1].id, action: 'unsubscribe' }, s)).status, 200);
  const me = await (await w.fetch(req('GET', '/ie/account/', { cookie: s.cookie }))).json();
  assert.deepEqual(me.alerts.map((a) => a.status), ['active']);
  // another holder's alert id is not reachable
  const other = await signIn(w, 'cv.missing@example.com');
  assert.equal((await post(w, '/ie/account/alerts', { alert_id: id, action: 'unsubscribe' }, other)).status, 404);
});

function cvForm(s, bytes, name = 'cv.pdf') {
  const fd = new FormData();
  fd.append('csrf', s.me.csrf);
  fd.append('cv', new File([bytes], name));
  return fd;
}

test('CV: upload, replace (versioned, previous kept), download, delete; type and size checked', async () => {
  const w = await world();
  const s = await signIn(w, 'old.timer@example.org');
  const up = (bytes, name) => w.fetch(req('POST', '/ie/account/cv', { cookie: s.cookie, form: cvForm(s, bytes, name) }));
  let r = await up(PDF_BYTES);
  assert.equal(r.status, 200);
  assert.equal((await r.json()).version, 1);
  r = await up(docxBytes(), 'cv.docx');
  assert.equal((await r.json()).version, 2);
  let rows = w.db.q('SELECT version, status, ext, store_key FROM account_cvs ORDER BY version');
  assert.deepEqual(rows.map((x) => [x.version, x.status, x.ext]), [[1, 'previous', 'pdf'], [2, 'current', 'docx']]);
  assert.equal(w.r2.objects.size, 2);
  assert.ok(rows.every((x) => !x.store_key.includes('cv.') || /\/v\d-[A-Za-z0-9_-]+\.(pdf|docx)$/.test(x.store_key)));
  assert.equal(w.r2.objects.get(rows[1].store_key).customMetadata.sha256.length, 64);
  r = await up(PDF_BYTES);
  rows = w.db.q('SELECT version, status FROM account_cvs ORDER BY version');
  assert.deepEqual(rows.map((x) => [x.version, x.status]), [[1, 'previous'], [2, 'previous'], [3, 'current']]);
  assert.equal(w.r2.objects.size, 3);
  const dl = await w.fetch(req('GET', '/ie/account/cv', { cookie: s.cookie }));
  assert.equal(dl.status, 200);
  assert.deepEqual(new Uint8Array(await dl.arrayBuffer()), PDF_BYTES);
  assert.equal((await w.fetch(req('GET', '/ie/account/cv'))).status, 401);
  assert.equal((await up(new TextEncoder().encode('MZ not a cv'), 'x.exe')).status, 415);
  const big = new Uint8Array(5 * 1024 * 1024 + 10);
  big.set(PDF_BYTES);
  assert.equal((await up(big)).status, 413);
  assert.equal((await post(w, '/ie/account/cv/delete', {}, s)).status, 200);
  assert.equal(w.r2.objects.size, 0);
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM account_cvs WHERE status <> 'deleted'")[0].n, 0);
});

test('CV: the D1 store (staging, no R2) round-trips bytes in parts', async () => {
  const w = await world({ ACCOUNT_CV_STORE: 'd1' });
  const s = await signIn(w, 'old.timer@example.org');
  const bytes = new Uint8Array(1_200_000);
  bytes.set(PDF_BYTES);
  for (let i = PDF_BYTES.length; i < bytes.length; i++) bytes[i] = i % 251;
  assert.equal((await w.fetch(req('POST', '/ie/account/cv', { cookie: s.cookie, form: cvForm(s, bytes) }))).status, 200);
  assert.ok(w.db.q('SELECT COUNT(*) AS n FROM account_cv_blobs')[0].n >= 2);
  const dl = await w.fetch(req('GET', '/ie/account/cv', { cookie: s.cookie }));
  assert.deepEqual(new Uint8Array(await dl.arrayBuffer()), bytes);
  const none = await world({ ACCOUNT_CV_STORE: 'none' });
  const s2 = await signIn(none, 'old.timer@example.org');
  assert.equal((await none.fetch(req('POST', '/ie/account/cv', { cookie: s2.cookie, form: cvForm(s2, PDF_BYTES) }))).status, 503);
});

test('one-click apply with the stored CV: attached, routed, deduped; link-mode and no-CV refused', async () => {
  const w = await world();
  const s = await signIn(w, 'old.timer@example.org');
  assert.equal((await post(w, '/ie/account/apply', { job_id: 'ie:strat:1002', consent: 'yes' }, s)).status, 409); // no CV yet
  await w.fetch(req('POST', '/ie/account/cv', { cookie: s.cookie, form: cvForm(s, PDF_BYTES) }));
  const n = w.mail.calls.length;
  const r = await post(w, '/ie/account/apply', { job_id: 'ie:strat:1002', consent: 'yes', cover_note: 'Keen.' }, s);
  assert.equal(r.status, 201);
  const body = await r.json();
  assert.equal(body.delivery, 'sent');
  const m = w.mail.calls[n].payload;
  assert.deepEqual(m.to, ['hr@acme.example']);
  assert.equal(m.reply_to, 'old.timer@example.org');
  assert.equal(m.attachments[0].filename, 'cv.pdf');
  assert.equal(Buffer.from(m.attachments[0].content, 'base64').toString(), Buffer.from(PDF_BYTES).toString());
  const app = w.db.q('SELECT applicant_email, applicant_name, source FROM applications WHERE id = ?1', body.application_id)[0];
  assert.deepEqual(app, { applicant_email: 'old.timer@example.org', applicant_name: '=HYPERLINK("x") Old', source: 'apply' });
  const dup = await post(w, '/ie/account/apply', { job_id: 'ie:strat:1002', consent: 'yes' }, s);
  assert.equal((await dup.json()).status, 'already_received');
  seedJob(w, { id: 'ie:strat:1003', apply_mode: 'link', apply_url: 'https://ats.example/apply' });
  assert.equal((await post(w, '/ie/account/apply', { job_id: 'ie:strat:1003', consent: 'yes' }, s)).status, 409);
  assert.equal((await post(w, '/ie/account/apply', { job_id: 'ie:strat:1001' }, s)).status, 400); // consent
});

test('one-click apply routes a blank apply_email to the company-profile email (Diana 26 Nov), with a route_fallback row', async () => {
  const w = await world();
  seedJob(w, { id: 'ie:strat:1004', title: 'Grid Planner', apply_email: null, contact_email: 'Careers@Profile.example' });
  const s = await signIn(w, 'old.timer@example.org');
  await w.fetch(req('POST', '/ie/account/cv', { cookie: s.cookie, form: cvForm(s, PDF_BYTES) }));
  const n = w.mail.calls.length;
  const r = await post(w, '/ie/account/apply', { job_id: 'ie:strat:1004', consent: 'yes' }, s);
  assert.equal(r.status, 201);
  const { application_id: id } = await r.json();
  assert.deepEqual(w.mail.calls[n].payload.to, ['careers@profile.example']);
  assert.equal(w.db.q('SELECT routed_to FROM applications WHERE id = ?1', id)[0].routed_to, 'careers@profile.example');
  const fb = w.db.q("SELECT detail_json FROM audit_log WHERE action = 'application.route_fallback' AND entity_id = ?1", id);
  assert.deepEqual(JSON.parse(fb[0].detail_json), { reason: 'company_profile_email', via: 'company_profile_email', routing: 'inbox' });
});

test('one-click apply in dry run (staging): recorded, nothing sent', async () => {
  const w = await world({ DRY_RUN: '1', LIVE_CONFIRM: '' });
  // dry run: no mail, so sign in through the smoke hook path's token issuer instead
  const { issueToken } = await import(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/accounts/core.js'));
  const acct = w.db.q("SELECT id FROM accounts WHERE email_norm = 'old.timer@example.org'")[0];
  const t = await issueToken(w.env, { email: 'old.timer@example.org', accountId: acct.id, site: 'ie', now: w.clock.now });
  const v = await w.fetch(req('POST', '/ie/account/verify', { body: { t: t.token } }));
  const cookie = cookieOf(v);
  const me = await (await w.fetch(req('GET', '/ie/account/', { cookie }))).json();
  const s = { cookie, me };
  await w.fetch(req('POST', '/ie/account/cv', { cookie, form: cvForm(s, PDF_BYTES) }));
  const r = await post(w, '/ie/account/apply', { job_id: 'ie:strat:1002', consent: 'yes' }, s);
  assert.equal(r.status, 201);
  assert.equal((await r.json()).delivery, 'dry_run');
  assert.equal(w.mail.calls.length, 0);
});

test('delete my account: data gone, tombstone kept, session ended, the address no longer signs in', async () => {
  const w = await world();
  const s = await signIn(w, 'ana.test@example.com');
  await w.fetch(req('POST', '/ie/account/cv', { cookie: s.cookie, form: cvForm(s, PDF_BYTES) }));
  assert.equal((await post(w, '/ie/account/delete', {}, s)).status, 400); // confirm tick
  const r = await post(w, '/ie/account/delete', { confirm: 'delete' }, s);
  assert.equal(r.status, 200);
  assert.match(r.headers.get('Set-Cookie'), /Max-Age=0/);
  const a = w.db.q('SELECT * FROM accounts WHERE id = ?1', s.me.account.id)[0];
  assert.equal(a.status, 'deleted');
  assert.equal(a.email_norm, null);
  assert.equal(a.first_name, null);
  for (const [sql, n] of [['SELECT COUNT(*) AS n FROM account_saved_jobs WHERE account_id = ?1', 0], ['SELECT COUNT(*) AS n FROM account_sessions WHERE account_id = ?1', 0]]) {
    assert.equal(w.db.q(sql, s.me.account.id)[0].n, n);
  }
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM alert_subscriptions WHERE email_norm = 'ana.test@example.com'")[0].n, 0);
  assert.equal(w.r2.objects.size, 0);
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM list_suppression")[0].n, 2);
  assert.equal(w.db.q("SELECT action FROM audit_log WHERE action = 'account.delete'").length, 1);
  assert.ok(!JSON.stringify(w.db.q("SELECT detail_json FROM audit_log WHERE entity = 'account'")).includes('ana'));
  assert.equal((await w.fetch(req('GET', '/ie/account/', { cookie: s.cookie }))).status, 200);
  assert.equal((await (await w.fetch(req('GET', '/ie/account/', { cookie: s.cookie }))).json()).signed_in, false);
  const n = w.mail.calls.length;
  await w.fetch(req('POST', '/ie/account/sign-in', { body: { email: 'ana.test@example.com' }, ip: '198.51.100.99' }));
  // B5 (operator 3 Dec): the address no longer signs in; it gets the "create an account" mail, never a sign-in link
  assert.equal(w.mail.calls.length, n + 1);
  assert.equal(w.mail.calls.at(-1).payload.subject, 'Create your GreenJobs account');
  assert.doesNotMatch(w.mail.calls.at(-1).payload.text, /verify\?t=/);
  // a re-import never resurrects it
  for (const sql of importSql()) w.db.sqlite.exec(sql);
  assert.equal(w.db.q('SELECT status FROM accounts WHERE id = ?1', s.me.account.id)[0].status, 'deleted');
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM alert_subscriptions WHERE email_norm = 'ana.test@example.com'")[0].n, 0);
});

test('employer users: imported mapping + email-link session reach /employer (flag on); flag off -> 404', async () => {
  const w = await world();
  const s = await signIn(w, 'jobs@acme-ecology.example');
  assert.equal(s.me.employer.posting, true);
  assert.deepEqual(s.me.employer.employers, [{ id: 'ie:strat:900', name: 'Acme Ecology Ltd' }]);
  const list = await w.fetch(new Request('https://greenjobs.ie/api/employer/jobs', { headers: { Cookie: s.cookie, 'CF-Connecting-IP': '203.0.113.60' } }));
  assert.equal(list.status, 200);
  const create = await w.fetch(new Request('https://greenjobs.ie/api/employer/jobs', {
    method: 'POST', body: JSON.stringify({ title: 'Field Ecologist', location: 'Cork', description: 'Habitat surveys across Munster for an ecology consultancy.', sectors: ['Environmental science & consulting'], status: 'live', closing: '2026-12-20' }),
    headers: { Cookie: s.cookie, Origin: 'https://greenjobs.ie', 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID(), 'CF-Connecting-IP': '203.0.113.60' },
  }));
  assert.equal(create.status, 201, await create.clone().text());
  // a candidate session is not an employer
  const cand = await signIn(w, 'ana.test@example.com');
  assert.equal((await w.fetch(new Request('https://greenjobs.ie/api/employer/jobs', { headers: { Cookie: cand.cookie } }))).status, 403);
  const off = await world({ EMPLOYER_POSTING_ENABLED: '0' });
  const s2 = await signIn(off, 'jobs@acme-ecology.example');
  assert.equal(s2.me.employer.posting, false);
  assert.equal((await off.fetch(new Request('https://greenjobs.ie/api/employer/jobs', { headers: { Cookie: s2.cookie } }))).status, 404);
});

test('staff recovery: re-attach a no-email account to a verified new address (audit-logged); service tokens refused', async () => {
  const w = await world();
  const acct = w.db.q("SELECT a.id FROM accounts a JOIN account_sources s ON s.account_id = a.id WHERE s.source_id = '901'")[0];
  const body = { account_id: acct.id, ticket: 'GJ-501', kind: 'email', new_email: 'new.owner@acme.example' };
  const svc = await w.fetch(await adminRequest('POST', '/api/admin/accounts/recover', { body, claims: { email: undefined, sub: '', common_name: SVC } }));
  assert.equal(svc.status, 403);
  const r = await w.fetch(await adminRequest('POST', '/api/admin/accounts/recover', { body }));
  assert.equal(r.status, 201);
  const rv = await r.json();
  assert.equal(rv.mail, 'sent');
  assert.deepEqual(w.mail.calls.at(-1).payload.to, ['new.owner@acme.example']);
  assert.equal(w.db.q('SELECT status FROM accounts WHERE id = ?1', acct.id)[0].status, 'needs_recovery'); // not until verified
  const look = await (await w.fetch(await adminRequest('GET', `/api/admin/accounts?q=ie:employer:901`))).json();
  assert.equal(look.accounts[0].recoveries[0].ticket, 'GJ-501');
  assert.equal(look.accounts[0].recoveries[0].new_email_norm, 'n***@acme.example');
  const v = await w.fetch(req('POST', '/ie/account/verify', { body: { t: tokenFrom(w.mail) } }));
  assert.equal(v.status, 200);
  const a = w.db.q('SELECT email_norm, status FROM accounts WHERE id = ?1', acct.id)[0];
  assert.deepEqual(a, { email_norm: 'new.owner@acme.example', status: 'active' });
  assert.equal(w.db.q("SELECT status FROM employer_accounts WHERE email_norm = 'new.owner@acme.example'")[0].status, 'active');
  const audit = w.db.q("SELECT actor, action, detail_json FROM audit_log WHERE action LIKE 'account.recovery%' ORDER BY id");
  assert.deepEqual(audit.map((x) => [x.actor, x.action]), [['keith@greenjobs.ie', 'account.recovery_open'], ['account', 'account.recovery_verified']]);
  assert.ok(audit.every((x) => !x.detail_json.includes('new.owner')));
  // an address already used by another account is refused
  const taken = await w.fetch(await adminRequest('POST', '/api/admin/accounts/recover', { body: { ...body, new_email: 'ana.test@example.com' } }));
  assert.equal(taken.status, 409);
  const page = await w.fetch(await adminRequest('GET', '/admin/accounts'));
  assert.match(await page.text(), /Account recovery/);
});

test('smoke hook: staging only (flag + dry-run pins), service token, synthetic @example.com only', async () => {
  const live = await world();
  const svc = { claims: { email: undefined, sub: '', common_name: SVC } };
  assert.equal((await live.fetch(await adminRequest('POST', '/api/admin/accounts/smoke-link', { ...svc, body: { email: 'ana.test@example.com' } }))).status, 404);
  const w = await world({ ACCOUNT_DEBUG_HOOK: '1', DRY_RUN: '1', LIVE_CONFIRM: '', MAIL_PROVIDER: 'none' });
  const r = await w.fetch(await adminRequest('POST', '/api/admin/accounts/smoke-link', { ...svc, body: { email: 'ana.test@example.com' } }));
  assert.equal(r.status, 201);
  const { token } = await r.json();
  assert.equal((await w.fetch(req('POST', '/ie/account/verify', { body: { t: token } }))).status, 200);
  assert.equal((await w.fetch(await adminRequest('POST', '/api/admin/accounts/smoke-link', { ...svc, body: { email: 'jobs@acme-ecology.example' } }))).status, 400);
  assert.equal((await w.fetch(await adminRequest('POST', '/api/admin/accounts/smoke-link', { ...svc, body: { email: 'nobody@example.com' } }))).status, 404);
  const man = await w.fetch(await adminRequest('GET', '/api/admin/accounts/cv-manifest', svc));
  assert.equal(man.status, 200);
  // the service token reaches nothing else of accounts
  assert.equal((await w.fetch(await adminRequest('GET', '/api/admin/accounts?q=needs_recovery', svc))).status, 403);
});

test('cv-manifest: current CVs with presence + stored sha256 (the reconciliation gate reads it)', async () => {
  const w = await world();
  const s = await signIn(w, 'old.timer@example.org');
  await w.fetch(req('POST', '/ie/account/cv', { cookie: s.cookie, form: cvForm(s, PDF_BYTES) }));
  const m = await (await w.fetch(await adminRequest('GET', '/api/admin/accounts/cv-manifest'))).json();
  assert.equal(m.cvs.length, 1);
  assert.equal(m.cvs[0].present, true);
  assert.equal(m.cvs[0].stored_sha256, m.cvs[0].sha256);
  w.r2.objects.clear();
  const m2 = await (await w.fetch(await adminRequest('GET', '/api/admin/accounts/cv-manifest'))).json();
  assert.equal(m2.cvs[0].present, false);
});

test('PII never logged during the account flows', async () => {
  const logs = [];
  const orig = { log: console.log, error: console.error };
  console.log = (...a) => logs.push(a.join(' '));
  console.error = (...a) => logs.push(a.join(' '));
  try {
    const w = await world();
    const s = await signIn(w, 'ana.test@example.com');
    await w.fetch(req('POST', '/ie/account/cv', { cookie: s.cookie, form: cvForm(s, PDF_BYTES) }));
    await post(w, '/ie/account/apply', { job_id: 'ie:strat:1002', consent: 'yes' }, s);
  } finally {
    console.log = orig.log;
    console.error = orig.error;
  }
  const all = logs.join('\n');
  for (const pii of ['ana.test@example.com', 'Ana', 'Test', '+353']) assert.ok(!all.includes(pii), pii);
});

test('legacy URL: /ie/account (no slash) 301s to the sign-in page', async () => {
  const w = await world();
  const r = await w.fetch(req('GET', '/ie/account', { json: false }));
  assert.equal(r.status, 301);
  assert.equal(r.headers.get('Location'), '/ie/account/');
});

void signToken;

test('one-click apply with CV_STORAGE r2: the application keeps its own CV copy (listed for the employer), mail still attaches it', async () => {
  const w = await world({ CV_STORAGE: 'r2' });
  const s = await signIn(w, 'old.timer@example.org');
  await w.fetch(req('POST', '/ie/account/cv', { cookie: s.cookie, form: cvForm(s, PDF_BYTES) }));
  const n = w.mail.calls.length;
  const r = await post(w, '/ie/account/apply', { job_id: 'ie:strat:1002', consent: 'yes' }, s);
  assert.equal(r.status, 201);
  const { application_id: id } = await r.json();
  const key = w.db.q('SELECT cv_key FROM applications WHERE id = ?1', id)[0].cv_key;
  assert.match(key, /^cv\/ie\/\d{4}\/\d{2}\/[0-9a-f-]{36}\.pdf$/);
  assert.deepEqual(w.r2.objects.get(key).bytes, PDF_BYTES);
  assert.equal(w.mail.calls[n].payload.attachments[0].filename, 'cv.pdf');
  // the account's CV can be deleted without losing the application's copy
  const accountKeys = w.db.q("SELECT store_key FROM account_cvs WHERE status = 'current'").map((x) => x.store_key);
  assert.ok(!accountKeys.includes(key));
  // a duplicate stores nothing new
  const before = w.r2.objects.size;
  assert.equal((await (await post(w, '/ie/account/apply', { job_id: 'ie:strat:1002', consent: 'yes' }, s)).json()).status, 'already_received');
  assert.equal(w.r2.objects.size, before);
});

test('recovery keeps employer links staff added by hand (9 Dec CHM incident: no account_sources row for them)', async () => {
  const w = await world();
  const acct = w.db.q("SELECT id FROM accounts WHERE email_norm = 'jobs@acme-ecology.example'")[0];
  const other = w.db.q("SELECT id FROM employers WHERE id <> 'ie:strat:900' ORDER BY id LIMIT 1")[0];
  assert.ok(acct && other, 'fixture has the employer account and a second employer');
  w.db.q("INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES ('jobs@acme-ecology.example', ?1, 'active', NULL, 'staff:ops', '2026-12-09T10:00:00Z', '2026-12-09T10:00:00Z')", other.id);
  const body = { account_id: acct.id, ticket: 'GJ-777', kind: 'email', new_email: 'owner2@acme.example' };
  assert.equal((await w.fetch(await adminRequest('POST', '/api/admin/accounts/recover', { body }))).status, 201);
  assert.equal((await w.fetch(req('POST', '/ie/account/verify', { body: { t: tokenFrom(w.mail) } }))).status, 200);
  const links = w.db.q("SELECT employer_id, status FROM employer_accounts WHERE email_norm = 'owner2@acme.example' ORDER BY employer_id").map((x) => [x.employer_id, x.status]);
  assert.deepEqual(links, [['ie:strat:900', 'active'], [other.id, 'active']].sort((a, b) => a[0].localeCompare(b[0])));
  assert.equal(w.db.q("SELECT COUNT(*) n FROM employer_accounts WHERE email_norm = 'jobs@acme-ecology.example' AND status = 'active'")[0].n, 0);
});

test('recovery never widens access: expired links are not carried, time-limited links keep their expiry', async () => {
  const w = await world();
  const acct = w.db.q("SELECT id FROM accounts WHERE email_norm = 'jobs@acme-ecology.example'")[0];
  const others = w.db.q("SELECT id FROM employers WHERE id <> 'ie:strat:900' ORDER BY id LIMIT 2");
  assert.equal(others.length, 2, 'fixture has two more employers');
  const ins = "INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES ('jobs@acme-ecology.example', ?1, 'active', ?2, 'staff:ops', '2026-12-01T10:00:00Z', '2026-12-01T10:00:00Z')";
  w.db.q(ins, others[0].id, '2000-01-01T00:00:00Z');
  w.db.q(ins, others[1].id, '2999-01-01T00:00:00Z');
  const body = { account_id: acct.id, ticket: 'GJ-778', kind: 'email', new_email: 'owner3@acme.example' };
  assert.equal((await w.fetch(await adminRequest('POST', '/api/admin/accounts/recover', { body }))).status, 201);
  assert.equal((await w.fetch(req('POST', '/ie/account/verify', { body: { t: tokenFrom(w.mail) } }))).status, 200);
  const got = Object.fromEntries(w.db.q("SELECT employer_id, expires_at FROM employer_accounts WHERE email_norm = 'owner3@acme.example'").map((x) => [x.employer_id, x.expires_at]));
  assert.ok(!(others[0].id in got), 'expired link not carried');
  assert.equal(got[others[1].id], '2999-01-01T00:00:00Z');
});

test('recovery never re-enables an imported employer link that staff disabled on purpose', async () => {
  const w = await world();
  const acct = w.db.q("SELECT id FROM accounts WHERE email_norm = 'jobs@acme-ecology.example'")[0];
  assert.equal(w.db.q("SELECT COUNT(*) n FROM account_sources WHERE account_id = ?1 AND kind = 'employer' AND employer_id = 'ie:strat:900'", acct.id)[0].n, 1, 'fixture: link comes from the import');
  w.db.q("UPDATE employer_accounts SET status = 'disabled', updated_at = '2026-12-09T11:00:00Z' WHERE email_norm = 'jobs@acme-ecology.example' AND employer_id = 'ie:strat:900'");
  const body = { account_id: acct.id, ticket: 'GJ-779', kind: 'email', new_email: 'owner4@acme.example' };
  assert.equal((await w.fetch(await adminRequest('POST', '/api/admin/accounts/recover', { body }))).status, 201);
  assert.equal((await w.fetch(req('POST', '/ie/account/verify', { body: { t: tokenFrom(w.mail) } }))).status, 200);
  assert.equal(w.db.q("SELECT COUNT(*) n FROM employer_accounts WHERE email_norm = 'owner4@acme.example' AND status = 'active'")[0].n, 0, 'disabled import link not re-enabled');
});

// ---- CVs are never deleted by an upload; every CV is tagged by site (0018) and shown 1:1 on its own site ----
function seedImportedCvs(w, email) {
  const aid = w.db.q('SELECT id FROM accounts WHERE email_norm = ?1', email)[0].id;
  const rows = [['uk', 'previous'], ['uk', 'current'], ['ie', 'previous'], ['ie', 'current']];
  const keys = [];
  rows.forEach(([site, status], i) => {
    const key = `accounts/${aid}/cv/import-${site}${i}.pdf`;
    w.r2.objects.set(key, { bytes: new Uint8Array(PDF_BYTES), httpMetadata: {}, customMetadata: {} });
    w.db.sqlite.prepare(`INSERT INTO account_cvs (account_id, version, store_key, sha256, bytes, ext, content_type, origin, status, uploaded_at, updated_at, site)
      VALUES (?1, ?2, ?3, ?4, 10, 'pdf', 'application/pdf', 'import', ?5, '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z', ?6)`)
      .run(aid, i + 1, key, String(i).repeat(64).slice(0, 64), status, site);
    keys.push(key);
  });
  return { aid, keys };
}

test('CV: an upload never deletes imported or previous CVs (R2 object and D1 row stay)', async () => {
  const w = await world();
  const s = await signIn(w, 'old.timer@example.org', 'uk');
  const { keys } = seedImportedCvs(w, 'old.timer@example.org');
  for (let n = 0; n < 3; n++) {
    const r = await w.fetch(req('POST', '/uk/account/cv', { site: 'uk', cookie: s.cookie, form: cvForm(s, PDF_BYTES) }));
    assert.equal(r.status, 200);
  }
  for (const k of keys) assert.ok(w.r2.objects.has(k), 'imported object kept in R2');
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM account_cvs WHERE status = 'deleted'")[0].n, 0);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM account_cvs')[0].n, 7);
  assert.equal(w.r2.objects.size, 7);
});

test('CV: 2 UK + 2 IE CVs -> UK page lists its 2 UK, IE page its 2 IE, 4 in total; the other site is never current', async () => {
  const w = await world();
  const su = await signIn(w, 'old.timer@example.org', 'uk');
  const si = await signIn(w, 'old.timer@example.org', 'ie');
  seedImportedCvs(w, 'old.timer@example.org');
  const uk = await (await w.fetch(req('GET', '/uk/account/', { site: 'uk', cookie: su.cookie }))).json();
  const ie = await (await w.fetch(req('GET', '/ie/account/', { site: 'ie', cookie: si.cookie }))).json();
  assert.deepEqual(uk.cvs.map((c) => [c.site, c.current]), [['uk', true], ['uk', false]]);
  assert.deepEqual(ie.cvs.map((c) => [c.site, c.current]), [['ie', true], ['ie', false]]);
  assert.equal(uk.cvs.length + ie.cvs.length, 4);
  assert.equal(uk.cv.version, 2);
  assert.equal(ie.cv.version, 4);
});

test("CV: apply on a site attaches that site's CV, not the other site's", async () => {
  const w = await world();
  const s = await signIn(w, 'old.timer@example.org', 'ie');
  const { keys } = seedImportedCvs(w, 'old.timer@example.org');
  w.r2.objects.set(keys[3], { bytes: new Uint8Array(docxBytes()), httpMetadata: {}, customMetadata: {} }); // IE current
  w.db.sqlite.prepare("UPDATE account_cvs SET ext = 'docx', content_type = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' WHERE store_key = ?1").run(keys[3]);
  const n = w.mail.calls.length;
  const r = await post(w, '/ie/account/apply', { job_id: 'ie:strat:1002', consent: 'yes' }, s);
  assert.equal(r.status, 201);
  assert.equal(w.mail.calls[n].payload.attachments[0].filename, 'cv.docx');
});

test('cv-manifest lists every live CV (current and previous, all boards) with status and site', async () => {
  const w = await world();
  await signIn(w, 'old.timer@example.org');
  seedImportedCvs(w, 'old.timer@example.org');
  const m = await (await w.fetch(await adminRequest('GET', '/api/admin/accounts/cv-manifest'))).json();
  assert.equal(m.cvs.length, 4);
  assert.deepEqual(m.cvs.map((c) => [c.site, c.status]).sort(), [['ie', 'current'], ['ie', 'previous'], ['uk', 'current'], ['uk', 'previous']]);
  assert.ok(m.cvs.every((c) => c.present));
});
