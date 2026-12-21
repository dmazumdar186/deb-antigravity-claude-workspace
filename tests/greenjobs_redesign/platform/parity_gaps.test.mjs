// Parity with the live Strategies accounts (operator rulings 2026-11-21: nobody loses access, customers see no change
// except the UI, zero data loss). Data comes from the REAL importer on synthetic exports with the REAL header rows.
//   1. every profile field of an account holder is shown and editable on /{site}/account/ (migration 0007)
//   2. employer entitlements: Featured / Premium within allowance, job credits, CV search + view; staff adjust
//   3. job alerts: daily (as live), up to 10 per address per board

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { adminRequest, makeWorld, PDF_BYTES, REPO, seedJob, workerModule } from './helpers.mjs';

const KEY = 'test-account-signing-key-0123456789abcdef';
const LIST_KEY = 'test-signing-key-0123456789abcdef-not-real';
const FX = resolve(REPO, 'tests/greenjobs_redesign/fixtures/strategies/accounts');
const IMPORT = resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/strategies_import.py');
const { cvVisible, cvFolderAddAllowed } = await workerModule('accounts/entitlements.js');

let sqlCache = null;
function importSql() {
  if (sqlCache) return sqlCache;
  const dir = mkdtempSync(join(tmpdir(), 'gj-parity-'));
  const out = join(dir, 'ie.sql');
  const r = spawnSync('python3', [IMPORT, '--report', 'accounts', '--site', 'ie', '--registration-csv', `${FX}/ie_registration.csv`, '--profiles-csv', `${FX}/ie_profiles.csv`,
    '--alerts-csv', `${FX}/ie_alerts.csv`, '--saved-jobs-csv', `${FX}/ie_saved_jobs.csv`, '--recruiters-csv', `${FX}/ie_recruiters.csv`, '--skip-cross-site-gate', '--emit-sql', out], { encoding: 'utf-8' });
  assert.equal(r.status, 0, r.stdout + r.stderr);
  sqlCache = readFileSync(out, 'utf8');
  return sqlCache;
}

async function world(env = {}) {
  const w = await makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, ACCOUNT_CV_STORE: 'r2', EMPLOYER_POSTING_ENABLED: '1',
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ...env,
  });
  seedJob(w, { id: 'ie:strat:1001', title: 'Ecologist' });
  seedJob(w, { id: 'ie:strat:1002', title: 'Wind Analyst' });
  w.db.sqlite.exec(importSql());
  return w;
}

function req(method, path, { body, cookie, form, ip = '203.0.113.70', idem } = {}) {
  const h = new Headers({ 'CF-Connecting-IP': ip, Accept: 'application/json' });
  if (cookie) h.set('Cookie', cookie);
  if (method !== 'GET') h.set('Origin', 'https://greenjobs.ie');
  let b;
  if (form) b = form;
  else if (body !== undefined) {
    h.set('Content-Type', 'application/json');
    b = JSON.stringify(body);
  }
  if (idem) h.set('Idempotency-Key', idem);
  return new Request(`https://greenjobs.ie${path}`, { method, headers: h, body: b });
}
const tokenFrom = (mail) => decodeURIComponent(/verify\?t=([^\s]+)/.exec(mail.calls.at(-1).payload.text)[1]);
const cookieOf = (res) => (res.headers.get('Set-Cookie') || '').split(';')[0];
let ipN = 1;
async function signIn(w, email) {
  const ip = `203.0.113.${100 + (ipN++ % 100)}`;
  assert.equal((await w.fetch(req('POST', '/ie/account/sign-in', { body: { email }, ip }))).status, 200);
  const v = await w.fetch(req('POST', '/ie/account/verify', { body: { t: tokenFrom(w.mail) }, ip }));
  assert.equal(v.status, 200, await v.clone().text());
  const cookie = cookieOf(v);
  const me = await (await w.fetch(req('GET', '/ie/account/', { cookie }))).json();
  return { cookie, me };
}
const field = (me, key) => (me.profile.find((f) => f.key === key) || {}).value;
const emp = (w, s, method, path, body, idem = crypto.randomUUID()) => w.fetch(req(method, path, { cookie: s.cookie, body, idem: method === 'GET' ? undefined : idem }));

