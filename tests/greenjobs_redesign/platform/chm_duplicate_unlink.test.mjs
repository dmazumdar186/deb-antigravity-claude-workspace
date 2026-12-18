// 9 Dec 2026 (production, ids only): one employer login linked ACTIVE to two UK employers, the imported
// uk:strat:64739 (22 job credits, existing jobs) and a self-registered, approved duplicate uk:gj:7efbea8d-... (0 credits,
// 0 jobs). The posting console never sends employer_id (routes/console.js submit handler), so createOwn answers
// 400 {fields:['employer_id']} for any login with != 1 employer. Proposed fix, run as ONE statement + one audit row:
//   UPDATE employer_accounts SET status='disabled', updated_at=? WHERE employer_id=<dup> AND status='active' AND email_norm=<login>
// This file reproduces the shape offline (in-memory D1, recording mail; no network), proves the before-state, applies
// exactly that UPDATE, proves every employer and staff path after it, and proves the reverse restores the before-state.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, validJobBody, workerModule } from './helpers.mjs';

const SITE = 'uk';
const HOST = 'greenjobs.co.uk';
const STRAT = 'uk:strat:64739';
const DUP = 'uk:gj:7efbea8d-0000-4000-8000-000000000001';
const LOGIN = 'login@employer.example'; // synthetic: the real address never appears in the repo
const ACCT = 'acct:0123456789abcdef01234567';
const JOB_LIVE = 'uk:strat:900001';
const JOB_CLOSED = 'uk:strat:900002';
const TS = '2026-11-01T09:00:00Z';
const FIX_TS = '2026-11-07T10:00:00Z';
const KEY = 'test-account-signing-key-0123456789abcdef';
const { regionChoices } = await workerModule('facets.js');
const { EMPLOYER_SCOPE } = await workerModule('sql_0003.js');
const { SQL_AUDIT } = await workerModule('routes/admin.js');
const UK_REGION = regionChoices('uk')[0];

const as = (o = {}) => ({ host: HOST, ...o, claims: { email: LOGIN } });
const staff = (o = {}) => ({ host: HOST, ...o }); // default claims email is a STAFF_EMAILS member

async function world() {
  const w = await makeWorld({
    EMPLOYER_POSTING_ENABLED: '1', ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, ACCOUNT_CV_STORE: 'r2',
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', // mail goes to the recording fake transport only
  });
  const s = w.db.sqlite;
  const emp = s.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES (?1,'uk',?2,?3,?4,?5,?6,?6)`);
  emp.run(STRAT, 'strategies', '64739', 'Employer A Ltd', 'employer a', TS);
  emp.run(DUP, 'console', 'reg-7efbea8d', 'Employer A Ltd', 'employer a', '2026-11-07T08:00:00Z');
  const ent = s.prepare(`INSERT INTO employer_entitlements (employer_id, site, job_credits, pending, source, created_at, updated_at) VALUES (?1,'uk',?2,0,?3,?4,?4)`);
  ent.run(STRAT, 22, 'import', TS);
  ent.run(DUP, 0, 'console', '2026-11-07T08:00:00Z');
  s.prepare(`INSERT INTO accounts (id, email_norm, status, first_name, origin, created_at, updated_at) VALUES (?1, ?2, 'active', 'Pat', 'import', ?3, ?3)`).run(ACCT, LOGIN, TS);
  const link = s.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES (?1,?2,'active',NULL,?3,?4,?4)`);
  link.run(LOGIN, STRAT, 'import', TS);
  link.run(LOGIN, DUP, 'self-registration', '2026-11-07T08:00:00Z');
  s.prepare(`INSERT INTO employer_registrations (employer_id, site, account_id, email_norm, company_name, contact_name, phone, website, sites_requested,
    status, decided_by, decided_at, created_at, updated_at) VALUES (?1,'uk',?2,?3,'Employer A Ltd','Pat Contact','+44 20 0000 0000',NULL,'uk','approved',
    'staff@greenjobs.ie','2026-11-07T09:00:00Z','2026-11-07T08:00:00Z','2026-11-07T09:00:00Z')`).run(DUP, ACCT, LOGIN);
  const job = s.prepare(`INSERT INTO jobs (id, site, source, source_id, employer_id, title, location, job_type, sal_text, sectors_json, summary, description,
    apply_mode, apply_email, status, posted_at, closing_at, created_by, created_at, updated_at)
    VALUES (?1,'uk','strategies',?2,?3,?4,'Leeds','Permanent','GBP 50,000','["Wind"]','Lead onshore wind.','Lead onshore wind projects across Yorkshire. Plenty of detail.',
    'email','hr@employer.example',?5,?6,?7,'import',?6,?6)`);
  job.run(JOB_LIVE, '900001', STRAT, 'Wind Project Engineer', 'live', TS, '2026-12-31T23:59:59Z');
  job.run(JOB_CLOSED, '900002', STRAT, 'Solar Site Manager', 'closed', '2026-09-01T09:00:00Z', '2026-10-01T23:59:59Z');
  s.prepare(`INSERT INTO applications (id, site, source, source_id, job_id, applicant_name, applicant_email, delivery_status, dedupe_key, submitted_at, created_at, updated_at)
    VALUES ('uk:strat:A900', 'uk', 'strategies', 'A900', ?1, 'Test Applicant', 'applicant@example.com', 'imported', 'k900', ?2, ?2, ?2)`).run(JOB_LIVE, TS);
  return w;
}

