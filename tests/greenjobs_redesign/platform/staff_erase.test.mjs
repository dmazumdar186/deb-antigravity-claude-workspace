// Staff erasure of one candidate (POST /api/admin/candidates/erase, src/accounts/erase.js). Synthetic people only:
// every address is @example.invalid, every name a placeholder. Nothing here touches the network or real data.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, seedJob } from './helpers.mjs';
import { createHash } from 'node:crypto';

// same derivation as accounts/core.js emailHash (sha256 of 'gj-acct|' + normalised address)
const ehash = (e) => createHash('sha256').update(`gj-acct|${e}`).digest('hex');

const KEY = 'test-account-signing-key-0123456789abcdef';
const SVC = 'svc-smoke.access';
const PATH = '/api/admin/candidates/erase';
const TS = '2026-11-01T09:00:00Z';
const A = 'acct:aaaaaaaaaaaaaaaaaaaaaaaa';
const B = 'acct:bbbbbbbbbbbbbbbbbbbbbbbb';
const EMAIL = 'cand.one@example.invalid';
// distinctive placeholder strings, so a full-database sweep can prove none survives
const PII = [EMAIL, 'Zyxfirst', 'Zyxlast', '+353 1 555 0101', 'Zyx cover note text', 'Zyx screening answer', 'zyx_cv_file.pdf', 'recovered.zyx@example.invalid'];

async function world(over = {}) {
  const w = await makeWorld({ ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, ACCOUNT_CV_STORE: 'r2', ACCESS_SERVICE_TOKEN_IDS: SVC, ...over });
  return w;
}

