// P2-17 / P2-18 (security fix c5c2cdb on main, ported to the maintenance release): a recruiter may add a candidate to
// a sourcing folder only when (a) this board's CV search would list the candidate and (b) the employer organisation
// has an active CV-access entitlement (staff bypass as in cvAccessFor).
// CV search, CV view and folder add share one visibility rule (entitlements.js cvVisible / candidateCvVisible), and
// that rule is the one production runs (baseline 78e6043): hidden only on a stored "anonymous = yes" reading or an
// "active = no" reading. A legacy profile with no, an empty or an unrecognised answer stays listed, as before.
// GJ-ADR-R19: folder add additionally needs an explicit "not anonymous" answer (cvVisibilityExplicit on top of
// cvVisible), and a folder read shows a stored candidate only while CV search would show them to that organisation.
// Offline port of main's G1-G7 scenarios (tests/greenjobs_redesign/security/security_folder_cv_gate.test.mjs) on
// node:sqlite (helpers.mjs), plus both editions, tenant boundaries and every stored visibility value.
// Synthetic data only: example.invalid addresses, fixture CV bytes.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, workerModule } from './helpers.mjs';

const TS = '2026-11-01T09:00:00Z';
const EMP = { A: 'ie:strat:emp-gate-a', B: 'ie:strat:emp-gate-b', U: 'uk:strat:emp-gate-u' };
const REC = { A: 'recruiter-a@example.invalid', B: 'recruiter-b@example.invalid', U: 'recruiter-u@example.invalid' };
const STAFF = 'keith@greenjobs.ie';
const HOST = { ie: 'greenjobs.ie', uk: 'greenjobs.co.uk' };
const acct = (n) => 'acct:' + n.toString(16).padStart(24, '0');
const cvBytes = (id) => `SYNTHETIC CV ${id} - test fixture, not a real document.`;

// Candidates: [key, site, stored 'anonymous' value (undefined = no row), stored 'active' value (undefined = no row)]
const CANDS = [
  ['CA', 'ie', '0', undefined], // explicit "not anonymous": visible
  ['CH', 'ie', '1', undefined], // explicit "anonymous": hidden
  ['CN', 'ie', undefined, undefined], // never answered (no row, legacy profile): listed, as in production
  ['CI', 'ie', '0', '0'], // visible answer but marked inactive: hidden
  ['CU', 'uk', '0', undefined], // UK edition, visible on the UK board only
  ['UH', 'uk', '1', undefined], // UK edition, explicit "anonymous": hidden
  ['UN', 'uk', undefined, undefined], // UK edition, never answered (legacy profile): listed, as in production
];
// Every stored form of the bool that the import (accounts_import.py profile_values keeps the raw export cell) or the
// account form (profile.js: '', '0', '1') can leave, with the visibility production gives it (baseline 78e6043).
const LEGACY = [
  ['', true], ['   ', true],
  ['1', false], ['-1', false], ['true', false], ['True', false], ['TRUE', false], ['yes', false], ['Yes', false],
  ['YES', false], ['y', false], ['Y', false], ['t', false], ['on', false], ['ON', false], [' 1 ', false],
  ['0', true], ['false', true], ['False', true], ['FALSE', true], ['no', true], ['No', true], ['n', true],
  ['f', true], ['off', true], [' 0 ', true],
  ['maybe', true], ['2', true], ['null', true], ['NULL', true], ['hidden', true],
];
// The production rule, copied verbatim from entitlements.js + profile.js at the production baseline 78e6043. It is the
// oracle for the table test below: the shipped cvVisible must return the same answer for every input.
const PROD_TRUE = new Set(['1', '-1', 'true', 'yes', 'y', 't', 'on']);
const prodTruthy = (v) => PROD_TRUE.has(String(v ?? '').trim().toLowerCase());
function prodCvVisible(r) {
  const anon = r.anon === null || r.anon === undefined ? '' : String(r.anon).trim();
  const active = r.active === null || r.active === undefined ? '' : String(r.active).trim();
  if (anon !== '' && prodTruthy(anon)) return false;
  if (active !== '' && !prodTruthy(active)) return false;
  return true;
}
const LEGACY_ID = (i) => acct(0x100 + i);
const ID = Object.fromEntries(CANDS.map(([k], i) => [k, acct(i + 1)]));

