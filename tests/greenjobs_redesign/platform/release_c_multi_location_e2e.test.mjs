// Release C (multi-location job posting), traced end to end on one in-memory world:
// an employer posts ONE job to two regions -> it is listed under each region (board page and /api/jobs)
// -> an alert subscriber of each region gets it in a digest, a third region's subscriber does not
// -> staff edit the region list in the admin API and search follows. Synthetic data; the transport is a fake.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, NOW, validJobBody, workerModule } from './helpers.mjs';

const { regionChoices } = await workerModule('facets.js');
const { runAlerts } = await workerModule('listmail/alerts.js');
const { newRun } = await workerModule('listmail/core.js');
const [A, B, C] = regionChoices('ie');
const TS = '2026-11-01T09:00:00Z';
const TITLE = 'Release C Heat Pump Engineer';
const ENV = {
  EMPLOYER_POSTING_ENABLED: '1', DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ALERTS_ENABLED: '1', NEWSLETTER_ENABLED: '0',
  ALERT_RECONFIRM_ENABLED: '0', LIST_MAIL_SIGNING_KEY: 'test-signing-key-0123456789abcdef-not-real',
  LIST_FROM_IE: 'GreenJobs.ie <alerts@mail.greenjobs.ie>', LIST_FROM_UK: 'GreenJobs.co.uk <alerts@mail.greenjobs.co.uk>',
};
const get = (path) => new Request(`https://greenjobs.ie${path}`, { headers: { 'CF-Connecting-IP': '198.51.100.9' } });
const rows = (html, t) => html.replace(/<script[\s\S]*?<\/script>/g, '').split(t).length - 1;

async function world() {
  const w = await makeWorld(ENV);
  w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES ('ie:strat:rc', 'ie', 'strategies', 'ie:strat:rc', 'Release C Energy', 'release c energy', ?1, ?1)`).run(TS);
  w.db.sqlite.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES ('hr@rc.example', 'ie:strat:rc', 'active', NULL, 'import', ?1, ?1)`).run(TS);
  for (const [n, region] of [[1, A], [2, B], [3, C]]) {
    w.db.sqlite.prepare(`INSERT INTO alert_subscriptions (id, site, email_norm, query_json, query_hash, frequency, status, consent_at, created_at, updated_at)
      VALUES (?1, 'ie', ?2, ?3, ?1, 'daily', 'active', ?4, ?4, ?4)`).run(`ie:gj:rc-alert-${n}`, `reader${n}@example.com`, JSON.stringify({ region }), TS);
  }
  return w;
}

async function inSearch(w, region) {
  const html = await (await w.fetch(get(`/ie/jobs/?region=${encodeURIComponent(region)}`))).text();
  // /api/jobs?view=board is the unfiltered live set; the static board filters client-side on each row's regions
  const api = await (await w.fetch(get('/api/jobs?view=board&site=ie'))).json();
  const row = api.jobs.find((j) => JSON.stringify(j).includes(TITLE));
  // a listed job prints its title more than once per row; "once" = same count as the unfiltered board (no duplicate rows)
  const all = await (await w.fetch(get('/ie/jobs/'))).text();
  const n = rows(html, TITLE);
  return { page: n === 0 ? 0 : n === rows(all, TITLE) ? 1 : n, api: Boolean(row && JSON.stringify(row).includes(JSON.stringify(region))) };
}

test('release C: employer posts one job to two regions -> search per region -> alerts per region -> admin edit', async () => {
  const w = await world();
  // 1. employer posts once, two regions
  const r = await w.fetch(await adminRequest('POST', '/api/employer/jobs', { claims: { email: 'hr@rc.example' }, body: validJobBody({ title: TITLE, employer: 'Release C Energy', sites: ['ie'], regions_by_site: { ie: [A, B] } }) }));
  assert.equal(r.status, 201, await r.clone().text());
  const { id } = await r.json();
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM jobs WHERE title = ?1', TITLE)[0].n, 1, 'one job row, not one per region');
  assert.equal(w.db.q('SELECT status FROM jobs WHERE id = ?1', id)[0].status, 'live');

  // 2. found under each chosen region, once; not under the third
  for (const reg of [A, B]) {
    const s = await inSearch(w, reg);
    assert.equal(s.page, 1, `board page lists it once under ${reg}`);
    assert.ok(s.api, `/api/jobs lists it under ${reg}`);
  }
  assert.deepEqual(await inSearch(w, C), { page: 0, api: false });

  // 3. alerts: a digest to the A and B subscribers, none to C
  w.db.sqlite.prepare('UPDATE jobs SET posted_at = ?2, created_at = ?2 WHERE id = ?1').run(id, '2026-11-07T08:00:00Z');
  const sent = [];
  await runAlerts({ env: w.env, db: w.db, now: NOW, run: newRun(w.env), transport: async (p) => { sent.push(p); return { ok: true, status: 200 }; } });
  const to = (n) => sent.filter((p) => JSON.stringify(p).includes(`reader${n}@example.com`));
  assert.equal(to(1).length, 1, 'region A subscriber gets one digest');
  assert.equal(to(2).length, 1, 'region B subscriber gets one digest');
  assert.equal(to(3).length, 0, 'region C subscriber gets nothing');
  for (const n of [1, 2]) assert.match(JSON.stringify(to(n)[0]), new RegExp(TITLE));

  // 4. staff edit the list: drop A, add C; search follows, jobs.region is the new first region
  const listed = (await (await w.fetch(await adminRequest('GET', '/api/admin/jobs'))).json()).jobs.find((j) => j.id === id);
  assert.deepEqual(listed.regions, [A, B], 'admin sees both regions');
  const p = await w.fetch(await adminRequest('PUT', `/api/admin/jobs/${encodeURIComponent(id)}`, { body: { regions: [B, C], version: listed.version } }));
  assert.equal(p.status, 200, await p.clone().text());
  assert.equal(w.db.q('SELECT region FROM jobs WHERE id = ?1', id)[0].region, B);
  assert.deepEqual(await inSearch(w, A), { page: 0, api: false });
  for (const reg of [B, C]) assert.equal((await inSearch(w, reg)).page, 1, `listed under ${reg} after the edit`);
});
