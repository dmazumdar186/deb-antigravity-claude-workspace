// B5.4 (3 Dec 2026; items briefed as B5.3, released as B5.4 = B5.3 713ab4a + B5.2), proven against the real Worker on SQLite-backed D1 (no network):
//   2. /api/stats live_jobs == the /api/jobs list == view=board total, on the same live rule
//   5. live rule compares the full closing timestamp (S3: a 02:00 closing no longer stays live until midnight)
//   6. Diana Lupu 17:11: job-title search + status filter, server-side and paginated, on the admin AND employer lists;
//      the console has Close selected (bulk close)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const IE = 'greenjobs.ie';
const get = (path) => new Request(`https://${IE}${path}`);
const jsonOf = async (r) => JSON.parse(await r.text());
const { isLive, liveWhere } = await workerModule('live.js');

test('B5.4 S3: the live rule compares the full closing timestamp; a date-only closing keeps its day', async () => {
  const at = '2026-11-07T10:00:00Z';
  const row = (closing_at) => ({ status: 'live', closing_at });
  assert.equal(isLive(row('2026-11-07T02:00:48Z'), at), false, 'closed at 02:00: gone at 10:00 (was live until midnight)');
  assert.equal(isLive(row('2026-11-07T23:59:59Z'), at), true, 'console closing day: live all day');
  assert.equal(isLive(row('2026-11-07'), at), true, 'date-only closing: the whole day');
  assert.equal(isLive(row('2026-11-07T02:00:48Z'), '2026-11-07'), true, 'a date-only caller keeps calendar days');
  const w = await makeWorld();
  const ids = {
    early: seedJob(w, { title: 'Closed At Two Engineer', closing_at: '2026-11-07T02:00:48Z' }),
    eod: seedJob(w, { title: 'Closes Tonight Engineer', closing_at: '2026-11-07T23:59:59Z' }),
    date: seedJob(w, { title: 'Date Only Engineer', closing_at: '2026-11-07' }),
  };
  const bySql = w.db.q(`SELECT id FROM jobs WHERE ${liveWhere('', '?1')}`, at).map((r) => r.id).sort();
  const rows = w.db.q('SELECT id, status, closing_at FROM jobs');
  assert.deepEqual(rows.filter((r) => isLive(r, at)).map((r) => r.id).sort(), bySql, 'SQL and JS agree');
  assert.deepEqual(bySql, [ids.eod, ids.date].sort());
  const { slugOf } = await workerModule('routes/board.js');
  assert.equal((await w.fetch(get(`/ie/jobs/${slugOf(ids.early)}/`))).status, 410);
  assert.equal((await w.fetch(get(`/ie/jobs/${slugOf(ids.eod)}/`))).status, 200);
});

test('B5.4 stats == list: /api/stats live_jobs equals the /api/jobs list and the view=board total', async () => {
  const w = await makeWorld();
  for (let i = 0; i < 7; i++) seedJob(w, { title: `Live ${i} Engineer` });
  seedJob(w, { title: 'Closed Engineer', status: 'closed' });
  seedJob(w, { title: 'Closed At Two Engineer', closing_at: '2026-11-07T02:00:48Z' });
  seedJob(w, { title: 'Expired Engineer', closing_at: '2026-11-01T00:00:00Z' });
  const stats = await jsonOf(await w.fetch(get('/api/stats?site=ie')));
  const list = await jsonOf(await w.fetch(get('/api/jobs?limit=1000')));
  const board = await jsonOf(await w.fetch(get('/api/jobs?view=board&site=ie&limit=500&text=0')));
  assert.equal(stats.live_jobs, 7);
  assert.equal(list.jobs.length, stats.live_jobs);
  assert.equal(board.total, stats.live_jobs);
  assert.equal(stats.salary.n_jobs, stats.live_jobs);
});