async function world(env = {}) {
  const w = await makeWorld({ ACCOUNT_CV_STORE: 'r2', EMPLOYER_POSTING_ENABLED: '1', ...env });
  const db = w.db.sqlite;
  const emp = db.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES (?1, ?2, 'strategies', ?3, ?4, ?5, ?6, ?6)`);
  emp.run(EMP.A, 'ie', 'emp-gate-a', 'Synthetic Org A', 'synthetic org a', TS);
  emp.run(EMP.B, 'ie', 'emp-gate-b', 'Synthetic Org B', 'synthetic org b', TS);
  emp.run(EMP.U, 'uk', 'emp-gate-u', 'Synthetic Org U', 'synthetic org u', TS);
  const login = db.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES (?1, ?2, 'active', NULL, 'import', ?3, ?3)`);
  for (const k of ['A', 'B', 'U']) login.run(REC[k], EMP[k], TS);
  // A and U hold an active CV-access entitlement; B has a row with cv_access = 0 (no CV access).
  const ent = db.prepare(`INSERT INTO employer_entitlements (employer_id, site, featured_allowance, premium_allowance, job_credits, cv_access, cv_expiry, cv_credits, ad_access, ad_expiry, feature_score, pending, source, version, created_at, updated_at)
    VALUES (?1, ?2, 0, 0, 5, ?3, '2099-12-31', 50, 0, NULL, 0, 0, 'import', 1, ?4, ?4)`);
  ent.run(EMP.A, 'ie', 1, TS);
  ent.run(EMP.B, 'ie', 0, TS);
  ent.run(EMP.U, 'uk', 1, TS);
  const all = [...CANDS.map(([k, site, anon, active]) => [ID[k], k, site, anon, active]),
    ...LEGACY.map(([v], i) => [LEGACY_ID(i), `L${i}`, 'ie', v, undefined])];
  const a = db.prepare(`INSERT INTO accounts (id, email_norm, status, first_name, last_name, headline, location, origin, created_at, updated_at) VALUES (?1, ?2, 'active', 'Synthetic', ?3, ?4, 'Nowhere', 'import', ?5, ?5)`);
  const cv = db.prepare(`INSERT INTO account_cvs (account_id, version, store_key, sha256, bytes, ext, content_type, origin, status, uploaded_at, updated_at) VALUES (?1, 1, ?2, ?3, ?4, 'pdf', 'application/pdf', 'import', 'current', ?5, ?5)`);
  const src = db.prepare(`INSERT INTO account_sources (site, kind, source_id, account_id, imported_at) VALUES (?1, 'candidate', ?2, ?3, ?4)`);
  const pf = db.prepare(`INSERT INTO account_profile_fields (account_id, site, field, value, origin, updated_at) VALUES (?1, ?2, ?3, ?4, 'import', ?5)`);
  for (const [id, k, site, anon, active] of all) {
    a.run(id, `candidate-${k.toLowerCase()}@example.invalid`, `Candidate${k}`, `Synthetic headline ${k}`, TS);
    const key = `seed/cv-${k.toLowerCase()}-1`;
    cv.run(id, key, 'e'.repeat(64), cvBytes(k).length, TS);
    await w.r2.put(key, new TextEncoder().encode(cvBytes(k)), { httpMetadata: { contentType: 'application/pdf' } });
    src.run(site, `seed-cand-${k.toLowerCase()}`, id, TS);
    if (anon !== undefined) pf.run(id, site, 'anonymous', anon, TS);
    if (active !== undefined) pf.run(id, site, 'active', active, TS);
  }
  // a deleted account (never addable)
  a.run(acct(0x99), 'deleted-x@example.invalid', 'Deleted', 'Synthetic headline D', TS);
  db.exec(`UPDATE accounts SET status = 'deleted' WHERE id = '${acct(0x99)}'`);
  return w;
}

