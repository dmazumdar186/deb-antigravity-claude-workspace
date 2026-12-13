// H20 (12 Dec 2026): two prod alerts said "application delivery failed" and promised a cron retry, but both were
// account mails (acct-register:, acct-noacct:) that the cron never retries. The alert must say what failed, must not
// promise a retry it will not make, and carries the provider's HTTP status; the audit row shape is unchanged.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { NOW, makeWorld, workerModule } from './helpers.mjs';

const { createMailer, buildAlertEmail, isApplicationKey } = await workerModule('mail.js');

const LIVE = { DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', OPS_ALERT_EMAIL: 'ops@greenjobs.ie' };

test('H20 application keys keep the application label and the retry line', () => {
  for (const key of ['ie:apply:169d0000', 'uk:apply:1b090000']) {
    assert.equal(isApplicationKey(key), true);
    const m = buildAlertEmail({ MAIL_FROM: 'GreenJobs <noreply@greenjobs.ie>', OPS_ALERT_EMAIL: 'ops@greenjobs.ie' }, key, 'provider', 503);
    assert.equal(m.subject, 'GreenJobs: application delivery failed (provider)');
    assert.match(m.text, /Application id: /);
    assert.match(m.text, /provider HTTP 503/);
    assert.match(m.text, /cron retries every 10 minutes/);
  }
});

test('H20 account keys say "account email" and never promise a retry', () => {
  for (const key of ['acct-register:410798c3', 'acct-noacct:a5e5ed0d', 'acct-help:00', 'acct-reg-existing:00', 'acct-signin:00']) {
    assert.equal(isApplicationKey(key), false);
    const m = buildAlertEmail({ MAIL_FROM: 'x <noreply@greenjobs.ie>', OPS_ALERT_EMAIL: 'ops@greenjobs.ie' }, key, 'provider', 422);
    assert.equal(m.subject, 'GreenJobs: account email delivery failed (provider)');
    assert.doesNotMatch(m.text, /cron retries/);
    assert.match(m.text, /not retried automatically/);
    assert.match(m.text, /Mail key: acct-/);
  }
  const other = buildAlertEmail({ MAIL_FROM: 'x <noreply@greenjobs.ie>', OPS_ALERT_EMAIL: 'ops@greenjobs.ie' }, 'uk:nl:60fafd9', 'timeout');
  assert.equal(other.subject, 'GreenJobs: email delivery failed (timeout)');
  assert.doesNotMatch(other.text, /HTTP/);
  // A key that merely contains ':apply:' later on is not an application.
  assert.equal(isApplicationKey('acct-register:ie:apply:x'), false);
  assert.equal(isApplicationKey(undefined), false);
});

test('H20 a provider error on an account mail: one unchanged row, one correctly labelled alert, no PII', async () => {
  const w = await makeWorld();
  Object.assign(w.env, LIVE);
  const sent = [];
  const transport = async (payload, env, key) => {
    if (key.startsWith('alert:')) {
      sent.push(payload);
      return { ok: true, status: 200 };
    }
    return { ok: false, status: 429 };
  };
  const mailer = createMailer({ transport });
  const payload = { from: 'GreenJobs <noreply@greenjobs.ie>', to: ['aoife.murphy@example.ie'], subject: 'Confirm', text: 'x' };
  const key = 'acct-register:410798c3df7607a5';
  const r = await mailer.deliver(w.env, w.db, payload, { idempotencyKey: key, now: NOW, kind: 'account' });
  assert.equal(r.status, 'failed');
  assert.equal(r.reason, 'provider');
  const rows = w.db.q("SELECT entity_id, detail_json FROM audit_log WHERE action = 'delivery.failed'");
  assert.deepEqual(rows, [{ entity_id: key, detail_json: '{"reason":"provider"}' }]);
  assert.equal(sent.length, 1);
  assert.equal(sent[0].subject, 'GreenJobs: account email delivery failed (provider)');
  assert.match(sent[0].text, /provider HTTP 429/);
  assert.doesNotMatch(JSON.stringify(sent[0]), /aoife|murphy|example\.ie/i, 'alert carries the key only');
  // Same key again: no second row, no second alert.
  await mailer.deliver(w.env, w.db, payload, { idempotencyKey: key, now: NOW, kind: 'account' });
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'delivery.failed'")[0].n, 1);
  assert.equal(sent.length, 1);
});

test('H20 a transport without a status: unchanged row, alert without an HTTP line {"reason":"provider"}', async () => {
  const w = await makeWorld();
  Object.assign(w.env, LIVE);
  const mailer = createMailer({ transport: async (p, e, key) => (key.startsWith('alert:') ? { ok: true, status: 200 } : { ok: false }) });
  const payload = { from: 'GreenJobs <noreply@greenjobs.ie>', to: ['a@example.ie'], subject: 'S', text: 'x' };
  await mailer.deliver(w.env, w.db, payload, { idempotencyKey: 'acct-noacct:a5e5', now: NOW, kind: 'account' });
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'mail.send' AND entity = 'alert'")[0].n, 1);
  assert.equal(w.db.q("SELECT detail_json FROM audit_log WHERE action = 'delivery.failed'")[0].detail_json, '{"reason":"provider"}');
});
