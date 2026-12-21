// Job credits only consume on a successful publish (operator DECISION 1, 2026-12-11).
// A draft or a preview never consumes a credit; a credit is consumed once, in the same D1 batch that makes the job live.
// Publishing with no credit left is refused with no state change; a duplicate or retried publish never charges again;
// a failed publication leaves the balance unchanged; editing an already-published job and re-publishing it charge nothing.
// Offline on node:sqlite with schema.sql + every migration (helpers.mjs). Synthetic employer and jobs only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, validJobBody } from './helpers.mjs';

const EMAIL = 'credits.employer@example.test';
const EMP = 'ie:strat:credit-emp';
const TS = '2026-11-01T09:00:00Z';
const JOBS = '/api/employer/jobs';
const uuid = () => crypto.randomUUID();

async function world(credits) {
  const w = await makeWorld({ EMPLOYER_POSTING_ENABLED: '1' });
  const s = w.db.sqlite;
  s.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES (?1, 'ie', 'strategies', ?2, ?3, ?4, ?5, ?5)`)
    .run(EMP, 'credit-emp', 'Credit Test Wind Ltd', 'credit test wind', TS);
  s.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES (?1, ?2, 'active', NULL, 'import', ?3, ?3)`)
    .run(EMAIL, EMP, TS);
  s.prepare(`INSERT INTO employer_entitlements (employer_id, site, job_credits, source, created_at, updated_at) VALUES (?1, 'ie', ?2, 'console', ?3, ?3)`)
    .run(EMP, credits, TS);
  return w;
}

const send = async (w, method, path, body, idem = uuid()) => w.fetch(await adminRequest(method, path, { claims: { email: EMAIL }, body, idem }));
const credits = (w) => w.db.q('SELECT job_credits FROM employer_entitlements WHERE employer_id = ?1', EMP)[0].job_credits;
const ledger = (w, ref) => w.db.q("SELECT delta FROM employer_entitlement_ledger WHERE employer_id = ?1 AND kind = 'job_credit' AND ref = ?2", EMP, ref);
const ledgerCount = (w) => w.db.q("SELECT COUNT(*) AS n FROM employer_entitlement_ledger WHERE employer_id = ?1 AND kind = 'job_credit'", EMP)[0].n;
const jobRow = (w, id) => w.db.q('SELECT status, posted_at, version FROM jobs WHERE id = ?1', id)[0];
const draftBody = (over = {}) => validJobBody({ title: 'Credit Test Draft Role', status: 'draft', closing: '2026-12-31', ...over });
const liveBody = (over = {}) => validJobBody({ title: 'Credit Test Live Role', status: 'live', closing: '2026-12-31', ...over });

/** Creates a draft with a fresh key and returns its id (asserts 201). */
async function createDraft(w, over = {}) {
  const r = await send(w, 'POST', JOBS, draftBody(over));
  assert.equal(r.status, 201, 'the draft is created, status ' + r.status + ' ' + (await r.clone().text()));
  return (await r.json()).id;
}

// ---------- the known defect: a draft consumes a credit ----------

test('regression: creating a draft consumes no job credit (the known defect)', async () => {
  const w = await world(1);
  const r = await send(w, 'POST', JOBS, draftBody());
  assert.equal(r.status, 201, 'the draft is accepted, status ' + r.status);
  const id = (await r.json()).id;
  assert.equal(credits(w), 1, 'the balance is unchanged by a draft');
  assert.equal(ledgerCount(w), 0, 'a draft writes no job_credit ledger row');
  assert.equal(jobRow(w, id).status, 'draft');
});

// ---------- scenario 1: creating a draft ----------

test('creating a draft with no credits left is allowed (a draft is not a spend)', async () => {
  const w = await world(0);
  const r = await send(w, 'POST', JOBS, draftBody());
  assert.equal(r.status, 201, 'a draft is accepted with 0 credits, status ' + r.status + ' ' + (await r.clone().text()));
  assert.equal(credits(w), 0);
  assert.equal(ledgerCount(w), 0);
});

// ---------- scenario 2: editing a draft ----------

test('editing a draft changes the title and never touches credits', async () => {
  const w = await world(1);
  const id = await createDraft(w);
  assert.equal(credits(w), 1, 'the balance is still 1 after the draft');
  const r = await send(w, 'PUT', `${JOBS}/${encodeURIComponent(id)}`, { version: 1, title: 'Credit Test Draft Role Edited' });
  assert.equal(r.status, 200, 'the draft edit is accepted, status ' + r.status + ' ' + (await r.clone().text()));
  assert.equal(jobRow(w, id).status, 'draft', 'the job stays a draft');
  assert.equal(credits(w), 1, 'editing a draft charges nothing');
  assert.equal(ledgerCount(w), 0);
});