/** One candidate with data in every table that can hold their personal data, on edition `site`. */
function seedCandidate(w, { id = A, email = EMAIL, site = 'ie', tag = 'Zyx' } = {}) {
  const run = (sql, ...p) => w.db.sqlite.prepare(sql).run(...p);
  const job = seedJob(w, { site });
  run(`INSERT INTO accounts (id, email_norm, status, first_name, last_name, phone, location, headline, origin, created_at, updated_at)
       VALUES (?1, ?2, 'active', '${tag}first', '${tag}last', '${tag === 'Zyx' ? '+353 1 555 0101' : '+353 1 555 0199'}', 'Cork', 'Engineer', 'import', ?3, ?3)`, id, email, TS);
  run(`INSERT INTO account_sources (site, kind, source_id, account_id, source_email_hash, cv_filename, imported_at) VALUES (?1, 'candidate', ?2, ?3, ?4, '${tag.toLowerCase()}_cv_file.pdf', ?5)`,
    site, `c-${id.slice(-4)}`, id, 'f'.repeat(64), TS);
  const cvKey = `accounts/${id}/cv/v1-abc.pdf`;
  run(`INSERT INTO account_cvs (account_id, version, store_key, sha256, bytes, ext, content_type, origin, status, uploaded_at, updated_at)
       VALUES (?1, 1, ?2, ?3, 10, 'pdf', 'application/pdf', 'upload', 'current', ?4, ?4)`, id, cvKey, 'a'.repeat(64), TS);
  run('INSERT INTO account_cv_sites (account_id, version, site) VALUES (?1, 1, ?2)', id, site);
  w.r2.objects.set(cvKey, { bytes: new Uint8Array([1]) });
  for (const h of ['s1', 's2']) run('INSERT INTO account_sessions (session_hash, account_id, site, created_at, expires_at, last_seen_at) VALUES (?1, ?2, ?3, ?4, ?5, ?4)', `${h}-${id}`, id, site, TS, '2026-12-30T00:00:00Z');
  run(`INSERT INTO account_login_tokens (token_hash, email_hash, account_id, purpose, site, expires_at, created_at) VALUES (?1, ?2, ?3, 'sign_in', ?4, ?5, ?5)`, `t-${id}`, 'e'.repeat(64), id, site, TS);
  run(`INSERT INTO account_saved_jobs (account_id, job_id, origin, saved_at) VALUES (?1, ?2, 'account', ?3)`, id, job, TS);
  run(`INSERT INTO account_profile_fields (account_id, site, field, value, origin, updated_at) VALUES (?1, ?2, 'about', '${tag}first about me', 'account', ?3)`, id, site, TS);
  run(`INSERT INTO account_passwords (account_id, cred_id, scheme, hash, origin, created_at, updated_at) VALUES (?1, 'gj', 'gj-pbkdf2-sha256', 'hashhashhash', 'rehash', ?2, ?2)`, id, TS);
  run('INSERT INTO account_login_names (site, login_norm, account_id, created_at) VALUES (?1, ?2, ?3, ?4)', site, `zyxfirst${id.slice(-4)}`, id, TS);
  run(`INSERT INTO account_recoveries (id, account_id, kind, ticket, new_email_norm, status, requested_by, created_at, updated_at) VALUES (?1, ?2, 'email', 'GJ-1', 'recovered.${tag.toLowerCase()}@example.invalid', 'cancelled', 'keith@greenjobs.ie', ?3, ?3)`, `rcv:${id}`, id, TS);
  run(`INSERT INTO account_registrations (account_id, site, kind, marketing_consent, consent_at, privacy_ack_at, created_at, updated_at) VALUES (?1, ?2, 'candidate', 1, ?3, ?3, ?3, ?3)`, id, site, TS);
  run(`INSERT INTO alert_subscriptions (id, site, email_norm, query_hash, status, created_at, updated_at) VALUES (?1, ?2, ?3, 'q1', 'active', ?4, ?4)`, `al-${id}`, site, email, TS);
  run(`INSERT INTO newsletter_subscribers (id, site, email_norm, status, created_at, updated_at) VALUES (?1, ?2, ?3, 'active', ?4, ?4)`, `nl-${id}`, site, email, TS);
  run(`INSERT INTO account_signups (token_hash, email_hash, kind, site, payload_json, expires_at, created_at) VALUES (?1, ?2, 'candidate', ?3, ?4, ?5, ?5)`, `su-${id}`, ehash(email), site, JSON.stringify({ first_name: `${tag}first` }), TS);
  const cand = `${site}:cand:${id.slice(-4)}`;
  run(`INSERT INTO candidates (id, site, source, email_norm, first_name, last_name, phone, created_at, updated_at) VALUES (?1, ?2, 'strategies', ?3, '${tag}first', '${tag}last', '${tag === 'Zyx' ? '+353 1 555 0101' : '+353 1 555 0199'}', ?4, ?4)`, cand, site, email, TS);
  // a one-click application (own CV copy in R2) and an imported one (files, answers, source row, account link)
  const app1 = `${site}:apply:${id.slice(-4)}-1`;
  const app2 = `${site}:strat:${id.slice(-4)}-2`;
  run(`INSERT INTO applications (id, site, source, job_id, candidate_id, applicant_name, applicant_email, phone, cover_note, cv_key, routed_to, delivery_status, dedupe_key, submitted_at, created_at, updated_at)
       VALUES (?1, ?2, 'apply', ?3, ?4, '${tag}first ${tag}last', ?5, '${tag === 'Zyx' ? '+353 1 555 0101' : '+353 1 555 0199'}', '${tag} cover note text', ?6, 'jobs@greenjobs.ie', 'sent', ?7, ?8, ?8, ?8)`, app1, site, job, cand, email, `cvs/${app1}.pdf`, `dk1-${id}`, TS);
  w.r2.objects.set(`cvs/${app1}.pdf`, { bytes: new Uint8Array([1]) });
  run(`INSERT INTO applications (id, site, source, source_id, job_id, applicant_name, applicant_email, cover_note, delivery_status, dedupe_key, submitted_at, created_at, updated_at)
       VALUES (?1, ?2, 'strategies', ?3, ?4, '${tag}first ${tag}last', ?5, '${tag} cover note text', 'imported', ?6, ?7, ?7, ?7)`, app2, site, `ap-${id.slice(-4)}`, job, 'other.alias@example.invalid', `dk2-${id}`, TS);
  run(`INSERT INTO application_accounts (application_id, account_id, linked_by, linked_at) VALUES (?1, ?2, 'candidate_id', ?3)`, app2, id, TS);
  run(`INSERT INTO application_files (application_id, kind, source_path, file_name, store_key, imported_at) VALUES (?1, 'cv', 'x/${tag.toLowerCase()}_cv_file.pdf', '${tag.toLowerCase()}_cv_file.pdf', ?2, ?3)`, app2, `files/${app2}.pdf`, TS);
  w.r2.objects.set(`files/${app2}.pdf`, { bytes: new Uint8Array([1]) });
  run(`INSERT INTO application_answers (application_id, question_key, question, answer, imported_at) VALUES (?1, 'q1', 'Why?', '${tag} screening answer', ?2)`, app2, TS);
  run(`INSERT INTO strategies_source_rows (site, source_table, source_id, entity, target_id, disposition, row_sha256, row_json, imported_at) VALUES (?1, 'applications', ?2, 'application', ?3, 'imported', ?4, ?5, ?6)`,
    site, `ap-${id.slice(-4)}`, app2, 'b'.repeat(64), JSON.stringify({ Name: `${tag}first ${tag}last`, Email: email }), TS);
  run(`INSERT INTO employer_cv_folders (id, employer_id, site, name, origin, created_at, updated_at) VALUES (?1, 'ie:strat:emp', ?2, ?4, 'console', ?3, ?3)`, `fld-${id}`, site, TS, `Shortlist ${id.slice(-4)}`);
  run(`INSERT INTO employer_cv_folder_items (folder_id, item_key, account_id, note, origin, added_at) VALUES (?1, ?2, ?2, '${tag}first looks good', 'console', ?3)`, `fld-${id}`, id, TS);
  return { job, app1, app2, cvKey };
}

