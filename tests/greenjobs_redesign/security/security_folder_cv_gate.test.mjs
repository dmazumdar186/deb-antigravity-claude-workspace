// Operator rule (binding): a recruiter may add a candidate to a sourcing folder ONLY when BOTH
//   (a) the candidate's CV visibility is explicitly enabled (profile 'anonymous' answered 'no'), AND
//   (b) the employer organisation has an active CV-access entitlement.
// An application submission grants access only to the CV submitted with that application, through the application
// workflow only, never through the sourcing folder or CV search routes.
// Routes covered: POST /api/employer/folders/:id/items (folder add), GET /api/employer/cvs (CV search),
// GET /api/employer/cvs/:acct (CV view), GET /api/employer/applications/:id/files/:n (application CV), and the
// folder detail read. Synthetic data only, against local wrangler dev. Each test asserts the secure outcome.
// Run: WRANGLER_BIN=<wrangler> GJ_QA_BASE=http://localhost:8789 node --test --test-concurrency=1 \
//        tests/greenjobs_redesign/security/security_folder_cv_gate.test.mjs
import { test, before } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { IDS, call, dbRows, prepareRun, signIn, freshIp } from './security_helpers.mjs';

const TAG = randomUUID().slice(0, 8);
const enc = encodeURIComponent;
const sq = (v) => `'${String(v).replace(/'/g, "''")}'`;
const REFUSED = (s) => s === 400 || s === 403 || s === 404;
const DENIED = (s) => s === 401 || s === 403 || s === 404 || (s >= 300 && s < 400);
const count = (sql) => Number(dbRows(sql)[0].n);

// Candidate CV bytes (synthetic fixtures, see security_helpers.mjs FIXTURES).
const CV = { CA: 'SYNTHETIC CV A', CB: 'SYNTHETIC CV B', CH: 'SYNTHETIC CV H', CN: 'SYNTHETIC CV N' };
const APP_CV = { A: 'SYNTHETIC APPLICATION CV A', B: 'SYNTHETIC APPLICATION CV B' };
// Candidate personal data that must never appear in an error response.
const LEAK_TERMS = [
  'CandidateH', 'Synthetic headline H', 'candidate-h@', 'Galway', 'seed/cv-h-1', CV.CH,
  'CandidateN', 'Synthetic headline N', 'candidate-n@', 'Limerick', 'seed/cv-n-1', CV.CN,
  'CandidateA', 'Synthetic headline A', 'candidate-a@', 'Dublin', 'seed/cv-a-1', CV.CA,
  'CandidateB', 'Synthetic headline B', 'candidate-b@', 'Cork', 'seed/cv-b-1', CV.CB,
  APP_CV.A, APP_CV.B, 'seed/app-a-cv', 'seed/app-b-cv',
];

const S = { RA: null, RB: null, FA: null, FB: null };

const COUNTS = () => ({
  items: count('SELECT COUNT(*) AS n FROM employer_cv_folder_items'),
  audit: count('SELECT COUNT(*) AS n FROM audit_log'),
  ledger: count('SELECT COUNT(*) AS n FROM employer_entitlement_ledger'),
});

function assertNoLeak(res, label) {
  for (const term of LEAK_TERMS) {
    assert.ok(!res.text.includes(term), `${label}: error response must not contain candidate data (${term.slice(0, 12)}...)`);
  }
}

function addItem(cookieName, folderKey, accountId) {
  return call('POST', `/api/employer/folders/${enc(S[folderKey])}/items`, { cookie: S[cookieName], body: { account_id: accountId } });
}

function itemRows(folderKey, accountId) {
  return count(`SELECT COUNT(*) AS n FROM employer_cv_folder_items WHERE folder_id = ${sq(S[folderKey])} AND account_id = ${sq(accountId)}`);
}