/** Exactly what the posting console's submit handler sends on create (routes/console.js ~455-489): no employer_id. */
const consoleCreateBody = (o = {}) => ({
  ...validJobBody({ employer: 'Employer A Ltd', location: 'Leeds', sal_text: 'GBP 50,000' }), currency: 'GBP', workplace: 'hybrid', period: '',
  apply_mode: 'email', apply_email: 'hr@employer.example', apply_url: '', sal_min: 50000, sal_max: 60000, featured: false,
  sites: [SITE], region_by_site: { uk: UK_REGION }, ...o,
});

/** The fix, exactly as proposed: one guarded UPDATE + one audit_log row. Returns rows changed by the UPDATE. */
function unlink(w, { status = 'disabled', from = 'active', action = 'employer_account.disable_duplicate' } = {}) {
  const r = w.db.sqlite.prepare(`UPDATE employer_accounts SET status = ?1, updated_at = ?2 WHERE employer_id = ?3 AND status = ?4 AND email_norm = ?5`)
    .run(status, FIX_TS, DUP, from, LOGIN);
  w.db.sqlite.prepare(SQL_AUDIT).run(FIX_TS, 'staff@greenjobs.ie', action, 'employer_account', `${LOGIN}|${DUP}`, `fix:${action}:${status}`,
    JSON.stringify({ employer_id: DUP, kept: STRAT, from, to: status }));
  return Number(r.changes);
}

const credits = (w, id) => w.db.q('SELECT job_credits FROM employer_entitlements WHERE employer_id = ?1', id)[0].job_credits;
const ledger = (w) => w.db.q("SELECT employer_id, kind, ref, delta FROM employer_entitlement_ledger ORDER BY id");
const scope = (w) => w.db.q(EMPLOYER_SCOPE, LOGIN, FIX_TS, SITE).map((r) => r.employer_id);
const dupRows = (w) => ({
  employer: w.db.q('SELECT * FROM employers WHERE id = ?1', DUP),
  registration: w.db.q('SELECT * FROM employer_registrations WHERE employer_id = ?1', DUP),
  entitlement: w.db.q('SELECT * FROM employer_entitlements WHERE employer_id = ?1', DUP),
  jobs: w.db.q('SELECT id FROM jobs WHERE employer_id = ?1', DUP),
});

// ---------- session (email-link sign-in, how a self-registered employer signs in) ----------
function req(method, path, { body, cookie, json = true } = {}) {
  const h = new Headers({ 'CF-Connecting-IP': '203.0.113.77' });
  if (json) h.set('Accept', 'application/json');
  if (cookie) h.set('Cookie', cookie);
  let b;
  if (method !== 'GET') {
    h.set('Origin', `https://${HOST}`);
    h.set('Content-Type', 'application/json');
    h.set('Idempotency-Key', crypto.randomUUID());
    b = JSON.stringify(body ?? {});
  }
  return new Request(`https://${HOST}${path}`, { method, headers: h, body: b });
}
async function signIn(w) {
  const n = w.mail.calls.length;
  const r = await w.fetch(req('POST', `/${SITE}/account/sign-in`, { body: { email: LOGIN } }));
  assert.equal(r.status, 200);
  assert.equal(w.mail.calls.length, n + 1, 'one sign-in mail (fake transport)');
  const t = decodeURIComponent(/verify\?t=([^\s]+)/.exec(w.mail.calls.at(-1).payload.text)[1]);
  const v = await w.fetch(req('POST', `/${SITE}/account/verify`, { body: { t } }));
  assert.equal(v.status, 200, await v.clone().text());
  const cookie = (v.headers.get('Set-Cookie') || '').split(';')[0];
  const me = await (await w.fetch(req('GET', `/${SITE}/account/`, { cookie }))).json();
  return { cookie, me };
}