const CHM = 'ie:strat:emp-chm';
const EMP = 'jobs@chm.example';
const as = (e, o = {}) => ({ ...o, claims: { email: e } });
async function titleWorld() {
  const w = await makeWorld({ EMPLOYER_POSTING_ENABLED: '1' });
  const TS = '2026-11-01T09:00:00Z';
  w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES (?1,'ie','strategies','emp-chm','CHM Recruit','chm recruit',?2,?2)`).run(CHM, TS);
  w.db.sqlite.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES (?1,?2,'active',NULL,'import',?3,?3)`).run(EMP, CHM, TS);
  const mine = [];
  for (let i = 0; i < 205; i++) mine.push(seedJob(w, { title: i % 2 ? `Wind Turbine Technician ${i}` : `Solar PV Designer ${i}`, status: i % 5 === 0 ? 'closed' : 'live' }));
  for (const id of mine) w.db.sqlite.prepare('UPDATE jobs SET employer_id = ?1 WHERE id = ?2').run(CHM, id);
  seedJob(w, { title: 'Wind Turbine Technician (other employer)' });
  return w;
}
async function allPages(w, base, o) {
  const out = [];
  let offset = 0;
  for (let i = 0; i < 20 && offset !== null; i++) {
    const r = await w.fetch(await adminRequest('GET', `${base}${base.includes('?') ? '&' : '?'}offset=${offset}`, o));
    assert.equal(r.status, 200, base);
    const j = await r.json();
    out.push(...j.jobs);
    offset = j.next_offset;
  }
  return out;
}

test('B5.4 Diana: employer console list filters by title (case-insensitive substring) and status, server-side, paginated', async () => {
  const w = await titleWorld();
  const all = await allPages(w, '/api/employer/jobs', as(EMP));
  assert.equal(all.length, 205, 'every page, own jobs only');
  const wind = await allPages(w, '/api/employer/jobs?q=wIND%20turbine', as(EMP));
  assert.equal(wind.length, 102);
  assert.ok(wind.every((j) => /wind turbine/i.test(j.title) && j.employer === 'CHM Recruit'), 'title match, own jobs only');
  const windLive = await allPages(w, '/api/employer/jobs?q=wind&status=live', as(EMP));
  assert.ok(windLive.length > 0 && windLive.every((j) => j.status === 'live' && /wind/i.test(j.title)));
  assert.equal(windLive.length, wind.filter((j) => j.status === 'live').length);
  const closed = await allPages(w, '/api/employer/jobs?status=closed', as(EMP));
  assert.equal(closed.length, 41);
  assert.equal((await allPages(w, "/api/employer/jobs?q=%25'%20OR%201%3D1--", as(EMP))).length, 0, 'wildcards and quotes are literal (bound)');
  assert.equal((await w.fetch(await adminRequest('GET', `/api/employer/jobs?q=${'x'.repeat(101)}`, as(EMP)))).status, 400);
  assert.equal((await w.fetch(await adminRequest('GET', '/api/employer/jobs?status=bogus', as(EMP)))).status, 400);
});

test('B5.4 Diana: admin jobs list filters by title and status too', async () => {
  const w = await titleWorld();
  const wind = await allPages(w, '/api/admin/jobs?limit=200&q=Wind%20Turbine', {});
  assert.equal(wind.length, 103, 'staff see every employer');
  const windClosed = await allPages(w, '/api/admin/jobs?limit=200&q=wind&status=closed', {});
  assert.ok(windClosed.length > 0 && windClosed.every((j) => j.status === 'closed' && /wind/i.test(j.title)));
});

test('B5.4 Diana: the console page and script carry the title search, server-side load over every page and Close selected', async () => {
  const { consoleAsset, consoleHtml } = await workerModule('routes/console.js');
  const html = await consoleHtml('ie', 'staff@greenjobs.ie').text();
  assert.match(html, /Search job titles <input id="search"/);
  assert.match(html, /id="bulk-close"/);
  assert.match(html, /id="select-all"/);
  assert.ok(html.includes('<th>Closing</th><th></th>'), 'employer page header rewrite still applies');
  const js = await consoleAsset('console.js').text();
  new Function(js); // parses
  assert.match(js, /'&q=' \+ encodeURIComponent/);
  assert.match(js, /next_offset/);
  assert.match(js, /\/close'\)/);
  assert.ok(js.includes('cell(j.status), cell(j.closing));'), 'employer counts columns rewrite still applies');
});