const req = (w, method, path, email, o = {}) => adminRequest(method, path, { ...o, claims: { email } }).then((r) => w.fetch(r));
async function folder(w, who, site, employerId) {
  const r = await req(w, 'POST', '/api/employer/folders', who, { host: HOST[site], body: { name: `Synthetic gate folder ${crypto.randomUUID().slice(0, 8)}`, employer_id: employerId } });
  assert.equal(r.status, 201, `setup: folder create must be 201 (got ${r.status})`);
  return (await r.json()).id;
}
const add = (w, who, site, fid, accountId) => req(w, 'POST', `/api/employer/folders/${encodeURIComponent(fid)}/items`, who, { host: HOST[site], body: { account_id: accountId } });
const rows = (w, fid, accountId) => w.db.q('SELECT COUNT(*) AS n FROM employer_cv_folder_items WHERE folder_id = ?1 AND account_id = ?2', fid, accountId)[0].n;
const counts = (w) => ({
  items: w.db.q('SELECT COUNT(*) AS n FROM employer_cv_folder_items')[0].n,
  audit: w.db.q('SELECT COUNT(*) AS n FROM audit_log')[0].n,
  ledger: w.db.q('SELECT COUNT(*) AS n FROM employer_entitlement_ledger')[0].n,
});
const search = async (w, who, site, q = '') => req(w, 'GET', `/api/employer/cvs${q}`, who, { host: HOST[site] });
const view = (w, who, site, id, q = '') => req(w, 'GET', `/api/employer/cvs/${encodeURIComponent(id)}${q}`, who, { host: HOST[site] });

test('G1 IE: visible candidate + entitled org can search, view the CV and add to a folder (201, stored once, replay 200)', async () => {
  const w = await world();
  const s = await search(w, REC.A, 'ie');
  assert.equal(s.status, 200);
  const listed = (await s.json()).results.map((x) => x.candidate);
  assert.ok(listed.includes(ID.CA), 'explicitly visible candidate is listed');
  const v = await view(w, REC.A, 'ie', ID.CA);
  assert.equal(v.status, 200);
  assert.equal(new TextDecoder().decode(await v.arrayBuffer()), cvBytes('CA'));
  const fid = await folder(w, REC.A, 'ie');
  const r = await add(w, REC.A, 'ie', fid, ID.CA);
  assert.equal(r.status, 201, await r.clone().text());
  assert.equal(rows(w, fid, ID.CA), 1);
  const again = await add(w, REC.A, 'ie', fid, ID.CA);
  assert.equal(again.status, 200);
  assert.equal((await again.json()).replayed, true);
  assert.equal(rows(w, fid, ID.CA), 1, 'a replay stores nothing new');
});

test('G1 UK: visible UK candidate + entitled UK org can search, view and add on the UK board', async () => {
  const w = await world();
  const listed = (await (await search(w, REC.U, 'uk')).json()).results.map((x) => x.candidate);
  assert.deepEqual(listed.sort(), [ID.CU, ID.UN].sort(), 'the UK board lists only its own candidates, and not the hidden one');
  const v = await view(w, REC.U, 'uk', ID.CU);
  assert.equal(v.status, 200);
  assert.equal(new TextDecoder().decode(await v.arrayBuffer()), cvBytes('CU'));
  const fid = await folder(w, REC.U, 'uk');
  assert.equal((await add(w, REC.U, 'uk', fid, ID.CU)).status, 201);
  assert.equal(rows(w, fid, ID.CU), 1);
  // UK hidden candidate: refused on every route; UK legacy never-answered candidate: served as in production
  assert.equal((await view(w, REC.U, 'uk', ID.UH)).status, 404);
  assert.equal((await add(w, REC.U, 'uk', fid, ID.UH)).status, 404);
  assert.equal(rows(w, fid, ID.UH), 0);
  assert.equal((await view(w, REC.U, 'uk', ID.UN)).status, 200);
  // GJ-ADR-R19: listed and viewable, but not addable to a folder without an explicit visibility answer
  assert.equal((await add(w, REC.U, 'uk', fid, ID.UN)).status, 404);
  assert.equal(rows(w, fid, ID.UN), 0);
});

