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

// ---- Hardening (operator review 18 Dec, issue 2): unambiguous single recipient, canonical delivery, atomic cap ----

test('test inbox: canonicalAddress accepts one plain or "Name <address>" entry, nothing ambiguous', async () => {
  const { canonicalAddress } = await workerModule('mail.js');
  assert.equal(canonicalAddress(INBOX), INBOX);
  assert.equal(canonicalAddress(` ${INBOX.toUpperCase()} `), INBOX);
  assert.equal(canonicalAddress(`Tester <${INBOX}>`), INBOX);
  for (const bad of [
    `${INBOX},other@example.org`, `other@example.org, ${INBOX}`, `${INBOX};other@example.org`,
    `"Evil, Name" <${INBOX}>`, `<other@example.org> <${INBOX}>`, `Name <other@example.org> ${INBOX}`,
    `other@example.org <${INBOX}>`, `<${INBOX}`, `${INBOX}>`, `<<${INBOX}>>`, `${INBOX}\nBcc: other@example.org`,
    `${INBOX}\u2028`, `in box@example.org`, `a@b@${INBOX}`, '', '   ', undefined, null, 42, [INBOX], { address: INBOX },
  ]) assert.equal(canonicalAddress(bad), '', JSON.stringify(String(bad)));
});

test('test inbox: unauthorised or ambiguous recipients never reach the transport (to / cc / bcc / headers)', async () => {
  const { calls, send } = await mailerFor(ON);
  const cases = [
    { to: [`${INBOX},stranger@example.com`] },
    { to: `${INBOX}, stranger@example.com` },
    { to: [`${INBOX};stranger@example.com`] },
    { to: [`"x, y" <${INBOX}>`] },
    { to: [`<stranger@example.com> <${INBOX}>`] },
    { to: [INBOX, INBOX] },
    { to: [INBOX], cc: [INBOX] },
    { to: [INBOX], cc: INBOX },
    { to: [INBOX], bcc: [INBOX] },
    { to: [INBOX], cc: ['stranger@example.com'] },
    { to: [INBOX], bcc: 'stranger@example.com' },
    { cc: [INBOX] },
    { bcc: [INBOX] },
    { to: { address: INBOX } },
    { to: [{ email: INBOX }] },
    { to: 7 },
    { to: [INBOX], cc: { x: 'stranger@example.com' } },
    { to: [INBOX], headers: { Bcc: 'stranger@example.com' } },
    { to: [INBOX], headers: { ' cc ': 'stranger@example.com' } },
    { to: [INBOX], headers: { 'Resent-To': 'stranger@example.com' } },
    { to: [INBOX], headers: 'Bcc: stranger@example.com' },
    { to: [`${INBOX}\r\nBcc: stranger@example.com`] },
    { to: ['stranger@example.com'] },
    { to: [INBOX.replace('o', '\u043e')] }, // Cyrillic lookalike
  ];
  for (const p of cases) assert.deepEqual(await send({ ...p, subject: 'x' }), { status: 'dry_run' }, JSON.stringify(p));
  for (const p of cases) assert.deepEqual(await send({ ...p, subject: 'x' }, 'application'), { status: 'dry_run' }, JSON.stringify(p));
  assert.equal(calls.length, 0, 'zero transport calls');
});

test('test inbox: delivery is canonical: the transport gets to = [inbox] and no cc / bcc', async () => {
  const { calls, send } = await mailerFor(ON);
  assert.equal((await send({ to: `Tester <${INBOX.toUpperCase()}>`, cc: [], bcc: [], subject: 'a', text: 't', reply_to: 'r@example.org' })).status, 'sent');
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0].to, [INBOX]);
  assert.equal('cc' in calls[0], false);
  assert.equal('bcc' in calls[0], false);
  assert.equal(calls[0].subject, 'a');
  assert.equal(calls[0].text, 't');
});

test('test inbox: the real transport refuses any non-canonical payload before the provider (defence in depth)', async () => {
  const w = await makeWorld(ON);
  const { resendTransport } = await workerModule('mail.js');
  const fetched = [];
  const t = resendTransport(async (url, init) => { fetched.push(JSON.parse(init.body)); return { ok: true, status: 200 }; });
  for (const p of [
    { to: ['stranger@example.com'] }, { to: [INBOX], bcc: ['stranger@example.com'] }, { to: [INBOX], cc: [] },
    { to: INBOX }, { to: [`Tester <${INBOX}>`] }, { to: [INBOX, 'stranger@example.com'] }, {},
  ]) assert.equal((await t({ ...p, subject: 'x' }, w.env, 'k')).refused, true, JSON.stringify(p));
  assert.equal(fetched.length, 0, 'provider never called');
  assert.equal((await t({ to: [INBOX], subject: 'x' }, w.env, 'k')).ok, true);
  assert.deepEqual(fetched.map((b) => b.to), [[INBOX]]);
});

test('test inbox: the daily cap holds under concurrency (atomic reservation, no read-then-send race)', async () => {
  const w = await makeWorld({ ...ON, MAIL_DAILY_CAP: '5' });
  const { createMailer } = await workerModule('mail.js');
  const calls = [];
  // Real provider latency: every send is in flight while the others check the cap (a read-then-send check lets all 25 pass).
  const mailer = createMailer({ transport: async (p) => { calls.push(p); await new Promise((r) => setTimeout(r, 20)); return { ok: true, status: 200 }; } });
  const results = await Promise.all(Array.from({ length: 25 }, (_, i) => mailer.deliver(w.env, w.db, { to: [INBOX], subject: `c${i}` },
    { idempotencyKey: `cc:${i}`, now: NOW, kind: i % 2 ? 'application' : 'other' })));
  const sent = results.filter((r) => r.status === 'sent').length;
  assert.equal(sent, 5, JSON.stringify(results));
  assert.equal(results.filter((r) => r.status === 'failed' && r.reason === 'daily_cap').length, 20);
  assert.equal(calls.length, 5, 'transport called exactly cap times');
  const rows = w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'mail.send'")[0].n;
  assert.equal(rows, 5, 'one ledger row per send, none doubled');
});

test('test inbox: a replayed idempotency key is not sent twice, and a failed send still uses its slot', async () => {
  const w = await makeWorld({ ...ON, MAIL_DAILY_CAP: '2' });
  const { createMailer } = await workerModule('mail.js');
  const calls = [];
  let fail = true;
  const mailer = createMailer({ transport: async (p) => { calls.push(p); if (fail) { fail = false; return { ok: false, status: 500 }; } return { ok: true, status: 200 }; } });
  const go = (key) => mailer.deliver(w.env, w.db, { to: [INBOX], subject: 'x' }, { idempotencyKey: key, now: NOW });
  assert.equal((await go('k1')).status, 'failed');
  assert.equal((await go('k1')).status, 'failed', 'replay of a reserved key does not send again');
  assert.equal((await go('k2')).status, 'sent');
  assert.deepEqual(await go('k3'), { status: 'failed', reason: 'daily_cap' }, 'two slots used: never above the cap');
  assert.equal(calls.length, 2);
});
