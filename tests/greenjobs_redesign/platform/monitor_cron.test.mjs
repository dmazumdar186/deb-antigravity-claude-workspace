// Worker cron go-live monitor (src/monitor.js, port of ops/go_live_monitor.py): off unless MONITOR_ENABLED = "1",
// every 10th minute only, SELECT-only checks on D1, one alert per check per hour (audit_log), Telegram only with both
// secrets, the token never in a row or a log, and an error in it never stops the rest of scheduled().
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test from 'node:test';
import { FakeD1, REPO, baseEnv, seedJob, workerModule } from './helpers.mjs';

const GJ = 'execution/gtm_client_workflows/greenjobs_redesign';
const TOML = readFileSync(resolve(REPO, GJ, 'platform_worker/wrangler.toml'), 'utf8');
const SWITCH = '2026-12-03T09:00:00Z';
const TICK = new Date('2026-12-04T12:00:00Z'); // minute 0 (cert hour), 12:00 Dublin, a day after the switch
const TOKEN = '123456789:AAFakeTokenForTestsOnly_0123456789';
const CHAT = '-1001234567890';
const TG = { TELEGRAM_BOT_TOKEN: TOKEN, TELEGRAM_CHAT_ID: CHAT };
const at = (d, min) => new Date(d.getTime() + min * 60000);
const ago = (d, h) => new Date(d.getTime() - h * 3600000).toISOString();

function fakeFetch({ certDays = 90, crt = 'ok' } = {}) {
  const calls = [];
  const tg = [];
  const f = async (url, init = {}) => {
    calls.push(String(url));
    const u = new URL(url);
    if (u.host === 'api.telegram.org') {
      tg.push(JSON.parse(init.body));
      return new Response('{"ok":true}', { status: 200 });
    }
    if (u.host === 'crt.sh') {
      const mode = typeof crt === 'function' ? crt() : crt;
      if (mode === 'throw') throw Object.assign(new Error('x'), { name: 'TypeError' });
      if (mode === '503') return new Response('busy', { status: 503 });
      const host = u.searchParams.get('q');
      const na = new Date(f.now.getTime() + certDays * 86400000).toISOString().slice(0, 19);
      return Response.json([{ name_value: `${host}\nother.example`, not_after: na }, { name_value: 'unrelated.example', not_after: '2099-01-01T00:00:00' }]);
    }
    throw new Error('unexpected fetch ' + u.host);
  };
  f.calls = calls;
  f.tg = tg;
  f.now = TICK;
  return f;
}

async function setup(envOver = {}, fetchOpts = {}) {
  const { runMonitor } = await workerModule('monitor.js');
  const { createMailer } = await workerModule('mail.js');
  const sent = [];
  const mailer = createMailer({ transport: async (p) => (sent.push(p), { ok: true, status: 200 }) });
  const db = new FakeD1();
  const env = baseEnv({ DB: db, MONITOR_ENABLED: '1', SWITCH_AT: SWITCH, ...envOver });
  const world = { db };
  const job = seedJob(world);
  const f = fakeFetch(fetchOpts);
  let n = 0;
  const app = (o = {}) => {
    n++;
    const ts = o.at || ago(TICK, 1);
    db.sqlite.prepare(`INSERT INTO applications (id, site, source, job_id, applicant_name, applicant_email, delivery_status, dedupe_key, submitted_at, created_at, updated_at)
      VALUES (?1, 'ie', ?2, ?3, 'Aoife Byrne', ?4, ?5, ?6, ?7, ?7, ?8)`).run(`app-${n}`, o.source || 'apply', job, `aoife${n}@example.ie`, o.status || 'sent', `dk-${n}`, ts, o.updated || ts);
  };
  const run = (now = TICK, e = env) => ((f.now = now), runMonitor(e, { fetchImpl: f, mailer, now }));
  const rows = (action) => db.q('SELECT * FROM audit_log WHERE action = ?1 ORDER BY id', action);
  return { runMonitor, mailer, env, db, f, sent, app, run, rows };
}