test('G2: hidden (anonymous = yes) and inactive candidates are refused (404) and not stored', async () => {
  const w = await world();
  const fid = await folder(w, REC.A, 'ie');
  for (const k of ['CH', 'CI']) {
    const r = await add(w, REC.A, 'ie', fid, ID[k]);
    assert.equal(r.status, 404, `${k} must be refused (got ${r.status})`);
    assert.deepEqual(await r.json(), { error: 'not_found' });
    assert.equal(rows(w, fid, ID[k]), 0);
    assert.equal((await view(w, REC.A, 'ie', ID[k])).status, 404, `${k}: CV view refused too`);
  }
  const listed = (await (await search(w, REC.A, 'ie')).json()).results.map((x) => x.candidate);
  for (const k of ['CH', 'CI']) assert.ok(!listed.includes(ID[k]), `${k} not listed in CV search`);
  // missing and deleted accounts get the same generic 404
  for (const id of [acct(0xabc), acct(0x99)]) assert.equal((await add(w, REC.A, 'ie', fid, id)).status, 404);
});

test('legacy profile with no stored visibility answer: listed and viewable as in production, not addable to a folder (R19)', async () => {
  const w = await world();
  const listed = (await (await search(w, REC.A, 'ie')).json()).results.map((x) => x.candidate);
  assert.ok(listed.includes(ID.CN), 'a never-answered legacy profile stays in CV search');
  const v = await view(w, REC.A, 'ie', ID.CN);
  assert.equal(v.status, 200);
  assert.equal(new TextDecoder().decode(await v.arrayBuffer()), cvBytes('CN'));
  const fid = await folder(w, REC.A, 'ie');
  const r = await add(w, REC.A, 'ie', fid, ID.CN);
  assert.equal(r.status, 404, 'folder add needs an explicit visibility answer');
  assert.deepEqual(await r.json(), { error: 'not_found' });
  assert.equal(rows(w, fid, ID.CN), 0);
});

test('G3 / G4: an org without CV access is refused (403 no_cv_access) for visible and hidden candidates; search and view too', async () => {
  const w = await world();
  const fid = await folder(w, REC.B, 'ie');
  for (const k of ['CA', 'CH', 'CN']) {
    const r = await add(w, REC.B, 'ie', fid, ID[k]);
    assert.equal(r.status, 403, `${k}: org without CV access must be refused (got ${r.status})`);
    assert.deepEqual(await r.json(), { error: 'no_cv_access' });
    assert.equal(rows(w, fid, ID[k]), 0);
  }
  assert.equal((await search(w, REC.B, 'ie')).status, 403);
  assert.equal((await view(w, REC.B, 'ie', ID.CA)).status, 403);
  // an expired entitlement is no CV access either
  w.db.sqlite.exec(`UPDATE employer_entitlements SET cv_expiry = '2026-01-01' WHERE employer_id = '${EMP.A}'`);
  const fa = await folder(w, REC.A, 'ie');
  assert.equal((await add(w, REC.A, 'ie', fa, ID.CA)).status, 403, 'expired CV access refused');
  // no entitlement row at all is no CV access
  w.db.sqlite.exec(`DELETE FROM employer_entitlements WHERE employer_id = '${EMP.A}'`);
  assert.equal((await add(w, REC.A, 'ie', fa, ID.CA)).status, 403, 'no entitlement row refused');
  assert.equal(rows(w, fa, ID.CA), 0);
});

test('staff bypass the entitlement exactly as CV search does, but never the visibility rule', async () => {
  const w = await world();
  const fid = await folder(w, STAFF, 'ie', EMP.B); // staff acting for org B (no CV access)
  assert.equal((await add(w, STAFF, 'ie', fid, ID.CA)).status, 201);
  assert.equal((await add(w, STAFF, 'ie', fid, ID.CH)).status, 404);
  assert.equal((await add(w, STAFF, 'ie', fid, ID.CI)).status, 404);
  assert.equal(rows(w, fid, ID.CH) + rows(w, fid, ID.CI), 0);
});

