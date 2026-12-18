// Journey 6: a candidate applies directly on a job page with the apply form. The application row, its dedupe on a
// repeat submit, and the delivery status are asserted in the database. Synthetic fixtures only.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { chromium, startSite, row, count, seedJob, mailTo, SYNTHETIC_PDF } from './_helpers/harness.mjs';

const { browser, reason } = await chromium();
after(async () => { if (browser) await browser.close(); });

const JOB = 'ie:strat:9601';
const APPLICANT = 'journey06.applicant@example.test';
const EMPLOYER_TO = 'jobs.journey06@example.test';

test('journey 06: candidate submits a direct application; row and dedupe hold, nothing sent from the test', { skip: browser ? false : reason }, async () => {
  const s = await startSite({ seed: (w) => seedJob(w, { id: JOB, title: 'Direct Apply Technician', location: 'Cork', apply_mode: 'email', apply_email: EMPLOYER_TO }) });
  const ctx = await browser.newContext();
  // The form's ts is stamped by the browser (main.js Date.now()), but the Worker judges its age on the fixed world clock.
  // Put the browser on the world timeline, 60 s behind it, so the render age is real and above the 3 s floor.
  await ctx.clock.setSystemTime(new Date(s.w.clock.now.getTime() - 60_000));
  const page = await ctx.newPage();
  const serverErrors = [];
  page.on('response', (r) => { if (r.status() >= 500) serverErrors.push(`${r.request().method()} ${new URL(r.url()).pathname} ${r.status()}`); });
  try {
    // 1. Reach the job page from the board, the way a candidate does.
    await page.goto(`${s.origin('ie')}/ie/jobs/?q=technician`);
    await page.locator(`article.row[data-id="${JOB}"] h3 a`).click();
    await page.waitForLoadState('load');
    const form = page.locator('#apply-form');
    await form.waitFor();

    // 2. Fill and submit the form with synthetic details.
    await form.locator('[name=name]').fill('Journey Applicant');
    await form.locator('[name=email]').fill(APPLICANT);
    await form.locator('[name=phone]').fill('+353 1 555 0100');
    await form.locator('[name=cover_note]').fill('Synthetic cover note for the journey test.');
    await form.locator('input[name=cv]').setInputFiles({ name: 'synthetic-cv.pdf', mimeType: 'application/pdf', buffer: Buffer.from(SYNTHETIC_PDF) });
    await form.locator('#ap-consent').check();
    const [resp] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith('/api/apply') && r.request().method() === 'POST'),
      form.locator('button[type=submit]').click(),
    ]);
    const body = await resp.json().catch(() => ({}));
    assert.equal(resp.status(), 201, 'the first submit creates the application (201), got ' + resp.status() + ' ' + JSON.stringify(body).slice(0, 300));
    assert.equal(body.ok, true, 'response ok');
    assert.equal(body.status, 'received', 'response status is received');
    assert.ok(['queued', 'dry_run', 'sent'].includes(body.delivery), 'delivery is one of queued|dry_run|sent, got ' + body.delivery);

    // 3. The database holds exactly one application for the job and this applicant, with no raw CV contents.
    assert.equal(count(s.w, 'SELECT COUNT(*) n FROM applications WHERE job_id = ? AND applicant_email = ?', JOB, APPLICANT), 1,
      'one applications row for this job and applicant');
    const app = row(s.w, 'SELECT site, source, job_id, applicant_name, delivery_status, cv_key, dedupe_key FROM applications WHERE job_id = ?', JOB);
    assert.equal(app.site, 'ie');
    assert.equal(app.applicant_name, 'Journey Applicant');
    assert.ok(['pending', 'dry_run', 'sent', 'failed', 'imported'].includes(app.delivery_status), 'delivery_status is a valid enum value');
    assert.ok(app.cv_key, 'the CV is stored under cv_key');
    assert.ok(s.w.r2.objects.get(app.cv_key), 'the CV object exists in R2');
    assert.ok(app.dedupe_key, 'a dedupe key is set');

    // 4. A repeat submit of the same application is recognised, not duplicated.
    // Same hidden fields the page sent (including the render timestamp), so only the duplicate itself is under test.
    const hidden = await form.evaluate((f) => Object.fromEntries([...f.querySelectorAll('input[type=hidden]')].map((i) => [i.name, i.value])));
    const dup = await page.request.post(`${s.origin('ie')}/api/apply`, {
      headers: { Origin: s.origin('ie') },
      multipart: {
        ...hidden, name: 'Journey Applicant', email: APPLICANT, phone: '+353 1 555 0100',
        cover_note: 'Synthetic cover note for the journey test.', consent: 'yes',
        cv: { name: 'synthetic-cv.pdf', mimeType: 'application/pdf', buffer: Buffer.from(SYNTHETIC_PDF) },
      },
    });
    const dupBody = await dup.json().catch(() => ({}));
    assert.equal(dup.status(), 200, 'the repeat submit answers 200 (already received), got ' + dup.status());
    assert.equal(dupBody.status ?? dupBody.code, 'already_received', 'the repeat is reported as already_received');
    assert.equal(count(s.w, 'SELECT COUNT(*) n FROM applications WHERE job_id = ? AND applicant_email = ?', JOB, APPLICANT), 1,
      'the repeat did not create a second row');

    // 5. Mail. The recording transport captures every send in-process (nothing leaves the test world). The product
    // routes an email-mode application to the employer: exactly one application mail, for this applicant, and the
    // repeat submit above must not send a second one. The applicant gets no mail from the submit.
    const employerMail = mailTo(s.w, EMPLOYER_TO);
    assert.equal(employerMail.length, 1, 'exactly one application mail reached the employer recorder, got ' + employerMail.length);
    assert.ok(JSON.stringify(employerMail[0].payload).includes('Journey Applicant'), 'the employer mail carries this applicant');
    assert.equal(mailTo(s.w, APPLICANT).length, 0, 'no mail was recorded to the applicant from the submit');

    assert.deepEqual(serverErrors.filter((e) => !e.includes('/js/')), [], 'no 5xx');
  } finally {
    await page.close();
    await ctx.close();
    await s.close();
  }
});
