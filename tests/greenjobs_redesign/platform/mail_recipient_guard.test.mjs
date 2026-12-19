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

// ---------- staging allow-list lane (operator 19 Dec 2026) ----------
const STG = { DRY_RUN: '1', LIVE_CONFIRM: '', MAIL_PROVIDER: 'none', RESEND_API_KEY: 'test-key', MAIL_FROM: 'GreenJobs <no-reply@send.greenjobs.ie>',
  MAIL_DAILY_CAP: '0', MAIL_ALLOWLIST_LIVE: '1', MAIL_ALLOWLIST_DAILY_CAP: '20',
  MAIL_RECIPIENT_ALLOWLIST: 'debanjan@prodcraft.fyi,debolshop+gj@gmail.com',
  STAFF_EMAILS: 'accounts@gaiatalent.com,debanjan@prodcraft.fyi,diana@greenjobs.ie,keith@gaiatalent.com,rashieda.ely@greenjobs.ie,rashieda@greenjobs.ie' };

test('lane: member mail goes ONLY to the non-staff test identity; staff and strangers stay dry_run', async () => {
  const w = await makeWorld(STG);
  const { createMailer } = await workerModule('mail.js');
  const calls = [];
  const mailer = createMailer({ transport: async (p) => { calls.push(p); return { ok: true, status: 200 }; } });
  const send = (to, k) => mailer.deliver(w.env, w.db, { to: [to], subject: 'Sign in' }, { idempotencyKey: `acct-signin:${k}`, now: NOW });
  assert.equal((await send('DebolShop+gj@gmail.com', 'a')).status, 'sent');
  for (const [i, to] of ['debanjan@prodcraft.fyi', 'keith@gaiatalent.com', 'stranger@example.com', 'debolshop@gmail.com'].entries()) {
    assert.equal((await send(to, `b${i}`)).status, 'dry_run', to);
  }
  const mixed = await mailer.deliver(w.env, w.db, { to: ['debolshop+gj@gmail.com'], cc: ['x@example.com'], subject: 's' }, { idempotencyKey: 'acct-signin:c', now: NOW });
  assert.equal(mixed.status, 'dry_run');
  const app = await mailer.deliver(w.env, w.db, { to: ['debolshop+gj@gmail.com'], subject: 's' }, { idempotencyKey: 'ie:apply:1', now: NOW, kind: 'application' });
  assert.equal(app.status, 'dry_run', 'applications never use the lane');
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0].to, ['DebolShop+gj@gmail.com']);
});

test('lane: off unless every pin holds (flag, DRY_RUN=1, empty LIVE_CONFIRM, key, list), capped by its own line', async () => {
  const { allowlistLaneOn } = await workerModule('mail.js');
  const p = { to: ['debolshop+gj@gmail.com'] };
  assert.equal(allowlistLaneOn(STG, p), true);
  for (const over of [{ MAIL_ALLOWLIST_LIVE: '0' }, { DRY_RUN: '0' }, { LIVE_CONFIRM: 'send-applications' }, { RESEND_API_KEY: '' },
    { MAIL_RECIPIENT_ALLOWLIST: '' }, { STAFF_EMAILS: STG.STAFF_EMAILS + ',debolshop+gj@gmail.com' }]) {
    assert.equal(allowlistLaneOn({ ...STG, ...over }, p), false, JSON.stringify(over));
  }
  const w = await makeWorld({ ...STG, MAIL_ALLOWLIST_DAILY_CAP: '1' });
  const { createMailer } = await workerModule('mail.js');
  const mailer = createMailer({ transport: async () => ({ ok: true, status: 200 }) });
  assert.equal((await mailer.deliver(w.env, w.db, { ...p, subject: 's' }, { idempotencyKey: 'acct-signin:1', now: NOW })).status, 'sent');
  assert.equal((await mailer.deliver(w.env, w.db, { ...p, subject: 's' }, { idempotencyKey: 'acct-signin:2', now: NOW })).status, 'failed');
});

test('lane: staff IdP codes on staging-gj reach debanjan only; the other five staff are refused before fetch', async () => {
  const { resendTransport } = await workerModule('mail.js');
  let fetched = 0;
  const t = resendTransport(async () => { fetched++; return { ok: true, status: 200 }; });
  assert.equal((await t({ to: ['debanjan@prodcraft.fyi'] }, STG, 'k0')).ok, true);
  for (const s of STG.STAFF_EMAILS.split(',').filter((x) => x !== 'debanjan@prodcraft.fyi')) {
    assert.equal((await t({ to: [s] }, STG, `k-${s}`)).refused, true, s);
  }
  assert.equal(fetched, 1);
});