test('tenant boundary: another org\'s folder, the other edition\'s folder and the other country\'s candidate are refused', async () => {
  const w = await world();
  const fa = await folder(w, REC.A, 'ie');
  const fb = await folder(w, REC.B, 'ie');
  const fu = await folder(w, REC.U, 'uk');
  const before = counts(w);
  assert.equal((await add(w, REC.A, 'ie', fb, ID.CA)).status, 403, 'org A cannot add to org B\'s folder');
  assert.equal((await add(w, REC.U, 'uk', fa, ID.CU)).status, 404, 'an IE folder is not reachable on the UK board');
  assert.equal((await add(w, REC.A, 'ie', fu, ID.CA)).status, 404, 'a UK folder is not reachable on the IE board');
  assert.equal((await add(w, REC.A, 'ie', fa, ID.CU)).status, 404, 'a UK-only candidate cannot be added on the IE board');
  assert.equal((await add(w, REC.U, 'uk', fu, ID.CA)).status, 404, 'an IE-only candidate cannot be added on the UK board');
  assert.equal((await view(w, REC.A, 'ie', ID.CU)).status, 404, 'no cross-country CV view');
  assert.equal((await view(w, REC.U, 'uk', ID.CA)).status, 404, 'no cross-country CV view');
  assert.equal((await req(w, 'GET', '/api/employer/cvs', REC.U, { host: HOST.ie })).status, 403, 'a UK recruiter has no IE employer');
  assert.deepEqual(counts(w), before, 'refused cross-tenant requests write no rows');
});

test('every stored visibility value: cvVisible equals the production rule; CV search, CV view and folder add agree with it', async () => {
  const { cvVisible, cvVisibilityExplicit, cvFolderAddAllowed } = await workerModule('accounts/entitlements.js');
  const EXPLICIT_NO = new Set(['0', 'false', 'no', 'n', 'f', 'off']);
  const explicit = (v) => EXPLICIT_NO.has(String(v ?? '').trim().toLowerCase());
  // one request per route per stored value: above the default per-minute request limit, which is not under test here
  const w = await world({ RATE_ADMIN_PER_MIN: '1000' });
  const fid = await folder(w, REC.A, 'ie');
  const listed = new Set((await (await search(w, REC.A, 'ie')).json()).results.map((x) => x.candidate));
  for (const [i, [value, visible]] of LEGACY.entries()) {
    const id = LEGACY_ID(i);
    assert.equal(prodCvVisible({ anon: value, active: null }), visible, `production rule for ${JSON.stringify(value)}`);
    assert.equal(cvVisible({ anon: value, active: null }), visible, `cvVisible(${JSON.stringify(value)})`);
    assert.equal(listed.has(id), visible, `search listing for ${JSON.stringify(value)}`);
    const v = await view(w, REC.A, 'ie', id);
    assert.equal(v.status, visible ? 200 : 404, `CV view for ${JSON.stringify(value)}`);
    const addable = visible && explicit(value);
    assert.equal(cvFolderAddAllowed({ anon: value, active: null }), addable, `cvFolderAddAllowed(${JSON.stringify(value)})`);
    const r = await add(w, REC.A, 'ie', fid, id);
    assert.equal(r.status, addable ? 201 : 404, `folder add for ${JSON.stringify(value)}`);
    assert.equal(rows(w, fid, id), addable ? 1 : 0);
  }
  assert.equal(cvVisible({ anon: undefined, active: undefined }), true, 'no row = listed, as in production');
  assert.equal(cvVisible({ anon: null, active: null }), true, 'NULL = listed, as in production');
  assert.equal(cvVisible({ anon: '0', active: 'false' }), false, 'inactive = hidden');
  assert.equal(cvVisible({ anon: '0', active: '1' }), true);
  // the full anonymous x active grid (stored values, no row, NULL, numbers) against the verbatim production rule
  const grid = [undefined, null, 0, 1, ...LEGACY.map(([v]) => v)];
  for (const anon of grid) for (const active of grid) {
    assert.equal(cvVisible({ anon, active }), prodCvVisible({ anon, active }), `anon=${JSON.stringify(anon)} active=${JSON.stringify(active)}`);
    // the folder-add rule is the base rule plus exactly one condition, never a second visibility algorithm
    assert.equal(cvFolderAddAllowed({ anon, active }), prodCvVisible({ anon, active }) && explicit(anon), `add anon=${JSON.stringify(anon)} active=${JSON.stringify(active)}`);
    assert.equal(cvVisibilityExplicit({ anon, active }), explicit(anon));
  }
});

