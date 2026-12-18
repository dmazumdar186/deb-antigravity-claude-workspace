// Controlled single test inbox (src/mail.js testInbox, operator 18 Dec 2026): staging keeps DRY_RUN "1"; ONE address
// (MAIL_TEST_INBOX + MAIL_TEST_INBOX_CONFIRM "single-inbox" + the transactional key) may receive transactional mail.
// Any other destination (to / cc / bcc) stays dry and never reaches the transport. Production (DRY_RUN "0") is unaffected.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeWorld, NOW, workerModule } from './helpers.mjs';

const INBOX = 'inbox-under-test@example.org';
const STG = { DRY_RUN: '1', LIVE_CONFIRM: '', MAIL_PROVIDER: 'none', RESEND_API_KEY: 'test-key', MAIL_FROM: 'GreenJobs <no-reply@send.greenjobs.ie>', MAIL_DAILY_CAP: '5' };
const ON = { ...STG, MAIL_TEST_INBOX: INBOX, MAIL_TEST_INBOX_CONFIRM: 'single-inbox' };

async function mailerFor(env) {
  const w = await makeWorld(env);
  const { createMailer } = await workerModule('mail.js');
  const calls = [];
  const mailer = createMailer({ transport: async (p) => { calls.push(p); return { ok: true, status: 200 }; } });
  let n = 0;
  const send = (payload, kind = 'other') => mailer.deliver(w.env, w.db, payload, { idempotencyKey: `t:${n++}`, now: NOW, kind });
  return { w, calls, send };
}

test('test inbox: off by default and fails closed on every missing or malformed input', async () => {
  const { testInbox } = await workerModule('mail.js');
  assert.equal(testInbox(STG), '');
  assert.equal(testInbox({ ...ON, MAIL_TEST_INBOX_CONFIRM: '' }), '', 'confirm required');
  assert.equal(testInbox({ ...ON, MAIL_TEST_INBOX_CONFIRM: 'yes' }), '', 'exact confirm word');
  assert.equal(testInbox({ ...ON, RESEND_API_KEY: '' }), '', 'key required');
  assert.equal(testInbox({ ...ON, DRY_RUN: '0' }), '', 'never on a live (production) Worker');
  assert.equal(testInbox({ ...ON, DRY_RUN: undefined }), '', 'DRY_RUN must be exactly "1"');
  assert.equal(testInbox({ ...ON, MAIL_TEST_INBOX: `${INBOX},other@example.org` }), '', 'one address only, never a list');
  assert.equal(testInbox({ ...ON, MAIL_TEST_INBOX: 'not-an-address' }), '');
  assert.equal(testInbox({ ...ON, MAIL_TEST_INBOX: ` ${INBOX.toUpperCase()} ` }), INBOX);
  assert.equal(testInbox(undefined), '');
});

test('test inbox: only a message whose every destination is the inbox is sent', async () => {
  const { calls, send } = await mailerFor(ON);
  assert.deepEqual(await send({ to: [INBOX], subject: 'Sign in' }), { status: 'sent' });
  assert.deepEqual(await send({ to: [`Tester <${INBOX.toUpperCase()}>`], subject: 'Sign in' }), { status: 'sent' });
  assert.equal(calls.length, 2);
  for (const p of [
    { to: ['stranger@example.com'] },
    { to: [INBOX], cc: ['stranger@example.com'] },
    { to: [INBOX], bcc: 'stranger@example.com' },
    { to: [INBOX, 'stranger@example.com'] },
    { to: [`${INBOX}.evil.com`] },
    { to: [] },
    {},
  ]) assert.deepEqual(await send({ ...p, subject: 'x' }), { status: 'dry_run' }, JSON.stringify(p));
  assert.deepEqual(await send({ to: ['staging-applications-ie@example.com'], subject: 'Application' }, 'application'), { status: 'dry_run' });
  assert.equal(calls.length, 2, 'nothing else reached the transport');
});

test('test inbox: off = every mail dry, the inbox included', async () => {
  const { calls, send } = await mailerFor(STG);
  assert.deepEqual(await send({ to: [INBOX], subject: 'Sign in' }), { status: 'dry_run' });
  assert.equal(calls.length, 0);
});

test('test inbox: bounded by MAIL_DAILY_CAP; a failure sends no ops alert while DRY_RUN is "1"', async () => {
  const { calls, send } = await mailerFor({ ...ON, MAIL_DAILY_CAP: '1', OPS_ALERT_EMAIL: 'ops@example.org' });
  assert.equal((await send({ to: [INBOX], subject: 'a' })).status, 'sent');
  assert.deepEqual(await send({ to: [INBOX], subject: 'b' }), { status: 'failed', reason: 'daily_cap' });
  assert.equal(calls.length, 1, 'no second send and no alert mail to OPS_ALERT_EMAIL');
});

test('test inbox: production (live, inbox vars accidentally set) behaves exactly as before', async () => {
  const LIVE = { ...ON, DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', MAIL_PROVIDER: 'resend', MAIL_DAILY_CAP: '20' };
  const { calls, send } = await mailerFor(LIVE);
  assert.equal((await send({ to: ['member@example.com'], subject: 'Sign in' })).status, 'sent', 'members still get mail');
  assert.equal(calls.length, 1);
});
