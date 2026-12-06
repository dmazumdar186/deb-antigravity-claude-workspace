// CV storage parity (4 Dec P0): on the old site the employer saw each applicant's CV in their account. With
// CV_STORAGE="r2" a new application's CV is stored in CVS (private bucket, key never leaves the server) AND still
// attached to the application mail; the employer's applicants page lists it; only the owning employer (or staff)
// can download it; any other employer gets 404 (never 403). Also pins production/staging config to "r2".

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { adminRequest, applyRequest, makeWorld, PDF_BYTES, REPO, seedJob } from './helpers.mjs';

const TS = '2026-11-01T09:00:00Z';
const as = (email) => ({ claims: { email } });
const get = async (w, path, email) => w.fetch(await adminRequest('GET', path, as(email)));

async function world(env = {}) {
  const w = await makeWorld({ CV_STORAGE: 'r2', EMPLOYER_POSTING_ENABLED: '1', ACCOUNT_CV_STORE: 'r2', DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ...env });
  const mine = seedJob(w, { id: 'ie:strat:7001', title: 'Wind Analyst', apply_email: 'hr@owner.example' });
  const theirs = seedJob(w, { id: 'ie:strat:7002', title: 'Solar Lead', apply_email: 'hr@other.example' });
  const empOf = (id) => w.db.q('SELECT employer_id FROM jobs WHERE id = ?1', id)[0].employer_id;
  const acct = w.db.sqlite.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES (?1, ?2, 'active', NULL, 'keith@greenjobs.ie', ?3, ?3)`);
  acct.run('owner@owner.example', empOf(mine), TS);
  acct.run('rival@other.example', empOf(theirs), TS);
  return w;
}

test('r2: the CV is stored with the application AND attached to the employer mail', async () => {
  const w = await world();
  const r = await w.fetch(applyRequest({ job_id: 'ie:strat:7001' }, { cv: PDF_BYTES }));
  assert.equal(r.status, 201, await r.clone().text());
  const app = w.db.q("SELECT id, cv_key FROM applications WHERE source = 'apply'")[0];
  assert.match(app.cv_key, /^cv\/ie\/\d{4}\/\d{2}\/[0-9a-f-]{36}\.pdf$/);
  assert.deepEqual(w.r2.objects.get(app.cv_key).bytes, PDF_BYTES);
  assert.equal(w.mail.calls.length, 1);
  const m = w.mail.calls[0].payload;
  assert.equal(m.attachments[0].filename, 'cv.pdf');
  assert.equal(Buffer.from(m.attachments[0].content, 'base64').toString(), Buffer.from(PDF_BYTES).toString());
});

test('r2: the owning employer sees and downloads the CV; another employer gets 404 on list and file', async () => {
  const w = await world();
  assert.equal((await w.fetch(applyRequest({ job_id: 'ie:strat:7001' }, { cv: PDF_BYTES }))).status, 201);
  const app = w.db.q("SELECT id, cv_key FROM applications WHERE source = 'apply'")[0];
  const list = await get(w, `/api/employer/jobs/${encodeURIComponent('ie:strat:7001')}/applications`, 'owner@owner.example');
  assert.equal(list.status, 200);
  const body = await list.json();
  assert.deepEqual(body.applications[0].files.map((f) => [f.n, f.kind, f.name, f.available]), [[0, 'cv', 'cv.pdf', true]]);
  assert.ok(!JSON.stringify(body).includes(app.cv_key), 'the store key never leaves the server');
  const html = await (await get(w, `/employer/applications/?job=${encodeURIComponent('ie:strat:7001')}`, 'owner@owner.example')).text();
  assert.match(html, /Download CV/);
  const path = `/api/employer/applications/${encodeURIComponent(app.id)}/files/0`;
  const dl = await get(w, path, 'owner@owner.example');
  assert.equal(dl.status, 200);
  assert.equal(dl.headers.get('Content-Type'), 'application/pdf');
  assert.match(dl.headers.get('Content-Disposition'), /filename="cv\.pdf"/);
  assert.equal(dl.headers.get('Cache-Control'), 'no-store');
  assert.deepEqual(new Uint8Array(await dl.arrayBuffer()), PDF_BYTES);
  // cross-employer refusal: same 404 as an unknown id (no probing)
  const rivalDl = await get(w, path, 'rival@other.example');
  assert.equal(rivalDl.status, 404);
  const rivalList = await get(w, `/api/employer/jobs/${encodeURIComponent('ie:strat:7001')}/applications`, 'rival@other.example');
  assert.equal(rivalList.status, 404);
  assert.equal((await get(w, `/api/employer/applications/${encodeURIComponent('ie:apply:nope')}/files/0`, 'rival@other.example')).status, 404);
  // a stranger with no employer account never reaches the file
  assert.notEqual((await get(w, path, 'nobody@example.org')).status, 200);
  // staff see it
  assert.equal((await get(w, path, 'keith@greenjobs.ie')).status, 200);
});

test('CV required (operator 4 Dec): no CV chosen -> 400 cv_required with a clear message, nothing stored or listed', async () => {
  const w = await world();
  const r = await w.fetch(applyRequest({ job_id: 'ie:strat:7001' }, { cv: null }));
  assert.equal(r.status, 400);
  const b = await r.json();
  assert.equal(b.error, 'cv_required');
  assert.match(b.message, /attach your CV/);
  assert.deepEqual(b.fields, ['cv']);
  assert.equal(w.r2.objects.size, 0);
  assert.equal(w.mail.calls.length, 0);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM applications')[0].n, 0);
});

test('CV required: the on-site form marks the CV input required and no longer says "optional"', () => {
  for (const f of ['execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/pages.js', 'execution/gtm_client_workflows/greenjobs_redesign/build_site.py']) {
    const src = readFileSync(resolve(REPO, f), 'utf8');
    const cv = src.match(/<label for="ap-cv">[^\n]*?<input[^>]*id="ap-cv"[^>]*>/)[0];
    assert.match(cv, /\srequired\s/, f);
    assert.doesNotMatch(cv, /optional/, f);
  }
});

test('r2 without a CVS binding degrades to attach (staging today): mail carries the CV, nothing stored', async () => {
  const w = await world();
  delete w.env.CVS;
  assert.equal((await w.fetch(applyRequest({ job_id: 'ie:strat:7001' }, { cv: PDF_BYTES }))).status, 201);
  assert.equal(w.db.q("SELECT cv_key FROM applications WHERE source = 'apply'")[0].cv_key, null);
  assert.equal(w.mail.calls[0].payload.attachments[0].filename, 'cv.pdf');
});

test('config: every env (production + staging) sets CV_STORAGE = "r2"; production binds CVS to greenjobs-cvs', () => {
  const toml = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml'), 'utf8');
  const vals = [...toml.matchAll(/^CV_STORAGE\s*=\s*"([^"]*)"/gm)].map((m) => m[1]);
  assert.equal(vals.length, 6);
  assert.deepEqual([...new Set(vals)], ['r2']);
  assert.match(toml, /\[\[env\.production\.r2_buckets\]\]\nbinding = "CVS"\nbucket_name = "greenjobs-cvs"/);
});

test('staging shape: ACCOUNT_CV_STORE "d1" + CVS bound -> the apply-form CV is still read from CVS (owner 200, rival 404)', async () => {
  // 4 Dec staging proof: the applicants list said "Download CV" but the download looked in the D1 account store.
  const w = await world({ ACCOUNT_CV_STORE: 'd1' });
  assert.equal((await w.fetch(applyRequest({ job_id: 'ie:strat:7001' }, { cv: PDF_BYTES }))).status, 201);
  const app = w.db.q("SELECT id FROM applications WHERE source = 'apply'")[0];
  const path = `/api/employer/applications/${encodeURIComponent(app.id)}/files/0`;
  const dl = await get(w, path, 'owner@owner.example');
  assert.equal(dl.status, 200);
  assert.deepEqual(new Uint8Array(await dl.arrayBuffer()), PDF_BYTES);
  assert.equal((await get(w, path, 'rival@other.example')).status, 404);
  const body = await (await get(w, `/api/employer/jobs/${encodeURIComponent('ie:strat:7001')}/applications`, 'owner@owner.example')).json();
  assert.ok(!('apply_cv' in body.applications[0].files[0]), 'internal store flag never leaves the server');
});

test('config: staging-gj and staging-gj-uk bind CVS to the private staging bucket greenjobs-cvs-staging', () => {
  const toml = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml'), 'utf8');
  for (const env of ['staging-gj', 'staging-gj-uk']) {
    assert.match(toml, new RegExp(`\\[\\[env\\.${env.replace('-', '\\-').replace('-uk', '\\-uk')}\\.r2_buckets\\]\\][^\\n]*\\nbinding = "CVS"\\nbucket_name = "greenjobs-cvs-staging"`));
  }
  const envs = JSON.parse(readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/deploy/environments.json'), 'utf8')).envs;
  assert.equal(envs['staging-gj'].r2, 'greenjobs-cvs-staging');
  assert.notEqual(envs.production.r2, envs['staging-gj'].r2, 'staging never shares the production CV bucket');
});
