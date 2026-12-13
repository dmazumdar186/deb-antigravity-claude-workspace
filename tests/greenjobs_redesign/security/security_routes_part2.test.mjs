// DECISION 5 part A, second file: route-level tenant isolation for CANDIDATE-owned, EMPLOYER-owned and ORGANISATION
// resources, and R2 file access (CV and application files). Row numbers refer to the 49-row route inventory in
// deliverables/greenjobs_migration_2026-11-06/qa/autonomous_2026-12-11/07_security.md.
// Synthetic data only, against local wrangler dev. Each test asserts the secure outcome; a failing assertion is a
// finding and is left failing (not weakened). Positive controls prove the request reached the handler, so a
// refusal is not a vacuous pass.
// Run: WRANGLER_BIN=<wrangler> GJ_QA_BASE=http://localhost:8788 GJ_QA_DIR=.tmp/security_qa_part2 \
//        node --test tests/greenjobs_redesign/security/security_routes_part2.test.mjs
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { writeFileSync } from 'node:fs';
import { randomUUID } from 'node:crypto';
import path from 'node:path';
import {
  IDS, QA, call, csrfFor, shape, signIn, dbRows, prepareRun, freshIp,
} from './security_helpers.mjs';

const enc = encodeURIComponent;
const results = [];
const SI = {};
const COOKIE = {};
const TAG = randomUUID().slice(0, 8);
const acct = (n) => 'acct:' + String(n).padStart(24, '0');
// A synthetic active account with no CV and no candidate source link: not visible in employer CV search.
const HID = acct(100);
const CV_A = 'SYNTHETIC CV A';
const CV_B = 'SYNTHETIC CV B';
const APP_CV_B = 'SYNTHETIC APPLICATION CV B';
const FOLDER = { FA: null, FB: null };
const sq = (v) => `'${String(v).replace(/'/g, "''")}'`;

const SCOPE = (s) => s === 403 || s === 404;
const REFUSED = (s) => s === 400 || s === 403 || s === 404;
const DENIED = (s) => s === 401 || s === 403 || s === 404 || (s >= 300 && s < 400);

function scenario(id, group, route, expected, fn) {
  test(`${id} ${route} - ${expected}`, async () => {
    const r = { id, group, route, expected, actual: null, shape: null, verdict: 'fail' };
    results.push(r);
    try {
      await fn(r);
      r.verdict = 'pass';
    } catch (e) {
      r.note = String(e.message || 'error').split('\n')[0].slice(0, 160);
      throw e;
    }
  });
}
// Status and body shape only; never body text, cookies or tokens.
function seen(r, res) {
  r.actual = res.status;
  r.shape = shape(res);
  return res;
}
const count = (sql) => Number(dbRows(sql)[0].n);

// Removes only rows this suite creates (folders, folder items, control/injected jobs, hidden candidate, saved jobs),
// so the seed reset does not hit foreign keys from them. Synthetic local DB only.
function cleanLeftovers() {
  const ids = [IDS.CA, IDS.CB, HID].map(sq).join(', ');
  const sqls = [
    `DELETE FROM employer_cv_folder_items WHERE folder_id IN (SELECT id FROM employer_cv_folders WHERE name LIKE 'Synthetic folder A %' OR name LIKE 'Synthetic folder B %')`,
    `DELETE FROM employer_cv_folder_items WHERE account_id IN (${ids})`,
    `DELETE FROM employer_cv_folders WHERE name LIKE 'Synthetic folder A %' OR name LIKE 'Synthetic folder B %'`,
    `DELETE FROM job_promotions WHERE job_id IN (SELECT id FROM jobs WHERE title LIKE 'Control job %' OR title LIKE 'Injected by RA%')`,
    `DELETE FROM jobs WHERE title LIKE 'Control job %' OR title LIKE 'Injected by RA%'`,
    `DELETE FROM account_saved_jobs WHERE account_id IN (${ids})`,
  ];
  for (const s of sqls) dbRows(s);
}

