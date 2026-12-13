// Migration 0010 (2026-11-22): per-job views / applications in the employer and staff console (U-S2), Pending
// recruiters (E17), the job expiry reminder (E17), credit usage history (E19) and saved-candidate folders, "Manage
// Folders" (E21). Offline on node:sqlite with schema.sql + every migration (helpers.mjs).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const CHM = 'ie:strat:emp-chm';
const MATT = 'ie:strat:emp-matt';
const TS = '2026-11-01T09:00:00Z';

async function world(env = { EMPLOYER_POSTING_ENABLED: '1' }) {
  const w = await makeWorld(env);
  const emp = w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES (?1, 'ie', 'strategies', ?2, ?3, ?4, ?5, ?5)`);
  emp.run(CHM, 'emp-chm', 'CHM Recruit', 'chm recruit', TS);
  emp.run(MATT, 'emp-matt', 'Mattinson Partnership', 'mattinson partnership', TS);
  const acct = w.db.sqlite.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES (?1, ?2, 'active', NULL, 'import', ?3, ?3)`);
  acct.run('jobs@chmrecruit.example', CHM, TS);
  acct.run('posts@mattinson.example', MATT, TS);
  const j1 = seedJob(w, { id: 'ie:strat:8101', closing_at: '2026-11-09T23:59:59Z' });
  const j2 = seedJob(w, { id: 'ie:strat:8102' });
  w.db.sqlite.exec(`UPDATE jobs SET employer_id='${CHM}' WHERE id IN ('${j1}','${j2}')`);
  return w;
}
const as = (email, o = {}) => ({ ...o, claims: { email } });
const req = (method, path, email, o = {}) => adminRequest(method, path, as(email, o));
const CHM_U = 'jobs@chmrecruit.example';

test('U-S2: employers and staff see per-job views, searches and applications (baseline + since the switch)', async () => {
  const w = await world();
  w.db.sqlite.exec(`INSERT INTO job_strategies_meta (job_id, site, no_applications, no_views, no_searches, imported_at)
    VALUES ('ie:strat:8101', 'ie', 7, 120, 300, '${TS}')`);
  const { recordJobView } = await workerModule('routes/employer.js');
  assert.equal(await recordJobView(w.env, 'ie', 'ie:strat:8101', new Date()), true);
  await recordJobView(w.env, 'ie', 'ie:strat:8101', new Date(), { views: 1, searches: 2 });
  w.db.sqlite.exec(`INSERT INTO applications (id, site, source, source_id, job_id, applicant_name, applicant_email, delivery_status, dedupe_key, submitted_at, created_at, updated_at)
    VALUES ('a1', 'ie', 'apply', NULL, 'ie:strat:8101', 'Pat', 'pat@example.com', 'sent', 'k1', '${TS}', '${TS}', '${TS}'),
           ('a2', 'ie', 'strategies', 's2', 'ie:strat:8102', 'Lee', 'lee@example.com', 'imported', 'k2', '${TS}', '${TS}', '${TS}')`);
  for (const who of [CHM_U, 'keith@greenjobs.ie']) {
    const list = await (await w.fetch(await req('GET', '/api/employer/jobs', who))).json();
    const by = Object.fromEntries(list.jobs.map((j) => [j.id, j]));
    assert.deepEqual([by['ie:strat:8101'].views, by['ie:strat:8101'].searches, by['ie:strat:8101'].applications], [122, 302, 8], who);
    assert.deepEqual([by['ie:strat:8102'].views, by['ie:strat:8102'].applications], [0, 1], who);
  }
  const page = await (await w.fetch(await req('GET', '/employer/', CHM_U))).text();
  assert.ok(page.includes('<th>Views</th><th>Applications</th>') && page.includes('/employer/folders/') && page.includes('/employer/credits/'));
  const js = await (await w.fetch(await req('GET', '/employer/console.js', CHM_U))).text();
  assert.ok(js.includes('cell(String(j.views') && js.includes('cell(String(j.applications'), 'console row carries the counts');
});

test('E17: a Pending recruiter cannot use the console until staff approve it', async () => {
  const w = await world();
  w.db.sqlite.exec(`INSERT INTO employer_entitlements (employer_id, site, pending, source, version, created_at, updated_at) VALUES ('${CHM}', 'ie', 1, 'import', 1, '${TS}', '${TS}')`);
  const r = await w.fetch(await req('GET', '/api/employer/jobs', CHM_U));
  assert.equal(r.status, 403);
  assert.equal((await r.json()).error, 'pending_approval');
  assert.equal((await w.fetch(await req('GET', '/api/employer/jobs', 'posts@mattinson.example'))).status, 200);
  w.db.sqlite.exec(`UPDATE employer_entitlements SET pending = 0 WHERE employer_id = '${CHM}'`);
  assert.equal((await w.fetch(await req('GET', '/api/employer/jobs', CHM_U))).status, 200);
});

