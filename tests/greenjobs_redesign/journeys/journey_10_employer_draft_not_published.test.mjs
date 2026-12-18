// Journey 10: an approved employer saves a vacancy as a DRAFT (the console's status "Draft" is its only preview path; no
// separate preview endpoint exists). The draft is stored for its employer and is never published: it is absent from the
// public API and the public board, and its public job page is 404. A live control job proves the board really renders
// rows, so the absence checks are not passing on an empty page. The draft's credit charge is observed and reported, and
// the test asserts only that the ledger and the entitlement agree. Synthetic data only; nothing is sent.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { chromium, startSite, registerApprovedCompany, inPage, seedJob, seedFacets, row, count } from './_helpers/harness.mjs';

const { browser, reason } = await chromium();
after(async () => { if (browser) await browser.close(); });

const EMAIL = 'journey10.employer@example.test';
const TITLE = 'Draft Only Wind Vacancy';
const CONTROL_ID = 'ie:strat:1001';
const CONTROL_TITLE = 'Control Wind Technician';

test('journey 10: an approved employer saves a draft; the draft is stored, visible to its employer, and never published', { skip: browser ? false : reason }, async () => {
  const s = await startSite({});
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const serverErrors = [];
  page.on('response', (r) => { if (r.status() >= 500) serverErrors.push(`${r.request().method()} ${new URL(r.url()).pathname} ${r.status()}`); });
  try {
    seedJob(s.w, { id: CONTROL_ID, title: CONTROL_TITLE, location: 'Cork', sectors: ['Wind energy'], posted_at: '2026-11-07T09:00:00Z' });
    seedFacets(s.w, CONTROL_ID, { sectors: ['Wind energy'], regions: ['Cork'], loc_class: 'ie' });

    // 1. The company is approved with 1 credit (approval through the staff route).
    const { employerId, approval } = await registerApprovedCompany(page, s, { email: EMAIL, company: 'Synthetic Wind Drafts Ltd', credits: 1 });
    assert.equal(approval.status, 200, 'approval is accepted, status ' + approval.status);

    // 2. Save the vacancy as a draft.
    const KEY = '5f1c2a10-0010-4000-8000-000000000010'; // the Worker requires a UUID Idempotency-Key
    const body = { title: TITLE, location: 'Cork', description: 'Synthetic draft vacancy, never published.', sectors: ['Wind energy'], status: 'draft' };
    const made = await inPage(page, 'POST', '/api/employer/jobs', { headers: { 'Idempotency-Key': KEY }, body });
    assert.equal(made.status, 201, 'the draft is saved, status ' + made.status + ' ' + JSON.stringify(made.body));
    const id = made.body.id;
    assert.ok(id, 'the draft has an id');

    // 3. Database: the row is a draft, never published, and belongs to the company.
    const job = row(s.w, 'SELECT status, posted_at, employer_id FROM jobs WHERE id = ?', id);
    assert.ok(job, 'one jobs row exists for the draft');
    assert.equal(job.status, 'draft', 'the stored status is draft');
    assert.equal(job.posted_at, null, 'a draft has no posted_at');
    assert.equal(job.employer_id, employerId, 'the draft belongs to the approved company');

    // 4. Credits: observed, then checked for consistency only. The draft currently draws a credit (employer.js charges
    //    before the batch whatever the status), so the test records the observation and asserts ledger == entitlement.
    const charge = row(s.w, "SELECT COUNT(*) n, COALESCE(SUM(delta), 0) total FROM employer_entitlement_ledger WHERE employer_id = ? AND ref = ?", employerId, id);
    const ent = row(s.w, 'SELECT job_credits FROM employer_entitlements WHERE employer_id = ?', employerId);
    console.log(`OBSERVATION journey 10: draft ledger rows for ref=${id}: ${charge.n}, total delta ${charge.total}; credits left ${ent.job_credits}`);
    assert.equal(ent.job_credits, 1 + charge.total, 'the entitlement equals the starting 1 credit plus the ledger total for this draft');

    // 5. Replaying the same Idempotency-Key gives the same draft: no second row, no second charge.
    const replay = await inPage(page, 'POST', '/api/employer/jobs', { headers: { 'Idempotency-Key': KEY }, body });
    assert.equal(replay.status, 200, 'the replay is answered 200, status ' + replay.status);
    assert.equal(replay.body.replayed, true);
    assert.equal(replay.body.id, id, 'the replay returns the same id');
    assert.equal(count(s.w, 'SELECT COUNT(*) n FROM jobs WHERE title = ?', TITLE), 1, 'the replay adds no second draft row');
    assert.equal(count(s.w, 'SELECT COUNT(*) n FROM employer_entitlement_ledger WHERE employer_id = ? AND ref = ?', employerId, id), charge.n, 'the replay adds no ledger row');

    // 6. The employer sees its own draft in the console API, with status draft.
    const mine = await inPage(page, 'GET', '/api/employer/jobs');
    assert.equal(mine.status, 200, 'the console list answers 200');
    assert.ok(JSON.stringify(mine.body).includes(id), 'the employer can see its draft');

    // 7. Not published: absent from the public API, the job URL is 404, and the public board lists only the live control.
    const list = await s.w.fetch(new Request('https://greenjobs.ie/api/jobs?limit=1000', { headers: { 'CF-Connecting-IP': '203.0.113.77' } }));
    const listText = await list.text();
    assert.equal(list.status, 200, 'the public list answers 200');
    assert.ok(listText.includes(CONTROL_ID), 'the public list carries the live control job (the list is not empty)');
    assert.ok(!listText.includes(id), 'the draft is absent from the public list');
    const direct = await page.request.get(`${s.origin('ie')}/api/jobs/${encodeURIComponent(id)}`);
    assert.equal(direct.status(), 404, 'the draft job URL is 404, status ' + direct.status());

    await page.goto(`${s.origin('ie')}/ie/jobs/`);
    const rows = await page.$$eval('article.row', (els) => els.map((e) => e.dataset.id));
    assert.ok(rows.includes(CONTROL_ID), 'the public board renders the live control row');
    assert.ok(!rows.includes(id), 'the public board does not list the draft');
    assert.doesNotMatch(await page.textContent('body'), new RegExp(TITLE), 'the draft title does not appear on the public board');

    assert.deepEqual(serverErrors.filter((e) => !e.includes('/js/')), [], 'no 5xx');
  } finally {
    await page.close();
    await ctx.close();
    await s.close();
  }
});