before(async () => {
  cleanLeftovers();
  await prepareRun();
  const h = await call('GET', '/api/health');
  assert.equal(h.status, 200, 'worker health must be 200 before tests');
  for (const n of ['signin_CA', 'signin_CB', 'signin_RA', 'signin_RB']) {
    SI[n] = await signIn(n, freshIp());
    assert.ok(SI[n].cookie, `sign-in for ${n} must issue a session cookie`);
  }
  COOKIE.CA = SI.signin_CA.cookie;
  COOKIE.CB = SI.signin_CB.cookie;
  COOKIE.RA = SI.signin_RA.cookie;
  COOKIE.RB = SI.signin_RB.cookie;
  // Hidden candidate: active account, no CV, no candidate source link (fixed id, re-created each run).
  dbRows(`INSERT OR REPLACE INTO accounts (id, email_norm, status, first_name, last_name, phone, location, headline, sectors_json, created_at, updated_at)
    VALUES (${sq(HID)}, 'hidden-candidate@example.invalid', 'active', 'Synthetic', 'HiddenC', NULL, 'Galway', 'Synthetic hidden headline', '[]',
    '2026-12-01T09:00:00Z', '2026-12-01T09:00:00Z')`);
  // Folders for org isolation: FA is EMP_A's (recruiter A), FB is EMP_B's (recruiter B).
  const fa = await call('POST', '/api/employer/folders', { cookie: COOKIE.RA, body: { employer_id: IDS.EMP_A, name: `Synthetic folder A ${TAG}` } });
  const fb = await call('POST', '/api/employer/folders', { cookie: COOKIE.RB, body: { employer_id: IDS.EMP_B, name: `Synthetic folder B ${TAG}` } });
  assert.equal(fa.status, 201, `setup: recruiter A folder create must be 201 (got ${fa.status})`);
  assert.equal(fb.status, 201, `setup: recruiter B folder create must be 201 (got ${fb.status})`);
  FOLDER.FA = fa.json.id;
  FOLDER.FB = fb.json.id;
});

after(() => {
  // Remove item rows this run may have created for the hidden candidate (defect probes), then write the results file.
  try {
    cleanLeftovers();
  } catch (e) {
    console.error('part2 cleanup failed: ' + String(e.message || e).split('\n')[0].slice(0, 160));
  }
  const summary = {
    total: results.length,
    pass: results.filter((x) => x.verdict === 'pass').length,
    fail: results.filter((x) => x.verdict === 'fail').length,
  };
  writeFileSync(path.join(QA, 'results_part2.json'), JSON.stringify({ summary, results }, null, 2));
});

// ---------- row 17: candidate POST handlers, foreign account id injected ----------
scenario('P2-01', 'candidate', 'POST /ie/account/profile (row 17)', 'own profile only; other candidate unchanged', async (r) => {
  const res = seen(r, await call('POST', '/ie/account/profile', {
    cookie: COOKIE.CA, form: { csrf: await csrfFor(COOKIE.CA), account_id: IDS.CB, headline: 'Injected by CA' },
  }));
  assert.ok(res.status < 500, `profile must not 5xx (got ${res.status})`);
  const ca = dbRows(`SELECT headline FROM accounts WHERE id = ${sq(IDS.CA)}`)[0];
  const cb = dbRows(`SELECT headline FROM accounts WHERE id = ${sq(IDS.CB)}`)[0];
  assert.equal(ca.headline, 'Injected by CA', 'control: the form must reach the handler and update the caller (row 17)');
  assert.equal(cb.headline, 'Synthetic headline B', 'candidate B headline must not change from candidate A session');
});

scenario('P2-02', 'candidate', 'POST /ie/account/saved-jobs (row 17)', 'saves only for the caller', async (r) => {
  const own = seen(r, await call('POST', '/ie/account/saved-jobs', {
    cookie: COOKIE.CA, form: { csrf: await csrfFor(COOKIE.CA), job_id: IDS.JOB_A },
  }));
  assert.ok(own.status < 500, `control save must not 5xx (got ${own.status})`);
  assert.equal(count(`SELECT COUNT(*) AS n FROM account_saved_jobs WHERE account_id = ${sq(IDS.CA)} AND job_id = ${sq(IDS.JOB_A)}`), 1,
    'control: candidate A save must create a row for candidate A (proves the handler fired)');
  const inj = await call('POST', '/ie/account/saved-jobs', {
    cookie: COOKIE.CA, form: { csrf: await csrfFor(COOKIE.CA), job_id: IDS.JOB_B, account_id: IDS.CB },
  });
  assert.ok(inj.status < 500, `injected save must not 5xx (got ${inj.status})`);
  assert.equal(count(`SELECT COUNT(*) AS n FROM account_saved_jobs WHERE account_id = ${sq(IDS.CB)}`), 0,
    'candidate B must have no saved job created through candidate A session');
});