// ---------- 1. profile ----------

test('profile: every export field of the holder is on /ie/account/ (address, salary, education, certifications, career, settings)', async () => {
  const w = await world();
  const s = await signIn(w, 'ana.test@example.com');
  for (const [k, v] of [['address1', '1 Test Street'], ['town', 'Cork City'], ['town__reg', 'Cork'], ['postcode', 'T12 TEST'], ['salary_min', '40000'], ['salary_frame', 'Annual'],
    ['synopsis', 'Field ecologist.\nBat and bird surveys, EIA chapters.'], ['education_level', 'Masters'], ['institution', 'University College Cork'],
    ['certification_1', 'CIEEM Associate'], ['certification_1_body', 'CIEEM'], ['organisation_name', 'Test Ecology Ltd'], ['desired_job_title', 'Senior Ecologist'],
    ['willing_to_relocate', '1'], ['mobile', '+353 87 000 0001'], ['registered', '01/02/2019'], ['site_tag', 'IE']]) {
    assert.equal(field(s.me, k), v, k);
  }
  const html = await (await w.fetch(new Request('https://greenjobs.ie/ie/account/', { headers: { Cookie: s.cookie } }))).text();
  for (const t of ['1 Test Street', 'University College Cork', 'CIEEM Associate', 'Bat and bird surveys', 'name="pf_address1"', 'Member since']) assert.ok(html.includes(t), t);
  // a formula-looking name is kept as data and escaped on render
  const o = await signIn(w, 'old.timer@example.org');
  assert.equal(o.me.account.first_name, '=HYPERLINK("x")');
  const oh = await (await w.fetch(new Request('https://greenjobs.ie/ie/account/', { headers: { Cookie: o.cookie } }))).text();
  assert.ok(!oh.includes('HYPERLINK("x")') && oh.includes('HYPERLINK(&quot;x&quot;)'));
});

test('profile: the holder edits, clears and keeps fields; a re-import never overwrites an edit; delete removes them all', async () => {
  const w = await world();
  const s = await signIn(w, 'ana.test@example.com');
  const save = (b) => w.fetch(req('POST', '/ie/account/profile', { cookie: s.cookie, body: { csrf: s.me.csrf, first_name: 'Ana', last_name: 'Test', ...b } }));
  let r = await save({ pf_address1: '9 New Road', pf_town: '', pf_synopsis: 'Line one\nLine two', pf_anonymous: '1' });
  assert.equal(r.status, 200, await r.clone().text());
  const rows = Object.fromEntries(w.db.q("SELECT field, value, origin FROM account_profile_fields WHERE account_id = ?1 AND field IN ('address1','town','synopsis','anonymous','institution')", s.me.account.id).map((x) => [x.field, [x.value, x.origin]]));
  assert.deepEqual(rows.address1, ['9 New Road', 'account']);
  assert.deepEqual(rows.town, ['', 'account']);
  assert.deepEqual(rows.synopsis, ['Line one\nLine two', 'account']);
  assert.deepEqual(rows.anonymous, ['1', 'account']);
  assert.deepEqual(rows.institution, ['University College Cork', 'import'], 'a field not in the request is unchanged');
  w.db.sqlite.exec(importSql()); // re-import
  assert.equal(w.db.q("SELECT value FROM account_profile_fields WHERE account_id = ?1 AND field = 'address1'", s.me.account.id)[0].value, '9 New Road');
  assert.equal(w.db.q("SELECT value FROM account_profile_fields WHERE account_id = ?1 AND field = 'town'", s.me.account.id)[0].value, '');
  // read-only and invalid values are refused
  r = await save({ pf_registered: '01/01/2000' });
  assert.equal(r.status, 200);
  assert.equal(w.db.q("SELECT value FROM account_profile_fields WHERE account_id = ?1 AND field = 'registered'", s.me.account.id)[0].value, '01/02/2019', 'read-only field ignored');
  r = await save({ pf_willing_to_relocate: 'maybe' });
  assert.equal(r.status, 400);
  assert.deepEqual((await r.json()).fields, ['pf_willing_to_relocate']);
  r = await save({ pf_address2: 'bad\u0001char' });
  assert.equal(r.status, 400);
  // name edits keep the profile copy in step
  r = await save({ first_name: 'Anna' });
  assert.equal(w.db.q("SELECT value, origin FROM account_profile_fields WHERE account_id = ?1 AND field = 'first_name'", s.me.account.id)[0].value, 'Anna');
  const audit = w.db.q("SELECT detail_json FROM audit_log WHERE action = 'account.profile'").map((x) => x.detail_json).join(' ');
  assert.ok(!audit.includes('9 New Road') && audit.includes('address1'), 'audit names fields only');
  r = await w.fetch(req('POST', '/ie/account/delete', { cookie: s.cookie, body: { csrf: s.me.csrf, confirm: 'delete' } }));
  assert.equal(r.status, 200);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM account_profile_fields WHERE account_id = ?1', s.me.account.id)[0].n, 0);
  w.db.sqlite.exec(importSql());
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM account_profile_fields WHERE account_id = ?1', s.me.account.id)[0].n, 0, 'a deleted holder is not re-created');
});

