// Gaia feed lifecycle, end to end: the real Python emitter (gaia_emit_driver.py -> gaia_feed_sync.py -> gaia_d1_sync.py)
// builds the batch from synthetic WordPress pages, and the exact JSON it produces is POSTed to the Worker import route
// (node:sqlite in-memory D1, helpers.mjs). Also: staff edits, employer disable, entitlement counts and read paths for
// one auto-closed job. Synthetic data only; the Gaia URL is never contacted (the emitter's fetch is a fake).
// Requirements 1-7 of the 2026-12-11 brief. Clock 2026-11-07T10:00:00Z.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { adminRequest, applyRequest, makeWorld, NOW, workerModule } from './helpers.mjs';
import { employerEntitlementRoute } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/accounts/entitlements.js';

const FUTURE = '2026-12-31T23:59:59Z';
const PAST = '2026-11-01T23:59:59Z';
const DRIVER = fileURLToPath(new URL('./gaia_emit_driver.py', import.meta.url));

// ---- harness (same feed shapes as job_lifecycle.test.mjs) ----

async function feedWorld() {
  const w = await makeWorld({ FEED_IMPORT_ENABLED: '1' });
  const { TAXONOMY } = await workerModule('render/lib.js');
  return { w, TAXONOMY, sectors: TAXONOMY.sectors.map((s) => s.name) };
}

function feedJob(f, n, closing = FUTURE) {
  return {
    source_id: `gaia:${n}`, title: 'Wind Technician', location: 'Cork', description: 'Maintain onshore wind turbines across Munster sites.',
    sectors: [f.sectors[0]], apply_mode: 'email', apply_email: null, status: 'live', closing_at: closing, posted_at: '2026-11-01T09:00:00Z',
    facets: {
      sectors: [f.sectors[0]], regions: [], contract: [], source_sectors: [], workplace: 'unspecified', loc_class: 'ie', level: null,
      job_type: 'Permanent', is_agency: 0, unverified_cur: 0, salary_display: null, search_text: 'wind technician cork',
      sector_confidence: 1, sector_method: 'rule', taxonomy_version: f.TAXONOMY.version,
    },
  };
}

// POST /api/admin/import with a body; the body's own taxonomy and fields win over the defaults.
function postImport(f, body) {
  return f.w.fetch(new Request('https://greenjobs.ie/api/admin/import', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: 'Bearer build-token-for-tests-only', 'CF-Connecting-IP': '198.51.100.9' },
    body: JSON.stringify({ source: 'gaia', site: 'ie', dry_run: false, taxonomy: { version: `frozen-${f.TAXONOMY.version}`, sectors: f.sectors }, ...body }),
  }));
}

async function seedFeed(f, ns, closing = FUTURE) {
  const res = await postImport(f, { jobs: ns.map((n) => feedJob(f, n, closing)), links: [], full_feed: true });
  assert.equal(res.status, 200, await res.clone().text());
}

function row(f, n) {
  return f.w.db.q("SELECT id, status, closing_at, closed_at, version FROM jobs WHERE site = 'ie' AND source_id = ?1", `gaia:${n}`)[0];
}

function statusOf(f, ns) {
  return Object.fromEntries(ns.map((n) => [n, row(f, n)?.status]));
}

// Run the real emitter for one synthetic scenario; returns the Worker payload for site ie (or the refusal).
function runEmitter(mode) {
  const r = spawnSync('python3', ['-I', DRIVER, mode], { encoding: 'utf8', timeout: 120_000 });
  return { status: r.status, stdout: r.stdout, stderr: r.stderr };
}

const ALL = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];

// ---- requirements 1 and 2: full_feed comes from the fetch; a partial feed closes nothing ----

test('req 1+7: a complete, header-verified catalogue is authoritative; only the job that is gone closes', async () => {
  const f = await feedWorld();
  await seedFeed(f, ALL);
  const r = runEmitter('complete');
  assert.equal(r.status, 0, r.stderr);
  const payload = JSON.parse(r.stdout).ie;
  assert.equal(payload.full_feed, true);
  assert.equal(payload.close_missing, true);
  const res = await postImport(f, payload);
  assert.equal(res.status, 200, await res.clone().text());
  const s = statusOf(f, ALL);
  assert.equal(s[10], 'closed');
  for (const n of ALL.slice(0, 9)) assert.equal(s[n], 'live', `gaia:${n}`);
});

test('req 2+7: an unmarked offline snapshot (6 of 10 jobs) is sent as a partial feed and closes nothing', async () => {
  const f = await feedWorld();
  await seedFeed(f, ALL);
  const r = runEmitter('offline_partial');
  assert.equal(r.status, 0, r.stderr);
  const payload = JSON.parse(r.stdout).ie;
  assert.equal(payload.full_feed, false, 'a snapshot with no completeness marker is not the whole catalogue');
  assert.equal(payload.close_missing, false);
  const res = await postImport(f, payload);
  assert.equal(res.status, 200, await res.clone().text());
  assert.deepEqual(Object.values(statusOf(f, ALL)).filter((x) => x !== 'live'), [], 'no job may close on a partial feed');
});

