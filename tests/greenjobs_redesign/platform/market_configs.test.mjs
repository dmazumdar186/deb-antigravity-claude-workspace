// Market configs: UK (greenjobs.co.uk, GBP) and IE (greenjobs.ie, EUR) kept separate on the public reads,
// the console validator and the saved-search matcher (QA autonomous 2026-12-11, TASK B).
// Synthetic jobs only, in-memory D1 (helpers.mjs), fixed clock 2026-11-07T10:00:00Z, no mail sent.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeWorld, seedJob, validJobBody, workerModule } from './helpers.mjs';

const { validateJob } = await workerModule('validate.js');
const { jobMatches } = await workerModule('listmail/alerts.js');

const HOST = { ie: 'greenjobs.ie', uk: 'greenjobs.co.uk' };

async function walk(w, site, limit) {
  const ids = [];
  let after = null;
  let pages = 0;
  do {
    const qs = `site=${site}&limit=${limit}${after ? `&after=${encodeURIComponent(after)}` : ''}`;
    const res = await w.fetch(new Request(`https://${HOST[site]}/api/jobs?${qs}`));
    assert.equal(res.status, 200, await res.clone().text());
    const body = await res.json();
    ids.push(...body.jobs.map((j) => j.id));
    after = body.next;
    pages += 1;
    assert.ok(pages < 20, 'pagination did not terminate');
  } while (after);
  return { ids, pages };
}

async function list(w, site) {
  const res = await w.fetch(new Request(`https://${HOST[site]}/api/jobs?limit=500`));
  assert.equal(res.status, 200);
  return (await res.json()).jobs.map((j) => j.id);
}

test('market host isolation: each board lists only its own edition, and a foreign id is 404 on the other host', async () => {
  const w = await makeWorld();
  const ie = seedJob(w, { site: 'ie', id: 'ie:strat:mkt1', location: 'Cork', sal_text: 'EUR 60,000' });
  const uk = seedJob(w, { site: 'uk', id: 'uk:strat:mkt1', location: 'London', sal_text: 'GBP 45,000' });

  assert.deepEqual(await list(w, 'ie'), [ie]);
  assert.deepEqual(await list(w, 'uk'), [uk]);

  const cross = await w.fetch(new Request(`https://${HOST.uk}/api/jobs/${ie}?site=uk`));
  assert.equal(cross.status, 404, 'IE job id must not resolve on the UK host');
  const crossIe = await w.fetch(new Request(`https://${HOST.ie}/api/jobs/${uk}?site=ie`));
  assert.equal(crossIe.status, 404, 'UK job id must not resolve on the IE host');
});

test('market salary text is passed through unconverted on each board (no FX in the public API)', async () => {
  const w = await makeWorld();
  const ie = seedJob(w, { site: 'ie', id: 'ie:strat:mkt2', sal_text: 'EUR 60,000 - 70,000' });
  const uk = seedJob(w, { site: 'uk', id: 'uk:strat:mkt2', sal_text: 'GBP 45,000 - 50,000' });

  const d1 = await (await w.fetch(new Request(`https://${HOST.ie}/api/jobs/${ie}`))).json();
  const d2 = await (await w.fetch(new Request(`https://${HOST.uk}/api/jobs/${uk}`))).json();
  assert.equal(d1.sal_text, 'EUR 60,000 - 70,000');
  assert.equal(d2.sal_text, 'GBP 45,000 - 50,000');
});

test('market pagination: keyset walk visits every live job of one edition exactly once, then next is null', async () => {
  const w = await makeWorld();
  const ukIds = [];
  for (let i = 0; i < 5; i += 1) {
    ukIds.push(seedJob(w, { site: 'uk', id: `uk:strat:pg${i}`, posted_at: `2026-11-0${i + 1}T09:00:00Z` }));
  }
  for (let i = 0; i < 3; i += 1) seedJob(w, { site: 'ie', id: `ie:strat:pg${i}`, posted_at: `2026-11-0${i + 1}T09:00:00Z` });

  const { ids, pages } = await walk(w, 'uk', 2);
  assert.equal(pages, 3, '5 jobs at limit 2 is 3 pages');
  assert.equal(new Set(ids).size, 5, 'no duplicates across pages');
  assert.deepEqual([...ids].sort(), [...ukIds].sort(), 'only UK jobs appear');
  assert.deepEqual(ids, ['uk:strat:pg4', 'uk:strat:pg3', 'uk:strat:pg2', 'uk:strat:pg1', 'uk:strat:pg0'], 'newest posted first across pages');
});

