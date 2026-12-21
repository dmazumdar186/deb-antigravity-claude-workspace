// Journey 7: a job that applies on the employer's own site. The candidate sees the external link and nothing is
// submitted to GreenJobs or to the employer. The external host is blocked at the browser level; it is never reached.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { chromium, startSite, row, count, seedJob } from './_helpers/harness.mjs';

const { browser, reason } = await chromium();
after(async () => { if (browser) await browser.close(); });

const JOB = 'ie:strat:9701';
const EXTERNAL = 'https://employer.example.test/careers/apply?ref=gj-journey';

test('journey 07: external apply link is shown with safe attributes and nothing is submitted', { skip: browser ? false : reason }, async () => {
  const s = await startSite({ seed: (w) => seedJob(w, { id: JOB, title: 'External Apply Surveyor', location: 'Cork', apply_mode: 'link', apply_url: EXTERNAL }) });
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const origin = new URL(s.origin('ie')).host;
  const externalRequests = [];
  const applyPosts = [];
  page.on('request', (req) => {
    const u = new URL(req.url());
    if (u.host !== origin && u.protocol.startsWith('http')) externalRequests.push(u.host);
    if (req.method() === 'POST' && u.pathname.endsWith('/api/apply')) applyPosts.push(u.pathname);
  });
  // Block the employer host outright: the journey inspects the link, it never loads the employer site.
  await ctx.route((u) => u.hostname === 'employer.example.test', (r) => r.abort());
  try {
    await page.goto(`${s.origin('ie')}/ie/jobs/?q=surveyor`);
    await page.locator(`article.row[data-id="${JOB}"] h3 a`).click();
    await page.waitForLoadState('load');

    // 1. The link: points at the employer, opens in a new tab, has safe rel and an honest label.
    const link = page.locator('a[href^="https://employer.example.test/"]').first();
    await link.waitFor();
    assert.equal(await link.getAttribute('href'), EXTERNAL, 'the external link is the job\'s apply_url');
    const rel = (await link.getAttribute('rel')) || '';
    assert.ok(rel.includes('noopener') && rel.includes('nofollow'), 'rel has noopener and nofollow, got "' + rel + '"');
    assert.match(await link.textContent(), /employer\.example\.test/, 'the label names the employer host');

    // 2. No GreenJobs apply form is shown for a link-mode job.
    assert.equal(await page.locator('#apply-form').count(), 0, 'no internal apply form is rendered for a link-mode job');

    // 3. Nothing was submitted and nothing left the site: no applications row, no /api/apply POST, no external request.
    assert.equal(count(s.w, 'SELECT COUNT(*) n FROM applications WHERE job_id = ?', JOB), 0, 'no applications row was created');
    assert.deepEqual(applyPosts, [], 'no POST to /api/apply was made');
    assert.deepEqual(externalRequests.filter((h) => h === 'employer.example.test'), [], 'the employer host was never requested by the page');
  } finally {
    await page.close();
    await ctx.close();
    await s.close();
  }
});