async function postConsole(w) {
  return w.fetch(await adminRequest('POST', '/api/employer/jobs', as({ body: consoleCreateBody() })));
}

test('BEFORE: two active UK employers -> console POST (no employer_id) is 400 employer_id, via Access AND via session; nothing charged', async () => {
  const w = await world();
  assert.deepEqual(scope(w).sort(), [DUP, STRAT].sort());
  let r = await postConsole(w);
  assert.equal(r.status, 400);
  assert.deepEqual(await r.json(), { error: 'invalid_input', fields: ['employer_id'] });
  const s = await signIn(w);
  assert.equal(s.me.employer.posting, true);
  assert.deepEqual(s.me.employer.employers.map((e) => e.id).sort(), [DUP, STRAT].sort());
  r = await w.fetch(req('POST', '/api/employer/jobs', { cookie: s.cookie, body: consoleCreateBody() }));
  assert.equal(r.status, 400);
  assert.deepEqual((await r.json()).fields, ['employer_id']);
  assert.equal(credits(w, STRAT), 22);
  assert.equal(credits(w, DUP), 0);
  assert.deepEqual(ledger(w), []);
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM jobs WHERE source = 'console'")[0].n, 0);
  // the list still works before the fix and offers both companies (the console has no picker that would use them)
  r = await w.fetch(await adminRequest('GET', '/api/employer/jobs', as()));
  assert.equal(r.status, 200);
  assert.deepEqual((await r.json()).employers.map((e) => e.id).sort(), [DUP, STRAT].sort());
  // the served posting page and its JS: no employer_id field, no company picker
  const page = await (await w.fetch(await adminRequest('GET', '/employer/', as()))).text();
  assert.doesNotMatch(page, /name="employer_id"/);
  const js = await (await w.fetch(await adminRequest('GET', '/employer/console.js', as()))).text();
  assert.doesNotMatch(js, /employer_id/, 'console.js never sends employer_id');
});

test('FIX: exactly one row changes; a re-run changes nothing (idempotent); one audit row per run', async () => {
  const w = await world();
  assert.equal(unlink(w), 1);
  assert.equal(unlink(w), 0, 're-run is a no-op');
  assert.deepEqual(w.db.q('SELECT employer_id, status FROM employer_accounts WHERE email_norm = ?1 ORDER BY employer_id', LOGIN).map((r) => ({ ...r })),
    [{ employer_id: DUP, status: 'disabled' }, { employer_id: STRAT, status: 'active' }].sort((a, b) => (a.employer_id < b.employer_id ? -1 : 1)));
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'employer_account.disable_duplicate'")[0].n, 1, 'INSERT OR IGNORE: same request_id once');
});

