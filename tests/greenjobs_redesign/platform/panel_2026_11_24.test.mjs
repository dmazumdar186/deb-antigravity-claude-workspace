// Panel review 24 Nov 2026 (rethink_2026-11-24): Worker fixes, offline (node:sqlite D1, recording mail transport).
//   fix 1  production signs in by emailed link only (wrangler.toml production PASSWORD_SIGNIN_ENABLED = "0")
//   fix 2  no "Keep your job alerts?" mail to imported alerts unless ALERT_RECONFIRM_ENABLED = "1"
//   fix 4  the sign-in page tells a username user what to type, to check spam, and where to write (per board)
//   fix 11 two mail streams (own key, own cap), signed bounce/complaint webhooks -> suppression, list-mail ramp

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { REPO, UPSERTS_PATH, makeWorld, workerModule } from './helpers.mjs';

const { svixSign, rampCap } = await workerModule('mail_events.js');
const { streamConfig, isLive, createMailer } = await workerModule('mail.js');
const { canonicalJson } = await workerModule('listmail/alerts.js');
const { listHash } = await workerModule('listmail/suppression.js');

const WRANGLER = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml'), 'utf8');
const section = (name) => {
  const i = WRANGLER.indexOf(`[${name}]`);
  const j = WRANGLER.indexOf('\n[', i + 1);
  return WRANGLER.slice(i, j === -1 ? undefined : j);
};
const varOf = (sec, k) => (new RegExp(`^${k} = "([^"]*)"`, 'm').exec(sec) || [])[1];

const ACCT_KEY = 'acct-signing-key-0123456789abcdef-not-real';
const LKEY = 'test-signing-key-0123456789abcdef-not-real';
const WH = 'whsec_' + Buffer.from('webhook-secret-for-tests-0123456789').toString('base64');
const WH_LIST = 'whsec_' + Buffer.from('alerts-webhook-secret-for-tests-0123').toString('base64');
const LIVE = {
  DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ALERTS_ENABLED: '1', LIST_MAIL_SIGNING_KEY: LKEY,
  LIST_FROM_IE: 'GreenJobs.ie <alerts@alerts.greenjobs.ie>', RESEND_WEBHOOK_SECRET: WH, RESEND_ALERTS_WEBHOOK_SECRET: WH_LIST,
};
const IMPORT_ALERT_SQL = readFileSync(UPSERTS_PATH, 'utf8').replace(/--[^\n]*/g, '').split(';').map((x) => x.trim()).find((x) => x.startsWith('INSERT INTO alert_subscriptions'));

let n = 0;
function seedImportedPending(w, email) {
  n++;
  const q = canonicalJson({ keywords: 'wind' });
  w.db.sqlite.prepare(IMPORT_ALERT_SQL).run(`ie:strat:alert-p${n}`, 'ie', email, q, `hp${n}`, 'daily', null, null, null, '2026-11-01T00:00:00Z');
  w.db.sqlite.prepare("INSERT INTO candidates (id, site, source, source_id, email_norm, consent_marketing, strategies_consent, created_at, updated_at) VALUES (?1, 'ie', 'strategies', ?2, ?3, 1, 1, 't', 't')")
    .run(`ie:strat:c-p${n}`, `c-p${n}`, email);
}

