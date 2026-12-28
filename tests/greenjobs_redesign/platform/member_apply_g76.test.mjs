// G76 (28 Dec 2026): a signed-in candidate's application on the normal form was stored as a guest's (no link to the
// account, saved CV not usable). POST /api/apply reads the candidate session of the SAME board, links the application
// (application_accounts), and takes a saved CV by its version number. Guest apply is unchanged; any problem with the
// session means guest apply, never a refused application.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { applyRequest, makeWorld, PDF_BYTES, seedJob, workerModule } from './helpers.mjs';

const core = await workerModule('accounts/core.js');
const KEY = 'test-account-signing-key-0123456789abcdef';
const JOB = 'ie:strat:1001';
const TS = '2026-11-01T09:00:00Z';
const ME = { id: 'acct:aaa', email: 'member@example.ie' };
const OTHER = { id: 'acct:bbb', email: 'other@example.ie' };
const CV_ERR = 'Your saved CV could not be used. Please attach a CV file (PDF or Word, up to 5 MB).';
const bytesOf = (tag) => new Uint8Array([...PDF_BYTES, ...new TextEncoder().encode(`\n%${tag}`)]);

async function world(env = {}) {
  const w = await makeWorld({ ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, ACCOUNT_CV_STORE: 'r2', CV_STORAGE: 'r2', RATE_APPLY_PER_10MIN: '50',
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ...env });
  seedJob(w, { id: JOB, title: 'Ecologist', apply_email: 'jobs@acme.example' });
  seedJob(w, { id: 'ie:strat:1002', title: 'Wind Analyst', apply_email: 'jobs@acme.example' });
  seedJob(w, { id: 'uk:strat:3001', site: 'uk', title: 'UK Solar Lead', apply_email: 'jobs@acme.example' });
  for (const a of [ME, OTHER]) {
    w.db.sqlite.prepare(`INSERT INTO accounts (id, email_norm, status, first_name, last_name, phone, origin, created_at, updated_at)
      VALUES (?1, ?2, 'active', 'Maeve', 'Member', '+353 1 234 5678', 'signup', ?3, ?3)`).run(a.id, a.email, TS);
  }
  return w;
}
/** A stored CV. site null = edition unknown (stored before migration 0018). */
async function addCv(w, acct, version, { site = 'ie', status = 'current', object = true } = {}) {
  const key = `accounts/${acct.id}/cv/v${version}-test.pdf`;
  const bytes = bytesOf(`${acct.id}v${version}`);
  if (object) await w.env.CVS.put(key, bytes, { httpMetadata: { contentType: 'application/pdf' } });
  w.db.sqlite.prepare(`INSERT INTO account_cvs (account_id, version, store_key, sha256, bytes, ext, content_type, origin, status, uploaded_at, updated_at)
    VALUES (?1, ?2, ?3, ?4, ?5, 'pdf', 'application/pdf', 'upload', ?6, ?7, ?7)`).run(acct.id, version, key, 'a'.repeat(64), bytes.length, status, TS);
  if (site) w.db.sqlite.prepare('INSERT INTO account_cv_sites (account_id, version, site) VALUES (?1, ?2, ?3)').run(acct.id, version, site);
  return { key, bytes };
}
async function session(w, acct = ME, site = 'ie') {
  const { cookie } = await core.createSession(w.env, acct.id, site, w.clock.now);
  const c = cookie.split(';')[0];
  const { sessionHash } = await core.currentSession(new Request('https://greenjobs.ie/', { headers: { Cookie: c } }), w.env, w.clock.now);
  return { cookie: c, csrf: await core.csrfFor(w.env, sessionHash) };
}
/** The form as the browser of a signed-in candidate sends it. */
function submit(w, s, fields = {}, o = {}) {
  const r = applyRequest({ name: 'Maeve Member', email: ME.email, ...(s && s.csrf !== undefined ? { csrf: s.csrf } : {}), ...fields }, { origin: 'https://greenjobs.ie', ...o });
  if (s) r.headers.set('Cookie', s.cookie);
  return w.fetch(r);
}
const apps = (w) => w.db.q('SELECT * FROM applications ORDER BY id');
const links = (w) => w.db.q('SELECT application_id, account_id, linked_by FROM application_accounts');
const sentCv = (w) => Buffer.from(w.mail.calls.find((c) => c.payload.attachments).payload.attachments[0].content, 'base64');

test('guest: stored without a link; a guest who names a saved CV is asked for a file', async () => {
  const w = await world();
  const r = await submit(w, null);
  assert.equal(r.status, 201);
  assert.deepEqual(await r.json(), { ok: true, status: 'received', delivery: 'sent' });
  assert.equal(apps(w)[0].candidate_id, null);
  assert.deepEqual(links(w), []);
  await addCv(w, ME, 1);
  const no = await submit(w, null, { job_id: 'ie:strat:1002', saved_cv: '1' }, { cv: null });
  assert.equal(no.status, 400);
  assert.deepEqual(await no.json(), { error: 'saved_cv_unavailable', message: CV_ERR, fields: ['cv'] });
  assert.equal(apps(w).length, 1);
});