test('req 2+7: a headerless page-1 response is refused by the emitter (no batch is produced)', () => {
  const r = runEmitter('headerless');
  assert.notEqual(r.status, 0, 'the emitter must refuse a response with no X-WP-Total / X-WP-TotalPages');
  assert.match(r.stderr, /emitter refused/);
});

test('req 2+7 consequence: if a headerless page were sent, the Worker must not close live jobs', async () => {
  const f = await feedWorld();
  await seedFeed(f, ALL);
  const r = runEmitter('headerless');
  if (r.status === 0) {
    // Only reached on unchanged code: the emitter built a full_feed batch from 6 of 10 jobs.
    const res = await postImport(f, JSON.parse(r.stdout).ie);
    assert.ok(res.status >= 200 && res.status < 500, await res.clone().text());
  }
  assert.deepEqual(Object.values(statusOf(f, ALL)).filter((x) => x !== 'live'), [], 'live jobs must not close on a headerless page');
});

// ---- requirements 3, 4, 5: sticky manual closures, expired stays expired, auto-closed reopens only on a full feed ----

test('req 3: a job closed by staff (PUT reopen, then the close action) is not reopened by a later full feed', async () => {
  const f = await feedWorld();
  await seedFeed(f, ALL);
  await seedFeed(f, ALL.slice(0, 9)); // a complete catalogue without gaia:10: the feed auto-closes it
  assert.equal(row(f, 10).status, 'closed');
  const id = row(f, 10).id;
  // Staff reopen through the job edit route (PUT status live), then close through the staff close action.
  const reopen = await f.w.fetch(await adminRequest('PUT', `/api/admin/jobs/${encodeURIComponent(id)}`, { body: { version: row(f, 10).version, status: 'live' } }));
  assert.equal(reopen.status, 200, await reopen.clone().text());
  assert.equal(row(f, 10).status, 'live');
  const closeIt = await f.w.fetch(await adminRequest('POST', `/api/admin/jobs/${encodeURIComponent(id)}/close`, { body: {} }));
  assert.equal(closeIt.status, 200, await closeIt.clone().text());
  await seedFeed(f, ALL); // the source lists gaia:10 live again
  assert.equal(row(f, 10).status, 'closed', 'a staff close is sticky: the feed must not reopen it');
});

test('req 4: an expired job stays expired after a full feed lists it live again without a new closing date', async () => {
  const f = await feedWorld();
  await seedFeed(f, [1], PAST);
  await seedFeed(f, [1], PAST);
  const ids = await f.w.fetch(new Request('https://greenjobs.ie/api/jobs?site=ie&limit=500'));
  const body = await ids.json();
  const rows = Array.isArray(body) ? body : body.jobs || body.items || [];
  assert.equal(rows.filter((r) => r.id === row(f, 1).id).length, 0, 'expired job is not listed');
  const det = await f.w.fetch(new Request(`https://greenjobs.ie/api/jobs/${encodeURIComponent(row(f, 1).id)}?site=ie`));
  assert.notEqual(det.status, 200, 'expired job is not served as live');
});

// ---- requirement 5 and the employer path ----

test('req 6 reachability: the Gaia feed employer (ie:feed:gaia) cannot be disabled through the admin company route', async () => {
  const f = await feedWorld();
  await seedFeed(f, ALL);
  const res = await f.w.fetch(await adminRequest('POST', '/api/admin/companies/ie%3Afeed%3Agaia/disable', { body: {} }));
  assert.equal(res.status, 404, 'if this becomes routable, the feed reopen path must exclude disabled employers');
});

// ---- requirement 6: entitlement counts use the one live rule ----

test('req 6 defect B2: featured live count excludes an expired job (same live rule as public readers)', async () => {
  const f = await feedWorld();
  // One complete feed carrying both jobs (two separate full feeds would auto-close the first, tripping the close ceiling).
  const both = await postImport(f, { jobs: [feedJob(f, 1, PAST), feedJob(f, 2, FUTURE)], links: [], full_feed: true });
  assert.equal(both.status, 200, await both.clone().text());
  const ts = '2026-11-07T09:00:00Z';
  for (const n of [1, 2]) {
    f.w.db.sqlite.prepare(`INSERT INTO job_flags (job_id, featured, source, updated_at) VALUES (?1, 1, 'import', ?2)`).run(row(f, n).id, ts);
  }
  const ctx = { env: f.w.env, now: NOW, site: 'ie' };
  const who = { staff: false, email: 'employer@example.com', employers: [{ employer_id: 'ie:feed:gaia', name: 'Gaia Talent' }] };
  const res = await employerEntitlementRoute(ctx, who, '/api/employer/entitlements', 'GET', 'https://greenjobs.ie/api/employer/entitlements');
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.employers[0].featured_live, 1, 'the expired featured job must not count as a live featured advert');
});

// ---- requirement 6: read paths agree on one auto-closed job ----