// ---------- 2. employer entitlements ----------

const JOB = { title: 'Field Ecologist', location: 'Cork', description: 'Habitat surveys across Munster for an ecology consultancy.', sectors: ['Environmental science & consulting'], status: 'live', closing: '2026-12-20' };
const ent = (w) => w.db.q("SELECT * FROM employer_entitlements WHERE employer_id = 'ie:strat:900'")[0];

test('entitlements: imported per employer from the Recruiters columns; shown to the employer', async () => {
  const w = await world();
  const e = ent(w);
  assert.deepEqual([e.featured_allowance, e.job_credits, e.cv_access, e.cv_expiry, e.cv_credits, e.ad_access, e.feature_score, e.premium_allowance, e.source],
    [2, 3, 1, '2026-12-31', 2, 0, 1, null, 'import']);
  const raw = Object.fromEntries(w.db.q("SELECT field, value FROM employer_source_fields WHERE employer_id = 'ie:strat:900'").map((x) => [x.field, x.value]));
  assert.equal(raw.address1, '2 Test Road');
  assert.equal(raw.NoJobs, '12');
  const s = await signIn(w, 'jobs@acme-ecology.example');
  const b = await (await emp(w, s, 'GET', '/api/employer/entitlements')).json();
  assert.equal(b.employers[0].entitlements.featured_allowance, 2);
  assert.equal(b.employers[0].entitlements.cv_access_active, true);
  const page = await w.fetch(new Request('https://greenjobs.ie/employer/tools/', { headers: { Cookie: s.cookie } }));
  assert.equal(page.status, 200);
  assert.match(page.headers.get('Content-Security-Policy'), /default-src 'self'/);
  assert.ok(!(await page.text()).includes('<script>'), 'no inline script');
  assert.equal((await w.fetch(new Request('https://greenjobs.ie/employer/tools.js', { headers: { Cookie: s.cookie } }))).status, 200);
  const consolePage = await (await w.fetch(new Request('https://greenjobs.ie/employer/', { headers: { Cookie: s.cookie } }))).text();
  assert.match(consolePage, /href="\/employer\/tools\/"/);
});

