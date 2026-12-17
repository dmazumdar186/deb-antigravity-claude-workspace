// Past applicants per job in the employer console, and a member's own application history (operator ruling
// 2026-11-22: zero data loss; customers see no change except the UI). Offline on node:sqlite with the real schema +
// every migration (0009: application_files / application_answers / application_accounts / job_strategies_meta).

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { adminRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const CHM = 'ie:strat:emp-chm';
const MATT = 'ie:strat:emp-matt';
const TS = '2026-11-01T09:00:00Z';
const CV = new TextEncoder().encode('%PDF-1.4 synthetic imported cv\n');

async function world() {
  const w = await makeWorld({ EMPLOYER_POSTING_ENABLED: '1', ACCOUNT_CV_STORE: 'r2' });
  const db = w.db.sqlite;
  const emp = db.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES (?1, 'ie', 'strategies', ?2, ?3, ?4, ?5, ?5)`);
  emp.run(CHM, 'emp-chm', 'CHM Recruit', 'chm recruit', TS);
  emp.run(MATT, 'emp-matt', 'Mattinson Partnership', 'mattinson partnership', TS);
  const acct = db.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES (?1, ?2, 'active', NULL, 'keith@greenjobs.ie', ?3, ?3)`);
  acct.run('jobs@chmrecruit.example', CHM, TS);
  acct.run('posts@mattinson.example', MATT, TS);
  seedJob(w, { id: 'ie:strat:8001', title: 'Senior Wind Engineer' });
  seedJob(w, { id: 'ie:strat:8003', title: 'Ecologist (2012 advert)', status: 'closed' });
  seedJob(w, { id: 'ie:strat:8002', title: 'Solar Lead' });
  db.exec(`UPDATE jobs SET employer_id='${CHM}' WHERE id IN ('ie:strat:8001','ie:strat:8003'); UPDATE jobs SET employer_id='${MATT}' WHERE id='ie:strat:8002';
           UPDATE jobs SET closing_at='2012-04-30T00:00:00Z', posted_at='2012-03-01T00:00:00Z' WHERE id='ie:strat:8003'`);
  db.prepare(`INSERT INTO job_strategies_meta (job_id, site, job_ref, no_applications, imported_at) VALUES ('ie:strat:8003', 'ie', 'REF-8003', 1, ?1)`).run(TS);
  const app = db.prepare(`INSERT INTO applications (id, site, source, source_id, job_id, applicant_name, applicant_email, cover_note, delivery_status, dedupe_key, submitted_at, created_at, updated_at)
    VALUES (?1, 'ie', 'strategies', ?2, ?3, ?4, ?5, ?6, 'imported', ?7, ?8, ?9, ?9)`);
  app.run('ie:strat:A1', 'A1', 'ie:strat:8001', 'Test Applicant', 'one@example.com', 'Dear hiring manager', 'k1', '2026-10-10T00:00:00Z', TS);
  app.run('ie:strat:A2', 'A2', 'ie:strat:8003', 'Old Applicant', 'one@example.com', null, 'k2', '2012-03-15T00:00:00Z', TS);
  app.run('ie:strat:A3', 'A3', 'ie:strat:8002', 'Matt Applicant', 'three@example.com', null, 'k3', '2026-10-11T00:00:00Z', TS);
  const key = 'applications/ie/abc/cv-0123456789abcdef.pdf';
  await w.r2.put(key, CV);
  const sha = createHash('sha256').update(CV).digest('hex');
  db.prepare(`INSERT INTO application_files (application_id, kind, source_path, file_name, store_key, bytes, sha256, content_type, imported_at)
    VALUES ('ie:strat:A1', 'cv', 'files/a1/cv.pdf', 'cv.pdf', ?1, ?2, ?3, 'application/pdf', ?4)`).run(key, CV.length, sha, TS);
  db.prepare(`INSERT INTO application_files (application_id, kind, source_path, file_name, store_key, bytes, sha256, content_type, imported_at)
    VALUES ('ie:strat:A1', 'attachment', 'files/a1/portfolio.pdf', 'portfolio.pdf', NULL, 10, ?1, 'application/pdf', ?2)`).run('0'.repeat(64), TS);
  db.prepare(`INSERT INTO application_answers (application_id, question_key, position, question, answer, imported_at)
    VALUES ('ie:strat:A1', 'Q1', 1, 'Do you hold a full driving licence?', 'Yes', ?1)`).run(TS);
  return { w, sha, key, db };
}

const as = (email, o = {}) => ({ ...o, claims: { email } });
const get = async (w, path, email, o = {}) => w.fetch(await adminRequest('GET', path, as(email, o)));
const jsonOf = async (r) => ({ status: r.status, body: await r.json() });