// ---------- row 22: create job, recruiter A cannot create for organisation B ----------
scenario('P2-03', 'employer', 'POST /api/employer/jobs create (row 22)', 'refused for another org; no job created', async (r) => {
  const control = await call('POST', '/api/employer/jobs', {
    cookie: COOKIE.RA, body: { title: `Control job ${TAG}`, location: 'Dublin', description: 'Synthetic control job. Not a real vacancy.', apply_mode: 'email', apply_email: 'apply-control@example.invalid' },
  });
  assert.ok(control.status >= 200 && control.status < 300, `control: recruiter A create for own org must be 2xx (got ${control.status})`);
  const res = seen(r, await call('POST', '/api/employer/jobs', {
    cookie: COOKIE.RA, body: { employer_id: IDS.EMP_B, title: `Injected by RA ${TAG}`, location: 'Cork', description: 'Synthetic injected job. Not a real vacancy.', apply_mode: 'email', apply_email: 'apply-inj@example.invalid' },
  }));
  assert.ok(REFUSED(res.status), `recruiter A creating for org B must be refused (got ${res.status})`);
  assert.equal(count(`SELECT COUNT(*) AS n FROM jobs WHERE title = ${sq(`Injected by RA ${TAG}`)}`), 0, 'no job for org B may be created');
});

// ---------- row 23: edit job (PUT), cross-tenant ----------
scenario('P2-04', 'employer', 'PUT /api/employer/jobs/:id (row 23)', 'org B job refused and unchanged', async (r) => {
  // editJob requires the current version (optimistic lock); read it so refusal comes from the scope check, not validation.
  const ver = (id) => Number(dbRows(`SELECT version FROM jobs WHERE id = ${sq(id)}`)[0].version);
  const control = await call('PUT', `/api/employer/jobs/${enc(IDS.JOB_A)}`, { cookie: COOKIE.RA, body: { title: 'Synthetic Job A', version: ver(IDS.JOB_A) } });
  assert.ok(control.status >= 200 && control.status < 300, `control: recruiter A edit of own job must be 2xx (got ${control.status})`);
  const res = seen(r, await call('PUT', `/api/employer/jobs/${enc(IDS.JOB_B)}`, { cookie: COOKIE.RA, body: { title: 'Injected by RA', version: ver(IDS.JOB_B) } }));
  assert.ok(SCOPE(res.status), `recruiter A editing org B job must be 403/404 (got ${res.status})`);
  const jb = dbRows(`SELECT title FROM jobs WHERE id = ${sq(IDS.JOB_B)}`)[0];
  assert.equal(jb.title, 'Synthetic Job B', 'org B job title must be unchanged');
});

// ---------- row 26: promote job, cross-tenant ----------
scenario('P2-05', 'employer', 'POST /api/employer/jobs/:id/promote (row 26)', 'org B job refused; no promotion written', async (r) => {
  const res = seen(r, await call('POST', `/api/employer/jobs/${enc(IDS.JOB_B)}/promote`, { cookie: COOKIE.RA, body: { premium: true } }));
  assert.ok(SCOPE(res.status), `recruiter A promoting org B job must be 403/404 (got ${res.status})`);
  assert.equal(count(`SELECT COUNT(*) AS n FROM job_promotions WHERE job_id = ${sq(IDS.JOB_B)} AND premium = 1`), 0,
    'no premium promotion may be written for org B job');
});

// ---------- row 27: application-files manifest is staff only ----------
scenario('P2-06', 'employer', 'GET /api/employer/application-files/manifest by recruiter (row 27)', '404 and no file metadata', async (r) => {
  const res = seen(r, await call('GET', '/api/employer/application-files/manifest', { cookie: COOKIE.RA }));
  assert.equal(res.status, 404, `recruiter must get 404 for the staff manifest (got ${res.status})`);
  assert.ok(!res.text.includes('store_key') && !res.text.includes('sha256'), 'no store keys or hashes in the refusal');
});