test('AFTER: post, list, edit, applications, session scope, duplicate untouched, staff pages', async () => {
  const w = await world();
  const before = dupRows(w);
  assert.equal(unlink(w), 1);

  // (a) the same console POST succeeds, on uk:strat:64739, charging it only
  let r = await postConsole(w);
  assert.equal(r.status, 201, await r.clone().text());
  const made = await r.json();
  assert.equal(made.employer_id, STRAT);
  assert.equal(w.db.q('SELECT employer_id FROM jobs WHERE id = ?1', made.id)[0].employer_id, STRAT);
  assert.equal(credits(w, STRAT), 21);
  assert.equal(credits(w, DUP), 0);
  assert.deepEqual(ledger(w), [{ employer_id: STRAT, kind: 'job_credit', ref: made.id, delta: -1 }]);
  // an explicit employer_id for the disabled duplicate is now refused
  r = await w.fetch(await adminRequest('POST', '/api/employer/jobs', as({ body: consoleCreateBody({ employer_id: DUP }) })));
  assert.equal(r.status, 403);
  assert.equal(credits(w, DUP), 0);

  // (b) the list shows the existing 64739 jobs (live and closed) and only one company
  r = await w.fetch(await adminRequest('GET', '/api/employer/jobs', as()));
  assert.equal(r.status, 200);
  const list = await r.json();
  const ids = list.jobs.map((j) => j.id);
  for (const id of [JOB_LIVE, JOB_CLOSED, made.id]) assert.ok(ids.includes(id), `listed: ${id}`);
  assert.deepEqual(list.employers.map((e) => e.id), [STRAT]);

  // (c) editing an existing job works and keeps it on 64739
  const j = list.jobs.find((x) => x.id === JOB_LIVE);
  r = await w.fetch(await adminRequest('PUT', `/api/employer/jobs/${encodeURIComponent(JOB_LIVE)}`, as({ body: { version: j.version, title: 'Senior Wind Project Engineer' } })));
  assert.equal(r.status, 200, await r.clone().text());
  assert.deepEqual({ ...w.db.q('SELECT title, employer_id FROM jobs WHERE id = ?1', JOB_LIVE)[0] }, { title: 'Senior Wind Project Engineer', employer_id: STRAT });

  // (d) applications: JSON per job and the HTML list
  r = await w.fetch(await adminRequest('GET', `/api/employer/jobs/${encodeURIComponent(JOB_LIVE)}/applications`, as()));
  assert.equal(r.status, 200);
  assert.equal((await r.json()).total, 1);
  r = await w.fetch(await adminRequest('GET', '/employer/applications/', as()));
  assert.equal(r.status, 200);
  assert.match(await r.text(), /Senior Wind Project Engineer/);

  // (e) email-link sign-in still works; scope is exactly [64739]; posting page + a session-cookie post work
  assert.deepEqual(scope(w), [STRAT]);
  const s = await signIn(w);
  assert.equal(s.me.employer.posting, true);
  assert.deepEqual(s.me.employer.employers.map((e) => e.id), [STRAT]);
  // 10 Dec CHM incident: the "approved, no job credits" notice must not name a company this login can no longer post for
  assert.deepEqual(s.me.employer.no_credits, []);
  const page0 = await (await w.fetch(req('GET', `/${SITE}/account/`, { cookie: s.cookie, json: false }))).text();
  assert.doesNotMatch(page0, /no job credits yet/);
  r = await w.fetch(req('GET', '/employer/', { cookie: s.cookie, json: false }));
  assert.equal(r.status, 200);
  r = await w.fetch(req('POST', '/api/employer/jobs', { cookie: s.cookie, body: consoleCreateBody({ title: 'Grid Connections Lead' }) }));
  assert.equal(r.status, 201, await r.clone().text());
  assert.equal((await r.json()).employer_id, STRAT);
  assert.equal(credits(w, STRAT), 20);
  assert.equal(credits(w, DUP), 0);

  // (f) the duplicate's employer, registration and entitlement rows are byte-identical; it has no jobs
  assert.deepEqual(dupRows(w), before);

  // (g) staff pages and listings still load and still show the duplicate where they should
  for (const p of ['/admin/', '/admin/accounts', '/admin/entitlements']) {
    assert.equal((await w.fetch(await adminRequest('GET', p, staff()))).status, 200, p);
  }
  r = await w.fetch(await adminRequest('GET', '/api/admin/registrations?status=approved', staff()));
  assert.equal(r.status, 200);
  assert.ok(JSON.stringify(await r.json()).includes(DUP), 'approved registration still listed');
  assert.equal((await w.fetch(await adminRequest('GET', '/api/admin/registrations?status=pending', staff()))).status, 200);
  r = await w.fetch(await adminRequest('GET', `/api/admin/accounts?q=${encodeURIComponent(LOGIN)}`, staff()));
  assert.equal(r.status, 200);
  assert.deepEqual((await r.json()).accounts.map((a) => a.id), [ACCT]);
  r = await w.fetch(await adminRequest('GET', '/api/admin/entitlements', staff()));
  assert.equal(r.status, 200);
  const ents = (await r.json()).employers;
  assert.equal(ents.find((e) => e.employer_id === STRAT).entitlements.job_credits, 20);
  assert.equal(ents.find((e) => e.employer_id === DUP).entitlements.job_credits, 0);
  r = await w.fetch(await adminRequest('GET', '/api/admin/jobs?limit=50', staff()));
  assert.equal(r.status, 200);
});

test('REVERSE: setting the link back to active restores the before-state (400 employer_id, two companies)', async () => {
  const w = await world();
  const before = dupRows(w);
  assert.equal(unlink(w), 1);
  assert.equal(unlink(w, { status: 'active', from: 'disabled', action: 'employer_account.reenable_duplicate' }), 1);
  assert.deepEqual(scope(w).sort(), [DUP, STRAT].sort());
  const r = await postConsole(w);
  assert.equal(r.status, 400);
  assert.deepEqual((await r.json()).fields, ['employer_id']);
  const s = await signIn(w);
  assert.deepEqual(s.me.employer.employers.map((e) => e.id).sort(), [DUP, STRAT].sort());
  assert.equal(credits(w, STRAT), 22);
  assert.deepEqual(ledger(w), []);
  assert.deepEqual(dupRows(w), before);
});