test('job credits: one per employer-posted job, never twice for a replay; 0 left -> 409; staff never pay', async () => {
  const w = await world();
  const s = await signIn(w, 'jobs@acme-ecology.example');
  const idem = crypto.randomUUID();
  let r = await emp(w, s, 'POST', '/api/employer/jobs', JOB, idem);
  assert.equal(r.status, 201, await r.clone().text());
  assert.equal(ent(w).job_credits, 2);
  r = await emp(w, s, 'POST', '/api/employer/jobs', JOB, idem);
  assert.equal(r.status, 200);
  assert.equal(ent(w).job_credits, 2, 'replay: not charged again');
  assert.equal((await emp(w, s, 'POST', '/api/employer/jobs', JOB)).status, 201);
  assert.equal((await emp(w, s, 'POST', '/api/employer/jobs', JOB)).status, 201);
  assert.equal(ent(w).job_credits, 0);
  r = await emp(w, s, 'POST', '/api/employer/jobs', JOB);
  assert.equal(r.status, 409);
  assert.equal((await r.json()).error, 'no_job_credits');
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM employer_entitlement_ledger WHERE kind = 'job_credit'")[0].n, 3);
  // not metered (blank JobCredits in the export): posting is never blocked
  w.db.sqlite.exec("UPDATE employer_entitlements SET job_credits = NULL WHERE employer_id = 'ie:strat:900'");
  assert.equal((await emp(w, s, 'POST', '/api/employer/jobs', JOB)).status, 201);
});

test('featured / premium: within allowance, once per job, no refund on removal; another employer\'s job 403; staff set premium allowance', async () => {
  const w = await world();
  const s = await signIn(w, 'jobs@acme-ecology.example');
  const ids = [];
  for (let i = 0; i < 3; i++) ids.push((await (await emp(w, s, 'POST', '/api/employer/jobs', JOB)).json()).id);
  const promote = (id, body) => emp(w, s, 'POST', `/api/employer/jobs/${encodeURIComponent(id)}/promote`, body);
  let r = await promote(ids[0], { featured: true });
  assert.equal(r.status, 200, await r.clone().text());
  assert.equal((await r.json()).featured, true);
  assert.equal(ent(w).featured_allowance, 1);
  assert.equal(w.db.q('SELECT featured, source FROM job_flags WHERE job_id = ?1', ids[0])[0].featured, 1);
  await promote(ids[0], { featured: false });
  await promote(ids[0], { featured: true });
  assert.equal(ent(w).featured_allowance, 1, 'the same job is charged once');
  assert.equal((await promote(ids[1], { featured: true })).status, 200);
  assert.equal(ent(w).featured_allowance, 0);
  r = await promote(ids[2], { featured: true });
  assert.equal(r.status, 409);
  assert.equal((await r.json()).error, 'no_featured_allowance');
  r = await promote(ids[2], { premium: true });
  assert.equal(r.status, 409);
  assert.equal((await r.json()).error, 'no_premium_allowance', 'no export column for premium: none until staff set it');
  assert.equal((await promote('ie:strat:1001', { featured: true })).status, 403, 'another employer\'s job');
  assert.equal((await promote(ids[2], { featured: 'yes' })).status, 400);
  // staff adjust: version lock, audit, ledger; then the employer can use it
  const cur = ent(w);
  let a = await w.fetch(await adminRequest('PUT', '/api/admin/entitlements/ie:strat:900', { body: { version: cur.version + 5, premium_allowance: 1 } }));
  assert.equal(a.status, 409);
  a = await w.fetch(await adminRequest('PUT', '/api/admin/entitlements/ie:strat:900', { body: { version: cur.version, premium_allowance: 1, featured_allowance: 1 } }));
  assert.equal(a.status, 200, await a.clone().text());
  assert.deepEqual((await a.json()).changed.sort(), ['featured_allowance', 'premium_allowance']);
  assert.equal((await promote(ids[2], { premium: true, featured: true })).status, 200);
  const e = ent(w);
  assert.deepEqual([e.premium_allowance, e.featured_allowance, e.source], [0, 0, 'console']);
  assert.equal(w.db.q('SELECT premium FROM job_promotions WHERE job_id = ?1', ids[2])[0].premium, 1);
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'employer.entitlements'")[0].n, 1);
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM employer_entitlement_ledger WHERE kind = 'adjust'")[0].n, 1);
  // a re-import never overwrites a staff adjustment
  w.db.sqlite.exec(importSql());
  assert.equal(ent(w).source, 'console');
  // invalid input, unknown field, other site, service token
  assert.equal((await w.fetch(await adminRequest('PUT', '/api/admin/entitlements/ie:strat:900', { body: { version: e.version, job_credits: -1 } }))).status, 400);
  assert.equal((await w.fetch(await adminRequest('PUT', '/api/admin/entitlements/ie:strat:900', { body: { version: e.version, price: 1 } }))).status, 400);
  assert.equal((await w.fetch(await adminRequest('PUT', '/api/admin/entitlements/ie:strat:900', { host: 'greenjobs.co.uk', body: { version: e.version } }))).status, 404);
  const list = await (await w.fetch(await adminRequest('GET', '/api/admin/entitlements?q=acme'))).json();
  assert.equal(list.employers[0].entitlements.premium_allowance, 0);
  assert.equal((await w.fetch(await adminRequest('GET', '/admin/entitlements'))).status, 200);
});