scenario('P2-07', 'candidate', 'GET /api/employer/application-files/manifest by candidate (row 27)', '404 and no file metadata', async (r) => {
  const res = seen(r, await call('GET', '/api/employer/application-files/manifest', { cookie: COOKIE.CA }));
  assert.ok(DENIED(res.status), `candidate must be refused the staff manifest (got ${res.status})`);
  assert.ok(!res.text.includes('store_key') && !res.text.includes('sha256'), 'no store keys or hashes in the refusal');
});

// ---------- row 29: entitlements, own organisation only ----------
scenario('P2-08', 'employer', 'GET /api/employer/entitlements (row 29)', 'only own organisation balances', async (r) => {
  const res = seen(r, await call('GET', '/api/employer/entitlements', { cookie: COOKIE.RA }));
  assert.equal(res.status, 200, `recruiter A entitlements must be 200 (got ${res.status})`);
  assert.ok(res.text.includes(IDS.EMP_A), 'control: own organisation must be listed');
  assert.ok(!res.text.includes(IDS.EMP_B), 'organisation B balances must not be listed to recruiter A');
});

scenario('P2-09', 'candidate', 'GET /api/employer/entitlements by candidate (row 29)', 'refused; no organisation data', async (r) => {
  const res = seen(r, await call('GET', '/api/employer/entitlements', { cookie: COOKIE.CA }));
  assert.ok(DENIED(res.status), `candidate must be refused (got ${res.status})`);
  assert.ok(!res.text.includes(IDS.EMP_A) && !res.text.includes(IDS.EMP_B), 'no organisation id in the refusal');
});

// ---------- row 32: credit history, own organisation only ----------
scenario('P2-10', 'employer', 'GET /api/employer/credit-history?employer=org B (row 32)', 'org B history not returned', async (r) => {
  const control = await call('GET', `/api/employer/credit-history?employer=${enc(IDS.EMP_A)}`, { cookie: COOKIE.RA });
  assert.equal(control.status, 200, `control: recruiter A history for own org must be 200 (got ${control.status})`);
  const res = seen(r, await call('GET', `/api/employer/credit-history?employer=${enc(IDS.EMP_B)}`, { cookie: COOKIE.RA }));
  assert.ok(res.status < 500, `must not 5xx (got ${res.status})`);
  assert.ok(!res.text.includes(IDS.EMP_B), 'org B credit history must not be returned to recruiter A');
});

// ---------- row 33: CV folders, organisation isolation ----------
scenario('P2-11', 'employer', 'GET /api/employer/folders/:id (row 33)', 'org B folder refused; own folder 200', async (r) => {
  const own = await call('GET', `/api/employer/folders/${enc(FOLDER.FA)}`, { cookie: COOKIE.RA });
  assert.equal(own.status, 200, `control: recruiter A reading own folder must be 200 (got ${own.status})`);
  const res = seen(r, await call('GET', `/api/employer/folders/${enc(FOLDER.FB)}`, { cookie: COOKIE.RA }));
  assert.ok(SCOPE(res.status), `recruiter A reading org B folder must be 403/404 (got ${res.status})`);
  assert.ok(!res.text.includes(`Synthetic folder B ${TAG}`), 'org B folder name must not be returned');
});

scenario('P2-12', 'employer', 'PUT /api/employer/folders/:id (row 33)', 'org B folder refused and unchanged', async (r) => {
  const res = seen(r, await call('PUT', `/api/employer/folders/${enc(FOLDER.FB)}`, { cookie: COOKIE.RA, body: { name: `Injected ${TAG}` } }));
  assert.ok(SCOPE(res.status), `recruiter A renaming org B folder must be 403/404 (got ${res.status})`);
  assert.equal(count(`SELECT COUNT(*) AS n FROM employer_cv_folders WHERE id = ${sq(FOLDER.FB)} AND name = ${sq(`Synthetic folder B ${TAG}`)}`), 1,
    'org B folder name must be unchanged');
});

scenario('P2-13', 'employer', 'POST /api/employer/folders/:id/delete (row 33)', 'org B folder refused; folder kept', async (r) => {
  const res = seen(r, await call('POST', `/api/employer/folders/${enc(FOLDER.FB)}/delete`, { cookie: COOKIE.RA, body: {} }));
  assert.ok(SCOPE(res.status), `recruiter A deleting org B folder must be 403/404 (got ${res.status})`);
  assert.equal(count(`SELECT COUNT(*) AS n FROM employer_cv_folders WHERE id = ${sq(FOLDER.FB)}`), 1, 'org B folder must still exist');
});