const erase = async (w, body, o = {}) => w.fetch(await adminRequest('POST', PATH, { body, ...o }));
const preview = async (w, o = {}) => {
  const r = await erase(w, { email: EMAIL }, o);
  return { r, j: await r.json() };
};
const dump = (w) => {
  const tables = w.db.q("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").map((t) => t.name);
  return tables.map((t) => JSON.stringify(w.db.q(`SELECT * FROM "${t}"`))).join('\n');
};
const audits = (w) => w.db.q("SELECT actor, action, entity_id, detail_json FROM audit_log WHERE action LIKE 'account.erase%' OR action = 'account.delete'");

test('erase: unauthenticated 401, non-staff 403, service token 403, GET 404, CSRF 403', async () => {
  const w = await world();
  seedCandidate(w);
  assert.equal((await erase(w, { email: EMAIL }, { token: null })).status, 401);
  assert.equal((await erase(w, { email: EMAIL }, { claims: { email: 'intruder@example.invalid' } })).status, 403);
  assert.equal((await erase(w, { email: EMAIL }, { claims: { email: undefined, sub: '', common_name: SVC } })).status, 403);
  assert.equal((await erase(w, { email: EMAIL }, { origin: 'https://evil.example.invalid' })).status, 403);
  assert.equal((await w.fetch(await adminRequest('GET', PATH))).status, 404);
  assert.equal(w.db.q('SELECT status FROM accounts WHERE id = ?1', A)[0].status, 'active');
  assert.equal(audits(w).length, 0);
});

test('erase: preview counts dependants, echoes no PII, writes nothing', async () => {
  const w = await world();
  seedCandidate(w);
  const before = dump(w);
  const { r, j } = await preview(w);
  assert.equal(r.status, 200, JSON.stringify(j));
  assert.equal(j.dry_run, true);
  assert.equal(j.account_id, A);
  assert.deepEqual(j.sites, ['ie']);
  assert.equal(j.counts.applications, 2);
  assert.equal(j.counts.application_files, 1);
  assert.equal(j.counts.application_cv_objects, 2);
  assert.equal(j.counts.sessions, 2);
  assert.equal(j.counts.account_cvs, 1);
  assert.match(j.confirm_token, /^\d{13}\.[0-9a-f]{64}$/);
  const text = JSON.stringify(j);
  for (const s of PII) assert.ok(!text.includes(s), `preview echoes ${s}`);
  assert.equal(dump(w), before);
  assert.equal(w.r2.objects.size, 3);
});

