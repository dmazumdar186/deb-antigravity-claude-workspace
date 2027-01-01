// Job lifecycle: the four closure states, the reopen rules for feed imports, and one live rule across every reader
// (list, detail, apply, alerts digest, newsletter, sitemap, JobPosting JSON-LD). QA autonomous 2026-12-11, decision 3.
// Synthetic jobs only, in-memory D1 (helpers.mjs), fixed clock 2026-11-07T10:00:00Z, mail transport recorded (never sent).
//
// States: Active (status live, closing future or absent) | Manually closed (admin or employer disable: sticky) |
// Expired (status live, closing passed: hidden, reopens only on an explicit source renewal) |
// Auto-closed (a FULL authoritative feed omitted the job: reopens when a later full feed lists it live again).
// Partial or incremental feeds never close a job and never reopen one.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { adminRequest, applyRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const TODAY_ISO = '2026-11-07';
const FUTURE = '2026-12-31T23:59:59Z';
const PAST = '2026-11-01T23:59:59Z';
const BUILD_D1 = new URL('../../../deliverables/greenjobs_migration_2026-11-06/build/d1/', import.meta.url);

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

// ---- feed helpers: the Gaia import as the Python emitter sends it (POST /api/admin/import, Bearer BUILD_TOKEN) ----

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

function feedPost(f, body) {
  return f.w.fetch(new Request('https://greenjobs.ie/api/admin/import', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: 'Bearer build-token-for-tests-only', 'CF-Connecting-IP': '198.51.100.9' },
    body: JSON.stringify({ source: 'gaia', site: 'ie', dry_run: false, taxonomy: { version: `frozen-${f.TAXONOMY.version}`, sectors: f.sectors }, ...body }),
  }));
}

async function feedFull(f, ns, closing = FUTURE) {
  const res = await feedPost(f, { jobs: ns.map((n) => feedJob(f, n, typeof closing === 'function' ? closing(n) : closing)), links: [], full_feed: true });
  assert.equal(res.status, 200, await res.clone().text());
  return res;
}

function feedRow(f, n) {
  return f.w.db.q("SELECT id, status, closing_at, closed_at FROM jobs WHERE site = 'ie' AND source_id = ?1", `gaia:${n}`)[0];
}