test('G5: an application id is not an account; the folder detail exposes no CV bytes', async () => {
  const w = await world();
  const fid = await folder(w, REC.A, 'ie');
  const r = await add(w, REC.A, 'ie', fid, 'ie:app:app-a-1');
  assert.equal(r.status, 400);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM employer_cv_folder_items WHERE folder_id = ?1', fid)[0].n, 0);
  assert.equal((await add(w, REC.A, 'ie', fid, ID.CA)).status, 201);
  const d = await req(w, 'GET', `/api/employer/folders/${encodeURIComponent(fid)}`, REC.A, { host: HOST.ie });
  assert.equal(d.status, 200);
  const text = await d.text();
  assert.ok(!text.includes(cvBytes('CA')) && !text.includes('seed/cv-ca-1'), 'no CV content or storage key in the folder detail');
});

test('G6: refused folder adds and CV views write no rows (items, audit, ledger)', async () => {
  const w = await world();
  const fa = await folder(w, REC.A, 'ie');
  const fb = await folder(w, REC.B, 'ie');
  const before = counts(w);
  const cases = [[REC.A, fa, ID.CH], [REC.A, fa, ID.CI], [REC.B, fb, ID.CA], [REC.B, fb, ID.CH], [REC.A, fa, ID.CU]];
  for (const [who, fid, id] of cases) {
    const r = await add(w, who, 'ie', fid, id);
    assert.ok(r.status === 403 || r.status === 404, `refused (got ${r.status})`);
  }
  assert.equal((await view(w, REC.A, 'ie', ID.CH)).status, 404);
  assert.equal((await view(w, REC.B, 'ie', ID.CA)).status, 403);
  assert.deepEqual(counts(w), before, 'refused requests must not write items, audit rows or ledger rows');
  const ent = w.db.q('SELECT cv_credits FROM employer_entitlements WHERE employer_id = ?1', EMP.A)[0].cv_credits;
  assert.equal(ent, 50, 'no CV credit spent on a refused view');
});

test('G7: error responses carry no CV content, name, headline, address or storage key', async () => {
  const w = await world();
  const fa = await folder(w, REC.A, 'ie');
  const fb = await folder(w, REC.B, 'ie');
  const leak = [];
  for (const k of ['CA', 'CH', 'CN', 'CI', 'CU']) leak.push(cvBytes(k), `Candidate${k}`, `Synthetic headline ${k}`, `candidate-${k.toLowerCase()}@`, `seed/cv-${k.toLowerCase()}-1`);
  const denied = [
    await add(w, REC.A, 'ie', fa, ID.CH), await add(w, REC.A, 'ie', fa, ID.CI), await add(w, REC.B, 'ie', fb, ID.CN),
    await add(w, REC.B, 'ie', fb, ID.CH), await add(w, REC.A, 'ie', fb, ID.CA), await add(w, REC.A, 'ie', fa, ID.CU),
    await view(w, REC.A, 'ie', ID.CH), await view(w, REC.B, 'ie', ID.CA),
  ];
  for (const r of denied) {
    assert.ok(r.status >= 400, `refused (got ${r.status})`);
    const t = await r.text();
    for (const term of leak) assert.ok(!t.includes(term), `error body must not contain candidate data (${term.slice(0, 14)}...)`);
  }
});

// ---------- GJ-ADR-R19: folder read respects current privacy and access; more refused-add states ----------
const readFolder = async (w, who, site, fid) => {
  const r = await req(w, 'GET', `/api/employer/folders/${encodeURIComponent(fid)}`, who, { host: HOST[site] });
  return { status: r.status, text: await r.text() };
};
const itemOf = (text, key) => JSON.parse(text).items.find((i) => i.item_key === key);
const setField = (w, id, site, field, value) => {
  w.db.sqlite.prepare('DELETE FROM account_profile_fields WHERE account_id = ?1 AND site = ?2 AND field = ?3').run(id, site, field);
  if (value !== undefined) w.db.sqlite.prepare(`INSERT INTO account_profile_fields (account_id, site, field, value, origin, updated_at) VALUES (?1, ?2, ?3, ?4, 'import', ?5)`).run(id, site, field, value, TS);
};

