// Client request 2026-11-26 (GreenJobs): GreenJobs no longer holds a 1% for the Planet membership, so no page the new
// site renders may mention it, show its logo or link to it. This covers the Worker-rendered pages (job page, job list,
// search, both editions) and the frozen bundle they render from (site_assets.gen.js). The static build has the same
// check in tests/greenjobs_redesign/test_build.py (test_no_one_percent_for_the_planet).
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test from 'node:test';
import { REPO, makeWorld, seedJob } from './helpers.mjs';

const BANNED = /1\s*%\s*for\s*the\s*planet|1 percent|onepercentfortheplanet|one-percent-for-the-planet|1fortheplanet/i;

test('1% for the Planet: the Worker bundle carries no mention, logo or size key', () => {
  const gen = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/site_assets.gen.js'), 'utf8');
  assert.doesNotMatch(gen, BANNED);
  assert.doesNotMatch(gen, /onepct/);
});

test('1% for the Planet: no Worker-rendered page mentions it (IE + UK, job page, list, search)', async () => {
  const w = await makeWorld();
  seedJob(w, { id: 'ie:strat:501' });
  seedJob(w, { id: 'uk:strat:502', site: 'uk', sal_text: 'GBP 40,000' });
  const pages = [
    ['greenjobs.ie', '/ie/jobs/501/'], ['greenjobs.ie', '/ie/jobs/'], ['greenjobs.ie', '/ie/jobs/?q=wind'],
    ['greenjobs.co.uk', '/uk/jobs/502/'], ['greenjobs.co.uk', '/uk/jobs/'], ['greenjobs.co.uk', '/uk/jobs/?q=wind'],
  ];
  let rendered = 0;
  for (const [host, path] of pages) {
    const r = await w.fetch(new Request(`https://${host}${path}`));
    const body = await r.text();
    if (r.status === 200 && /<footer/i.test(body)) rendered++;
    assert.doesNotMatch(body, BANNED, `${host}${path}`);
  }
  assert.ok(rendered >= 2, `at least the two job pages render with the shared footer (got ${rendered})`);
});