before(async () => {
  await prepareRun();
  const h = await call('GET', '/api/health');
  assert.equal(h.status, 200, 'worker health must be 200 before tests');
  S.RA = (await signIn('signin_RA', freshIp())).cookie;
  S.RB = (await signIn('signin_RB', freshIp())).cookie;
  assert.ok(S.RA && S.RB, 'sign-in for recruiters A and B must issue session cookies');
  const fa = await call('POST', '/api/employer/folders', { cookie: S.RA, body: { employer_id: IDS.EMP_A, name: `Synthetic gate folder A ${TAG}` } });
  const fb = await call('POST', '/api/employer/folders', { cookie: S.RB, body: { employer_id: IDS.EMP_B, name: `Synthetic gate folder B ${TAG}` } });
  assert.equal(fa.status, 201, `setup: recruiter A folder create must be 201 (got ${fa.status})`);
  assert.equal(fb.status, 201, `setup: recruiter B folder create must be 201 (got ${fb.status})`);
  S.FA = fa.json.id;
  S.FB = fb.json.id;
});

// Test 1: visible + entitled -> allowed.
test('G1 visible candidate + entitled org: folder add is allowed (201) and stored', async () => {
  const res = await addItem('RA', 'FA', IDS.CA);
  assert.equal(res.status, 201, `visible candidate, entitled org must be added (got ${res.status})`);
  assert.equal(itemRows('FA', IDS.CA), 1, 'the item must be stored once');
});

// Test 2: invisible + entitled -> denied. Covers an explicit 'yes' (hidden) and a never-answered visibility setting.
test('G2 hidden candidate (anonymous = yes) + entitled org: folder add is denied, nothing stored', async () => {
  const res = await addItem('RA', 'FA', IDS.CH);
  assert.ok(REFUSED(res.status), `hidden candidate must be refused (got ${res.status})`);
  assert.equal(itemRows('FA', IDS.CH), 0, 'hidden candidate must not be stored');
});

test('G2b candidate who never answered the visibility setting + entitled org: folder add is denied', async () => {
  const res = await addItem('RA', 'FA', IDS.CN);
  assert.ok(REFUSED(res.status), `a candidate without an explicit "not anonymous" answer must be refused (got ${res.status})`);
  assert.equal(itemRows('FA', IDS.CN), 0, 'candidate without an explicit answer must not be stored');
});

// Test 3: visible + not entitled -> denied.
test('G3 visible candidate + org without CV access: folder add is denied (403), nothing stored', async () => {
  const res = await addItem('RB', 'FB', IDS.CA);
  assert.equal(res.status, 403, `org without CV access must be refused (got ${res.status})`);
  assert.equal(itemRows('FB', IDS.CA), 0, 'no item may be stored for an org without CV access');
});

// Test 4: invisible + not entitled -> denied.
test('G4 hidden candidate + org without CV access: folder add is denied, nothing stored', async () => {
  const res = await addItem('RB', 'FB', IDS.CH);
  assert.ok(REFUSED(res.status), `hidden candidate and no CV access must be refused (got ${res.status})`);
  assert.equal(itemRows('FB', IDS.CH), 0, 'hidden candidate must not be stored');
});

// Test 5: applicant-submitted CV reachable only through its application.
test('G5 application CV: reachable through its own application only, not through the folder or CV search routes', async () => {
  const own = await call('GET', `/api/employer/applications/${enc(IDS.APP_A)}/files/0`, { cookie: S.RA });
  assert.equal(own.status, 200, `control: recruiter A must download the application CV for own job (got ${own.status})`);
  assert.ok(own.text.includes(APP_CV.A), 'control: application CV bytes must be returned through the application route');

  const other = await call('GET', `/api/employer/applications/${enc(IDS.APP_B)}/files/0`, { cookie: S.RA });
  assert.ok(DENIED(other.status), `org A must not download org B's application CV (got ${other.status})`);
  assert.ok(!other.text.includes(APP_CV.B), 'org B application CV bytes must not be returned to org A');

  // Folder route: adding a visible, entitled candidate stores an id only and does not expose any CV or application file.
  const add = await addItem('RA', 'FA', IDS.CA);
  assert.ok(add.status === 201 || add.status === 200, `control: visible candidate add must succeed (got ${add.status})`);
  const detail = await call('GET', `/api/employer/folders/${enc(S.FA)}`, { cookie: S.RA });
  assert.equal(detail.status, 200, `control: folder detail must be 200 (got ${detail.status})`);
  for (const term of [APP_CV.A, APP_CV.B, 'seed/app-a-cv', 'seed/app-b-cv', CV.CA, 'seed/cv-a-1']) {
    assert.ok(!detail.text.includes(term), `folder detail must not expose CV or file content (${term})`);
  }

  // An application id is not an account: the folder route must refuse it and store nothing.
  const asApp = await addItem('RA', 'FA', IDS.APP_A);
  assert.ok(REFUSED(asApp.status), `an application id must not be accepted as a folder item (got ${asApp.status})`);
  assert.equal(itemRows('FA', IDS.APP_A), 0, 'an application id must not be stored as a folder item');
});

