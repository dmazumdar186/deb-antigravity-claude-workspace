// Job lifecycle: one live rule across the public readers, the apply route and the feed import (QA autonomous 2026-12-11).
// Synthetic jobs only, in-memory D1 (helpers.mjs), fixed clock 2026-11-07T10:00:00Z, mail transport recorded (never sent).
//   active / manually closed / expired / future-closing / missing-closing-date / external-apply / direct-apply
// The last test is a known defect (todo): a feed job closed by a batch that omits it is never reopened when the feed
// lists it live again with a future closing date. It is not fixed here: the sticky 'closed' status also protects
// admin closures, and the business rule for re-listing a closed feed job is not in the repo (see the QA report).

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { applyRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const TODAY_ISO = '2026-11-07';
const FUTURE = '2026-12-31T23:59:59Z';
const PAST = '2026-11-01T23:59:59Z';

async function listIds(w, site = 'ie') {
  const res = await w.fetch(new Request(`https://greenjobs.${site === 'uk' ? 'co.uk' : 'ie'}/api/jobs?site=${site}&limit=500`));
  assert.equal(res.status, 200, await res.clone().text());
  const body = await res.json();
  const rows = Array.isArray(body) ? body : body.jobs || body.items || [];
  return rows.map((r) => r.id);
}

async function detail(w, id, site = 'ie') {
  return w.fetch(new Request(`https://greenjobs.${site === 'uk' ? 'co.uk' : 'ie'}/api/jobs/${encodeURIComponent(id)}?site=${site}`));
}

test('lifecycle: active, future-closing, date-only and missing closing dates are live on list and detail', async () => {
  const w = await makeWorld();
  const active = seedJob(w, { id: 'ie:strat:90001', closing_at: FUTURE });
  const dateOnly = seedJob(w, { id: 'ie:strat:90002', closing_at: '2026-12-15' });
  const noClosing = seedJob(w, { id: 'ie:strat:90003', closing_at: null });
  const closesToday = seedJob(w, { id: 'ie:strat:90004', closing_at: `${TODAY_ISO}T23:59:59Z` });
  const ids = await listIds(w);
  for (const id of [active, dateOnly, noClosing, closesToday]) {
    assert.ok(ids.includes(id), `${id} listed`);
    assert.equal((await detail(w, id)).status, 200, `${id} detail 200`);
  }
});

test('lifecycle: manually closed (status closed, closing still in the future) is gone from list and detail', async () => {
  const w = await makeWorld();
  const closed = seedJob(w, { id: 'ie:strat:90010', status: 'closed', closing_at: FUTURE });
  assert.ok(!(await listIds(w)).includes(closed));
  assert.equal((await detail(w, closed)).status, 410);
});

test('lifecycle: expired (status live, closing date passed) is gone from list and detail', async () => {
  const w = await makeWorld();
  const expired = seedJob(w, { id: 'ie:strat:90020', closing_at: PAST });
  assert.ok(!(await listIds(w)).includes(expired));
  assert.equal((await detail(w, expired)).status, 410);
});

test('lifecycle: the closing instant is compared in full (a job closing earlier today has left; a date-only closing keeps its day)', async () => {
  const w = await makeWorld();
  const earlierToday = seedJob(w, { id: 'ie:strat:90030', closing_at: `${TODAY_ISO}T08:00:00Z` });
  const laterToday = seedJob(w, { id: 'ie:strat:90031', closing_at: `${TODAY_ISO}T18:00:00Z` });
  const dayOnly = seedJob(w, { id: 'ie:strat:90032', closing_at: TODAY_ISO });
  const ids = await listIds(w);
  assert.ok(!ids.includes(earlierToday), 'closed at 08:00Z, clock is 10:00Z');
  assert.ok(ids.includes(laterToday));
  assert.ok(ids.includes(dayOnly));
});

test('lifecycle: direct-apply (email) job applies while live; a closed job answers 404 and sends no mail', async () => {
  const w = await makeWorld();
  const live = seedJob(w, { id: 'ie:strat:90040', apply_mode: 'email', apply_email: null, closing_at: FUTURE });
  const closed = seedJob(w, { id: 'ie:strat:90041', apply_mode: 'email', apply_email: null, status: 'closed', closing_at: FUTURE });
  const expired = seedJob(w, { id: 'ie:strat:90042', apply_mode: 'email', apply_email: null, closing_at: PAST });
  const r404 = await w.fetch(applyRequest({ job_id: closed }));
  assert.equal(r404.status, 404);
  assert.equal((await w.fetch(applyRequest({ job_id: expired }))).status, 404);
  const rLive = await w.fetch(applyRequest({ job_id: live }));
  assert.notEqual(rLive.status, 404, 'a live job is found by the apply route');
  assert.notEqual(rLive.status, 409, 'a direct-apply job is not sent to the external link');
  assert.equal(w.mail.calls.length, 0, 'no mail sent by the closed or expired applies');
});

test('lifecycle: external-apply (link) job is listed while live, its link is returned, and apply answers 409 apply_externally', async () => {
  const w = await makeWorld();
  const link = seedJob(w, { id: 'ie:strat:90050', apply_mode: 'link', apply_url: 'https://employer.example.ie/jobs/1', closing_at: FUTURE });
  const expiredLink = seedJob(w, { id: 'ie:strat:90051', apply_mode: 'link', apply_url: 'https://employer.example.ie/jobs/2', closing_at: PAST });
  assert.ok((await listIds(w)).includes(link));
  assert.ok(!(await listIds(w)).includes(expiredLink));
  const d = await (await detail(w, link)).json();
  assert.equal(d.apply_url ?? d.apply?.url ?? null, 'https://employer.example.ie/jobs/1');
  const r = await w.fetch(applyRequest({ job_id: link }));
  assert.equal(r.status, 409);
  assert.equal((await r.json()).error, 'apply_externally');
  assert.equal(w.mail.calls.length, 0);
});

test('lifecycle: one live rule across readers: list count, stats live_jobs and the JS isLive agree on the fixture set', async () => {
  const w = await makeWorld();
  seedJob(w, { id: 'ie:strat:90060', closing_at: FUTURE });
  seedJob(w, { id: 'ie:strat:90061', closing_at: null });
  seedJob(w, { id: 'ie:strat:90062', closing_at: PAST });
  seedJob(w, { id: 'ie:strat:90063', status: 'closed', closing_at: FUTURE });
  const { isLive } = await workerModule('live.js');
  const rows = w.db.q("SELECT id, status, closing_at FROM jobs WHERE id LIKE 'ie:strat:9006%' ORDER BY id");
  const expected = rows.filter((r) => isLive(r, '2026-11-07T10:00:00Z')).map((r) => r.id);
  assert.deepEqual(expected, ['ie:strat:90060', 'ie:strat:90061']);
  const ids = (await listIds(w)).filter((id) => id.startsWith('ie:strat:9006')).sort();
  assert.deepEqual(ids, expected);
  const stats = await (await w.fetch(new Request('https://greenjobs.ie/api/stats?site=ie'))).json();
  assert.equal(stats.live_jobs, (await listIds(w)).length);
});

// Known defect, not fixed. Expected: a feed job the feed lists live again, with a closing date in the future, is live.
// Actual: FEED_JOB_UPSERT keeps status 'closed' (sql_0003.js:14) for a row that FEED_CLOSE_MISSING closed (sql_0003.js:28),
// so a single batch that omits a job (or rejects its row) closes it for good.
test('lifecycle (known defect, todo): a feed job closed because a batch omitted it reopens when the feed lists it live again', { todo: 'sticky closed status shared by feed close-missing and admin closure; business rule for re-listing not in repo' }, async () => {
  const w = await makeWorld({ FEED_IMPORT_ENABLED: '1' });
  const { TAXONOMY } = await workerModule('render/lib.js');
  const sectors = TAXONOMY.sectors.map((s) => s.name);
  const job = (n) => ({
    source_id: `gaia:${n}`, title: 'Wind Technician', location: 'Cork', description: 'Maintain onshore wind turbines across Munster sites.',
    sectors: [sectors[0]], apply_mode: 'email', apply_email: null, status: 'live', closing_at: FUTURE, posted_at: '2026-11-01T09:00:00Z',
    facets: {
      sectors: [sectors[0]], regions: [], contract: [], source_sectors: [], workplace: 'unspecified', loc_class: 'ie', level: null,
      job_type: 'Permanent', is_agency: 0, unverified_cur: 0, salary_display: null, search_text: 'wind technician cork',
      sector_confidence: 1, sector_method: 'rule', taxonomy_version: TAXONOMY.version,
    },
  });
  const post = (body) => w.fetch(new Request('https://greenjobs.ie/api/admin/import', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: 'Bearer build-token-for-tests-only', 'CF-Connecting-IP': '198.51.100.9' },
    body: JSON.stringify({ source: 'gaia', site: 'ie', dry_run: false, close_missing: true, taxonomy: { version: `frozen-${TAXONOMY.version}`, sectors }, ...body }),
  }));
  const first = await post({ jobs: [job(5001), job(5002)], links: [] });
  assert.equal(first.status, 200, await first.clone().text());
  const second = await post({ jobs: [job(5001)], links: [] });
  assert.equal(second.status, 200, await second.clone().text());
  const third = await post({ jobs: [job(5001), job(5002)], links: [] });
  assert.equal(third.status, 200, await third.clone().text());
  const row = w.db.q("SELECT status, closing_at FROM jobs WHERE id = 'ie:gaia:5002' OR source_id = 'gaia:5002'")[0];
  assert.equal(row?.status, 'live', `status after the feed lists it live again (closing ${row?.closing_at})`);
});