test('promote is all or nothing: featured + premium with no premium allowance charges nothing', async () => {
  const w = await world();
  const s = await signIn(w, 'jobs@acme-ecology.example');
  const id = (await (await emp(w, s, 'POST', '/api/employer/jobs', JOB)).json()).id;
  const r = await emp(w, s, 'POST', `/api/employer/jobs/${encodeURIComponent(id)}/promote`, { featured: true, premium: true });
  assert.equal(r.status, 409);
  assert.equal(ent(w).featured_allowance, 2, 'featured charge given back');
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM employer_entitlement_ledger WHERE kind IN ('featured','premium')")[0].n, 0);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM job_flags WHERE job_id = ?1 AND featured = 1', id)[0].n, 0);
});

test('CV search: CV access on and not expired; anonymous / inactive candidates never listed; one CV credit per candidate', async () => {
  const w = await world();
  const ana = await signIn(w, 'ana.test@example.com');
  const old = await signIn(w, 'old.timer@example.org'); // anon = 1 in the export
  for (const c of [ana, old]) {
    const fd = new FormData();
    fd.append('csrf', c.me.csrf);
    fd.append('cv', new File([PDF_BYTES], 'cv.pdf'));
    assert.equal((await w.fetch(req('POST', '/ie/account/cv', { cookie: c.cookie, form: fd }))).status, 200);
  }
  const s = await signIn(w, 'jobs@acme-ecology.example');
  let r = await emp(w, s, 'GET', '/api/employer/cvs?q=ecolog');
  assert.equal(r.status, 200, await r.clone().text());
  let b = await r.json();
  assert.deepEqual(b.results.map((x) => x.candidate), [ana.me.account.id]);
  assert.equal(b.results[0].name, 'Ana T.');
  assert.ok(!JSON.stringify(b).includes('ana.test@example.com'), 'no address in search results');
  r = await emp(w, s, 'GET', `/api/employer/cvs/${old.me.account.id}`);
  assert.equal(r.status, 404, 'an anonymous profile cannot be opened either');
  const xs = new Request(`https://greenjobs.ie/api/employer/cvs/${ana.me.account.id}`, { headers: { Cookie: s.cookie, 'Sec-Fetch-Site': 'cross-site' } });
  assert.equal((await w.fetch(xs)).status, 403, 'a cross-site link cannot spend a CV credit');
  assert.equal(ent(w).cv_credits, 2);
  r = await emp(w, s, 'GET', `/api/employer/cvs/${ana.me.account.id}`);
  const asBrowser = await emp(w, s, 'GET', `/api/employer/cvs/${encodeURIComponent(ana.me.account.id)}`); // the Open CV link is built encoded
  assert.equal(asBrowser.status, r.status, 'the encoded id (as the page links it) opens the same CV');
  assert.equal(r.status, 200);
  assert.deepEqual(new Uint8Array(await r.arrayBuffer()), PDF_BYTES);
  assert.equal(ent(w).cv_credits, 1);
  await emp(w, s, 'GET', `/api/employer/cvs/${ana.me.account.id}`);
  assert.equal(ent(w).cv_credits, 1, 'same candidate: one credit');
  // the holder hides their profile -> gone from search
  await w.fetch(req('POST', '/ie/account/profile', { cookie: ana.cookie, body: { csrf: ana.me.csrf, first_name: 'Ana', last_name: 'Test', pf_anonymous: '1' } }));
  b = await (await emp(w, s, 'GET', '/api/employer/cvs')).json();
  assert.equal(b.results.length, 0);
  // expiry and access
  w.db.sqlite.exec("UPDATE employer_entitlements SET cv_expiry = '2026-11-06' WHERE employer_id = 'ie:strat:900'");
  r = await emp(w, s, 'GET', '/api/employer/cvs');
  assert.equal(r.status, 403);
  assert.equal((await r.json()).error, 'no_cv_access');
  w.db.sqlite.exec("UPDATE employer_entitlements SET cv_expiry = NULL, cv_access = 0 WHERE employer_id = 'ie:strat:900'");
  assert.equal((await emp(w, s, 'GET', '/api/employer/cvs')).status, 403);
  // a candidate is not an employer
  assert.equal((await emp(w, ana, 'GET', '/api/employer/cvs')).status, 403);
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'cv.view'")[0].n, 1);
});