test('erase: wrong tenant (UK host for an IE-only account) is 404 and touches nothing', async () => {
  const w = await world();
  seedCandidate(w);
  const r = await erase(w, { email: EMAIL }, { host: 'greenjobs.co.uk' });
  assert.equal(r.status, 404);
  // and a token minted on IE is refused on UK
  const { j } = await preview(w);
  const x = await erase(w, { email: EMAIL, account_id: A, confirm_token: j.confirm_token, apply: true }, { host: 'greenjobs.co.uk' });
  assert.equal(x.status, 404);
  assert.equal(w.db.q('SELECT status FROM accounts WHERE id = ?1', A)[0].status, 'active');
});

test('erase: an account on both editions is refused (cross_site_account), one tenant per call', async () => {
  const w = await world();
  seedCandidate(w);
  w.db.sqlite.prepare("INSERT INTO alert_subscriptions (id, site, email_norm, query_hash, status, created_at, updated_at) VALUES ('al-uk', 'uk', ?1, 'q2', 'active', ?2, ?2)").run(EMAIL, TS);
  const { r, j } = await preview(w);
  assert.equal(r.status, 409);
  assert.deepEqual(j.reasons, ['cross_site_account']);
  assert.equal(j.confirm_token, undefined);
});

test('erase: execute refuses a mismatched email, missing / tampered / foreign / expired token', async () => {
  const w = await world();
  seedCandidate(w);
  const { j } = await preview(w);
  const tok = j.confirm_token;
  const go = (b, o) => erase(w, { email: EMAIL, account_id: A, confirm_token: tok, apply: true, ...b }, o);
  assert.equal((await go({ email: 'cand.on@example.invalid' })).status, 404); // a different address matches nothing
  assert.equal((await go({ account_id: B })).status, 409); // account id must be the match
  assert.equal((await go({ email: '*@example.invalid' })).status, 400); // no wildcard
  assert.equal((await go({ confirm_token: undefined })).status, 400);
  const tampered = tok.slice(0, -1) + (tok.endsWith('0') ? '1' : '0');
  assert.equal((await go({ confirm_token: tampered })).status, 403);
  const longer = `${Number(tok.split('.')[0]) + 600000}.${tok.split('.')[1]}`; // extend the expiry: signature breaks
  assert.equal((await go({ confirm_token: longer })).status, 403);
  // another staff member cannot use this staff member's token
  const foreign = await go({}, { claims: { email: 'staff@greenjobs.ie' } });
  assert.equal(foreign.status, 403);
  assert.equal((await foreign.json()).error, 'confirm_invalid');
  w.advance(11 * 60 * 1000);
  const late = await go({});
  assert.equal(late.status, 403);
  assert.equal((await late.json()).error, 'confirm_expired');
  assert.equal(w.db.q('SELECT status FROM accounts WHERE id = ?1', A)[0].status, 'active');
  assert.equal(w.r2.objects.size, 3);
  assert.equal(audits(w).length, 0);
});

test('erase: employer / recruiter identities and staff addresses are refused', async () => {
  const w = await world();
  seedCandidate(w);
  w.db.sqlite.prepare("INSERT INTO employer_accounts (email_norm, employer_id, status, created_by, created_at, updated_at) VALUES (?1, 'ie:strat:900', 'active', 'import', ?2, ?2)").run(EMAIL, TS);
  const { r, j } = await preview(w);
  assert.equal(r.status, 409);
  assert.deepEqual(j.reasons, ['employer_account']);
  const w2 = await world({ STAFF_EMAILS: `keith@greenjobs.ie,${EMAIL}` });
  seedCandidate(w2);
  const p2 = await preview(w2);
  assert.equal(p2.r.status, 409);
  assert.deepEqual(p2.j.reasons, ['staff_account']);
});