for (const [site, who, k, empId] of [['ie', REC.A, 'CA', EMP.A], ['uk', REC.U, 'CU', EMP.U]]) {
  test(`R19 ${site.toUpperCase()}: a saved folder entry stops showing the candidate after hide, inactive, CV removal, CV-access expiry or deletion`, async () => {
    const w = await world();
    const fid = await folder(w, who, site);
    assert.equal((await add(w, who, site, fid, ID[k])).status, 201);
    const shownNow = async () => itemOf((await readFolder(w, who, site, fid)).text, ID[k]);
    const base = await shownNow();
    assert.equal(base.available, true);
    assert.equal(base.headline, `Synthetic headline ${k}`);
    const hiddenItem = (it, why) => {
      assert.equal(it.available, false, why);
      assert.equal(it.account_id, null, why);
      assert.equal(it.name, '', why);
      assert.equal(it.headline, '', why);
    };
    const leakFree = async (why) => {
      const t = (await readFolder(w, who, site, fid)).text;
      for (const term of [`Candidate${k}`, `Synthetic headline ${k}`, cvBytes(k), `seed/cv-${k.toLowerCase()}-1`]) assert.ok(!t.includes(term), `${why}: no ${term.slice(0, 14)}`);
    };
    setField(w, ID[k], site, 'anonymous', '1');
    hiddenItem(await shownNow(), 'after hide'); await leakFree('after hide');
    assert.equal((await view(w, who, site, ID[k])).status, 404, 'CV view refused after hide');
    const before = counts(w);
    const replay = await add(w, who, site, fid, ID[k]);
    assert.equal(replay.status, 404, 'a replayed add of a now-hidden candidate is refused, not a 200 replay');
    assert.deepEqual(counts(w), before, 'refused replay writes nothing');
    setField(w, ID[k], site, 'anonymous', '0');
    assert.equal((await shownNow()).available, true, 'visible again after un-hide');
    setField(w, ID[k], site, 'active', '0');
    hiddenItem(await shownNow(), 'inactive');
    setField(w, ID[k], site, 'active', undefined);
    w.db.sqlite.prepare(`UPDATE account_cvs SET status = 'deleted' WHERE account_id = ?1`).run(ID[k]);
    hiddenItem(await shownNow(), 'no current CV');
    assert.equal((await view(w, who, site, ID[k])).status, 404, 'no CV view without a current CV');
    w.db.sqlite.prepare(`UPDATE account_cvs SET status = 'current' WHERE account_id = ?1`).run(ID[k]);
    w.db.sqlite.prepare(`UPDATE employer_entitlements SET cv_expiry = '2026-01-01' WHERE employer_id = ?1`).run(empId);
    hiddenItem(await shownNow(), 'expired CV access'); await leakFree('expired CV access');
    w.db.sqlite.prepare(`UPDATE employer_entitlements SET cv_expiry = '2099-12-31' WHERE employer_id = ?1`).run(empId);
    w.db.sqlite.prepare(`DELETE FROM employer_accounts WHERE email_norm = ?1`).run(who);
    const gone = await readFolder(w, who, site, fid);
    assert.equal(gone.status, 403, 'a recruiter no longer in the organisation cannot read its folder');
    assert.ok(!gone.text.includes(`Synthetic headline ${k}`));
    w.db.sqlite.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES (?1, ?2, 'active', NULL, 'import', ?3, ?3)`).run(who, empId, TS);
    w.db.sqlite.prepare(`UPDATE accounts SET status = 'deleted' WHERE id = ?1`).run(ID[k]);
    hiddenItem(await shownNow(), 'deleted account');
    assert.equal(rows(w, fid, ID[k]), 1, 'the entry itself stays so the recruiter can remove it (no data rewrite)');
  });

  test(`R19 ${site.toUpperCase()}: folder add refuses missing, blank, whitespace and malformed answers and writes nothing`, async () => {
    const w = await world({ RATE_ADMIN_PER_MIN: '1000' });
    const fid = await folder(w, who, site);
    for (const value of [undefined, '', '   ', 'maybe', '2', 'null']) {
      setField(w, ID[k], site, 'anonymous', value);
      const before = counts(w);
      const r = await add(w, who, site, fid, ID[k]);
      assert.equal(r.status, 404, `anonymous=${JSON.stringify(value)}`);
      assert.deepEqual(await r.json(), { error: 'not_found' });
      assert.deepEqual(counts(w), before, `no rows for anonymous=${JSON.stringify(value)}`);
      assert.equal((await view(w, who, site, ID[k])).status, 200, `CV view keeps production semantics for ${JSON.stringify(value)}`);
    }
  });
}