test('E17: the job expiry reminder goes once per closing date, dry by default, to expiryEmail or the login', async () => {
  const w = await world();
  const { runExpiryReminders } = await workerModule('listmail/expiry.js');
  w.db.sqlite.exec(`INSERT INTO employer_mail_prefs (employer_id, site, expiry_reminder, expiry_to, pending, source, created_at, updated_at)
    VALUES ('${CHM}', 'ie', 1, NULL, 0, 'import', '${TS}', '${TS}')`);
  const ctx = (env) => ({ env: { ...w.env, ...env }, db: w.db, now: new Date('2026-11-07T10:00:00Z'), run: { count: 0, cap: 20 }, transport: async (p) => { w.mail.calls.push({ payload: p }); return { ok: true }; } });
  const dry = await runExpiryReminders(ctx({}));
  assert.equal(dry.dry_run, 1); // 8101 closes in 2.6 days; 8102 (31 Dec) is not due
  assert.equal(w.mail.calls.length, 0);
  const liveEnv = { DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', LIST_FROM_IE: 'GreenJobs.ie <jobs@mail.greenjobs.ie>' };
  const sent = await runExpiryReminders(ctx(liveEnv));
  assert.equal(sent.sent, 1);
  assert.deepEqual(w.mail.calls[0].payload.to, [CHM_U]);
  assert.match(w.mail.calls[0].payload.subject, /expires on 2026-11-09/);
  assert.equal((await runExpiryReminders(ctx(liveEnv))).sent, 0, 'never twice for the same closing date');
  // renewed: a new closing date -> a new reminder, to the expiryEmail address now set
  w.db.sqlite.exec(`UPDATE jobs SET closing_at = '2026-11-08T23:59:59Z' WHERE id = 'ie:strat:8101'`);
  w.db.sqlite.exec(`UPDATE employer_mail_prefs SET expiry_to = 'ads@chmrecruit.example'`);
  assert.equal((await runExpiryReminders(ctx(liveEnv))).sent, 1);
  assert.deepEqual(w.mail.calls[1].payload.to, ['ads@chmrecruit.example']);
  // off for an employer with no expiryEmail; a hard-bounced address is skipped
  w.db.sqlite.exec(`UPDATE jobs SET closing_at = '2026-11-08T12:00:00Z' WHERE id = 'ie:strat:8101'`);
  const { listHash } = await workerModule('listmail/suppression.js');
  w.db.sqlite.prepare(`INSERT INTO mail_suppression (site, email_hash, scope, reason, origin, created_at) VALUES ('all', ?1, 'all', 'hard_bounce', 'import', ?2)`).run(await listHash('ads@chmrecruit.example'), TS);
  assert.equal((await runExpiryReminders(ctx(liveEnv))).skipped, 1);
  assert.equal((await runExpiryReminders(ctx({ EXPIRY_REMINDERS_ENABLED: '0' }))).off, true);
});

test('E19: credit usage history = imported months + usage since the switch, own employer only (staff: any)', async () => {
  const w = await world();
  w.db.sqlite.exec(`INSERT INTO employer_credit_history (id, employer_id, site, kind, period, at, quantity, ref, raw_json, origin, imported_at) VALUES
    ('ie:strat:ch-1', '${CHM}', 'ie', 'job', '2026-09', '2026-09-03', 2, 'J-1', '{}', 'import', '${TS}'),
    ('ie:strat:ch-2', '${CHM}', 'ie', 'cv', '2026-09', '2026-09-04', 1, NULL, '{}', 'import', '${TS}')`);
  w.db.sqlite.exec(`INSERT INTO employer_entitlement_ledger (employer_id, kind, ref, delta, actor, created_at) VALUES
    ('${CHM}', 'job_credit', 'ie:gj:x', -1, '${CHM_U}', '2026-11-05T10:00:00Z'), ('${CHM}', 'featured', 'ie:gj:x', -1, '${CHM_U}', '2026-11-05T10:00:00Z')`);
  const h = await (await w.fetch(await req('GET', '/api/employer/credit-history', CHM_U))).json();
  assert.deepEqual(h.months.map((m) => [m.month, m.job_credits_used, m.cv_credits_used]), [['2026-11', 1, 0], ['2026-09', 2, 1]]);
  assert.equal((await w.fetch(await req('GET', `/api/employer/credit-history?employer=${MATT}`, CHM_U))).status, 400);
  const staff = await (await w.fetch(await req('GET', `/api/employer/credit-history?employer=${CHM}`, 'keith@greenjobs.ie'))).json();
  assert.equal(staff.months.length, 2);
  assert.equal((await w.fetch(await req('GET', '/employer/credits/', CHM_U))).status, 200);
});

test('E21: Manage Folders: imported folders listed; create, rename, add, remove, delete; scope enforced', async () => {
  const w = await world();
  w.db.sqlite.exec(`INSERT INTO accounts (id, email_norm, status, first_name, last_name, headline, origin, created_at, updated_at)
    VALUES ('acct:aaaaaaaaaaaaaaaaaaaaaaaa', 'cand@example.com', 'active', 'Ana', 'Test', 'Ecologist', 'import', '${TS}', '${TS}')`);
  // CV visibility is explicit: the candidate has answered 'no' to "Hide my profile and CV" (value '0').
  w.db.sqlite.exec(`INSERT INTO account_profile_fields (account_id, site, field, value, origin, updated_at)
    VALUES ('acct:aaaaaaaaaaaaaaaaaaaaaaaa', 'ie', 'anonymous', '0', 'import', '${TS}')`);
  // The candidate is a real, listable CV holder: a current CV and a candidate source row for site 'ie'.
  w.db.sqlite.exec(`INSERT INTO account_cvs (account_id, version, store_key, sha256, bytes, ext, content_type, origin, status, uploaded_at, updated_at)
    VALUES ('acct:aaaaaaaaaaaaaaaaaaaaaaaa', 1, 'seed/cv-e21-1', '${'c'.repeat(64)}', 1024, 'pdf', 'application/pdf', 'import', 'current', '${TS}', '${TS}')`);
  w.db.sqlite.exec(`INSERT INTO account_sources (site, kind, source_id, account_id, imported_at)
    VALUES ('ie', 'candidate', '5001', 'acct:aaaaaaaaaaaaaaaaaaaaaaaa', '${TS}')`);
  // The recruiter's employer has an active CV-access entitlement (cv_access = 1, not expired).
  w.db.sqlite.exec(`INSERT INTO employer_entitlements (employer_id, site, featured_allowance, premium_allowance, job_credits, cv_access, cv_expiry, cv_credits, ad_access, ad_expiry, feature_score, pending, source, version, created_at, updated_at)
    VALUES ('${CHM}', 'ie', 0, 0, 5, 1, '2099-12-31', 10, 0, NULL, 0, 0, 'import', 1, '${TS}', '${TS}')`);
  const fid = 'ie:fld:0123456789abcdef01234567';
  w.db.sqlite.exec(`INSERT INTO employer_cv_folders (id, employer_id, site, name, origin, source_id, created_at, updated_at) VALUES ('${fid}', '${CHM}', 'ie', 'Ecologists', 'import', '1', '${TS}', '${TS}')`);
  w.db.sqlite.exec(`INSERT INTO employer_cv_folder_items (folder_id, item_key, account_id, candidate_source_id, note, origin, added_at)
    VALUES ('${fid}', 'src:5001', 'acct:aaaaaaaaaaaaaaaaaaaaaaaa', '5001', 'strong', 'import', '${TS}')`);
  const list = await (await w.fetch(await req('GET', '/api/employer/folders', CHM_U))).json();
  assert.deepEqual(list.folders.map((f) => [f.name, f.items]), [['Ecologists', 1]]);
  const one = await (await w.fetch(await req('GET', `/api/employer/folders/${fid}`, CHM_U))).json();
  assert.equal(one.items[0].name, 'Ana T.');
  assert.equal((await w.fetch(await req('GET', `/api/employer/folders/${fid}`, 'posts@mattinson.example'))).status, 403);
  const made = await w.fetch(await req('POST', '/api/employer/folders', CHM_U, { body: { name: 'Shortlist' } }));
  assert.equal(made.status, 201);
  const { id } = await made.json();
  assert.equal((await w.fetch(await req('POST', '/api/employer/folders', CHM_U, { body: { name: 'Shortlist' } }))).status, 409);
  assert.equal((await w.fetch(await req('PUT', `/api/employer/folders/${id}`, CHM_U, { body: { name: 'Ecologists' } }))).status, 409);
  assert.equal((await w.fetch(await req('PUT', `/api/employer/folders/${id}`, CHM_U, { body: { name: 'Final list' } }))).status, 200);
  assert.equal((await w.fetch(await req('POST', `/api/employer/folders/${id}/items`, CHM_U, { body: { account_id: 'acct:aaaaaaaaaaaaaaaaaaaaaaaa', note: 'call' } }))).status, 201);
  assert.equal((await w.fetch(await req('POST', `/api/employer/folders/${id}/items`, CHM_U, { body: { account_id: 'acct:bbbbbbbbbbbbbbbbbbbbbbbb' } }))).status, 404);
  assert.equal((await w.fetch(await req('POST', `/api/employer/folders/${id}/items`, 'posts@mattinson.example', { body: { account_id: 'acct:aaaaaaaaaaaaaaaaaaaaaaaa' } }))).status, 403);
  const rm = await (await w.fetch(await req('POST', `/api/employer/folders/${id}/items/remove`, CHM_U, { body: { item_key: 'acct:aaaaaaaaaaaaaaaaaaaaaaaa' } }))).json();
  assert.equal(rm.removed, true);
  assert.equal((await w.fetch(await req('POST', `/api/employer/folders/${id}/delete`, CHM_U, { body: {} }))).status, 200);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM employer_cv_folders')[0].n, 1, 'the imported folder stays');
  assert.equal((await w.fetch(await req('POST', '/api/employer/folders', CHM_U, { body: { name: 'x' }, idem: null }))).status, 400, 'idempotency key required');
  const page = await (await w.fetch(await req('GET', '/employer/folders/', CHM_U))).text();
  assert.ok(page.includes('Manage Folders') && page.includes('/employer/extras.js'));
  const js = await w.fetch(await req('GET', '/employer/extras.js', CHM_U));
  assert.equal(js.status, 200);
});