test('req 6: one auto-closed feed job is hidden from search, detail and apply', async () => {
  const f = await feedWorld();
  await seedFeed(f, ALL);
  await seedFeed(f, ALL.slice(0, 9));
  const id = row(f, 10).id;
  assert.equal(row(f, 10).status, 'closed');
  const list = await f.w.fetch(new Request('https://greenjobs.ie/api/jobs?site=ie&limit=500'));
  const body = await list.json();
  const rows = Array.isArray(body) ? body : body.jobs || body.items || [];
  assert.equal(rows.some((r) => r.id === id), false, 'search must not list a closed job');
  const det = await f.w.fetch(new Request(`https://greenjobs.ie/api/jobs/${encodeURIComponent(id)}?site=ie`));
  assert.notEqual(det.status, 200, 'detail must not serve a closed job as live');
  const app = await f.w.fetch(applyRequest({ job_id: id }));
  assert.equal(app.status, 404, 'apply must refuse a closed job');
});

// ---- requirement 6: the alert digest selects live jobs only (closed and expired jobs never reach a subscriber) ----
// Recording transport (makeWorld) stands in for the mail provider: nothing leaves the process. Live mode is needed so the
// digest is actually built and handed to the transport; the payload is then read back from f.sent.

const { runAlerts } = await workerModule('listmail/alerts.js');
const { newRun } = await workerModule('listmail/core.js');
const ALERT_ENV = {
  DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ALERTS_ENABLED: '1', NEWSLETTER_ENABLED: '0', ALERT_RECONFIRM_ENABLED: '0',
  LIST_MAIL_SIGNING_KEY: 'test-signing-key-0123456789abcdef-not-real', IMPORT_MAX_CLOSE_SHARE: '1',
  LIST_FROM_IE: 'GreenJobs.ie <alerts@mail.greenjobs.ie>', LIST_FROM_UK: 'GreenJobs.co.uk <alerts@mail.greenjobs.co.uk>',
};

async function alertWorld() {
  const w = await makeWorld({ FEED_IMPORT_ENABLED: '1', ...ALERT_ENV });
  const { TAXONOMY } = await workerModule('render/lib.js');
  return { w, TAXONOMY, sectors: TAXONOMY.sectors.map((s) => s.name), sent: [] };
}

// Four jobs posted inside the digest window: gaia:1 stays live, gaia:2 and gaia:3 are closed by a later full feed,
// gaia:4 is expired (closing date passed) while its status is still 'live'.
const RECENT = '2026-11-07T08:00:00Z';
function titled(f, n, closing = FUTURE) {
  return { ...feedJob(f, n, closing), title: `Req6 Role ${n}`, posted_at: RECENT };
}

async function alertSubscriber(f) {
  f.w.db.sqlite.prepare(`INSERT INTO alert_subscriptions (id, site, email_norm, query_json, query_hash, frequency, status, consent_at, created_at, updated_at)
    VALUES ('ie:gj:alert-req6', 'ie', 'reader@example.com', '{}', 'req6', 'daily', 'active', '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z')`).run();
}

// The digest transport is passed explicitly and records to f.sent: without it runAlerts falls back to the real Resend client.
async function runDigest(f) {
  return runAlerts({ env: f.w.env, db: f.w.db, now: NOW, run: newRun(f.w.env), transport: async (payload) => { f.sent.push(payload); return { ok: true, status: 200 }; } });
}

test('req 6 alerts: a digest carries the live job and never a closed or expired one', async () => {
  const f = await alertWorld();
  await alertSubscriber(f);
  const first = await postImport(f, { jobs: [1, 2, 3, 4].map((n) => titled(f, n, n === 4 ? PAST : FUTURE)), links: [], full_feed: true });
  assert.equal(first.status, 200, await first.clone().text());
  const second = await postImport(f, { jobs: [1, 4].map((n) => titled(f, n, n === 4 ? PAST : FUTURE)), links: [], full_feed: true });
  assert.equal(second.status, 200, await second.clone().text());
  assert.deepEqual(statusOf(f, [1, 2, 3, 4]), { 1: 'live', 2: 'closed', 3: 'closed', 4: 'live' }, 'two closed by the feed; the expired one keeps status live');
  await runDigest(f);
  assert.equal(f.sent.length, 1, 'exactly one digest for the one live job');
  const sent = JSON.stringify(f.sent[0]);
  assert.match(sent, /Req6 Role 1/, 'the live job is in the digest');
  for (const n of [2, 3, 4]) assert.doesNotMatch(sent, new RegExp(`Req6 Role ${n}\\b`), `job ${n} (closed or expired) must not be in the digest`);
});

test('req 6 alerts: when only closed or expired jobs match, no digest is sent and the period is recorded empty', async () => {
  const f = await alertWorld();
  await alertSubscriber(f);
  const first = await postImport(f, { jobs: [1, 2, 3, 4].map((n) => titled(f, n, n === 4 ? PAST : FUTURE)), links: [], full_feed: true });
  assert.equal(first.status, 200, await first.clone().text());
  const second = await postImport(f, { jobs: [4].map((n) => titled(f, n, PAST)), links: [], full_feed: true });
  assert.equal(second.status, 200, await second.clone().text());
  const stats = await runDigest(f);
  assert.equal(f.sent.length, 0, 'no mail when nothing live matches');
  assert.equal(stats.digest.empty, 1, 'the subscriber period is recorded as empty');
});