test('MONITOR_ENABLED is "1" with SWITCH_AT in production only; "0" everywhere else', () => {
  const sections = TOML.split(/^\[/m);
  const prod = sections.filter((s) => s.startsWith('env.production.vars]')).join('');
  const rest = sections.filter((s) => !s.startsWith('env.production.vars]')).join('');
  const val = (src, k) => [...src.matchAll(new RegExp(`^${k}\\s*=\\s*"([^"]*)"`, 'gm'))].map((m) => m[1]);
  assert.deepEqual(val(prod, 'MONITOR_ENABLED'), ['1']);
  assert.deepEqual(val(prod, 'SWITCH_AT'), [SWITCH]);
  const off = val(rest, 'MONITOR_ENABLED');
  assert.ok(off.length >= 3 && off.every((v) => v === '0'), off.join());
  assert.ok(!/TELEGRAM_BOT_TOKEN\s*=/.test(TOML), 'the token is a Worker secret, never a var');
});

test('KNOWN_FAILURES mirrors ops/monitor_known_failures.json; SWITCH_AT matches the Python default', async () => {
  const { KNOWN_FAILURES } = await workerModule('monitor.js');
  const json = JSON.parse(readFileSync(resolve(REPO, GJ, 'ops/monitor_known_failures.json'), 'utf8'));
  assert.deepEqual(KNOWN_FAILURES, json.map((x) => ({ check: x.check, until: x.until })));
  const py = readFileSync(resolve(REPO, GJ, 'ops/go_live_monitor.py'), 'utf8');
  assert.match(py, new RegExp(`DEFAULT_SWITCH = "${SWITCH}"`));
});

test('disabled: zero queries, zero fetches; off-tick minutes: the same', async () => {
  const { db, f, run, env } = await setup({ MONITOR_ENABLED: '0', ...TG });
  db.log.length = 0;
  assert.deepEqual(await run(), { skipped: true });
  assert.deepEqual(await run(TICK, { ...env, MONITOR_ENABLED: undefined }), { skipped: true });
  const on = { ...env, MONITOR_ENABLED: '1' };
  for (const m of [1, 5, 9, 11, 59]) assert.equal((await run(at(TICK, m), on)).reason, 'not_this_tick');
  assert.equal(db.log.length, 0);
  assert.equal(f.calls.length, 0);
});

test('all clear: every check ok, the first run sends the heartbeat to Telegram, only SELECTs on the business tables', async () => {
  const { db, f, run, app, rows } = await setup(TG);
  app();
  db.log.length = 0;
  const r = await run();
  for (const [n, c] of Object.entries(r.checks)) assert.equal(c.status, 'ok', n);
  assert.equal(r.alerts, 0);
  assert.equal(r.heartbeat, 'sent');
  assert.equal(f.tg.length, 1);
  assert.match(f.tg[0].text, /^GreenJobs monitor alive: 6\/6 checks ok at 2026-12-04T12:00:00Z$/);
  assert.equal(f.tg[0].chat_id, CHAT);
  assert.equal(f.calls.filter((u) => u.startsWith('https://crt.sh/')).length, 5);
  const writes = db.log.filter((s) => !/^\s*SELECT/i.test(s));
  assert.ok(writes.every((s) => /^INSERT OR IGNORE INTO audit_log/.test(s)), writes.join('\n'));
  assert.equal(rows('monitor.run').length, 1);
  // ten minutes later: no heartbeat (not due), no cert fetch (hourly), nothing to Telegram
  f.calls.length = 0;
  const r2 = await run(at(TICK, 10));
  assert.equal(r2.heartbeat, 'not_due');
  assert.equal(r2.checks.cert_expiry.status, 'not_due');
  assert.equal(f.calls.length, 0);
  // 24 h later: heartbeat again
  app({ at: ago(at(TICK, 24 * 60), 1) });
  assert.equal((await run(at(TICK, 24 * 60))).heartbeat, 'sent');
  assert.equal(rows('monitor.heartbeat').length, 2);
});

test('failed_deliveries: alert with counts only, one Telegram + one audit row per hour, again the next hour', async () => {
  const { f, run, app, rows } = await setup(TG);
  app();
  app({ status: 'failed', updated: ago(TICK, 1) });
  app({ status: 'failed', at: ago(TICK, 5), updated: ago(TICK, 3) }); // outside the 2 h window
  const r = await run();
  assert.equal(r.checks.failed_deliveries.status, 'alert');
  assert.equal(r.checks.failed_deliveries.count, 1);
  assert.equal(r.new_alerts, 1);
  assert.equal(r.telegram, 'sent');
  assert.equal(r.heartbeat, 'covered_by_alert');
  assert.equal(f.tg.length, 1);
  assert.equal(f.tg[0].text, 'GreenJobs monitor ALERT: failed_deliveries: 1 failed application deliveries in the last 2 h');
  assert.ok(!/aoife|example\.ie|Byrne/i.test(f.tg[0].text), 'no personal data');
  assert.equal((await run(at(TICK, 10))).new_alerts, 0, 'same hour: deduped');
  assert.equal((await run(at(TICK, 50))).new_alerts, 0);
  assert.equal(f.tg.length, 1);
  assert.equal(rows('monitor.alert').length, 1);
  assert.equal((await run(at(TICK, 60))).new_alerts, 1, 'next hour: alerts again');
  assert.equal(f.tg.length, 2);
});

test('dry_run_after_switch: not checked before SWITCH_AT; alerts on a dry_run application created after it', async () => {
  const { run, app, db } = await setup();
  app({ status: 'dry_run', at: '2026-12-02T12:00:00Z' });
  const pre = new Date('2026-12-03T08:00:00Z');
  db.log.length = 0;
  const r0 = await run(pre);
  assert.equal(r0.checks.dry_run_after_switch.status, 'ok');
  assert.ok(!db.log.some((s) => /dry_run/.test(s)), 'no query before the switch');
  assert.equal((await run()).checks.dry_run_after_switch.status, 'ok', 'the pre-switch dry run does not count');
  app({ status: 'dry_run', at: ago(TICK, 2) });
  const r = await run(at(TICK, 10));
  assert.equal(r.checks.dry_run_after_switch.status, 'alert');
  assert.equal(r.checks.dry_run_after_switch.count, 1);
});

test('mail_caps: a daily_cap failure alerts; mail_suppression +5 since the previous run alerts, +4 does not', async () => {
  const { run, app, db } = await setup();
  app();
  const supp = (k) => db.sqlite.prepare("INSERT INTO mail_suppression (site, email_hash, scope, reason, origin, created_at) VALUES ('all', ?1, 'all', 'hard_bounce', 'webhook', '2026-12-04T00:00:00Z')").run('h' + k);
  for (let i = 0; i < 3; i++) supp('a' + i);
  assert.equal((await run()).checks.mail_caps.status, 'ok', 'first run: baseline');
  for (let i = 0; i < 4; i++) supp('b' + i);
  assert.equal((await run(at(TICK, 10))).checks.mail_caps.status, 'ok', '+4');
  for (let i = 0; i < 5; i++) supp('c' + i);
  assert.equal((await run(at(TICK, 20))).checks.mail_caps.status, 'alert', '+5');
  assert.equal((await run(at(TICK, 30))).checks.mail_caps.status, 'ok', 'baseline moved');
  db.sqlite.prepare("INSERT INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json) VALUES (?1, 'system', 'delivery.failed', 'application', 'x', 'r1', '{\"reason\":\"daily_cap\"}')").run(ago(TICK, -0.5));
  const r = await run(at(TICK, 40));
  assert.equal(r.checks.mail_caps.status, 'alert');
  assert.equal(r.checks.mail_caps.count, 1);
});

test('no_applications: alerts on a silent Dublin daytime; quiet hours and the first hours after the switch are not checked', async () => {
  const { run, app } = await setup();
  assert.equal((await run()).checks.no_applications.status, 'alert');
  assert.equal((await run(new Date('2026-12-04T23:00:00Z'))).checks.no_applications.status, 'ok', '23:00 Dublin');
  assert.equal((await run(new Date('2026-12-03T12:00:00Z'))).checks.no_applications.status, 'ok', '3 h after the switch');
  app({ source: 'strategies' }); // an imported row is not an application on the new site
  assert.equal((await run(at(TICK, 10))).checks.no_applications.status, 'alert');
  app();
  assert.equal((await run(at(TICK, 20))).checks.no_applications.status, 'ok');
});

test('signin_links: >= 10 issued and < 20% used alerts; 2 of 10 used does not', async () => {
  const { run, db, app } = await setup();
  app();
  let k = 0;
  const tok = (used) => db.sqlite.prepare("INSERT INTO account_login_tokens (token_hash, email_hash, purpose, site, expires_at, used_at, created_at) VALUES (?1, 'e', 'sign_in', 'ie', '2026-12-05T00:00:00Z', ?2, ?3)").run('t' + ++k, used ? ago(TICK, 0.5) : null, ago(TICK, 1));
  for (let i = 0; i < 9; i++) tok(i === 0);
  assert.equal((await run()).checks.signin_links.status, 'ok', '9 issued: under the floor');
  tok(false);
  const r = await run(at(TICK, 10));
  assert.equal(r.checks.signin_links.status, 'alert');
  assert.equal(r.checks.signin_links.count, 10);
  db.sqlite.exec("UPDATE account_login_tokens SET used_at = created_at WHERE token_hash = 't2'");
  assert.equal((await run(at(TICK, 20))).checks.signin_links.status, 'ok', '2 of 10 used');
});

test('cert_expiry: under 21 days alerts (after the known-failure date), downgraded to a note before it; crt.sh down = unknown, twice = blind', async () => {
  const s = await setup({}, { certDays: 10 });
  s.app();
  const r = await s.run();
  assert.equal(r.checks.cert_expiry.status, 'alert');
  assert.equal(r.checks.cert_expiry.count, 5);
  const early = await s.run(new Date('2026-12-03T14:00:00Z'));
  assert.equal(early.checks.cert_expiry.status, 'note', 'known failure until 3 Dec 15:00 UTC');

  const d = await setup({ ...TG }, { crt: '503' });
  d.app();
  const u1 = await d.run();
  assert.equal(u1.checks.cert_expiry.status, 'unknown');
  const u2 = await d.run(at(TICK, 60));
  assert.equal(u2.checks.cert_expiry.status, 'alert');
  assert.ok(d.f.tg.some((m) => m.text === 'GreenJobs monitor ALERT: monitor blind: cert_expiry'), JSON.stringify(d.f.tg));
});

test('monitor blind: a DB check that errors twice in a row alerts; a missing table does not count', async () => {
  const s = await setup(TG);
  s.app();
  const real = s.db.prepare.bind(s.db);
  s.db.prepare = (sql) => {
    if (/delivery_status = 'failed'/.test(sql)) return { bind: () => ({ all: async () => { throw new Error('D1_ERROR: network lost'); } }) };
    if (/FROM account_login_tokens/.test(sql)) return { bind: () => ({ all: async () => { throw new Error('D1_ERROR: no such table: account_login_tokens'); } }) };
    return real(sql);
  };
  const r1 = await s.run();
  assert.equal(r1.checks.failed_deliveries.status, 'unknown');
  const r2 = await s.run(at(TICK, 10));
  assert.equal(r2.checks.failed_deliveries.status, 'alert');
  assert.equal(r2.checks.signin_links.status, 'unknown', 'schema gap: not blind');
  assert.equal((await s.run(at(TICK, 20))).checks.signin_links.status, 'unknown');
  assert.ok(s.f.tg.some((m) => /monitor blind: failed_deliveries/.test(m.text)));
});

test('no Telegram secrets: audit rows only, no Telegram call; email goes through the ops alert path when ops mail is live', async () => {
  const s = await setup({ DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', RESEND_API_KEY: 'k', OPS_ALERT_EMAIL: 'ops@greenjobs.ie', TELEGRAM_BOT_TOKEN: TOKEN });
  s.app({ status: 'failed' });
  const r = await s.run();
  assert.equal(r.telegram, 'not_configured');
  assert.ok(!s.f.calls.some((u) => u.includes('telegram')));
  assert.equal(s.rows('monitor.alert').length, 1);
  assert.equal(s.sent.length, 1);
  assert.deepEqual(s.sent[0].to, ['ops@greenjobs.ie']);
  assert.match(s.sent[0].subject, /GreenJobs monitor: failed_deliveries/);
  assert.ok(!/aoife/i.test(s.sent[0].text));
  const malformed = await setup({ TELEGRAM_BOT_TOKEN: 'x/../evil', TELEGRAM_CHAT_ID: CHAT });
  malformed.app();
  assert.equal((await malformed.run()).telegram, 'not_configured');
  assert.equal(malformed.f.tg.length, 0);
});

test('the Telegram token never lands in an audit row or a log line', async () => {
  const lines = [];
  const orig = { error: console.error, log: console.log, warn: console.warn };
  for (const k of Object.keys(orig)) console[k] = (...a) => lines.push(a.map(String).join(' '));
  try {
    const s = await setup(TG, { crt: 'throw' });
    s.app({ status: 'failed' });
    await s.run();
    await s.run(at(TICK, 60));
    const failing = async (url) => { if (String(url).includes('telegram')) throw Object.assign(new Error(String(url)), { name: 'TypeError' }); return s.f(url); };
    await s.runMonitor(s.env, { fetchImpl: failing, mailer: s.mailer, now: at(TICK, 120) });
    const all = JSON.stringify(s.db.q('SELECT * FROM audit_log'));
    assert.ok(!all.includes(TOKEN) && !all.includes(TOKEN.split(':')[1]), 'token in an audit row');
    assert.ok(!lines.some((l) => l.includes(TOKEN.split(':')[1])), 'token in a log line');
    assert.ok(lines.some((l) => /monitor: telegram failed/.test(l)), 'a failed send is logged');
  } finally {
    Object.assign(console, orig);
  }
});

test('scheduled(): monitor absent when off; a monitor that throws never stops the delivery retries or uptime', async () => {
  const { createHandler } = await workerModule('index.js');
  const db = new FakeD1();
  const world = { db };
  const job = seedJob(world);
  const now = new Date('2026-12-04T12:00:00Z');
  const pending = (id) => db.sqlite.prepare(`INSERT INTO applications (id, site, source, job_id, applicant_name, applicant_email, delivery_status, dedupe_key, submitted_at, created_at, updated_at)
    VALUES (?1, 'ie', 'apply', ?2, 'Aoife Byrne', ?3, 'pending', ?1, ?4, ?4, ?4)`).run(id, job, `${id}@example.ie`, ago(now, 1));
  let monitorCalls = 0;
  const h = createHandler({
    now: () => new Date(now),
    mailTransport: async () => ({ ok: true, status: 200 }),
    uptimeFetch: async () => new Response('', { status: 200 }),
    runMonitor: async () => { monitorCalls++; throw new TypeError('boom'); },
  });
  const off = await h.scheduled({}, baseEnv({ DB: db }), {});
  pending('p1');
  assert.equal(off.monitor, undefined);
  assert.equal(monitorCalls, 0);
  const env = baseEnv({ DB: db, MONITOR_ENABLED: '1', UPTIME_ENABLED: '1', UPTIME_TARGETS: 'https://www.greenjobs.ie/' });
  const out = await h.scheduled({}, env, {});
  assert.equal(monitorCalls, 1);
  assert.deepEqual(out.monitor, { error: true });
  assert.equal(out.retried, 1, 'the delivery retry ran');
  assert.equal(db.q("SELECT delivery_status FROM applications WHERE id = 'p1'")[0].delivery_status, 'dry_run');
  assert.equal(out.uptime.checked, 1, 'uptime ran');
});
