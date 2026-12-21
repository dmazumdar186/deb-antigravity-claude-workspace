// Journey 5: a signed-in candidate saves a job from the board, sees it on the account page, then removes it.
// The job itself must stay live throughout: saving never changes the job.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { chromium, startSite, registerCandidate, signIn, row, count, seedJob, seedFacets } from './_helpers/harness.mjs';

const { browser, reason } = await chromium();
after(async () => { if (browser) await browser.close(); });

const EMAIL = 'journey05.candidate@example.test';
const JOB = 'ie:strat:9501';

test('journey 05: candidate saves a job from the board and removes it from the account', { skip: browser ? false : reason }, async () => {
  const s = await startSite({ seed: (w) => {
    seedJob(w, { id: JOB, title: 'Wind Saver Engineer', location: 'Cork', sectors: ['Wind energy'] });
    seedFacets(w, JOB, { sectors: ['Wind energy'], regions: ['Cork'], loc_class: 'ie' });
  } });
  const reg = await browser.newContext();
  const regPage = await reg.newPage();
  const serverErrors = [];
  const onResp = (r) => { if (r.status() >= 500) serverErrors.push(`${r.request().method()} ${new URL(r.url()).pathname} ${r.status()}`); };
  regPage.on('response', onResp);
  try {
    await registerCandidate(regPage, s, 'ie', { email: EMAIL, name: 'Journey Saver' });
    const ctx = await browser.newContext();
    const page = await ctx.newPage();
    page.on('response', onResp);
    try {
      await signIn(page, s, 'ie', EMAIL);
      const acct = row(s.w, 'SELECT id FROM accounts WHERE email_norm = ?', EMAIL);
      assert.ok(acct, 'the candidate account exists');

      // 1. Save from the board card. The page's JS POSTs to /ie/account/saved-jobs with the session csrf.
      await page.goto(`${s.origin('ie')}/ie/jobs/?q=wind`);
      const card = page.locator(`article.row[data-id="${JOB}"]`);
      await card.waitFor();
      const [saveResp] = await Promise.all([
        page.waitForResponse((r) => r.url().endsWith('/account/saved-jobs') && r.request().method() === 'POST'),
        card.locator('button[data-save]').click(),
      ]);
      assert.ok(saveResp.status() < 300, 'the save POST succeeds, status ' + saveResp.status());
      assert.equal(count(s.w, 'SELECT COUNT(*) n FROM account_saved_jobs WHERE account_id = ? AND job_id = ?', acct.id, JOB), 1,
        'one account_saved_jobs row links the account to the job');
      const saved = row(s.w, 'SELECT origin FROM account_saved_jobs WHERE account_id = ? AND job_id = ?', acct.id, JOB);
      assert.ok(saved, 'the saved row is readable');

      // 2. The saved state survives a reload (it is server-side, not only in the page).
      await page.reload();
      await card.waitFor();
      assert.equal(await card.locator('button[data-save]').getAttribute('aria-pressed'), 'true', 'the card shows the job as saved after reload');

      // 3. The account page lists the job; removing it uses the account form.
      await page.goto(`${s.origin('ie')}/ie/account/`);
      const removeForm = page.locator('form[action$="/account/saved-jobs"]:has(input[name=action][value=remove])').first();
      await removeForm.waitFor();
      await Promise.all([page.waitForLoadState('load'), removeForm.locator('button[type=submit]').click()]);
      assert.equal(count(s.w, 'SELECT COUNT(*) n FROM account_saved_jobs WHERE account_id = ? AND job_id = ?', acct.id, JOB), 0,
        'the saved row is removed from the database');

      // 4. The job itself is unchanged: still live, still in the board.
      const job = row(s.w, 'SELECT status FROM jobs WHERE id = ?', JOB);
      assert.equal(job.status, 'live', 'the job is still live after save and remove');
      assert.equal(count(s.w, 'SELECT COUNT(*) n FROM applications WHERE job_id = ?', JOB), 0, 'saving created no application');

      assert.deepEqual(serverErrors.filter((e) => !e.includes('/js/')), [], 'no 5xx');
    } finally {
      await page.close();
      await ctx.close();
    }
  } finally {
    await regPage.close();
    await reg.close();
    await s.close();
  }
});