async function hook(w, stream, evt, { secret = stream === 'list' ? WH_LIST : WH, id = `msg_${Math.random().toString(36).slice(2)}`, ts } = {}) {
  const body = JSON.stringify(evt);
  const t = String(ts ?? Math.floor(w.clock.now.getTime() / 1000));
  const sig = await svixSign(secret, id, t, body);
  return w.fetch(new Request(`https://greenjobs.ie/api/mail/events/${stream}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'svix-id': id, 'svix-timestamp': t, 'svix-signature': `v1,${sig}` }, body,
  }));
}

// ---------- fix 1 ----------

test('fix 1: production has password sign-in OFF; the sign-in page then offers the email link only', async () => {
  const prod = section('env.production.vars');
  assert.equal(varOf(prod, 'PASSWORD_SIGNIN_ENABLED'), '0');
  const w = await makeWorld({ ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: ACCT_KEY, PASSWORD_SIGNIN_ENABLED: varOf(prod, 'PASSWORD_SIGNIN_ENABLED') });
  const html = await (await w.fetch(new Request('https://greenjobs.ie/ie/account/'))).text();
  assert.match(html, /Email me a sign-in link/);
  assert.doesNotMatch(html, /type="password"/);
  assert.doesNotMatch(html, /and password/);
  const r = await w.fetch(new Request('https://greenjobs.ie/ie/account/password', { method: 'POST', headers: { Origin: 'https://greenjobs.ie', 'Content-Type': 'application/json' }, body: '{"login":"a","password":"b"}' }));
  assert.equal(r.status, 404);
});

// ---------- fix 4 ----------

test('fix 4: sign-in copy covers usernames, spam and a help address per board (UK address from the site contact)', async () => {
  for (const [host, site, addr] of [['greenjobs.ie', 'ie', 'rashieda.ely@greenjobs.ie'], ['greenjobs.co.uk', 'uk', 'info@greenjobs.co.uk']]) {
    const w = await makeWorld({ ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: ACCT_KEY, PASSWORD_SIGNIN_ENABLED: '0' });
    const html = await (await w.fetch(new Request(`https://${host}/${site}/account/`))).text();
    assert.match(html, /Used a username on the old site\? Sign in with the email address of that account/);
    assert.match(html, /Check your spam or junk folder/);
    assert.ok(html.includes(`mailto:${addr}`), `${site} help address`);
    const sent = await (await w.fetch(new Request(`https://${host}/${site}/account/?m=sent`))).text();
    assert.match(sent, /Nothing within 5 minutes\? Check your spam or junk folder/);
    assert.match(sent, /not your old username/);
    assert.ok(sent.includes(`mailto:${addr}`));
  }
  const site = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/site_assets.gen.js'), 'utf8');
  assert.ok(site.includes('"emails": ["info@greenjobs.co.uk"'), 'the UK address is the board\'s own published contact');
});

// ---------- fix 2 ----------

test('fix 2: imported pending alerts get no re-confirm mail by default; only ALERT_RECONFIRM_ENABLED = "1" sends it', async () => {
  for (const sec of ['vars', 'env.staging.vars', 'env.staging-uk.vars', 'env.production.vars']) {
    assert.equal(varOf(section(sec), 'ALERT_RECONFIRM_ENABLED'), '0', sec);
  }
  const w = await makeWorld(LIVE);
  seedImportedPending(w, 'held@example.ie');
  const out = await w.handler.scheduled({}, w.env, {});
  assert.equal(w.mail.calls.length, 0);
  assert.equal(out.alerts.reconfirm.skipped_disabled, true);
  const w2 = await makeWorld({ ...LIVE, ALERT_RECONFIRM_ENABLED: '1' });
  seedImportedPending(w2, 'held@example.ie');
  await w2.handler.scheduled({}, w2.env, {});
  assert.equal(w2.mail.calls.length, 1);
  assert.match(w2.mail.calls[0].payload.subject, /Keep your/);
});

// ---------- fix 11 ----------