test('employer: every own job, live AND closed, with its application count (paged)', async () => {
  const { w } = await world();
  const { status, body } = await jsonOf(await get(w, '/api/employer/jobs', 'jobs@chmrecruit.example'));
  assert.equal(status, 200);
  const byId = Object.fromEntries(body.jobs.map((j) => [j.id, j]));
  assert.deepEqual(Object.keys(byId).sort(), ['ie:strat:8001', 'ie:strat:8003']);
  assert.equal(byId['ie:strat:8003'].status, 'closed');
  assert.equal(byId['ie:strat:8001'].applications, 1);
  assert.equal(body.next_offset, null);
  // the closed job stays 410 for the public
  const pub = await w.fetch(new Request('https://greenjobs.ie/ie/jobs/8003/'));
  assert.equal(pub.status, 410);
});

test('employer: applicants per job as today (name, email, date, CV download, answers), closed job included', async () => {
  const { w } = await world();
  const { status, body } = await jsonOf(await get(w, `/api/employer/jobs/${encodeURIComponent('ie:strat:8001')}/applications`, 'jobs@chmrecruit.example'));
  assert.equal(status, 200);
  assert.equal(body.total, 1);
  const a = body.applications[0];
  assert.equal(a.name, 'Test Applicant');
  assert.equal(a.email, 'one@example.com');
  assert.equal(a.date, '2026-10-10T00:00:00Z');
  assert.equal(a.cover_note, 'Dear hiring manager');
  assert.deepEqual(a.answers, [{ question: 'Do you hold a full driving licence?', answer: 'Yes' }]);
  assert.deepEqual(a.files.map((f) => [f.n, f.kind, f.available]), [[0, 'cv', true], [1, 'attachment', false]]);
  assert.ok(!JSON.stringify(body).includes('applications/ie/abc'), 'the store key never leaves the server');
  const old = await jsonOf(await get(w, '/api/employer/jobs/ie:strat:8003/applications', 'jobs@chmrecruit.example'));
  assert.equal(old.status, 200);
  assert.equal(old.body.job.job_ref, 'REF-8003');
  assert.equal(old.body.applications[0].name, 'Old Applicant');
  // download the CV: same bytes
  const dl = await get(w, '/api/employer/applications/ie:strat:A1/files/0', 'jobs@chmrecruit.example');
  assert.equal(dl.status, 200);
  assert.match(dl.headers.get('Content-Disposition'), /attachment; filename="cv.pdf"/);
  assert.deepEqual(new Uint8Array(await dl.arrayBuffer()), CV);
  assert.equal((await get(w, '/api/employer/applications/ie:strat:A1/files/1', 'jobs@chmrecruit.example')).status, 404); // not arrived
  // HTML pages
  const list = await (await get(w, '/employer/applications/', 'jobs@chmrecruit.example')).text();
  assert.match(list, /Senior Wind Engineer/);
  assert.match(list, /Ecologist \(2012 advert\)/);
  assert.match(list, /Closed/);
  const one = await get(w, `/employer/applications/?job=${encodeURIComponent('ie:strat:8001')}`, 'jobs@chmrecruit.example');
  assert.equal(one.status, 200);
  assert.match(one.headers.get('Content-Security-Policy'), /default-src 'self'/);
  const html = await one.text();
  assert.match(html, /Test Applicant/);
  assert.match(html, /Download CV/);
  assert.match(html, /portfolio\.pdf \(file not available\)/);
  assert.match(html, /driving licence/);
  const posting = await (await get(w, '/employer/', 'jobs@chmrecruit.example')).text();
  assert.match(posting, /href="\/employer\/applications\/"/);
});

test('employer: another employer\'s applicants, files and the staff manifest are not reachable', async () => {
  const { w } = await world();
  for (const p of ['/api/employer/jobs/ie:strat:8002/applications', '/api/employer/applications/ie:strat:A3/files/0',
    `/employer/applications/?job=${encodeURIComponent('ie:strat:8002')}`, '/api/employer/jobs/uk:strat:8001/applications',
    '/api/employer/jobs/%27%3Bdrop/applications', '/api/employer/application-files/manifest']) {
    assert.equal((await get(w, p, 'jobs@chmrecruit.example')).status, 404, p);
  }
  const matt = await jsonOf(await get(w, '/api/employer/jobs/ie:strat:8001/applications', 'posts@mattinson.example'));
  assert.equal(matt.status, 404);
  // no identity at all: 401 before any lookup
  const anon = await w.fetch(new Request('https://greenjobs.ie/api/employer/jobs/ie:strat:8001/applications'));
  assert.equal(anon.status, 401);
});

