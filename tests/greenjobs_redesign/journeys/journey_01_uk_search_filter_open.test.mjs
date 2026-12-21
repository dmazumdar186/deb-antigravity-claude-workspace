// Journey 1: a UK candidate searches, filters and opens a job (real Chromium, real Worker, recording mail).
// Asserts the server-rendered result (HTTP), the browser DOM after jobs.js runs, and the job row in D1.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { chromium, startSite, seedJob, row, count } from './_helpers/harness.mjs';

const { browser, reason } = await chromium();
after(async () => { if (browser) await browser.close(); });

test('journey 01: UK candidate searches, filters and opens a job', { skip: browser ? false : reason }, async () => {
  const s = await startSite({
    seed: (w) => {
      seedJob(w, { site: 'uk', id: 'uk:strat:9101', title: 'Offshore Wind Technician', location: 'Aberdeen', sectors: ['Wind'] });
      // Own summary and description: seedJob's default text mentions wind, which would make this job match q=wind on text.
      seedJob(w, {
        site: 'uk', id: 'uk:strat:9102', title: 'Solar Install Surveyor', location: 'Bristol', sectors: ['Solar'],
        summary: 'Survey rooftop solar arrays.', description: 'Site surveys for rooftop photovoltaic installations across the South West.',
      });
      seedJob(w, { site: 'ie', id: 'ie:strat:9103', title: 'Offshore Wind Engineer Cork', location: 'Cork', sectors: ['Wind'] });
    },
  });
  const page = await browser.newPage();
  const sameOriginFailures = [];
  page.on('response', (r) => { if (r.status() >= 500) sameOriginFailures.push(`${r.request().method()} ${new URL(r.url()).pathname} ${r.status()}`); });
  try {
    // 1. Server result for the search: HTTP, not the browser. The IE job must never appear on the UK board.
    // The server filters the visible rows (routes/board.js applyFilters). #gj-data embeds the whole edition for jobs.js,
    // so the assertion reads only the rendered <article class="row"> titles, not every occurrence of a title in the page.
    const res = await fetch(`${s.uk}/uk/jobs/?q=wind`);
    assert.equal(res.status, 200);
    const html = await res.text();
    const serverTitles = [...html.matchAll(/<article class="row[^"]*"[\s\S]*?<\/article>/g)]
      .map((m) => (m[0].match(/<h3[^>]*>\s*<a[^>]*>([^<]+)<\/a>/) || [])[1]).filter(Boolean);
    assert.deepEqual(serverTitles, ['Offshore Wind Technician'], 'server-rendered UK results for q=wind: ' + serverTitles.join(' | '));
    assert.doesNotMatch(html, /Offshore Wind Engineer Cork/, 'an Irish job never appears in the UK edition payload');

    // 2. The browser: the same search, rows as the candidate sees them after jobs.js runs.
    await page.goto(`${s.uk}/uk/jobs/?q=wind`);
    await page.waitForSelector('article.row', { timeout: 15000 });
    const titles = await page.locator('article.row h3 a').allTextContents();
    assert.ok(titles.includes('Offshore Wind Technician'), 'browser list has the UK wind job: ' + titles.join(' | '));
    assert.ok(!titles.some((t) => /Cork|Solar/.test(t)), 'browser list excludes non-matching and Irish jobs: ' + titles.join(' | '));

    // 3. Open the job from the list.
    // Select by the row's data-id: jobs.js wraps matched words in <mark>, so a text-based locator is unreliable.
    const link = page.locator('article.row[data-id="uk:strat:9101"] h3 a');
    await link.waitFor({ state: 'visible', timeout: 15000 });
    await Promise.all([page.waitForURL(/\/uk\/jobs\/[^/]+\/?$/), link.click()]);
    assert.match(await page.textContent('h1'), /Offshore Wind Technician/);

    // 4. The database row the page was rendered from: a live UK job, unchanged by browsing.
    const j = row(s.w, "SELECT site, status, title, location FROM jobs WHERE id = 'uk:strat:9101'");
    assert.deepEqual(j, { site: 'uk', status: 'live', title: 'Offshore Wind Technician', location: 'Aberdeen' });
    assert.equal(count(s.w, "SELECT COUNT(*) n FROM applications WHERE job_id = 'uk:strat:9101'"), 0, 'browsing writes no application');
    assert.deepEqual(sameOriginFailures, [], 'no 5xx while searching and opening');
  } finally {
    await page.close();
    await s.close();
  }
});