// ---------- scenario 3: previewing a draft ----------
// No employer preview route exists (employer.js has GET list and GET credits only). The read an employer uses to see a
// draft is the console list, so that is what is checked: reading the draft never touches credits.

test('previewing a draft (reading it in the employer console) never touches credits', async () => {
  const w = await world(1);
  const id = await createDraft(w);
  assert.equal(credits(w), 1, 'the balance is still 1 after the draft');
  const r = await w.fetch(await adminRequest('GET', JOBS, { claims: { email: EMAIL } }));
  assert.equal(r.status, 200, 'the console list answers, status ' + r.status);
  const listed = await r.json();
  const rows = Array.isArray(listed) ? listed : listed.jobs || listed.items || [];
  assert.ok(rows.some((x) => x.id === id), 'the draft is listed for the employer');
  assert.equal(credits(w), 1, 'reading the draft charges nothing');
  assert.equal(ledgerCount(w), 0);
});

// ---------- scenario 4: publishing a draft ----------

test('publishing a draft consumes exactly one credit, in the publish, with one ledger row for the job', async () => {
  const w = await world(1);
  const id = await createDraft(w);
  assert.equal(credits(w), 1, 'the draft left the balance at 1');
  const r = await send(w, 'PUT', `${JOBS}/${encodeURIComponent(id)}`, { version: 1, status: 'live' });
  assert.equal(r.status, 200, 'the publish is accepted, status ' + r.status + ' ' + (await r.clone().text()));
  assert.equal(jobRow(w, id).status, 'live', 'the job is live');
  assert.ok(jobRow(w, id).posted_at, 'a live job has posted_at');
  assert.equal(credits(w), 0, 'the publish consumed the credit');
  assert.deepEqual(ledger(w, id), [{ delta: -1 }], 'one -1 ledger row for this job');
});

// ---------- scenario 5: publishing without sufficient credits ----------

test('publishing a draft with no credits left is refused (409) with no state change and no charge', async () => {
  const w = await world(0);
  const id = await createDraft(w);
  const before = jobRow(w, id);
  const r = await send(w, 'PUT', `${JOBS}/${encodeURIComponent(id)}`, { version: 1, status: 'live' });
  assert.equal(r.status, 409, 'the publish is refused, status ' + r.status + ' ' + (await r.clone().text()));
  assert.equal((await r.json()).error, 'no_job_credits');
  assert.deepEqual(jobRow(w, id), before, 'the job is unchanged (still a draft, same version, no posted_at)');
  assert.equal(credits(w), 0, 'the balance stays at 0');
  assert.equal(ledgerCount(w), 0, 'no ledger row');
});

test('creating a live job with no credits left is refused (409) and writes no row', async () => {
  const w = await world(0);
  const r = await send(w, 'POST', JOBS, liveBody());
  assert.equal(r.status, 409);
  assert.equal((await r.json()).error, 'no_job_credits');
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM jobs WHERE title = ?1', 'Credit Test Live Role')[0].n, 0);
  assert.equal(ledgerCount(w), 0);
});

// ---------- scenario 6: duplicate publish requests ----------

test('duplicate publish requests charge once: a replayed key and a second publish of a live job cost nothing more', async () => {
  const w = await world(2);
  const id = await createDraft(w);
  assert.equal(credits(w), 2, 'the draft left the balance at 2 (no charge yet)');
  const key = uuid();
  const first = await send(w, 'PUT', `${JOBS}/${encodeURIComponent(id)}`, { version: 1, status: 'live' }, key);
  assert.equal(first.status, 200, 'the first publish is accepted, status ' + first.status);
  assert.equal(credits(w), 1, 'the first publish charged one credit (2 to 1)');
  const replay = await send(w, 'PUT', `${JOBS}/${encodeURIComponent(id)}`, { version: 1, status: 'live' }, key);
  assert.equal(replay.status, 200, 'the replayed publish is answered 200');
  assert.equal((await replay.json()).replayed, true, 'the replay says it is a replay');
  const again = await send(w, 'PUT', `${JOBS}/${encodeURIComponent(id)}`, { version: 2, status: 'live' });
  assert.equal(again.status, 200, 'a second publish of the now-live job is accepted, status ' + again.status);
  assert.equal(credits(w), 1, 'duplicate publishes charge nothing more');
  assert.deepEqual(ledger(w, id), [{ delta: -1 }], 'still exactly one ledger row for the job');
});