test('erase: 0 matches is 404; an address tied to two accounts is refused (ambiguous_match)', async () => {
  const w = await world();
  assert.equal((await erase(w, { email: 'nobody@example.invalid' })).status, 404);
  const { app1 } = seedCandidate(w);
  seedCandidate(w, { id: B, email: 'cand.two@example.invalid' });
  // one of A's applications is also linked to account B: erasing by A's address would hit B's data
  w.db.sqlite.prepare("INSERT INTO application_accounts (application_id, account_id, linked_by, linked_at) VALUES (?1, ?2, 'email', ?3)").run(app1, B, TS);
  const { r, j } = await preview(w);
  assert.equal(r.status, 409);
  assert.deepEqual(j.reasons, ['ambiguous_match']);
  assert.equal(j.matches, 2);
});

test('erase: success removes PII everywhere, deletes R2 objects, revokes sessions, one PII-free audit row; re-run is a no-op', async () => {
  const w = await world();
  const { app1, app2, cvKey } = seedCandidate(w);
  const other = seedCandidate(w, { id: B, email: 'cand.two@example.invalid', tag: 'Qwv' }); // a bystander who must be untouched
  const run = (sql, ...p) => w.db.sqlite.prepare(sql).run(...p);
  // imported CV-folder entries whose candidate had no account at import time (account_id NULL, candidate_source_id set)
  const folderItem = "INSERT INTO employer_cv_folder_items (folder_id, item_key, account_id, candidate_source_id, note, origin, added_at) VALUES (?1, ?2, NULL, ?3, ?4, 'import', ?5)";
  run(folderItem, `fld-${A}`, 'src:c-aaaa', 'c-aaaa', 'Zyxfirst imported note', TS);
  run(folderItem, `fld-${B}`, 'src:c-bbbb', 'c-bbbb', 'Qwvfirst imported note', TS);
  // verbatim source rows of the application's files and answers (strategies_full_import: target_id = the application id)
  const srcRow = "INSERT INTO strategies_source_rows (site, source_table, source_id, entity, target_id, disposition, row_sha256, row_json, imported_at) VALUES ('ie', ?1, ?2, ?3, ?4, 'imported', ?5, ?6, ?7)";
  run(srcRow, 'application_files', 'f-aaaa', 'application_file', app2, 'c'.repeat(64), JSON.stringify({ FileName: 'zyx_cv_file.pdf' }), TS);
  run(srcRow, 'application_answers', 'q-aaaa', 'application_answer', app2, 'd'.repeat(64), JSON.stringify({ Answer: 'Zyx screening answer' }), TS);
  const deletes = [];
  const del = w.r2.delete.bind(w.r2);
  w.r2.delete = async (k) => { deletes.push(k); return del(k); };
  const { j } = await preview(w);
  const idem = crypto.randomUUID();
  const r = await erase(w, { email: '  Cand.One@Example.invalid ', account_id: A, confirm_token: j.confirm_token, apply: true }, { idem });
  const out = await r.json();
  assert.equal(r.status, 200, JSON.stringify(out));
  assert.equal(out.erased, true);
  for (const s of PII) assert.ok(!JSON.stringify(out).includes(s));
  // R2: the account CV and both application CVs are gone; the bystander's objects stay
  assert.deepEqual(deletes.sort(), [`cvs/${app1}.pdf`, `files/${app2}.pdf`, cvKey].sort());
  assert.ok(w.r2.objects.has(other.cvKey));
  // sessions and sign-in tokens revoked
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM account_sessions WHERE account_id = ?1', A)[0].n, 0);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM account_login_tokens WHERE account_id = ?1', A)[0].n, 0);
  // applications kept (employer counts) but anonymised
  const apps = w.db.q('SELECT applicant_name, applicant_email, phone, cover_note, cv_key, candidate_id FROM applications WHERE id IN (?1, ?2)', app1, app2);
  assert.equal(apps.length, 2);
  for (const a of apps) assert.deepEqual({ ...a }, { applicant_name: 'Erased candidate', applicant_email: 'erased@erased.invalid', phone: null, cover_note: null, cv_key: null, candidate_id: null });
  assert.equal(w.db.q('SELECT status FROM accounts WHERE id = ?1', A)[0].status, 'deleted');
  // full-database sweep: not one of the person's strings survives in any table (the bystander uses different strings)
  const sweep = dump(w);
  for (const s of PII) assert.ok(!sweep.includes(s), `still present somewhere: ${s} :: ${sweep.split('\n').filter((l) => l.includes(s)).map((l) => l.slice(0, 300)).join(' | ')}`);
  assert.ok(sweep.includes('Qwv screening answer') && sweep.includes('cand.two@example.invalid'), 'bystander data must survive');
  assert.ok(sweep.includes('Qwvfirst imported note'), "bystander's imported folder entry must survive");
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM employer_cv_folder_items WHERE candidate_source_id = 'c-aaaa'")[0].n, 0);
  for (const e of ['application_file', 'application_answer']) assert.equal(w.db.q('SELECT row_json FROM strategies_source_rows WHERE entity = ?1 AND target_id = ?2', e, app2)[0].row_json, '{"erased":true}');
  for (const [tbl, col] of [['accounts', 'id'], ['candidates', 'email_norm'], ['alert_subscriptions', 'email_norm'], ['newsletter_subscribers', 'email_norm']]) {
    const rows = w.db.q(`SELECT * FROM ${tbl}`).filter((x) => x[col] === A || x[col] === EMAIL);
    for (const row of rows) for (const s of PII) assert.ok(!JSON.stringify(row).includes(s), `${tbl} keeps ${s}`);
  }
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM application_files WHERE application_id = ?1', app2)[0].n, 0);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM application_answers WHERE application_id = ?1', app2)[0].n, 0);
  assert.equal(w.db.q('SELECT row_json FROM strategies_source_rows WHERE target_id = ?1', app2)[0].row_json, '{"erased":true}');
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM employer_cv_folder_items WHERE account_id = ?1', A)[0].n, 0);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM list_suppression').map((x) => x.n)[0] >= 2, true);
  // the bystander is intact
  assert.equal(w.db.q('SELECT status, first_name FROM accounts WHERE id = ?1', B)[0].first_name, 'Qwvfirst');
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM applications WHERE applicant_email = 'cand.two@example.invalid'")[0].n, 1);
  // exactly one audit row: staff id, account id, counts, outcome; no address or name
  const au = audits(w);
  assert.equal(au.length, 1);
  assert.equal(au[0].action, 'account.erase');
  assert.equal(au[0].actor, 'keith@greenjobs.ie');
  assert.equal(au[0].entity_id, A);
  const d = JSON.parse(au[0].detail_json);
  assert.equal(d.outcome, 'erased');
  assert.equal(d.counts.applications, 2);
  for (const s of PII) assert.ok(!au[0].detail_json.includes(s));
  // re-run: same key and a fresh key both find nothing; no second audit row, no further deletes
  const n = deletes.length;
  for (const o of [{ idem }, {}]) {
    const again = await erase(w, { email: EMAIL, account_id: A, confirm_token: j.confirm_token, apply: true }, o);
    assert.equal(again.status, 404);
    assert.equal((await erase(w, { email: EMAIL }, o)).status, 404);
  }
  assert.equal(deletes.length, n);
  assert.equal(audits(w).length, 1);
});

