// Journey 8: a candidate creates a job alert from the home page, confirms it from the mail link (double opt-in), gets a
// digest through the scheduled hook, then unsubscribes from the digest link. Every state is read from the database.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { chromium, startSite, mailLink, mailTo, row, count, seedJob, seedFacets } from './_helpers/harness.mjs';

const { browser, reason } = await chromium();
after(async () => { if (browser) await browser.close(); });

const EMAIL = 'journey08.alert@example.test';
const JOB = 'ie:strat:9801';
const JOB_NEW = 'ie:strat:9802';
const sha256 = (s) => createHash('sha256').update(s).digest('hex');

test('journey 08: candidate creates, confirms and unsubscribes from a job alert', { skip: browser ? false : reason }, async () => {
  const s = await startSite({
    // LIST_MAIL_SIGNING_KEY: synthetic test value (>= 32 chars, listmail/core.js:47); the alert route refuses without it.
    // The list stream has its own key name (mail.js streamConfig 'list'). Placeholder only: the recorder transport
    // captures the payload and nothing is sent.
    env: {
      ALERTS_ENABLED: '1', LIST_MAIL_SIGNING_KEY: 'journey08-test-list-signing-key-0123456789',
      RESEND_ALERTS_API_KEY: 'recorder-only-placeholder',
      // Sender for list mail (listmail/core.js:116); without it the send fails with no_sender before the recorder.
      LIST_FROM_IE: 'GreenJobs Alerts <alerts@greenjobs.ie>',
    },
    liveApi: true,
    seed: (w) => {
      seedJob(w, { id: JOB, title: 'Wind Alert Engineer', location: 'Cork', sectors: ['Wind energy'] });
      seedFacets(w, JOB, { sectors: ['Wind energy'], regions: ['Cork'], loc_class: 'ie' });
    },
  });
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const serverErrors = [];
  page.on('response', (r) => { if (r.status() >= 500) serverErrors.push(`${r.request().method()} ${new URL(r.url()).pathname} ${r.status()}`); });
  try {
    // 1. Create the alert from the home page form (the JS posts to /api/alerts?site=ie).
    await page.goto(`${s.origin('ie')}/ie/#h-alert`);
    await page.fill('#al-email', EMAIL);
    const [alertResp] = await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/alerts') && r.request().method() === 'POST'),
      page.click('form[data-signup="alerts"] button[type=submit]'),
    ]);
    assert.equal(alertResp.status(), 202, 'the alert POST is accepted (202), status ' + alertResp.status());
    assert.deepEqual(await alertResp.json(), { ok: true, next: 'check_email' }, 'the response tells the page to check email');

    const pending = row(s.w, "SELECT id, status, frequency, confirm_token_hash, consent_at FROM alert_subscriptions WHERE site = 'ie' AND email_norm = ?", EMAIL);
    assert.ok(pending, 'one alert_subscriptions row exists for the address');
    assert.equal(pending.status, 'pending', 'the alert waits for confirmation');
    assert.equal(pending.frequency, 'daily', 'the alert is a daily digest');
    assert.equal(pending.consent_at, null, 'no consent is recorded before the mail link is used');
    assert.equal(count(s.w, "SELECT COUNT(*) n FROM alert_subscriptions WHERE email_norm = ?", EMAIL), 1, 'exactly one alert row for the address');

    // 2. The confirmation mail carries a one-time link; only its hash is stored.
    const confirmMails = mailTo(s.w, EMAIL);
    assert.equal(confirmMails.length, 1, 'one confirmation mail is sent to the candidate');
    const confirmPath = mailLink(s.w, '/api/alerts/confirm?t=');
    const token = new URL(s.origin('ie') + confirmPath).searchParams.get('t');
    assert.ok(token && token.length > 20, 'the confirm link carries a token');
    assert.equal(pending.confirm_token_hash, sha256(token), 'the database stores the SHA-256 of the token, never the token');

    // 3. Confirm through the page (GET shows the button, POST activates).
    await page.goto(s.origin('ie') + confirmPath);
    await Promise.all([page.waitForLoadState('load'), page.click('form[action="/api/alerts/confirm"] button[type=submit]')]);
    assert.match(await page.textContent('body'), /Job alert confirmed/, 'the confirm page says the alert is confirmed');
    const active = row(s.w, 'SELECT status, consent_at, confirm_token_hash FROM alert_subscriptions WHERE id = ?', pending.id);
    assert.equal(active.status, 'active', 'the alert is active after confirmation');
    assert.ok(active.consent_at, 'consent time is recorded');
    assert.equal(active.confirm_token_hash, null, 'the one-time confirm hash is cleared');

    // 4. Confirming the same link again does not reactivate or duplicate anything.
    const again = await page.request.post(`${s.origin('ie')}/api/alerts/confirm`, { form: { t: token } });
    assert.equal(count(s.w, 'SELECT COUNT(*) n FROM alert_subscriptions WHERE email_norm = ?', EMAIL), 1, 'a second confirm creates no duplicate row');
    assert.equal(row(s.w, 'SELECT status FROM alert_subscriptions WHERE id = ?', pending.id).status, 'active', 'the alert stays active');
    assert.ok([200, 400].includes(again.status()), 'the replayed link is answered, status ' + again.status());

    // 5. Invalid input never creates a row: missing consent and a bad address are refused by the Worker.
    const noConsent = await page.request.post(`${s.origin('ie')}/api/alerts?site=ie`, {
      headers: { 'Content-Type': 'application/json' }, data: { email: 'journey08.noconsent@example.test', consent: false },
    });
    assert.equal(noConsent.status(), 400, 'an alert without consent is refused');
    assert.equal((await noConsent.json()).error, 'consent_required');
    const badMail = await page.request.post(`${s.origin('ie')}/api/alerts?site=ie`, {
      headers: { 'Content-Type': 'application/json' }, data: { email: 'not-an-email', consent: true },
    });
    assert.equal(badMail.status(), 400, 'a malformed address is refused');
    assert.equal(count(s.w, "SELECT COUNT(*) n FROM alert_subscriptions WHERE email_norm IN ('journey08.noconsent@example.test','not-an-email')"), 0,
      'refused requests create no alert rows');

    // 6. The digest only carries jobs posted after the alert's last digest (set at confirmation, 10:00Z). Post a new
    // job at 11:00Z, move the world clock to 12:00Z, then run the scheduled hook. The seeded job (2026-11-01) must not appear.
    seedJob(s.w, { id: JOB_NEW, title: 'Onshore Wind Digest Engineer', location: 'Cork', sectors: ['Wind energy'], posted_at: '2026-11-07T11:00:00Z' });
    seedFacets(s.w, JOB_NEW, { sectors: ['Wind energy'], regions: ['Cork'], loc_class: 'ie' });
    s.w.advance(2 * 60 * 60 * 1000);
    const before = mailTo(s.w, EMAIL).length;
    await s.w.handler.scheduled({}, s.w.env, {});
    const digests = mailTo(s.w, EMAIL).slice(before);
    assert.ok(digests.length >= 1, 'the scheduled hook sends a digest to the active alert');
    const digestBody = digests.map((m) => `${m.payload?.text || ''}\n${m.payload?.html || ''}`).join('\n');
    assert.ok(digestBody.includes('Onshore Wind Digest Engineer'), 'the digest names the job posted after confirmation');
    assert.ok(!digestBody.includes('Wind Alert Engineer'), 'the digest does not resend the job posted before confirmation');
    const unsubPath = mailLink(s.w, '/api/alerts/unsubscribe?t=');

    // 7. Unsubscribe from the digest link: the alert stops and the address is suppressed.
    await page.goto(s.origin('ie') + unsubPath);
    assert.equal(row(s.w, 'SELECT status FROM alert_subscriptions WHERE id = ?', pending.id).status, 'unsubscribed', 'the alert is unsubscribed');
    assert.equal(count(s.w, "SELECT COUNT(*) n FROM list_suppression WHERE site = 'ie' AND reason = 'alerts_unsubscribed'"), 1,
      'the address is suppressed for alerts');

    // 8. A later scheduled run sends nothing more to the unsubscribed address.
    const sentBeforeRerun = mailTo(s.w, EMAIL).length;
    await s.w.handler.scheduled({}, s.w.env, {});
    assert.equal(mailTo(s.w, EMAIL).length, sentBeforeRerun, 'no mail after unsubscribe');

    assert.deepEqual(serverErrors.filter((e) => !e.includes('/js/')), [], 'no 5xx');
  } finally {
    await page.close();
    await ctx.close();
    await s.close();
  }
});