test('guest: no session read, no other account query (the same database statements as before)', async () => {
  const w = await world();
  const seen = [];
  const prepare = w.env.DB.prepare.bind(w.env.DB);
  w.env.DB.prepare = (sql) => { seen.push(sql); return prepare(sql); };
  assert.equal((await submit(w, null)).status, 201);
  assert.deepEqual(seen.filter((q) => /account_sessions|account_cvs|application_accounts/.test(q)), []);
});

test('signed in: linked to the account, listed exactly once on the account page', async () => {
  const w = await world();
  const s = await session(w);
  assert.equal((await submit(w, s)).status, 201);
  const [a] = apps(w);
  assert.equal(a.candidate_id, null, 'candidate_id points at the older candidates table, not at accounts');
  assert.deepEqual(links(w).map((x) => ({ ...x })), [{ application_id: a.id, account_id: ME.id, linked_by: 'email' }]);
  const list = async () => (await (await w.fetch(new Request('https://greenjobs.ie/ie/account/applications', { headers: { Cookie: s.cookie, Accept: 'application/json' } }))).json());
  assert.deepEqual((await list()).applications.map((x) => x.id), [a.id]);
  // the link keeps the application in the list when the account's address changes later
  w.db.sqlite.prepare("UPDATE accounts SET email_norm = 'new@example.ie' WHERE id = ?1").run(ME.id);
  assert.deepEqual((await list()).applications.map((x) => x.id), [a.id]);
});

test('signed in, saved CV: that file goes to the advertiser and the application keeps its own copy', async () => {
  const w = await world();
  const s = await session(w);
  await addCv(w, ME, 1, { status: 'previous' });
  const cv = await addCv(w, ME, 2);
  const r = await submit(w, s, { saved_cv: '2' }, { cv: null });
  assert.equal(r.status, 201, await r.clone().text());
  assert.deepEqual(sentCv(w), Buffer.from(cv.bytes));
  const [a] = apps(w);
  assert.ok(a.cv_key && a.cv_key !== cv.key);
  assert.ok(await w.env.CVS.get(a.cv_key));
  assert.ok(await w.env.CVS.get(cv.key), 'the account keeps its CV');
  assert.equal(links(w).length, 1);
});

test('signed in, saved CV with mail-only storage (production attach mode): sent before the answer, nothing stored', async () => {
  const w = await world({ CV_STORAGE: 'attach' });
  const s = await session(w);
  const cv = await addCv(w, ME, 1, { site: null }); // edition unknown: the account's own CV, accepted
  assert.equal((await submit(w, s, { saved_cv: '1' }, { cv: null })).status, 201);
  assert.deepEqual(sentCv(w), Buffer.from(cv.bytes));
  assert.equal(apps(w)[0].cv_key, null);
});

test('a file in the same form wins over the saved CV', async () => {
  const w = await world();
  const s = await session(w);
  await addCv(w, ME, 1);
  assert.equal((await submit(w, s, { saved_cv: '1' })).status, 201);
  assert.deepEqual(sentCv(w), Buffer.from(PDF_BYTES));
});

test('saved CV refused: someone else\'s, deleted, the other board\'s, missing object, a storage key; the same form with a file is accepted', async () => {
  const w = await world();
  const s = await session(w);
  const theirs = await addCv(w, OTHER, 7);
  await addCv(w, ME, 1, { status: 'deleted' });
  await addCv(w, ME, 2, { site: 'uk', status: 'previous' });
  await addCv(w, ME, 3, { object: false });
  for (const v of ['7', '1', '2', '3', theirs.key, '0', '-1', '3 OR 1=1', '99999999999']) {
    const r = await submit(w, s, { saved_cv: v }, { cv: null });
    assert.equal(r.status, 400, v);
    assert.deepEqual(await r.json(), { error: 'saved_cv_unavailable', message: CV_ERR, fields: ['cv'] }, v);
  }
  assert.equal(apps(w).length, 0);
  assert.equal(w.mail.calls.length, 0);
  assert.equal((await submit(w, s, { saved_cv: '7' })).status, 201);
});

test('session problems mean guest apply: expired, other board, wrong or absent csrf, foreign origin, accounts off, database error', async () => {
  const cases = {
    expired: async (w, s) => { w.db.sqlite.prepare("UPDATE account_sessions SET expires_at = '2026-11-01T00:00:00Z'").run(); return s; },
    'other board': async (w) => session(w, ME, 'uk'),
    'wrong csrf': async (w, s) => ({ ...s, csrf: 'f'.repeat(40) }),
    'no csrf': async (w, s) => ({ cookie: s.cookie }),
    'accounts off': async (w, s) => { w.env.ACCOUNTS_ENABLED = '0'; return s; },
    'session table error': async (w, s) => {
      const prepare = w.env.DB.prepare.bind(w.env.DB);
      w.env.DB.prepare = (sql) => { if (/account_sessions/.test(sql)) throw new Error('D1_ERROR'); return prepare(sql); };
      return s;
    },
  };
  for (const [name, change] of Object.entries(cases)) {
    const w = await world();
    await addCv(w, ME, 1);
    const s = await change(w, await session(w));
    const no = await submit(w, s, { saved_cv: '1' }, { cv: null });
    assert.equal(no.status, 400, name);
    assert.equal((await no.json()).error, 'saved_cv_unavailable', name);
    assert.equal((await submit(w, s)).status, 201, name);
    assert.equal(apps(w).length, 1, name);
    assert.deepEqual(links(w), [], name);
  }
  const w = await world();
  const s = await session(w);
  assert.equal((await submit(w, s, {}, { origin: undefined })).status, 201, 'no Origin and no Referer');
  assert.deepEqual(links(w), []);
});

