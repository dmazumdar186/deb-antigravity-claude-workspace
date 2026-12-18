// Journey 11: an approved employer posts a live vacancy with its one available credit. The post is charged exactly once,
// the job is live and reachable on the public API, board and job page, a replay of the same Idempotency-Key does not
// charge or create again, and a new key with no credit left is refused (409 no_job_credits) with no row. Credits come
// from the staff approval route on a synthetic company; no purchase is made. Synthetic data only; nothing is sent.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { chromium, startSite, registerApprovedCompany, inPage, pathOf, row, count } from './_helpers/harness.mjs';

const { browser, reason } = await chromium();
after(async () => { if (browser) await browser.close(); });

const EMAIL = 'journey11.employer@example.test';
const TITLE = 'Journey Eleven Wind Technician';
const KEY_POST = '5f1c2a10-0011-4000-8000-000000000011';
const KEY_NEW = '5f1c2a10-0011-4000-8000-000000000012';

test('journey 11: an approved employer posts a live job with one credit; replay is free, a second job is refused', { skip: browser ? false : reason }, async () => {
  const s = await startSite({});
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const serverErrors = [];
  page.on('response', (r) => { if (r.status() >= 500) serverErrors.push(`${r.request().method()} ${new URL(r.url()).pathname} ${r.status()}`); });
  try {
    // 1. Approved with exactly 1 credit (staff route).
    const { employerId, approval } = await registerApprovedCompany(page, s, { email: EMAIL, company: 'Synthetic Wind Posts Ltd', credits: 1 });
    assert.equal(approval.status, 200, 'approval is accepted, status ' + approval.status);
    assert.equal(row(s.w, 'SELECT job_credits FROM employer_entitlements WHERE employer_id = ?', employerId).job_credits, 1, 'one credit is available before the post');

    // 2. Post a live job.
    const body = { title: TITLE, location: 'Cork', description: 'Synthetic live vacancy for the journey test.', sectors: ['Wind energy'], status: 'live', closing: '2026-12-31' };
    const posted = await inPage(page, 'POST', '/api/employer/jobs', { headers: { 'Idempotency-Key': KEY_POST }, body });
    assert.equal(posted.status, 201, 'the live post is accepted, status ' + posted.status + ' ' + JSON.stringify(posted.body));
    assert.equal(posted.body.replayed, false, 'the first post is not a replay');
    const id = posted.body.id;
    assert.equal(posted.body.employer_id, employerId, 'the job is returned for the approved company');

    // 3. Database: the job is live and posted; one job_credit ledger row (-1) for this job; the company has 0 left.
    const job = row(s.w, 'SELECT status, posted_at, closing_at, employer_id FROM jobs WHERE id = ?', id);
    assert.equal(job.status, 'live', 'the stored status is live');
    assert.ok(job.posted_at, 'a live job has posted_at');
    assert.equal(job.closing_at, '2026-12-31T23:59:59Z', 'the closing date is stored as the end of that day');
    const charge = row(s.w, "SELECT COUNT(*) n, COALESCE(SUM(delta), 0) total FROM employer_entitlement_ledger WHERE employer_id = ? AND kind = 'job_credit' AND ref = ?", employerId, id);
    assert.equal(charge.n, 1, 'exactly one job_credit ledger row for the job');
    assert.equal(charge.total, -1, 'the job_credit row is a -1 debit');
    assert.equal(row(s.w, 'SELECT job_credits FROM employer_entitlements WHERE employer_id = ?', employerId).job_credits, 0, 'the company has no credits left');

    // 4. Replay of the same key: 200, same id, no second charge, no second job.
    const replay = await inPage(page, 'POST', '/api/employer/jobs', { headers: { 'Idempotency-Key': KEY_POST }, body });
    assert.equal(replay.status, 200, 'the replay is answered 200, status ' + replay.status);
    assert.equal(replay.body.replayed, true, 'the replay says it is a replay');
    assert.equal(replay.body.id, id, 'the replay returns the same id');
    assert.equal(count(s.w, "SELECT COUNT(*) n FROM employer_entitlement_ledger WHERE employer_id = ? AND kind = 'job_credit'", employerId), 1, 'the replay adds no ledger row');
    assert.equal(count(s.w, 'SELECT COUNT(*) n FROM jobs WHERE title = ?', TITLE), 1, 'the replay adds no job row');

    // 5. A new key with no credit left: 409 no_job_credits, no job row, no ledger row, credits still 0.
    const refused = await inPage(page, 'POST', '/api/employer/jobs', { headers: { 'Idempotency-Key': KEY_NEW }, body: { ...body, title: 'Journey Eleven Second Role' } });
    assert.equal(refused.status, 409, 'a second job with no credit is refused, status ' + refused.status);
    assert.equal(refused.body.error, 'no_job_credits');
    assert.equal(count(s.w, "SELECT COUNT(*) n FROM jobs WHERE title = 'Journey Eleven Second Role'"), 0, 'the refused job has no row');
    assert.equal(count(s.w, "SELECT COUNT(*) n FROM employer_entitlement_ledger WHERE employer_id = ? AND kind = 'job_credit'", employerId), 1, 'the refused post adds no ledger row');
    assert.equal(row(s.w, 'SELECT job_credits FROM employer_entitlements WHERE employer_id = ?', employerId).job_credits, 0, 'credits stay at 0');

    // 6. Public reach: the public list carries the job, the job API returns it, the board lists it, and its page opens.
    const list = await s.w.fetch(new Request('https://greenjobs.ie/api/jobs?limit=1000', { headers: { 'CF-Connecting-IP': '203.0.113.77' } }));
    assert.equal(list.status, 200);
    assert.ok((await list.text()).includes(id), 'the public list carries the live job');
    const api = await page.request.get(`${s.origin('ie')}/api/jobs/${encodeURIComponent(id)}`);
    assert.equal(api.status(), 200, 'the job API answers 200, status ' + api.status());
    assert.equal((await api.json()).title, TITLE, 'the job API returns the posted title');

    await page.goto(`${s.origin('ie')}/ie/jobs/`);
    const rows = await page.$$eval('article.row', (els) => els.map((e) => e.dataset.id));
    assert.ok(rows.includes(id), 'the board lists the live job');

    const pageRes = await page.goto(`${s.origin('ie')}${pathOf(posted.body.url)}`);
    assert.equal(pageRes.status(), 200, 'the job page opens, status ' + pageRes.status());
    assert.match(await page.textContent('body'), new RegExp(TITLE), 'the job page shows the posted title');

    assert.deepEqual(serverErrors.filter((e) => !e.includes('/js/')), [], 'no 5xx');
  } finally {
    await page.close();
    await ctx.close();
    await s.close();
  }
});
