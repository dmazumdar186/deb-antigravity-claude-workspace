// Journey 12: closed and expired vacancies disappear from every active result. A live control, a closed job (status
// 'closed') and an expired job (status 'live' with a closing date in the past) are seeded with facets so that the board
// could show them if liveness were not enforced. The public list, the job API and the board must carry the control only;
// the closed and expired job pages must answer 410 'gone'. Synthetic fixtures only; nothing is sent.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { chromium, startSite, seedJob, seedFacets, row, count, DATE_PAST } from './_helpers/harness.mjs';

const { browser, reason } = await chromium();
after(async () => { if (browser) await browser.close(); });

const CONTROL = 'ie:strat:1201';
const CLOSED = 'ie:strat:1202';
const EXPIRED = 'ie:strat:1203';

test('journey 12: closed and expired vacancies are absent from active results and answer 410', { skip: browser ? false : reason }, async () => {
  const s = await startSite({
    seed: (w) => {
      seedJob(w, { id: CONTROL, title: 'Journey Twelve Control Wind Role', status: 'live', posted_at: '2026-11-07T09:00:00Z', sectors: ['Wind energy'], location: 'Cork', closing_at: '2026-12-31T23:59:59Z' });
      seedFacets(w, CONTROL, { sectors: ['Wind energy'], regions: ['Cork'], job_type: 'Full-time', loc_class: 'ie' });
      seedJob(w, { id: CLOSED, title: 'Journey Twelve Closed Wind Role', status: 'closed', posted_at: '2026-11-07T09:00:00Z', sectors: ['Wind energy'], location: 'Cork', closing_at: null });
      seedFacets(w, CLOSED, { sectors: ['Wind energy'], regions: ['Cork'], job_type: 'Full-time', loc_class: 'ie' });
      seedJob(w, { id: EXPIRED, title: 'Journey Twelve Expired Wind Role', status: 'live', posted_at: '2026-09-01T09:00:00Z', sectors: ['Wind energy'], location: 'Cork', closing_at: DATE_PAST });
      seedFacets(w, EXPIRED, { sectors: ['Wind energy'], regions: ['Cork'], job_type: 'Full-time', loc_class: 'ie' });
    },
  });
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  try {
    // 1. Database: the three rows hold the statuses the test relies on.
    assert.equal(row(s.w, 'SELECT status FROM jobs WHERE id = ?', CONTROL).status, 'live');
    assert.equal(row(s.w, 'SELECT status FROM jobs WHERE id = ?', CLOSED).status, 'closed');
    const exp = row(s.w, 'SELECT status, closing_at FROM jobs WHERE id = ?', EXPIRED);
    assert.equal(exp.status, 'live', 'the expired job is still status live in the table; only its closing date has passed');
    assert.ok(exp.closing_at < '2026-11-07T10:00:00Z', 'its closing date is before the clock now');

    // 2. Public list: the control is present; the closed and expired jobs are absent.
    const list = await s.w.fetch(new Request('https://greenjobs.ie/api/jobs?limit=1000', { headers: { 'CF-Connecting-IP': '203.0.113.77' } }));
    assert.equal(list.status, 200);
    const listed = (await list.json()).jobs ?? (await list.text());
    const listText = typeof listed === 'string' ? listed : JSON.stringify(listed);
    assert.ok(listText.includes(CONTROL), 'the public list carries the live control');
    assert.ok(!listText.includes(CLOSED), 'the public list omits the closed job');
    assert.ok(!listText.includes(EXPIRED), 'the public list omits the expired job');

    // 3. Job API: control 200; closed and expired 410 'gone'.
    const ctl = await page.request.get(`${s.origin('ie')}/api/jobs/${encodeURIComponent(CONTROL)}`);
    assert.equal(ctl.status(), 200, 'the control job API answers 200');
    for (const id of [CLOSED, EXPIRED]) {
      const r = await page.request.get(`${s.origin('ie')}/api/jobs/${encodeURIComponent(id)}`);
      assert.equal(r.status(), 410, `${id} answers 410, status ${r.status()}`);
      assert.equal((await r.json()).error, 'gone', `${id} error is 'gone'`);
    }

    // 4. Board: the control is listed; the closed and expired jobs are not.
    await page.goto(`${s.origin('ie')}/ie/jobs/`);
    const rows = await page.$$eval('article.row', (els) => els.map((e) => e.dataset.id));
    assert.ok(rows.includes(CONTROL), 'the board lists the control');
    assert.ok(!rows.includes(CLOSED), 'the board omits the closed job');
    assert.ok(!rows.includes(EXPIRED), 'the board omits the expired job');
    const bodyText = await page.textContent('body');
    assert.ok(!bodyText.includes('Journey Twelve Closed Wind Role'), 'the closed title is not shown on the board');
    assert.ok(!bodyText.includes('Journey Twelve Expired Wind Role'), 'the expired title is not shown on the board');

    // 5. Job pages use the slug (publicPath: /<site>/jobs/<ref>/ for strat ids). Control renders 200; closed and expired answer 410.
    const slugOfId = (id) => id.split(':')[2];
    const ctlPage = await page.goto(`${s.origin('ie')}/ie/jobs/${slugOfId(CONTROL)}/`);
    assert.equal(ctlPage.status(), 200, `the control job page renders, status ${ctlPage.status()}`);
    for (const id of [CLOSED, EXPIRED]) {
      const res = await page.goto(`${s.origin('ie')}/ie/jobs/${slugOfId(id)}/`);
      assert.equal(res.status(), 410, `the ${id} job page answers 410, status ${res.status()}`);
    }
    assert.equal(count(s.w, "SELECT COUNT(*) n FROM jobs WHERE status = 'live' AND id IN (?, ?)", CLOSED, EXPIRED), 1, 'only the expired job is status live in the table');
  } finally {
    await page.close();
    await ctx.close();
    await s.close();
  }
});