test('a failed link never loses the application', async () => {
  const w = await world();
  const s = await session(w);
  w.db.sqlite.exec('DROP TABLE application_accounts');
  assert.equal((await submit(w, s)).status, 201);
  assert.equal(apps(w).length, 1);
  assert.equal(apps(w)[0].delivery_status, 'sent');
});

test('another email than the account\'s: accepted as typed, not linked', async () => {
  const w = await world();
  const s = await session(w);
  assert.equal((await submit(w, s, { email: OTHER.email })).status, 201);
  assert.equal(apps(w)[0].applicant_email, OTHER.email);
  assert.deepEqual(links(w), []);
  assert.equal((await submit(w, s, { email: 'MEMBER@example.ie' })).status, 201, 'case does not matter');
  assert.equal(links(w).length, 1);
});

test('double submit: one application, one link, one mail, no CV copy left over', async () => {
  const w = await world();
  const s = await session(w);
  await addCv(w, ME, 1);
  const rs = await Promise.all([submit(w, s, { saved_cv: '1' }, { cv: null }), submit(w, s, { saved_cv: '1' }, { cv: null })]);
  const again = await submit(w, s, { saved_cv: '1' }, { cv: null });
  assert.deepEqual(rs.map((r) => r.status).sort(), [200, 201]);
  assert.equal((await again.json()).status, 'already_received');
  assert.equal(apps(w).length, 1);
  assert.equal(links(w).length, 1);
  assert.equal(w.mail.calls.filter((c) => c.payload.attachments).length, 1);
});

test('one-click apply from the account page links too', async () => {
  const w = await world();
  const s = await session(w);
  await addCv(w, ME, 1);
  const click = (job_id) => w.fetch(new Request('https://greenjobs.ie/ie/account/apply', { method: 'POST', body: JSON.stringify({ csrf: s.csrf, consent: 'yes', job_id }),
    headers: { Cookie: s.cookie, Origin: 'https://greenjobs.ie', Accept: 'application/json', 'Content-Type': 'application/json' } }));
  const r = await click(JOB);
  assert.equal(r.status, 201, await r.clone().text());
  assert.deepEqual(links(w).map((x) => x.account_id), [ME.id]);
});

test('deleting the account removes its links, so a later account with the same address is not an ambiguous match', async () => {
  const w = await world();
  const s = await session(w);
  assert.equal((await submit(w, s)).status, 201);
  const r = await w.fetch(new Request('https://greenjobs.ie/ie/account/delete', { method: 'POST', body: JSON.stringify({ csrf: s.csrf, confirm: 'delete' }),
    headers: { Cookie: s.cookie, Origin: 'https://greenjobs.ie', Accept: 'application/json', 'Content-Type': 'application/json' } }));
  assert.equal(r.status, 200, await r.clone().text());
  assert.equal(apps(w).length, 1, 'the application stays with the employer');
  assert.deepEqual(links(w), []);
});

test('job page HTML is the same for a signed-in candidate and a guest (it is edge cached); details come from the no-store account JSON', async () => {
  const w = await world();
  const s = await session(w);
  await addCv(w, ME, 1);
  const page = async (h) => (await w.fetch(new Request('https://greenjobs.ie/ie/jobs/1001/', { headers: h }))).text();
  const mine = await page({ Cookie: s.cookie });
  assert.ok(mine.includes('data-apply-form'));
  assert.equal(mine, await page({}));
  assert.ok(!mine.includes(ME.email) && !mine.includes(s.csrf));
  const me = await w.fetch(new Request('https://greenjobs.ie/ie/account/', { headers: { Cookie: s.cookie, Accept: 'application/json' } }));
  assert.match(me.headers.get('Cache-Control'), /no-store/);
  const a = await me.json();
  assert.equal(a.session_site, 'ie');
  assert.equal(a.account.email, ME.email);
  assert.equal(a.cvs[0].version, 1);
});

test('mail-only storage and the send fails: no row, no link, the account keeps its CV, the retry is accepted', async () => {
  const w = await world({ CV_STORAGE: 'attach' });
  const s = await session(w);
  const cv = await addCv(w, ME, 1);
  w.mail.ok = false;
  assert.equal((await submit(w, s, { saved_cv: '1' }, { cv: null })).status, 502);
  assert.equal(apps(w).length, 0);
  assert.deepEqual(links(w), []);
  assert.ok(await w.env.CVS.get(cv.key));
  w.mail.ok = true;
  assert.equal((await submit(w, s, { saved_cv: '1' }, { cv: null })).status, 201);
  assert.equal(links(w).length, 1);
});