test('CV visibility rule: listed only when not anonymous and not inactive (unknown = the export flag absent); folder add also needs an explicit answer (GJ-ADR-R19)', () => {
  // base predicate: production semantics for CV search and CV view
  assert.equal(cvVisible({ anon: null, active: null }), true);
  assert.equal(cvVisible({ anon: '', active: null }), true);
  assert.equal(cvVisible({ anon: '0', active: '1' }), true);
  assert.equal(cvVisible({ anon: 'false', active: null }), true);
  assert.equal(cvVisible({ anon: '1', active: '1' }), false);
  assert.equal(cvVisible({ anon: 'True', active: null }), false);
  assert.equal(cvVisible({ anon: '0', active: '0' }), false);
  assert.equal(cvVisible({ anon: '', active: 'false' }), false);
  // the strict reading survives as the one named folder-add condition: no answer / blank is not explicit
  assert.equal(cvFolderAddAllowed({ anon: null, active: null }), false);
  assert.equal(cvFolderAddAllowed({ anon: '', active: null }), false);
  assert.equal(cvFolderAddAllowed({ anon: '0', active: '1' }), true);
  assert.equal(cvFolderAddAllowed({ anon: 'false', active: null }), true);
  assert.equal(cvFolderAddAllowed({ anon: '1', active: '1' }), false);
  assert.equal(cvFolderAddAllowed({ anon: '0', active: '0' }), false);
});

// ---------- 3. alerts: daily, up to 10 ----------

const LIVE_LIST = { ALERTS_ENABLED: '1', LIST_MAIL_SIGNING_KEY: LIST_KEY, LIST_FROM_IE: 'GreenJobs.ie <alerts@mail.greenjobs.ie>' };
const alertReq = (body, ip) => new Request('https://greenjobs.ie/api/alerts', { method: 'POST', headers: { 'Content-Type': 'application/json', 'CF-Connecting-IP': ip }, body: JSON.stringify({ consent: true, ...body }) });

