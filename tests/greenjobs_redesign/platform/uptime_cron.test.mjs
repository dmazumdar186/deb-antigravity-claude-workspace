// Worker cron uptime check (src/uptime.js): off until the Controller's account is configured, one 'uptime.slow' row per
// failed check, one 'uptime.down' row and one ops alert per URL per hour once two checks in a row failed (G79, live mail
// only), never a call when disabled, and wired into scheduled().
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test from 'node:test';
import { FakeD1, REPO, baseEnv, makeWorld, workerModule } from './helpers.mjs';

const TOML = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml'), 'utf8');
const TICK = new Date('2026-12-03T09:10:00Z'); // minute 10: an uptime tick
const at = (hhmm) => new Date(`2026-12-03T${hhmm}:00Z`);
const count = (env, action) => env.DB.sqlite.prepare('SELECT COUNT(*) AS n FROM audit_log WHERE action = ?1').get(action).n;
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

test('down URL: one audit row + one ops alert per URL per hour from the second failed check; up URL: nothing', async () => {
  const { runUptime, mailer, env, sent } = await setup({
    ...LIVE,
    UPTIME_ENABLED: '1',
    UPTIME_TARGETS: 'https://www.greenjobs.ie/,https://www.greenjobs.co.uk/,http://insecure.example/,not a url',
  });
  const f = fakeFetch({ 'www.greenjobs.ie': 503, 'www.greenjobs.co.uk': 301 });
  const first = await runUptime(env, { fetchImpl: f, mailer, now: TICK });
  assert.deepEqual(f.calls, ['https://www.greenjobs.ie/', 'https://www.greenjobs.co.uk/'], 'https targets only');
  assert.deepEqual(first, { checked: 2, down: ['https://www.greenjobs.ie/'], alerted: 0 }, 'one failed check: logged only');
  assert.equal(sent.length, 0);
  const r = await runUptime(env, { fetchImpl: f, mailer, now: at('09:20') });
  assert.deepEqual(r, { checked: 2, down: ['https://www.greenjobs.ie/'], alerted: 1 });
  assert.equal(sent.length, 1);
  assert.deepEqual(sent[0].to, ['ops@greenjobs.ie']);
  assert.match(sent[0].subject, /www\.greenjobs\.ie is down \(503\)/);
  const again = await runUptime(env, { fetchImpl: f, mailer, now: at('09:30') });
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
  const f = fakeFetch({ 'wrong-target.greenjobs.ie': 'throw' });
  await runUptime(env, { fetchImpl: f, mailer, now: TICK });
  const r = await runUptime(env, { fetchImpl: f, mailer, now: at('09:20') });
  assert.equal(r.alerted, 1);
  assert.deepEqual(sent.map((p) => p.to), [['ops@greenjobs.ie']]);
  const member = await mailer.deliver(env, env.DB, { from: env.MAIL_FROM, to: ['candidate@example.com'], subject: 's', text: 't' }, { idempotencyKey: 'app-1', now: TICK });
  assert.equal(member.status, 'dry_run', 'member mail is still held by DRY_RUN=1');
  assert.equal(sent.length, 1);
  const { isOpsLive } = await workerModule('mail.js');
  assert.equal(isOpsLive({ ...env, UPTIME_ENABLED: '0' }), false, 'monitoring off: no ops send in dry run');
  assert.equal(isOpsLive({ ...env, OPS_ALERT_EMAIL: '' }), false);
});

// ---------- G79: 20 s timeout, alert on two failed checks in a row ----------

const ONE = { ...LIVE, UPTIME_ENABLED: '1', UPTIME_TARGETS: 'https://www.greenjobs.ie/' };
const URL1 = 'https://www.greenjobs.ie/';
/** Runs one tick per [time, status] pair and returns the alerts of each. */
async function ticks(ctx, steps) {
  const out = [];
  for (const [hhmm, status] of steps) {
    out.push((await ctx.runUptime(ctx.env, { fetchImpl: fakeFetch({ 'www.greenjobs.ie': status }), mailer: ctx.mailer, now: at(hhmm) })).alerted);
  }
  return out;
}

test('G79: a check waits 20 s by default; UPTIME_TIMEOUT_MS still overrides it', async () => {
  const ctx = await setup(ONE);
  const real = AbortSignal.timeout;
  const seen = [];
  AbortSignal.timeout = (ms) => (seen.push(ms), real.call(AbortSignal, ms));
  try {
    await ticks(ctx, [['09:10', 200]]);
    ctx.env.UPTIME_TIMEOUT_MS = '5000';
    await ticks(ctx, [['09:20', 200]]);
  } finally {
    AbortSignal.timeout = real;
  }
  assert.deepEqual(seen, [20000, 5000]);
});