test('staff: application-files manifest hashes the STORED object (reconcile_jobs --store-manifest)', async () => {
  const { w, sha, key } = await world();
  const { status, body } = await jsonOf(await get(w, '/api/employer/application-files/manifest', 'keith@greenjobs.ie'));
  assert.equal(status, 200);
  const f = body.files.find((x) => x.store_key === key);
  assert.deepEqual([f.present, f.sha256, f.bytes, f.d1_sha256], [true, sha, CV.length, sha]);
  const missing = body.files.find((x) => x.store_key === null);
  assert.equal(missing.present, false);
  assert.equal(body.next, null);
  await w.r2.put(key, new TextEncoder().encode('tampered'));
  const again = (await jsonOf(await get(w, '/api/employer/application-files/manifest', 'keith@greenjobs.ie'))).body;
  assert.notEqual(again.files.find((x) => x.store_key === key).sha256, sha);
});

test('candidate: own application history (imported by email link or account link), read only', async () => {
  const { w } = await world();
  const { candidateApplications } = await workerModule('routes/applications.js');
  const db = w.db.sqlite;
  db.prepare(`INSERT INTO accounts (id, email_norm, status, created_at, updated_at) VALUES ('acct:one', 'one@example.com', 'active', ?1, ?1)`).run(TS);
  db.prepare(`INSERT INTO accounts (id, email_norm, status, created_at, updated_at) VALUES ('acct:three', 'renamed@example.com', 'active', ?1, ?1)`).run(TS);
  db.prepare(`INSERT INTO application_accounts (application_id, account_id, linked_by, linked_at) VALUES ('ie:strat:A3', 'acct:three', 'candidate_id', ?1)`).run(TS);
  const cookie = 'c'.repeat(32);
  const hash = createHash('sha256').update(cookie).digest('hex');
  db.prepare(`INSERT INTO account_sessions (session_hash, account_id, site, created_at, expires_at, last_seen_at) VALUES (?1, 'acct:one', 'ie', ?2, '2027-01-01T00:00:00Z', ?2)`).run(hash, TS);
  const cookie3 = 'd'.repeat(32);
  db.prepare(`INSERT INTO account_sessions (session_hash, account_id, site, created_at, expires_at, last_seen_at) VALUES (?1, 'acct:three', 'ie', ?2, '2027-01-01T00:00:00Z', ?2)`)
    .run(createHash('sha256').update(cookie3).digest('hex'), TS);
  const call = (ck, accept = 'application/json') => {
    const url = new URL('https://greenjobs.ie/ie/account/applications');
    const request = new Request(url, { headers: { Accept: accept, ...(ck ? { Cookie: `__Host-gj_acct=${ck}` } : {}) } });
    return candidateApplications({ env: w.env, site: 'ie', request, url, now: new Date(w.clock.now) });
  };
  const r = await jsonOf(await call(cookie));
  assert.equal(r.status, 200);
  assert.deepEqual(r.body.applications.map((a) => [a.title, a.live]), [['Senior Wind Engineer', true], ['Ecologist (2012 advert)', false]]);
  const r3 = await jsonOf(await call(cookie3));
  assert.deepEqual(r3.body.applications.map((a) => a.id), ['ie:strat:A3']); // linked at import, though the email changed
  const html = await (await call(cookie, 'text/html')).text();
  assert.match(html, /Your applications/);
  assert.match(html, /Ecologist \(2012 advert\)<\/[^>]*>|Ecologist \(2012 advert\) <span class="note">\(closed\)/);
  assert.equal((await call(null)).status, 401);
  assert.equal((await call(null, 'text/html')).status, 303);
});

test('employer: an application with no files shows a plain "No CV" label; one with a file keeps its CV link (J2-APPS-002)', async () => {
  const { w } = await world();
  const page = async (job) => {
    const r = await get(w, `/employer/applications/?job=${encodeURIComponent(job)}`, 'jobs@chmrecruit.example');
    assert.equal(r.status, 200);
    return r.text();
  };
  const none = await page('ie:strat:8003');
  assert.match(none, /Old Applicant/);
  assert.match(none, /<td>No CV<\/td>/);
  assert.doesNotMatch(none, /Download CV/);
  const withFile = await page('ie:strat:8001');
  assert.match(withFile, new RegExp(`<a href="/api/employer/applications/${encodeURIComponent('ie:strat:A1')}/files/0">Download CV</a>`));
  assert.doesNotMatch(withFile, /No CV/);
  // cover letter only: the letter stays downloadable and the cell still says there is no CV
  const { w: w2, db } = await world();
  db.prepare(`INSERT INTO application_files (application_id, kind, source_path, file_name, store_key, bytes, sha256, content_type, imported_at)
    VALUES ('ie:strat:A2', 'cover', 'files/a2/cover.pdf', 'cover.pdf', NULL, 10, ?1, 'application/pdf', ?2)`).run('1'.repeat(64), TS);
  const r = await get(w2, `/employer/applications/?job=${encodeURIComponent('ie:strat:8003')}`, 'jobs@chmrecruit.example');
  const coverOnly = await r.text();
  assert.match(coverOnly, /<td>No CV<br>/);
  assert.match(coverOnly, /cover/i);
  assert.doesNotMatch(coverOnly, /Download CV/);
});