test('fix 11: separate stream config; list mail needs its own key and never counts against the transactional cap', async () => {
  assert.deepEqual(streamConfig({ MAIL_PROVIDER: 'resend' }), { provider: 'resend', keyName: 'RESEND_API_KEY' });
  assert.deepEqual(streamConfig({ MAIL_PROVIDER: 'resend' }, 'list'), { provider: 'resend', keyName: 'RESEND_ALERTS_API_KEY' });
  const base = { DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', MAIL_PROVIDER: 'resend', RESEND_API_KEY: 'k' };
  assert.equal(isLive(base), true);
  assert.equal(isLive(base, 'list'), false, 'no list key: list mail stays dry (never borrows the sign-in key)');
  assert.equal(isLive({ ...base, RESEND_ALERTS_API_KEY: 'k2' }, 'list'), true);
  assert.equal(isLive({ ...base, RESEND_ALERTS_API_KEY: 'k2', LIST_MAIL_PROVIDER: 'none' }, 'list'), false);
  // the transport authenticates each stream with its own key
  const { resendTransport } = await workerModule('mail.js');
  const seen = [];
  const f = async (u, i) => { seen.push(i.headers.Authorization); return { ok: true, status: 200 }; };
  await resendTransport(f)({}, { RESEND_API_KEY: 'tx', RESEND_ALERTS_API_KEY: 'bulk' }, 'a');
  await resendTransport(f, { stream: 'list' })({}, { RESEND_API_KEY: 'tx', RESEND_ALERTS_API_KEY: 'bulk' }, 'b');
  assert.deepEqual(seen, ['Bearer tx', 'Bearer bulk']);
  // 5 list sends today do not use up a transactional cap of 1: the sign-in / application mail still goes
  const w = await makeWorld({ ...LIVE, MAIL_DAILY_CAP: '1' });
  const t = new Date(w.clock.now).toISOString();
  for (let i = 0; i < 5; i++) {
    w.db.sqlite.prepare("INSERT INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json) VALUES (?1, 'system', 'mail.send', 'list.digest', ?2, ?3, '{}')").run(t, `k${i}`, `r${i}`);
  }
  const sent = [];
  const mailer = createMailer({ transport: async (p) => { sent.push(p); return { ok: true, status: 200 }; } });
  const r = await mailer.deliver(w.env, w.env.DB, { from: 'a@send.greenjobs.ie', to: ['x@example.ie'], subject: 's', text: 't' }, { idempotencyKey: 'signin-1', now: w.clock.now });
  assert.equal(r.status, 'sent');
});

test('fix 11: signed webhooks record bounces + complaints into suppression that every send checks; unsigned/replayed refused', async () => {
  const w = await makeWorld({ ...LIVE, ALERT_RECONFIRM_ENABLED: '1' });
  // unsigned, wrong secret, stale timestamp
  const bad = await w.fetch(new Request('https://greenjobs.ie/api/mail/events/list', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }));
  assert.equal(bad.status, 401);
  assert.equal((await hook(w, 'list', { type: 'email.bounced' }, { secret: WH })).status, 401, 'the other stream\'s secret');
  assert.equal((await hook(w, 'list', { type: 'email.bounced' }, { ts: Math.floor(w.clock.now.getTime() / 1000) - 3600 })).status, 401);
  // no secret configured: fail closed
  const w0 = await makeWorld({ ...LIVE, RESEND_ALERTS_WEBHOOK_SECRET: '' });
  assert.equal((await hook(w0, 'list', { type: 'email.bounced' })).status, 503);

  const hard = { type: 'email.bounced', data: { to: ['Gone@Example.ie'], bounce: { type: 'Permanent' } } };
  const r1 = await hook(w, 'list', hard, { id: 'msg_hard_1' });
  assert.equal(r1.status, 200);
  assert.deepEqual(await r1.json(), { ok: true, kind: 'hard_bounce', recorded: 1 });
  assert.deepEqual(await (await hook(w, 'list', hard, { id: 'msg_hard_1' })).json(), { ok: true, kind: 'hard_bounce', recorded: 0 }, 'replay is a no-op');
  await hook(w, 'transactional', { type: 'email.complained', data: { to: ['angry@example.ie'] } }, { id: 'msg_c' });
  await hook(w, 'list', { type: 'email.bounced', data: { to: ['soft@example.ie'], bounce: { type: 'Transient' } } }, { id: 'msg_s' });
  assert.equal((await hook(w, 'list', { type: 'email.delivered', data: { to: ['x@example.ie'] } })).status, 200);
  const sup = w.db.q('SELECT site, scope, reason, origin FROM mail_suppression ORDER BY reason');
  assert.deepEqual(sup.map((r) => [r.site, r.scope, r.reason, r.origin]), [['all', 'list', 'complaint', 'webhook'], ['all', 'all', 'hard_bounce', 'webhook']]);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM mail_events')[0].n, 3);
  assert.equal(w.db.q('SELECT email_hash FROM mail_suppression WHERE reason = ?1', 'hard_bounce')[0].email_hash, await listHash('gone@example.ie'));
  // every send checks it: the hard-bounced address gets neither list mail nor a sign-in link; the complainer still
  // gets a sign-in link (transactional) but no list mail
  seedImportedPending(w, 'gone@example.ie');
  seedImportedPending(w, 'angry@example.ie');
  await w.handler.scheduled({}, w.env, {});
  assert.equal(w.mail.calls.length, 0, 'both suppressed for list mail');
  const mailer = createMailer({ transport: async () => ({ ok: true, status: 200 }) });
  const send = (to, k) => mailer.deliver(w.env, w.env.DB, { from: 'a@send.greenjobs.ie', to: [to], subject: 's', text: 't' }, { idempotencyKey: k, now: w.clock.now });
  assert.equal((await send('gone@example.ie', 'k1')).reason, 'suppressed');
  assert.equal((await send('angry@example.ie', 'k2')).status, 'sent');
});