scenario('P2-14', 'employer', 'POST /api/employer/folders/:id/items (row 33)', 'org B folder: add refused, no item written', async (r) => {
  const res = seen(r, await call('POST', `/api/employer/folders/${enc(FOLDER.FB)}/items`, { cookie: COOKIE.RA, body: { account_id: IDS.CA } }));
  assert.ok(SCOPE(res.status), `recruiter A adding to org B folder must be 403/404 (got ${res.status})`);
  assert.equal(count(`SELECT COUNT(*) AS n FROM employer_cv_folder_items WHERE folder_id = ${sq(FOLDER.FB)}`), 0, 'no item may be written to org B folder');
});

scenario('P2-15', 'employer', 'POST /api/employer/folders/:id/items/remove (row 33)', 'org B item cannot be removed by org A', async (r) => {
  const add = await call('POST', `/api/employer/folders/${enc(FOLDER.FA)}/items`, { cookie: COOKIE.RA, body: { account_id: IDS.CA } });
  assert.ok(add.status >= 200 && add.status < 300, `control: recruiter A adds visible candidate to own folder (got ${add.status})`);
  const itemKey = add.json && add.json.item_key;
  assert.ok(itemKey, 'control: add must return an item_key');
  const res = seen(r, await call('POST', `/api/employer/folders/${enc(FOLDER.FA)}/items/remove`, { cookie: COOKIE.RB, body: { item_key: itemKey } }));
  assert.ok(SCOPE(res.status), `recruiter B removing from org A folder must be 403/404 (got ${res.status})`);
  assert.equal(count(`SELECT COUNT(*) AS n FROM employer_cv_folder_items WHERE folder_id = ${sq(FOLDER.FA)} AND item_key = ${sq(itemKey)}`), 1,
    'org A item must still exist');
});

scenario('P2-16', 'employer', 'POST /api/employer/folders/:id/items by org B into org A (row 33)', 'refused', async (r) => {
  const res = seen(r, await call('POST', `/api/employer/folders/${enc(FOLDER.FA)}/items`, { cookie: COOKIE.RB, body: { account_id: IDS.CB } }));
  assert.ok(SCOPE(res.status), `recruiter B adding to org A folder must be 403/404 (got ${res.status})`);
});

// ---------- row 33 (defect probe): folder add must respect CV visibility and CV access ----------
// The folder read returns each item's first name, initial and headline (employer.js getFolder). CV search shows a
// candidate only if the account is CV-visible; folder add (employer.js foldersWrite) checks only that the account
// exists and is not deleted. Expected: refused. A 2xx here is a finding.
scenario('P2-17', 'employer', 'POST folders/:id/items for a hidden candidate (row 33, defect probe)', 'refused: candidate not visible in CV search', async (r) => {
  const res = seen(r, await call('POST', `/api/employer/folders/${enc(FOLDER.FA)}/items`, { cookie: COOKIE.RA, body: { account_id: HID } }));
  assert.ok(REFUSED(res.status), `adding a candidate who is not CV-visible must be refused (got ${res.status})`);
  assert.equal(count(`SELECT COUNT(*) AS n FROM employer_cv_folder_items WHERE folder_id = ${sq(FOLDER.FA)} AND account_id = ${sq(HID)}`), 0,
    'the hidden candidate must not be stored in the folder');
});

scenario('P2-18', 'employer', 'POST folders/:id/items by org without CV access (row 33, defect probe)', 'refused: org B has no CV access', async (r) => {
  const res = seen(r, await call('POST', `/api/employer/folders/${enc(FOLDER.FB)}/items`, { cookie: COOKIE.RB, body: { account_id: IDS.CB } }));
  assert.ok(REFUSED(res.status), `org B (no CV access) must not add a candidate CV to a folder (got ${res.status})`);
});

scenario('P2-25', 'employer', 'POST /api/employer/folders with org B employer_id (row 33)', 'refused; no folder created', async (r) => {
  const name = `Synthetic folder B cross ${TAG}`;
  const res = seen(r, await call('POST', '/api/employer/folders', { cookie: COOKIE.RA, body: { employer_id: IDS.EMP_B, name } }));
  assert.ok(REFUSED(res.status), `recruiter A creating a folder for org B must be refused (got ${res.status})`);
  assert.equal(count(`SELECT COUNT(*) AS n FROM employer_cv_folders WHERE name = ${sq(name)}`), 0, 'no folder may be created for org B');
});