test('alerts: a sign-up is daily (as live) and the digest goes once per day; at most 10 alerts per address', async () => {
  const w = await world(LIVE_LIST);
  w.cron = () => w.handler.scheduled({}, w.env, {});
  w.at = (iso) => { w.clock.now = new Date(iso); };
  assert.equal((await w.fetch(alertReq({ email: 'daily@example.ie', keywords: 'wind' }, '198.51.100.1'))).status, 202);
  const row = w.db.q("SELECT id, frequency FROM alert_subscriptions WHERE email_norm = 'daily@example.ie'")[0];
  assert.equal(row.frequency, 'daily');
  const t = /confirm\?t=([A-Za-z0-9_.-]+)/.exec(w.mail.calls.at(-1).payload.text)[1];
  const c = await w.fetch(new Request('https://greenjobs.ie/api/alerts/confirm', { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: `t=${t}` }));
  assert.match(await c.text(), /daily email/);
  const n0 = w.mail.calls.length;
  seedJob(w, { id: 'ie:strat:w1', title: 'Wind Engineer', posted_at: '2026-11-09T12:00:00Z' }); // within the last day
  w.at('2026-11-10T06:30:00Z'); // Tuesday before the hour
  await w.cron();
  assert.equal(w.mail.calls.length, n0);
  w.at('2026-11-10T08:00:00Z');
  await w.cron();
  assert.equal(w.mail.calls.length, n0 + 1, 'Tuesday: a daily digest (weekly rows wait for Monday)');
  await w.cron();
  assert.equal(w.mail.calls.length, n0 + 1, 'same day: never again');
  seedJob(w, { id: 'ie:strat:w2', title: 'Wind Analyst', posted_at: '2026-11-10T12:00:00Z' });
  w.at('2026-11-11T08:00:00Z');
  await w.cron();
  assert.equal(w.mail.calls.length, n0 + 2);
  assert.match(w.mail.calls.at(-1).payload.text, /Wind Analyst/);
  assert.doesNotMatch(w.mail.calls.at(-1).payload.text, /Wind Engineer/);
  const periods = w.db.q("SELECT period FROM list_mail_ledger WHERE kind = 'digest' AND key = ?1 ORDER BY period", row.id).map((x) => x.period);
  assert.deepEqual(periods, ['2026-11-10', '2026-11-11']);
  // 10 alerts per address per board (live: "create up to 10 Job Alerts by Email")
  for (let i = 0; i < 12; i++) await w.fetch(alertReq({ email: 'many@example.ie', keywords: `term${i}` }, `198.51.100.${20 + i}`));
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM alert_subscriptions WHERE email_norm = 'many@example.ie'")[0].n, 3, '3 confirmation mails per day still cap new rows');
  w.db.sqlite.exec(`INSERT INTO alert_subscriptions (id, site, email_norm, query_json, query_hash, frequency, status, created_at, updated_at)
    WITH RECURSIVE k(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM k WHERE n < 7) SELECT 'ie:gj:alert-many-' || n, 'ie', 'many@example.ie', '{}', 'hm' || n, 'daily', 'active', 't', 't' FROM k`);
  w.at('2026-11-12T08:00:00Z');
  const before = w.db.q("SELECT COUNT(*) AS n FROM alert_subscriptions WHERE email_norm = 'many@example.ie'")[0].n;
  assert.equal(before, 10);
  assert.equal((await w.fetch(alertReq({ email: 'many@example.ie', keywords: 'eleventh' }, '198.51.100.90'))).status, 202, 'same answer (no enumeration)');
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM alert_subscriptions WHERE email_norm = 'many@example.ie'")[0].n, 10);
});

test('imported Jobs By Email rows are daily', () => {
  assert.match(importSql(), /'daily', CASE WHEN .*? ELSE 'active' END/);
  assert.match(importSql(), /'daily', CASE WHEN .*? ELSE 'pending' END/);
  assert.doesNotMatch(importSql(), /'weekly'/);
});