test('fix 11: list ramp: day-1 start, doubles after a clean day, pauses after a bounce or complaint spike', async () => {
  const w = await makeWorld({ ...LIVE, LIST_MAIL_RAMP_START: '3', ALERT_RECONFIRM_ENABLED: '1', LIST_MAIL_RUN_CAP: '100', LIST_MAIL_DAILY_CAP: '1000' });
  for (let i = 0; i < 10; i++) seedImportedPending(w, `r${i}@example.ie`);
  await w.handler.scheduled({}, w.env, {});
  assert.equal(w.mail.calls.length, 3, 'day 1: the ramp start');
  const env = { LIST_MAIL_RAMP_START: '3' };
  const day2 = new Date(w.clock.now.getTime() + 86400000);
  assert.deepEqual(await rampCap(env, w.env.DB, day2), { cap: 6 }, 'clean day: double yesterday\'s 3');
  // 5 hard bounces yesterday (under 50 sends the ramp counts bounces, 28 Dec; it was 1 of 3 = 33 %): paused, audited once
  const y = new Date(w.clock.now).toISOString().slice(0, 10);
  for (let i = 1; i <= 5; i++) w.db.sqlite.prepare("INSERT INTO mail_events (event_id, stream, kind, email_hash, day, created_at) VALUES (?2, 'list', 'hard_bounce', 'h', ?1, 't')").run(y, `e${i}`);
  assert.deepEqual(await rampCap(env, w.env.DB, day2), { cap: 0, paused: true });
  await rampCap(env, w.env.DB, day2);
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'list.ramp_paused'")[0].n, 1);
  w.clock.now = day2;
  const before = w.mail.calls.length;
  await w.handler.scheduled({}, w.env, {});
  assert.equal(w.mail.calls.length, before, 'paused: nothing sent');
  assert.deepEqual(await rampCap({ LIST_MAIL_RAMP_START: '0' }, w.env.DB, day2), { cap: Infinity }, 'ramp off');
  // production ships the ramp on
  assert.equal(varOf(section('env.production.vars'), 'LIST_MAIL_RAMP_START'), '2000');
  assert.notEqual(varOf(section('env.production.vars'), 'MAIL_KEY_NAME'), varOf(section('env.production.vars'), 'LIST_MAIL_KEY_NAME'));
});