async function adminClose(w, id) {
  return w.fetch(await adminRequest('POST', `/api/admin/jobs/${encodeURIComponent(id)}/close`, { body: {} }));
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

// ---- transitions: the feed (Gaia full snapshot) closes and reopens; admin and employer closure stay sticky ----

test('transition: active -> auto-closed when a FULL feed omits the job', async () => {
  const f = await feedWorld();
  await feedFull(f, [5001, 5002]);
  assert.equal(feedRow(f, 5002).status, 'live');
  await feedFull(f, [5001]);
  assert.equal(feedRow(f, 5002).status, 'closed', 'omitted from a full feed: closed');
  assert.equal(feedRow(f, 5001).status, 'live', 'still listed: untouched');
});

test('transition: auto-closed -> reopened when a LATER FULL feed lists the job live again (rule 4)', async () => {
  const f = await feedWorld();
  await feedFull(f, [5001, 5002]);
  await feedFull(f, [5001]);
  await feedFull(f, [5001, 5002]);
  const row = feedRow(f, 5002);
  assert.equal(row.status, 'live', `status after the full feed lists it live again (closing ${row.closing_at})`);
  assert.equal(row.closed_at, null, 'closed_at cleared on reopen');
  const ids = await listIds(f.w);
  assert.ok(ids.includes(row.id), 'reopened job is listed again');
});

test('transition: a PARTIAL feed (no full_feed) never closes a job it does not list (rule 3)', async () => {
  const f = await feedWorld();
  await feedFull(f, [5001, 5002]);
  const partial = await feedPost(f, { jobs: [feedJob(f, 5001)], links: [] });
  assert.equal(partial.status, 200, await partial.clone().text());
  assert.equal(feedRow(f, 5002).status, 'live', 'omitted by a partial feed: still live');
});

test('transition: close_missing without full_feed is refused loudly, and nothing is written (rule 3)', async () => {
  const f = await feedWorld();
  await feedFull(f, [5001, 5002]);
  const res = await feedPost(f, { jobs: [feedJob(f, 5001)], links: [], close_missing: true });
  assert.equal(res.status, 400, await res.clone().text());
  assert.equal((await res.json()).error, 'close_missing_requires_full_feed');
  assert.equal(feedRow(f, 5002).status, 'live');
});

test('transition: active -> manually closed; the admin close is final: a later full feed listing it live does not reopen it (rule 1)', async () => {
  const f = await feedWorld();
  await feedFull(f, [5001, 5002]);
  const id = feedRow(f, 5002).id;
  const closed = await adminClose(f.w, id);
  assert.equal(closed.status, 200, await closed.clone().text());
  assert.equal(feedRow(f, 5002).status, 'closed');
  assert.ok(feedRow(f, 5002).closed_at, 'closed_at set by the admin close');
  assert.equal((await detail(f.w, id)).status, 410);
  await feedFull(f, [5001, 5002]);
  assert.equal(feedRow(f, 5002).status, 'closed', 'manual closure stays closed on a later full feed');
  assert.ok(!(await listIds(f.w)).includes(id));
});

test('transition: auto-closed then manually closed by an admin: the admin close makes it final (rule 1)', async () => {
  const f = await feedWorld();
  await feedFull(f, [5001, 5002]);
  await feedFull(f, [5001]);
  const id = feedRow(f, 5002).id;
  assert.equal(feedRow(f, 5002).status, 'closed');
  const res = await adminClose(f.w, id);
  assert.equal(res.status, 200, await res.clone().text());
  await feedFull(f, [5001, 5002]);
  assert.equal(feedRow(f, 5002).status, 'closed', 'an admin close of an auto-closed job is not undone by a later feed');
});

test('transition: expired stays expired: an auto-closed job re-listed with a passed closing date does not reopen', async () => {
  const f = await feedWorld();
  await feedFull(f, [5001, 5002]);
  await feedFull(f, [5001]);
  await feedFull(f, [5001, 5002], (n) => (n === 5002 ? PAST : FUTURE));
  assert.equal(feedRow(f, 5002).status, 'closed');
  assert.ok(!(await listIds(f.w)).includes(feedRow(f, 5002).id));
});

test('transition: expired stays expired: a feed row listed live with a passed closing date is hidden on list and detail (rule 2)', async () => {
  const f = await feedWorld();
  await feedFull(f, [5003], PAST);
  await feedFull(f, [5003], PAST);
  const id = feedRow(f, 5003).id;
  assert.ok(!(await listIds(f.w)).includes(id));
  assert.equal((await detail(f.w, id)).status, 410);
});

test('transition: expired is extended only by an explicit source renewal (a new future closing date) (rule 2)', async () => {
  const f = await feedWorld();
  await feedFull(f, [5004], PAST);
  const id = feedRow(f, 5004).id;
  assert.ok(!(await listIds(f.w)).includes(id), 'expired: hidden');
  await feedFull(f, [5004], PAST);
  assert.ok(!(await listIds(f.w)).includes(id), 'the same passed date does not renew it');
  await feedFull(f, [5004], FUTURE);
  assert.ok((await listIds(f.w)).includes(id), 'a renewed closing date in the source makes it live again');
  assert.equal((await detail(f.w, id)).status, 200);
});

test('transition: closure marker migration 0022 exists: additive CREATE IF NOT EXISTS, a down file, and schema.sql carries the table', () => {
  const up = new URL('migrations/0022_job_auto_closures.sql', BUILD_D1);
  const down = new URL('migrations_down/0022_job_auto_closures.down.sql', BUILD_D1);
  assert.ok(existsSync(up), 'migrations/0022_job_auto_closures.sql present');
  assert.ok(existsSync(down), 'migrations_down/0022_job_auto_closures.down.sql present');
  const upSql = readFileSync(up, 'utf8');
  assert.match(upSql, /CREATE TABLE IF NOT EXISTS job_auto_closures/);
  assert.doesNotMatch(upSql, /ALTER TABLE/, 'no ALTER TABLE: the migration harness runs each file twice');
  assert.match(readFileSync(down, 'utf8'), /DROP TABLE IF EXISTS job_auto_closures/);
  assert.match(readFileSync(new URL('schema.sql', BUILD_D1), 'utf8'), /job_auto_closures/);
});

// ---- predicate consistency: every reader that shows a job uses the same rule (rule 5) ----

test('consistency: list, detail, apply, sitemap and JobPosting JSON-LD agree on one fixture set', async () => {
  const w = await makeWorld();
  const live = seedJob(w, { id: 'ie:strat:90100', closing_at: FUTURE });
  const noClosing = seedJob(w, { id: 'ie:strat:90101', closing_at: null });
  const expired = seedJob(w, { id: 'ie:strat:90102', closing_at: PAST });
  const closed = seedJob(w, { id: 'ie:strat:90103', status: 'closed', closing_at: FUTURE });
  const earlierToday = seedJob(w, { id: 'ie:strat:90104', closing_at: `${TODAY_ISO}T08:00:00Z` });
  const expectLive = [live, noClosing];
  const expectGone = [expired, closed, earlierToday];

  const ids = (await listIds(w)).filter((id) => id.startsWith('ie:strat:9010')).sort();
  assert.deepEqual(ids, [...expectLive].sort(), 'list');

  const sitemap = await (await w.fetch(new Request('https://greenjobs.ie/sitemap-jobs.xml'))).text();
  for (const id of expectLive) {
    const slug = id.split(':').pop();
    assert.equal((await detail(w, id)).status, 200, `${id} detail`);
    assert.ok(sitemap.includes(`/ie/jobs/${slug}/`), `${id} in sitemap`);
    const page = await w.fetch(new Request(`https://greenjobs.ie/ie/jobs/${slug}/`));
    assert.equal(page.status, 200, `${id} job page`);
    assert.ok((await page.text()).includes('application/ld+json'), `${id} JobPosting JSON-LD`);
    assert.notEqual((await w.fetch(applyRequest({ job_id: id }))).status, 404, `${id} apply found`);
  }
  for (const id of expectGone) {
    const slug = id.split(':').pop();
    assert.equal((await detail(w, id)).status, 410, `${id} detail gone`);
    assert.ok(!sitemap.includes(`/ie/jobs/${slug}/`), `${id} not in sitemap`);
    assert.equal((await w.fetch(new Request(`https://greenjobs.ie/ie/jobs/${slug}/`))).status, 410, `${id} job page gone`);
    assert.equal((await w.fetch(applyRequest({ job_id: id }))).status, 404, `${id} apply not found`);
  }
  assert.equal(w.mail.calls.length, 0);
});

test('consistency: a newsletter featuring a job that has expired while its status is still live drops it (rule 5)', async () => {
  const w = await makeWorld();
  const { renderNewsletter } = await workerModule('listmail/newsletter.js');
  const expired = seedJob(w, { id: 'ie:strat:90120', title: 'Expired Newsletter Role', closing_at: PAST });
  const open = seedJob(w, { id: 'ie:strat:90121', title: 'Open Newsletter Role', closing_at: FUTURE });
  const nl = { site: 'ie', subject: 'Jobs this week', intro: 'Hello from the board.', items_json: JSON.stringify({ jobs: [expired, open], advertisers: [] }) };
  const mail = await renderNewsletter(w.env, w.db, 'test-secret-not-real', nl, { to: 'reader@example.invalid', subId: 'sub-1', now: w.clock.now });
  const serialised = JSON.stringify(mail);
  assert.ok(serialised.includes('Open Newsletter Role'), 'a live featured job is included');
  assert.ok(!serialised.includes('Expired Newsletter Role'), 'an expired featured job is dropped');
});