test('erase: a refusal found at execute time writes one refused audit row and erases nothing', async () => {
  const w = await world();
  seedCandidate(w);
  const { j } = await preview(w);
  // the account became a recruiter login between preview and execute
  w.db.sqlite.prepare("INSERT INTO employer_accounts (email_norm, employer_id, status, created_by, created_at, updated_at) VALUES (?1, 'ie:strat:900', 'active', 'import', ?2, ?2)").run(EMAIL, TS);
  const r = await erase(w, { email: EMAIL, account_id: A, confirm_token: j.confirm_token, apply: true });
  assert.equal(r.status, 409);
  assert.equal(w.db.q('SELECT status FROM accounts WHERE id = ?1', A)[0].status, 'active');
  assert.equal(w.r2.objects.size, 3);
  const au = audits(w);
  assert.equal(au.length, 1);
  assert.equal(au[0].action, 'account.erase_refused');
  for (const s of PII) assert.ok(!au[0].detail_json.includes(s));
});

test('erase: a UK host learns nothing of an IE-only address (single, linked-only, mismatch, ambiguous): one 404 body', async () => {
  const w = await world();
  const { app1 } = seedCandidate(w);
  const uk = { host: 'greenjobs.co.uk' };
  const none = await erase(w, { email: 'nobody@example.invalid' }, uk);
  const ref = { status: none.status, body: await none.text() };
  assert.equal(ref.status, 404);
  const same = async (body, why) => {
    const r = await erase(w, body, uk);
    assert.deepEqual({ status: r.status, body: await r.text() }, ref, why);
  };
  await same({ email: EMAIL }, 'single match');
  await same({ email: 'other.alias@example.invalid' }, 'address only linked through an application');
  await same({ email: EMAIL, account_id: B }, 'account_id mismatch');
  seedCandidate(w, { id: B, email: 'cand.two@example.invalid', tag: 'Qwv' });
  w.db.sqlite.prepare("INSERT INTO application_accounts (application_id, account_id, linked_by, linked_at) VALUES (?1, ?2, 'email', ?3)").run(app1, B, TS);
  await same({ email: EMAIL }, 'ambiguous match');
  await same({ email: EMAIL, account_id: A }, 'ambiguous match with account id');
  // on its own edition the refusals are unchanged
  assert.equal((await erase(w, { email: EMAIL })).status, 409);
  assert.equal(audits(w).length, 0);
});