test('G79: one slow check is logged as uptime.slow and mails nobody', async () => {
  const ctx = await setup(ONE);
  const slow = async () => { throw Object.assign(new Error('x'), { name: 'TimeoutError' }); };
  const r = await ctx.runUptime(ctx.env, { fetchImpl: slow, mailer: ctx.mailer, now: at('09:10') });
  assert.deepEqual(r, { checked: 1, down: [URL1], alerted: 0 });
  const rows = ctx.env.DB.sqlite.prepare("SELECT entity, entity_id, detail_json FROM audit_log WHERE action = 'uptime.slow'").all();
  assert.equal(rows.length, 1);
  assert.deepEqual([rows[0].entity, rows[0].entity_id, JSON.parse(rows[0].detail_json)], ['uptime', URL1, { status: 0, error: 'timeout' }]);
  assert.equal(count(ctx.env, 'uptime.down'), 0);
  assert.equal(ctx.sent.length, 0);
});

test('G79: fail, ok, fail never alerts; an outage alerts on its second check, across an hour and a day change', async () => {
  const a = await setup(ONE);
  assert.deepEqual(await ticks(a, [['09:10', 503], ['09:20', 200], ['09:30', 503], ['09:40', 200]]), [0, 0, 0, 0]);
  assert.equal(count(a.env, 'uptime.slow'), 2);
  const b = await setup(ONE);
  assert.deepEqual(await ticks(b, [['09:50', 503], ['10:00', 503]]), [0, 1]);
  const c = await setup(ONE);
  const f = fakeFetch({ 'www.greenjobs.ie': 503 });
  await c.runUptime(c.env, { fetchImpl: f, mailer: c.mailer, now: at('23:50') });
  assert.equal((await c.runUptime(c.env, { fetchImpl: f, mailer: c.mailer, now: new Date('2026-12-04T00:00:41.500Z') })).alerted, 1, 'a late cron start is still the next check');
});

test('G79: a long outage mails once per hour, and another URL failing does not count as the second failure', async () => {
  const ctx = await setup(ONE);
  assert.deepEqual(await ticks(ctx, [['09:10', 503], ['09:20', 503], ['09:30', 503], ['09:50', 503], ['10:00', 503], ['10:10', 503]]), [0, 1, 0, 0, 1, 0]);
  assert.equal(ctx.sent.length, 2);
  const two = await setup({ ...ONE, UPTIME_TARGETS: 'https://www.greenjobs.ie/,https://www.greenjobs.co.uk/' });
  await two.runUptime(two.env, { fetchImpl: fakeFetch({ 'www.greenjobs.ie': 503, 'www.greenjobs.co.uk': 200 }), mailer: two.mailer, now: at('09:10') });
  const r = await two.runUptime(two.env, { fetchImpl: fakeFetch({ 'www.greenjobs.ie': 200, 'www.greenjobs.co.uk': 503 }), mailer: two.mailer, now: at('09:20') });
  assert.equal(r.alerted, 0);
});

test('G79: the cron fired twice in one minute is one failed check, not two', async () => {
  const ctx = await setup(ONE);
  const f = fakeFetch({ 'www.greenjobs.ie': 503 });
  for (const s of ['00', '02', '58']) {
    const r = await ctx.runUptime(ctx.env, { fetchImpl: f, mailer: ctx.mailer, now: new Date(`2026-12-03T09:10:${s}Z`) });
    assert.equal(r.alerted, 0, `second ${s}`);
  }
  assert.equal(count(ctx.env, 'uptime.slow'), 1);
});

test('G79: when the uptime.slow row cannot be read or written, the first failed check alerts', async () => {
  for (const verb of ['SELECT', 'INSERT']) {
    const ctx = await setup(ONE);
    const db = ctx.env.DB;
    ctx.env.DB = {
      prepare: (sql) => {
        const st = db.prepare(sql);
        return { bind: (...args) => {
          if (args.includes('uptime.slow') && sql.trim().startsWith(verb)) throw new Error('D1 error');
          return st.bind(...args);
        } };
      },
    };
    const r = await ctx.runUptime(ctx.env, { fetchImpl: fakeFetch({ 'www.greenjobs.ie': 503 }), mailer: ctx.mailer, now: at('09:10') });
    assert.equal(r.alerted, 1, `${verb} failed`);
    assert.equal(ctx.sent.length, 1);
  }
});