// ---------- scenario 7: failed publication ----------

test('a publish that fails validation leaves the credit and the draft unchanged', async () => {
  const w = await world(1);
  const id = await createDraft(w);
  const r = await send(w, 'PUT', `${JOBS}/${encodeURIComponent(id)}`, { version: 1, status: 'live', closing: 'not-a-date' });
  assert.equal(r.status, 400, 'the invalid publish is refused, status ' + r.status);
  assert.equal(jobRow(w, id).status, 'draft', 'the job is still a draft');
  assert.equal(credits(w), 1, 'the credit is still there');
  assert.equal(ledgerCount(w), 0);
});

test('a publish whose write fails midway leaves the credit, the ledger and the draft unchanged', async () => {
  const w = await world(1);
  const id = await createDraft(w);
  const realBatch = w.db.batch.bind(w.db);
  let fail = true;
  w.db.batch = async (stmts) => {
    if (fail) { fail = false; throw new Error('injected: D1 batch failure'); }
    return realBatch(stmts);
  };
  let status;
  try {
    status = (await send(w, 'PUT', `${JOBS}/${encodeURIComponent(id)}`, { version: 1, status: 'live' })).status;
  } catch {
    status = 'threw';
  }
  assert.ok(status === 'threw' || status >= 500, 'the failed publish is an error, status ' + status);
  assert.equal(jobRow(w, id).status, 'draft', 'the job is still a draft');
  assert.equal(credits(w), 1, 'the credit is not lost');
  assert.equal(ledgerCount(w), 0, 'no ledger row survives the failure');
  // The retry with a fresh key now succeeds and charges exactly once.
  const retry = await send(w, 'PUT', `${JOBS}/${encodeURIComponent(id)}`, { version: 1, status: 'live' });
  assert.equal(retry.status, 200, 'the retry is accepted, status ' + retry.status);
  assert.equal(credits(w), 0, 'the retry charges exactly once');
  assert.deepEqual(ledger(w, id), [{ delta: -1 }]);
});

// ---------- scenario 8: re-publishing an already published job ----------

test('re-publishing an already published job (close, then reopen) and editing it charge nothing', async () => {
  const w = await world(2);
  const id = await createDraft(w);
  assert.equal(credits(w), 2, 'the draft left the balance at 2 (no charge yet)');
  const pub = await send(w, 'PUT', `${JOBS}/${encodeURIComponent(id)}`, { version: 1, status: 'live' });
  assert.equal(pub.status, 200, 'the publish is accepted, status ' + pub.status);
  assert.equal(credits(w), 1, 'the publish charged one credit');
  const edit = await send(w, 'PUT', `${JOBS}/${encodeURIComponent(id)}`, { version: 2, title: 'Credit Test Live Role Edited' });
  assert.equal(edit.status, 200, 'an edit of a live job is accepted, status ' + edit.status);
  const close = await send(w, 'POST', `${JOBS}/${encodeURIComponent(id)}/close`, {});
  assert.equal(close.status, 200, 'the close is accepted, status ' + close.status);
  const reopen = await send(w, 'PUT', `${JOBS}/${encodeURIComponent(id)}`, { version: 4, status: 'live' });
  assert.equal(reopen.status, 200, 'the reopen is accepted, status ' + reopen.status + ' ' + (await reopen.clone().text()));
  assert.equal(jobRow(w, id).status, 'live');
  assert.equal(credits(w), 1, 're-publishing an already published job charges nothing');
  assert.deepEqual(ledger(w, id), [{ delta: -1 }], 'still one ledger row for the job');
});

// ---------- guard: a same-key create-and-publish charges once (already true; kept so it stays true) ----------

test('a replayed create-and-publish (same Idempotency-Key) charges once', async () => {
  const w = await world(2);
  const key = uuid();
  const first = await send(w, 'POST', JOBS, liveBody(), key);
  assert.equal(first.status, 201, 'the live job is created, status ' + first.status);
  const id = (await first.json()).id;
  const replay = await send(w, 'POST', JOBS, liveBody(), key);
  assert.equal(replay.status, 200);
  assert.equal((await replay.json()).id, id);
  assert.equal(credits(w), 1, 'one credit for the job, not two');
  assert.deepEqual(ledger(w, id), [{ delta: -1 }]);
});