for (const [label, over] of [['account CV store not configured', { ACCOUNT_CV_STORE: '' }], ['R2 binding missing', { CVS: null }]]) {
  test(`erase: ${label} is 503 cv_storage_unavailable with nothing deleted`, async () => {
    const w = await world(over);
    const r2 = w.r2;
    seedCandidate(w, { id: A });
    const before = dump(w);
    const deletes = [];
    const del = r2.delete.bind(r2);
    r2.delete = async (k) => { deletes.push(k); return del(k); };
    const { j } = await preview(w);
    assert.match(j.confirm_token || '', /^\d{13}\./, JSON.stringify(j));
    const r = await erase(w, { email: EMAIL, account_id: A, confirm_token: j.confirm_token, apply: true });
    assert.equal(r.status, 503);
    assert.equal((await r.json()).error, 'cv_storage_unavailable');
    assert.deepEqual(deletes, []);
    assert.equal(r2.objects.size, 3);
    assert.equal(dump(w), before);
  });
}

for (const [label, key] of [['unset', undefined], ['shorter than 32 characters', 'short-key-0123456789']]) {
  test(`erase: ACCOUNT_SIGNING_KEY ${label} is 503 auth_unavailable and writes nothing`, async () => {
    const w = await world({ ACCOUNT_SIGNING_KEY: key });
    seedCandidate(w);
    const before = dump(w);
    const r = await erase(w, { email: EMAIL });
    assert.equal(r.status, 503);
    assert.equal((await r.json()).error, 'auth_unavailable');
    assert.equal(dump(w), before);
  });
}

// Cloudflare D1 refuses a compound SELECT with more than 5 terms; local SQLite allows 500, so only a source
// check catches it before production (22 Dec 2026: the 6-term sites query answered 500 on live D1).
test('erase: no SQL statement in the Worker source has more than 5 compound SELECT terms (D1 limit)', async () => {
  const { readdirSync, readFileSync, statSync } = await import('node:fs');
  const { join } = await import('node:path');
  const root = new URL('../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/', import.meta.url).pathname;
  const files = [];
  const walk = (d) => { for (const n of readdirSync(d)) { const p = join(d, n); if (statSync(p).isDirectory()) walk(p); else if (p.endsWith('.js')) files.push(p); } };
  walk(root);
  assert.ok(files.length > 10, `Worker source not found under ${root}`);
  const over = [];
  for (const f of files) {
    const src = readFileSync(f, 'utf8');
    for (const m of src.matchAll(/`[^`]*`|"[^"\n]*"|'[^'\n]*'/g)) {
      const terms = (m[0].match(/\b(UNION|INTERSECT|EXCEPT)\b/g) || []).length + 1;
      if (terms > 5) over.push(`${f.slice(root.length)}:${src.slice(0, m.index).split('\n').length} (${terms} terms)`);
    }
  }
  assert.deepEqual(over, []);
});