// H32: the check must go through this Worker's own handler, because fetch() of the own zone skips the Worker.
async function ownBoards({ originStatus = 200, breakJobs = false, targets, stored }) {
  const { createHandler } = await workerModule('index.js');
  const sent = [];
  const origin = [];
  let now = TICK;
  const env = baseEnv({ DB: new FakeD1(), UPTIME_ENABLED: '1', UPTIME_TARGETS: targets, ...LIVE });
  if (breakJobs) {
    const prepare = env.DB.prepare.bind(env.DB);
    env.DB.prepare = (sql) => {
      if (/\bFROM jobs\b/i.test(sql) && !/applications/i.test(sql)) throw new Error('D1_ERROR: boards broken');
      return prepare(sql);
    };
  }
  const handler = createHandler({
    now: () => now,
    mailTransport: async (p) => (sent.push(p), { ok: true, status: 200 }),
    originFetch: async (r) => (origin.push(r.url), new Response('<html><body>static</body></html>', { status: originStatus, headers: { 'Content-Type': 'text/html' } })),
  });
  const real = globalThis.fetch;
  const outside = [];
  globalThis.fetch = async (u) => (outside.push(String(u)), new Response('', { status: 200 }));
  const realCaches = globalThis.caches;
  if (stored) globalThis.caches = { default: { match: async () => new Response(stored, { status: 200 }), put: async () => {}, delete: async () => false } };
  const run = async (when) => {
    now = when;
    return (await handler.scheduled({}, env, { waitUntil() {} })).uptime;
  };
  try {
    return { first: await run(TICK), second: await run(new Date(TICK.getTime() + 600000)), sent, origin, outside, env };
  } finally {
    globalThis.fetch = real;
    if (realCaches === undefined) delete globalThis.caches; else globalThis.caches = realCaches;
  }
}
const BOARDS = 'https://www.greenjobs.ie/ie/,https://www.greenjobs.ie/ie/jobs/,https://www.greenjobs.co.uk/uk/,https://www.greenjobs.co.uk/uk/jobs/';

test('H32: healthy boards are up, answered by this Worker itself and never by a plain fetch', async () => {
  const r = await ownBoards({ targets: BOARDS });
  assert.deepEqual(r.first, { checked: 4, down: [], alerted: 0 });
  assert.deepEqual(r.outside, []);
  assert.ok(r.origin.length >= 2, 'the two home pages still reach the static site');
  assert.equal(r.sent.length, 0);
});

test('H32: the job boards failing in this Worker is down and alerts on the second check, although the static site is fine', async () => {
  const r = await ownBoards({ targets: BOARDS, breakJobs: true });
  for (const u of ['https://www.greenjobs.ie/ie/jobs/', 'https://www.greenjobs.co.uk/uk/jobs/']) {
    assert.ok(r.first.down.includes(u), u);
    assert.ok(r.second.down.includes(u), u);
  }
  assert.equal(r.first.alerted, 0);
  assert.equal(r.second.alerted, r.second.down.length);
  assert.equal(r.sent.length, r.second.alerted);
});

test('H32: a healthy page stored in the edge cache does not hide failing job boards', async () => {
  const r = await ownBoards({ targets: BOARDS, breakJobs: true, stored: '<html><body>25 jobs</body></html>' });
  // The two home pages answer 200 with their as-built copy when the jobs cannot be read: H28 counts that as down too.
  assert.deepEqual(r.first.down, ['https://www.greenjobs.ie/ie/', 'https://www.greenjobs.ie/ie/jobs/', 'https://www.greenjobs.co.uk/uk/', 'https://www.greenjobs.co.uk/uk/jobs/']);
  assert.equal(r.second.alerted, 4);
});

test('H32: the static site failing is down too; a host that is not a board is fetched as before', async () => {
  const r = await ownBoards({ targets: 'https://www.greenjobs.ie/ie/,https://status.example.com/', originStatus: 503 });
  assert.deepEqual(r.first.down, ['https://www.greenjobs.ie/ie/']);
  assert.deepEqual(r.outside, ['https://status.example.com/', 'https://status.example.com/']);
});

// H42: production, 29 Dec 10:00 UTC onwards. A fetch() of our own zone made by the cron comes back in through the front
// door to this Worker (only a fetch made while serving a visitor goes straight to Pages), so the loop guard answered 503
// for both home pages while every visitor got 200.
async function frontDoor({ pagesStatus = 200 } = {}) {
  const { createHandler } = await workerModule('index.js');
  const env = baseEnv({ DB: new FakeD1(), UPTIME_ENABLED: '1', UPTIME_TARGETS: BOARDS, ...LIVE });
  const pages = [];
  const visitor = createHandler({
    now: () => TICK,
    originFetch: async (r) => (pages.push(r.url), new Response('<html><body>static</body></html>', { status: pagesStatus, headers: { 'Content-Type': 'text/html' } })),
  });
  const ctx = { waitUntil() {} };
  const cron = createHandler({ now: () => TICK, mailTransport: async () => ({ ok: true, status: 200 }), originFetch: (r) => visitor.fetch(r, env, ctx) });
  return { up: (await cron.scheduled({}, env, ctx)).uptime, pages };
}

test('H42: a static home page is up when the cron reaches the origin through the front door', async () => {
  const r = await frontDoor();
  assert.deepEqual(r.up, { checked: 4, down: [], alerted: 0 });
  assert.deepEqual(r.pages.sort(), ['https://www.greenjobs.co.uk/uk/', 'https://www.greenjobs.ie/ie/']);
});

test('H42: a static site that really fails is still down through the front door', async () => {
  const r = await frontDoor({ pagesStatus: 503 });
  assert.deepEqual(r.up.down, ['https://www.greenjobs.ie/ie/', 'https://www.greenjobs.co.uk/uk/']);
});
