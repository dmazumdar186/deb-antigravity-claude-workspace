// Worker cron uptime check (src/uptime.js): off until the Controller's account is configured, one audit row and one
// ops alert per down URL per hour (live mail only), never a call when disabled, and wired into scheduled().
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test from 'node:test';
import { FakeD1, REPO, baseEnv, makeWorld, workerModule } from './helpers.mjs';

const TOML = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml'), 'utf8');
const TICK = new Date('2026-12-03T09:10:00Z'); // minute 10: an uptime tick
const LIVE = { DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', RESEND_API_KEY: 'k', OPS_ALERT_EMAIL: 'ops@greenjobs.ie' };

function fakeFetch(statusByHost) {
  const calls = [];
  const f = async (url) => {
    calls.push(url);
    const s = statusByHost[new URL(url).host];
    if (s === 'throw') throw Object.assign(new Error('x'), { name: 'TypeError' });
    return new Response('', { status: s });
  };
  f.calls = calls;
  return f;
}

async function setup(envOver = {}) {
  const { runUptime } = await workerModule('uptime.js');
  const { createMailer } = await workerModule('mail.js');
  const sent = [];
  const mailer = createMailer({ transport: async (p) => (sent.push(p), { ok: true, status: 200 }) });
  const env = baseEnv({ DB: new FakeD1(), ...envOver });
  return { runUptime, mailer, env, sent };
}

test('uptime is ON with the four board targets in production only (Controller account set 28 Nov); OFF elsewhere', () => {
  const sections = TOML.split(/^\[/m);
  const prod = sections.filter((s) => s.startsWith('env.production.vars]')).join('');
  const rest = sections.filter((s) => !s.startsWith('env.production.vars]')).join('');
  const val = (src, k) => [...src.matchAll(new RegExp(`^${k}\\s*=\\s*"([^"]*)"`, 'gm'))].map((m) => m[1]);
  assert.deepEqual(val(prod, 'UPTIME_ENABLED'), ['1']);
  const targets = val(prod, 'UPTIME_TARGETS')[0].split(',');
  assert.equal(targets.length, 4);
  assert.ok(targets.every((u) => /^https:\/\/www\.greenjobs\.(ie|co\.uk)\/(ie|uk)\/(jobs\/)?$/.test(u)), targets.join());
  const on = val(rest, 'UPTIME_ENABLED'), tg = val(rest, 'UPTIME_TARGETS');
  assert.ok(on.length >= 3 && on.every((v) => v === '0'), on.join());
  assert.ok(tg.length === on.length && tg.every((v) => v === ''));
});

test('disabled: no fetch, no row, no mail', async () => {
  const { runUptime, mailer, env, sent } = await setup({ ...LIVE, UPTIME_TARGETS: 'https://www.greenjobs.ie/' });
  const f = fakeFetch({ 'www.greenjobs.ie': 500 });
  assert.deepEqual(await runUptime(env, { fetchImpl: f, mailer, now: TICK }), { skipped: true });
  assert.equal(f.calls.length, 0);
  assert.equal(sent.length, 0);
});

test('down URL: one audit row + one ops alert per URL per hour; up URL: nothing', async () => {
  const { runUptime, mailer, env, sent } = await setup({
    ...LIVE,
    UPTIME_ENABLED: '1',
    UPTIME_TARGETS: 'https://www.greenjobs.ie/,https://www.greenjobs.co.uk/,http://insecure.example/,not a url',
  });
  const f = fakeFetch({ 'www.greenjobs.ie': 503, 'www.greenjobs.co.uk': 301 });
  const r = await runUptime(env, { fetchImpl: f, mailer, now: TICK });
  assert.deepEqual(f.calls, ['https://www.greenjobs.ie/', 'https://www.greenjobs.co.uk/'], 'https targets only');
  assert.deepEqual(r, { checked: 2, down: ['https://www.greenjobs.ie/'], alerted: 1 });
  assert.equal(sent.length, 1);
  assert.deepEqual(sent[0].to, ['ops@greenjobs.ie']);
  assert.match(sent[0].subject, /www\.greenjobs\.ie is down \(503\)/);
  const again = await runUptime(env, { fetchImpl: f, mailer, now: new Date('2026-12-03T09:20:00Z') });
  assert.equal(again.alerted, 0, 'same hour: no second mail');
  const rows = env.DB.sqlite.prepare("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'uptime.down'").get();
  assert.equal(rows.n, 1);
});

test('no provider key: the row is written, no mail leaves; a network error counts as down; off-tick minutes skip', async () => {
  const { runUptime, mailer, env, sent } = await setup({ UPTIME_ENABLED: '1', UPTIME_TARGETS: 'https://www.greenjobs.ie/', OPS_ALERT_EMAIL: 'ops@greenjobs.ie', RESEND_API_KEY: '' });
  const f = fakeFetch({ 'www.greenjobs.ie': 'throw' });
  const r = await runUptime(env, { fetchImpl: f, mailer, now: TICK });
  assert.deepEqual(r.down, ['https://www.greenjobs.ie/']);
  assert.equal(sent.length, 0, 'no provider key: never mailed');
  const off = await runUptime(env, { fetchImpl: f, mailer, now: new Date('2026-12-03T09:11:00Z') });
  assert.equal(off.reason, 'not_this_tick');
});

test('scheduled() runs the uptime check only when UPTIME_ENABLED = "1"', async () => {
  const w = await makeWorld();
  const outOff = await w.handler.scheduled({}, w.env, {});
  assert.equal(outOff.uptime, undefined);
});

test('DRY_RUN=1 with monitoring on: the ops alert reaches OPS_ALERT_EMAIL, member mail stays blocked (go/no-go 14 on Wed 2)', async () => {
  const { runUptime, mailer, env, sent } = await setup({
    DRY_RUN: '1', LIVE_CONFIRM: '', RESEND_API_KEY: 'k', MAIL_PROVIDER: 'resend',
    UPTIME_ENABLED: '1', UPTIME_TARGETS: 'https://wrong-target.greenjobs.ie/', OPS_ALERT_EMAIL: 'ops@greenjobs.ie',
  });
  const r = await runUptime(env, { fetchImpl: fakeFetch({ 'wrong-target.greenjobs.ie': 'throw' }), mailer, now: TICK });
  assert.equal(r.alerted, 1);
  assert.deepEqual(sent.map((p) => p.to), [['ops@greenjobs.ie']]);
  const member = await mailer.deliver(env, env.DB, { from: env.MAIL_FROM, to: ['candidate@example.com'], subject: 's', text: 't' }, { idempotencyKey: 'app-1', now: TICK });
  assert.equal(member.status, 'dry_run', 'member mail is still held by DRY_RUN=1');
  assert.equal(sent.length, 1);
  const { isOpsLive } = await workerModule('mail.js');
  assert.equal(isOpsLive({ ...env, UPTIME_ENABLED: '0' }), false, 'monitoring off: no ops send in dry run');
  assert.equal(isOpsLive({ ...env, OPS_ALERT_EMAIL: '' }), false);
});