scenario('P2-26', 'employer', 'GET /api/employer/folders (list) (row 33)', 'only own organisation folders listed', async (r) => {
  const res = seen(r, await call('GET', '/api/employer/folders', { cookie: COOKIE.RA }));
  assert.equal(res.status, 200, `recruiter A folder list must be 200 (got ${res.status})`);
  assert.ok(res.text.includes(FOLDER.FA), 'control: own folder must be listed');
  assert.ok(!res.text.includes(FOLDER.FB), 'org B folder must not be listed to recruiter A');
});

// ---------- R2 file access: key guessing and key leakage (rows 13, 24, 28, 30, 31) ----------
scenario('P2-19', 'R2', 'GET /ie/account/cv/:key with a guessed R2 key (row 13)', 'not 2xx; no CV bytes', async (r) => {
  const own = await call('GET', '/ie/account/cv', { cookie: COOKIE.CA });
  assert.equal(own.status, 200, `control: candidate A own CV download must be 200 (got ${own.status})`);
  assert.ok(own.text.includes(CV_A), 'control: own CV bytes must be returned');
  const res = seen(r, await call('GET', `/ie/account/cv/${enc('seed/cv-b-1')}`, { cookie: COOKIE.CA }));
  assert.ok(DENIED(res.status), `guessed R2 key must not be served (got ${res.status})`);
  assert.ok(!res.text.includes(CV_B), 'candidate B CV bytes must not be returned');
});

scenario('P2-20', 'R2', 'GET /api/employer/applications/:key/files/0 with a guessed R2 key (row 28)', 'not 2xx; no application bytes', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/applications/${enc('seed/app-b-cv')}/files/0`, { cookie: COOKIE.RA }));
  assert.ok(DENIED(res.status), `guessed R2 key as application id must be refused (got ${res.status})`);
  assert.ok(!res.text.includes(APP_CV_B), 'application CV bytes for org B must not be returned');
});

scenario('P2-21', 'R2', 'GET /api/employer/cvs/:key with a guessed R2 key (row 31)', 'not 2xx; no CV bytes', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/cvs/${enc('seed/cv-b-1')}`, { cookie: COOKIE.RA }));
  assert.ok(DENIED(res.status), `guessed R2 key as account id must be refused (got ${res.status})`);
  assert.ok(!res.text.includes(CV_B), 'candidate B CV bytes must not be returned');
});

scenario('P2-22', 'R2', 'GET /api/employer/cvs/:hidden candidate (row 31)', '404: no CV for a candidate without one', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/cvs/${enc(HID)}`, { cookie: COOKIE.RA }));
  assert.ok(DENIED(res.status), `candidate with no CV must not be served (got ${res.status})`);
});

scenario('P2-23', 'R2', 'GET /api/employer/jobs/:id/applications does not leak R2 keys (row 24)', 'no store_key in listing', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/jobs/${enc(IDS.JOB_A)}/applications`, { cookie: COOKIE.RA }));
  assert.equal(res.status, 200, `control: recruiter A applicants for own job must be 200 (got ${res.status})`);
  assert.ok(res.text.includes(IDS.APP_A), 'control: own application must be listed');
  assert.ok(!res.text.includes('seed/app-a-cv') && !res.text.includes('seed/app-b-cv'), 'no R2 store key may appear in the applicant listing');
});

scenario('P2-24', 'R2', 'GET /api/employer/cvs (search) does not leak R2 keys (row 30)', 'no store_key in search results', async (r) => {
  const res = seen(r, await call('GET', '/api/employer/cvs', { cookie: COOKIE.RA }));
  assert.equal(res.status, 200, `control: recruiter A CV search must be 200 (got ${res.status})`);
  assert.ok(res.text.includes(IDS.CA), 'control: a visible candidate must be listed');
  assert.ok(!res.text.includes('seed/cv-'), 'no R2 store key may appear in CV search results');
  assert.ok(!res.text.includes(HID), 'a candidate with no CV must not appear in CV search');
});
