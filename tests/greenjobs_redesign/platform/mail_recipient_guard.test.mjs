// Staging-only recipient guard (src/mail.js refusedRecipients, 2 Dec 2026): with MAIL_RECIPIENT_ALLOWLIST set, a live
// send to any address outside it is refused before the transport, ledgered as audit_log 'mail.refused', never retried.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { applyRequest, makeWorld, NOW, seedJob, workerModule } from './helpers.mjs';

const LIVE = { DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', MAIL_PROVIDER: 'resend', RESEND_API_KEY: 'test-key', MAIL_FROM: 'GreenJobs <applications@send.greenjobs.ie>', MAIL_DAILY_CAP: '20' };
const ALLOW = 'ops-a@example.org, Ops-B@example.org';

test('guard: unset = no guard (production behaviour unchanged)', async () => {
  const { refusedRecipients, recipientAllowlist } = await workerModule('mail.js');
  assert.equal(recipientAllowlist({}), null);
  assert.equal(recipientAllowlist({ MAIL_RECIPIENT_ALLOWLIST: '  ' }), null);
  assert.deepEqual(refusedRecipients({}, { to: ['anyone@example.com'] }), []);
});

test('guard: to / cc / bcc all checked, case-insensitive, display names stripped; no recipient = refused', async () => {
  const { refusedRecipients } = await workerModule('mail.js');
  const env = { MAIL_RECIPIENT_ALLOWLIST: ALLOW };
  assert.deepEqual(refusedRecipients(env, { to: ['OPS-A@example.org'] }), []);
  assert.deepEqual(refusedRecipients(env, { to: ['Ops <ops-b@example.org>'] }), []);
  assert.deepEqual(refusedRecipients(env, { to: ['ops-a@example.org'], bcc: 'x@example.com' }), ['x@example.com']);
  assert.deepEqual(refusedRecipients(env, { to: ['ops-a@example.org'], cc: ['ops-a@example.org.evil.com'] }), ['ops-a@example.org.evil.com']);
  assert.deepEqual(refusedRecipients(env, {}), ['(none)']);
});

test('guard: deliver() refuses an off-list sign-in mail before the transport and ledgers mail.refused', async () => {
  const w = await makeWorld({ ...LIVE, MAIL_RECIPIENT_ALLOWLIST: ALLOW });
  const { createMailer } = await workerModule('mail.js');
  const calls = [];
  const mailer = createMailer({ transport: async (p) => { calls.push(p); return { ok: true, status: 200 }; } });
  const off = await mailer.deliver(w.env, w.db, { to: ['stranger@example.com'], subject: 'Sign in' }, { idempotencyKey: 'acct-signin:x', now: NOW });
  assert.deepEqual(off, { status: 'refused', reason: 'recipient_not_allowlisted' });
  assert.equal(calls.length, 0, 'never handed to the provider');
  const rows = w.db.q("SELECT action, entity_id, detail_json FROM audit_log WHERE action LIKE 'mail.%' OR action = 'delivery.failed'");
  assert.deepEqual(rows.map((r) => r.action), ['mail.refused'], 'no mail.send, no delivery.failed alert');
  assert.ok(!rows[0].detail_json.includes('stranger'), 'no address in the ledger');
  const on = await mailer.deliver(w.env, w.db, { to: ['ops-a@example.org'], subject: 'Sign in' }, { idempotencyKey: 'acct-signin:y', now: NOW });
  assert.equal(on.status, 'sent');
  assert.equal(calls.length, 1);
});

test('guard: the real apply path to an off-list inbox is refused, stored dry_run (no retry), transport untouched', async () => {
  const w = await makeWorld({ ...LIVE, MAIL_RECIPIENT_ALLOWLIST: ALLOW });
  seedJob(w, { id: 'ie:strat:4242' });
  const r = await w.fetch(applyRequest({ job_id: 'ie:strat:4242' }));
  assert.equal(r.status, 201);
  assert.equal(w.mail.calls.length, 0);
  assert.equal(w.db.q('SELECT delivery_status FROM applications')[0].delivery_status, 'dry_run');
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'mail.refused' AND entity = 'application'")[0].n, 1);
});

test('guard: resendTransport itself refuses (list stream / expiry path) without calling fetch', async () => {
  const { resendTransport } = await workerModule('mail.js');
  let fetched = 0;
  const t = resendTransport(async () => { fetched++; return { ok: true, status: 200 }; });
  const env = { ...LIVE, MAIL_RECIPIENT_ALLOWLIST: ALLOW };
  assert.deepEqual(await t({ to: ['stranger@example.com'] }, env, 'k'), { ok: false, status: 0, refused: true });
  assert.equal(fetched, 0);
  assert.equal((await t({ to: ['ops-a@example.org'] }, env, 'k2')).ok, true);
  assert.equal(fetched, 1);
});