test('market empty results: a board with no live jobs returns 200, an empty array and next null', async () => {
  const w = await makeWorld();
  seedJob(w, { site: 'ie', id: 'ie:strat:only1' });
  const res = await w.fetch(new Request(`https://${HOST.uk}/api/jobs?limit=50`));
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.deepEqual(body.jobs, []);
  assert.equal(body.next, null);
});

test('market unknown site on the query is ignored by the public list (Host decides) and a bad cursor is 400', async () => {
  const w = await makeWorld();
  const uk = seedJob(w, { site: 'uk', id: 'uk:strat:q1' });
  seedJob(w, { site: 'ie', id: 'ie:strat:q1' });
  const res = await w.fetch(new Request(`https://${HOST.uk}/api/jobs?site=xx`));
  assert.equal(res.status, 200);
  assert.deepEqual((await res.json()).jobs.map((j) => j.id), [uk]);
  const bad = await w.fetch(new Request(`https://${HOST.uk}/api/jobs?after=${encodeURIComponent('a b\u0000')}`));
  assert.equal(bad.status, 400);
});

test('market currency defaults: a console job with no currency takes GBP on UK and EUR on IE', () => {
  const body = validJobBody({ sal_text: undefined });
  delete body.currency;
  const uk = validateJob(body, { site: 'uk', today: '2026-11-07', provided: new Set(Object.keys(body)) });
  const ie = validateJob(body, { site: 'ie', today: '2026-11-07', provided: new Set(Object.keys(body)) });
  assert.equal(uk.ok, true, JSON.stringify(uk.errors));
  assert.equal(ie.ok, true, JSON.stringify(ie.errors));
  assert.equal(uk.value.currency, 'GBP');
  assert.equal(ie.value.currency, 'EUR');
});

test('market currency allow-list: USD is refused on both boards; the validator accepts GBP on IE (handled by the matcher)', () => {
  const body = validJobBody({ currency: 'USD' });
  for (const site of ['uk', 'ie']) {
    const r = validateJob(body, { site, today: '2026-11-07', provided: new Set(Object.keys(body)) });
    assert.equal(r.ok, false, `${site}: USD must be refused`);
    assert.ok(r.errors.includes('currency'), `${site}: error names currency`);
  }
  // Foreign currency on a board is allowed by the validator (listed and flagged in the saved-search matcher instead).
  const gbpOnIe = validateJob({ ...validJobBody(), currency: 'GBP' }, { site: 'ie', today: '2026-11-07', provided: new Set(['currency']) });
  assert.equal(gbpOnIe.ok, true);
  assert.equal(gbpOnIe.value.currency, 'GBP');
});

test('market salary periods: year, month, day and hour are accepted; week is refused by the validator', () => {
  for (const period of ['year', 'month', 'day', 'hour']) {
    const body = { ...validJobBody(), period };
    const r = validateJob(body, { site: 'uk', today: '2026-11-07', provided: new Set(Object.keys(body)) });
    assert.equal(r.ok, true, `period ${period}: ${JSON.stringify(r.errors)}`);
  }
  const week = { ...validJobBody(), period: 'week' };
  const r = validateJob(week, { site: 'uk', today: '2026-11-07', provided: new Set(Object.keys(week)) });
  assert.equal(r.ok, false);
  assert.ok(r.errors.includes('period'));
});

test('market saved search: region and keyword filters match on the right board and do not leak across regions', async () => {
  const london = { site: 'uk', title: 'Retrofit Surveyor', location: 'London', region: 'London', summary: 'Heat pump surveys', description: 'Surveys for retrofit projects', employer: 'Acme', sectors_json: '["Retrofit"]', job_type: 'Permanent', currency: 'GBP', sal_min: 40000, sal_max: 45000 };
  const cork = { site: 'ie', title: 'Wind Engineer', location: 'Cork', region: 'Cork', summary: 'Onshore wind', description: 'Wind farm design', employer: 'Acme', sectors_json: '["Wind"]', job_type: 'Permanent', currency: 'EUR', sal_min: 60000, sal_max: 70000 };
  assert.equal(jobMatches(london, { region: 'London' }), true);
  assert.equal(jobMatches(cork, { region: 'London' }), false);
  assert.equal(jobMatches(london, { keywords: 'retrofit surveyor' }), true);
  assert.equal(jobMatches(london, { keywords: 'wind' }), false);
  assert.equal(jobMatches(cork, { sectors: ['Wind'] }), true);
  assert.equal(jobMatches(london, { sectors: ['Wind'] }), false);
});
