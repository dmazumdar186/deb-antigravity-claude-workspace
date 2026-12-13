// Journey 9: an employer registers a SYNTHETIC company through the real register-company page, confirms its address from
// the mail link, waits as pending (no posting), and is approved by staff through the admin route. Approval is replayed to
// prove it has no second effect. Every state is read from the database; approval is the staff route, never a live purchase.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { chromium, startSite, registerApprovedCompany, approveCompany, inPage, mailTo, row, count } from './_helpers/harness.mjs';

const { browser, reason } = await chromium();
after(async () => { if (browser) await browser.close(); });

const EMAIL = 'journey09.employer@example.test';

test('journey 09: employer registers, waits pending, staff approve with credits; replay has no second effect', { skip: browser ? false : reason }, async () => {
  const s = await startSite({});
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const serverErrors = [];
  page.on('response', (r) => { if (r.status() >= 500) serverErrors.push(`${r.request().method()} ${new URL(r.url()).pathname} ${r.status()}`); });
  try {
    // 1. Register in the browser, confirm the address from the recorded link. The company is pending.
    const { employerId } = await registerApprovedCompany(page, s, { email: EMAIL, company: 'Synthetic Wind Ltd', credits: null });
    const reg = row(s.w, 'SELECT employer_id, status, decided_by, decided_at FROM employer_registrations WHERE email_norm = ?', EMAIL);
    assert.ok(reg, 'one employer_registrations row exists for the address');
    assert.equal(reg.status, 'pending', 'a verified new company waits for staff approval');
    assert.equal(reg.decided_by, null, 'no staff decision is recorded yet');
    const pendingEnt = row(s.w, 'SELECT job_credits, pending FROM employer_entitlements WHERE employer_id = ?', employerId);
    assert.ok(pendingEnt, 'an entitlements row exists for the company');
    assert.equal(pendingEnt.pending, 1, 'the entitlement is flagged pending');
    assert.equal(pendingEnt.job_credits, 0, 'a new company starts with 0 job credits (register.js NEW_EMPLOYER_JOB_CREDITS)');
    assert.equal(count(s.w, 'SELECT COUNT(*) n FROM employer_entitlement_ledger WHERE employer_id = ?', employerId), 0, 'no ledger row before approval');

    // 2. While pending the posting API refuses; no job row is created.
    const early = await inPage(page, 'POST', '/api/employer/jobs', {
      headers: { 'Idempotency-Key': '5f1c2a10-0009-4000-8000-000000000009' }, // a UUID, as the Worker requires
      body: { title: 'Too Early Wind Role', location: 'Cork', description: 'Synthetic role, pending company.', sectors: ['Wind energy'], status: 'live', closing: '2026-12-20' },
    });
    assert.equal(early.status, 403, 'a pending company cannot post, status ' + early.status);
    assert.equal(early.body.error, 'pending_approval');
    assert.equal(count(s.w, "SELECT COUNT(*) n FROM jobs WHERE title = 'Too Early Wind Role'"), 0, 'the refused post creates no job');

    // 3. Staff approve with 2 credits through the admin route.
    const mailBefore = mailTo(s.w, EMAIL).length;
    const approval = await approveCompany(s, employerId, 2);
    assert.equal(approval.status, 200, 'approval is accepted, status ' + approval.status);
    assert.equal(approval.body.status, 'approved');
    assert.equal(approval.body.job_credits, 2);
    assert.equal(approval.body.employer_id, employerId);
    const approved = row(s.w, 'SELECT status, decided_by, decided_at FROM employer_registrations WHERE employer_id = ?', employerId);
    assert.equal(approved.status, 'approved', 'the registration is approved in the database');
    assert.ok(approved.decided_by, 'the decision records who decided');
    assert.ok(approved.decided_at, 'the decision records when');
    const ent = row(s.w, 'SELECT job_credits, pending FROM employer_entitlements WHERE employer_id = ?', employerId);
    assert.equal(ent.job_credits, 2, 'the approved credits are on the entitlement');
    assert.equal(ent.pending, 0, 'the pending flag is cleared');
    const adjust = row(s.w, "SELECT COUNT(*) n, COALESCE(SUM(delta), 0) total FROM employer_entitlement_ledger WHERE employer_id = ? AND kind = 'adjust'", employerId);
    assert.equal(adjust.n, 1, 'exactly one adjust ledger row records the grant');
    assert.equal(adjust.total, 2, 'the adjust row carries the +2 grant');
    const approvalMails = mailTo(s.w, EMAIL).slice(mailBefore);
    assert.equal(approvalMails.length, 1, 'one approval mail goes to the company');
    assert.match(`${approvalMails[0].payload.text || ''}${approvalMails[0].payload.html || ''}`, /approved/i, 'the approval mail says the company is approved');

    // 4. Replaying the approval changes nothing: 409, one ledger row, no second mail.
    const replay = await approveCompany(s, employerId, 2);
    assert.equal(replay.status, 409, 'a second approval is refused, status ' + replay.status);
    assert.equal(replay.body.error, 'already_decided');
    assert.equal(count(s.w, "SELECT COUNT(*) n FROM employer_entitlement_ledger WHERE employer_id = ? AND kind = 'adjust'", employerId), 1, 'the replay adds no ledger row');
    assert.equal(row(s.w, 'SELECT job_credits FROM employer_entitlements WHERE employer_id = ?', employerId).job_credits, 2, 'credits unchanged by the replay');
    assert.equal(mailTo(s.w, EMAIL).length, mailBefore + 1, 'the replay sends no second approval mail');

    // 5. The company console opens for the approved company (signed in by the verify step) and shows no pending notice.
    const res = await page.goto(`${s.origin('ie')}/ie/employer/`);
    assert.equal(res.status(), 200, 'the console answers 200 for an approved company');
    assert.doesNotMatch(await page.textContent('body'), /Waiting for approval/, 'the console no longer says the company is pending');

    assert.deepEqual(serverErrors.filter((e) => !e.includes('/js/')), [], 'no 5xx');
  } finally {
    await page.close();
    await ctx.close();
    await s.close();
  }
});
