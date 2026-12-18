// Journey 2: an Irish candidate searches, filters and opens a job (real Chromium, real Worker, recording mail).
// Mirror of journey 1 for the ie edition: the filter is sector + location (applyFilters in routes/board.js).
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { chromium, startSite, seedJob, seedFacets, row, count } from './_helpers/harness.mjs';

const { browser, reason } = await chromium();
after(async () => { if (browser) await browser.close(); });

test('journey 02: Irish candidate filters by sector and location, then opens a job', { skip: browser ? false : reason }, async () => {
  const s = await startSite({
    seed: (w) => {
      // Canonical sector names (taxonomy.json): 'Wind energy', 'Solar energy'. The filter reads job_facets.
      seedJob(w, { site: 'ie', id: 'ie:strat:9201', title: 'Wind Farm Electrician', location: 'Cork', sectors: ['Wind'] });
      seedFacets(w, 'ie:strat:9201', { sectors: ['Wind energy'], regions: ['Cork'], loc_class: 'ie' });
      seedJob(w, {
        site: 'ie', id: 'ie:strat:9202', title: 'Solar Install Surveyor', location: 'Cork', sectors: ['Solar'],
        summary: 'Survey rooftop solar arrays.', description: 'Site surveys for rooftop photovoltaic installations in Munster.',
      });
      seedFacets(w, 'ie:strat:9202', { sectors: ['Solar energy'], regions: ['Cork'], loc_class: 'ie' });
      seedJob(w, { site: 'ie', id: 'ie:strat:9203', title: 'Wind Farm Electrician Dublin', location: 'Dublin', sectors: ['Wind'] });
      seedFacets(w, 'ie:strat:9203', { sectors: ['Wind energy'], regions: ['Dublin'], loc_class: 'ie' });
      // A UK job in the same sector and city name must never show on the Irish board.
      seedJob(w, { site: 'uk', id: 'uk:strat:9204', title: 'Wind Farm Electrician Cork UK', location: 'Cork', sectors: ['Wind'] });
      seedFacets(w, 'uk:strat:9204', { sectors: ['Wind energy'], regions: ['Cork'], loc_class: 'uk' });
    },
  });
  const page = await browser.newPage();
  const serverErrors = [];
  page.on('response', (r) => { if (r.status() >= 500) serverErrors.push(`${r.request().method()} ${new URL(r.url()).pathname} ${r.status()}`); });
  try {
    // 1. Server result for sector=Wind and loc=Cork, over HTTP. Only the rendered rows count (#gj-data holds the whole edition).
    const url = '/ie/jobs/?sector=' + encodeURIComponent('Wind energy') + '&loc=Cork';
    const res = await fetch(`${s.ie}${url}`);
    assert.equal(res.status, 200);
    const html = await res.text();
    const serverTitles = [...html.matchAll(/<article class="row[^"]*"[\s\S]*?<\/article>/g)]
      .map((m) => (m[0].match(/<h3[^>]*>\s*<a[^>]*>([^<]+)<\/a>/) || [])[1]).filter(Boolean);
    assert.deepEqual(serverTitles, ['Wind Farm Electrician'], 'server-rendered Irish results: ' + serverTitles.join(' | '));
    assert.doesNotMatch(html, /<article class="row[^"]*" data-id="uk:/, 'a UK job never appears in the Irish list');

    // 2. The browser with the same filter: rows as the candidate sees them.
    await page.goto(`${s.ie}${url}`);
    await page.waitForSelector('article.row', { timeout: 15000 });
    const ids = await page.locator('article.row').evaluateAll((els) => els.map((e) => e.getAttribute('data-id')));
    assert.deepEqual(ids, ['ie:strat:9201'], 'browser rows for sector=Wind loc=Cork: ' + ids.join(' | '));

    // 3. Open the job from the list (select by data-id: jobs.js wraps matched words in <mark>).
    const link = page.locator('article.row[data-id="ie:strat:9201"] h3 a');
    await link.waitFor({ state: 'visible', timeout: 15000 });
    await Promise.all([page.waitForURL(/\/ie\/jobs\/[^/]+\/?$/), link.click()]);
    assert.match(await page.textContent('h1'), /Wind Farm Electrician/);

    // 4. The database: a live Irish job, unchanged by browsing; browsing writes no application.
    const j = row(s.w, "SELECT site, status, title, location FROM jobs WHERE id = 'ie:strat:9201'");
    assert.deepEqual(j, { site: 'ie', status: 'live', title: 'Wind Farm Electrician', location: 'Cork' });
    assert.equal(count(s.w, "SELECT COUNT(*) n FROM applications WHERE job_id = 'ie:strat:9201'"), 0, 'browsing writes no application');
    assert.deepEqual(serverErrors, [], 'no 5xx while filtering and opening');
  } finally {
    await page.close();
    await s.close();
  }
});