// Test 5b: the shared visibility rule also governs CV search and CV view (the other employer routes that read CVs).
test('G5b CV search and CV view apply the same visibility and entitlement rule', async () => {
  const search = await call('GET', '/api/employer/cvs', { cookie: S.RA });
  assert.equal(search.status, 200, `control: recruiter A CV search must be 200 (got ${search.status})`);
  assert.ok(search.text.includes(IDS.CA), 'control: explicitly visible candidate must be listed');
  assert.ok(!search.text.includes(IDS.CH), 'hidden candidate must not be listed in CV search');
  assert.ok(!search.text.includes(IDS.CN), 'candidate without an explicit answer must not be listed in CV search');

  const viewControl = await call('GET', `/api/employer/cvs/${enc(IDS.CA)}`, { cookie: S.RA });
  assert.equal(viewControl.status, 200, `control: recruiter A CV view of a visible candidate must be 200 (got ${viewControl.status})`);
  assert.ok(viewControl.text.includes(CV.CA), 'control: visible candidate CV bytes must be returned');

  for (const id of [IDS.CH, IDS.CN]) {
    const res = await call('GET', `/api/employer/cvs/${enc(id)}`, { cookie: S.RA });
    assert.ok(DENIED(res.status), `CV view of ${id} must be denied (got ${res.status})`);
    for (const cv of Object.values(CV)) assert.ok(!res.text.includes(cv), 'no CV bytes may be returned for a non-visible candidate');
  }

  const noEnt = await call('GET', `/api/employer/cvs/${enc(IDS.CA)}`, { cookie: S.RB });
  assert.ok(DENIED(noEnt.status), `org without CV access must not view a CV (got ${noEnt.status})`);
  assert.ok(!noEnt.text.includes(CV.CA), 'no CV bytes may be returned to an org without CV access');
});

// Test 6: denied requests create no records.
test('G6 denied folder adds create no rows (items, audit, ledger)', async () => {
  const cases = [['RA', 'FA', IDS.CH], ['RA', 'FA', IDS.CN], ['RB', 'FB', IDS.CA], ['RB', 'FB', IDS.CH]];
  const before = COUNTS();
  for (const [who, folder, acct] of cases) {
    const res = await addItem(who, folder, acct);
    assert.ok(DENIED(res.status), `denied case ${who}/${acct} must be refused (got ${res.status})`);
  }
  const cv = await call('GET', `/api/employer/cvs/${enc(IDS.CH)}`, { cookie: S.RA });
  assert.ok(DENIED(cv.status), `denied CV view must be refused (got ${cv.status})`);
  const after = COUNTS();
  assert.deepEqual(after, before, 'refused requests must not write items, audit rows or entitlement ledger rows');
});

// Test 7: error responses contain no candidate data.
test('G7 error responses carry no CV content, headline, name or other candidate data', async () => {
  const denied = [
    ['folder add, hidden + entitled', await addItem('RA', 'FA', IDS.CH)],
    ['folder add, no answer + entitled', await addItem('RA', 'FA', IDS.CN)],
    ['folder add, visible + not entitled', await addItem('RB', 'FB', IDS.CA)],
    ['folder add, hidden + not entitled', await addItem('RB', 'FB', IDS.CH)],
    ['CV view, hidden', await call('GET', `/api/employer/cvs/${enc(IDS.CH)}`, { cookie: S.RA })],
    ['CV view, no entitlement', await call('GET', `/api/employer/cvs/${enc(IDS.CA)}`, { cookie: S.RB })],
    ['application file, other org', await call('GET', `/api/employer/applications/${enc(IDS.APP_B)}/files/0`, { cookie: S.RA })],
  ];
  for (const [label, res] of denied) {
    assert.ok(DENIED(res.status) || REFUSED(res.status), `${label}: must be refused (got ${res.status})`);
    assertNoLeak(res, label);
  }
});
