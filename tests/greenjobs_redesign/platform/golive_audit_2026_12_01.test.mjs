// Go-live audit 1 Dec 2026 (.tmp/gj_audit_2026-12-01/security.md + ux.md): each fix proven to fire.
//   H1        separate mail budget lines: sign-in links exhaust their share, an application still sends
//   M-alert   the ops alert has its own reserve: a daily_cap failure still mails OPS_ALERT_EMAIL
//   M-sched   scheduled(): every stage in its own try/catch; D1 down does not stop the uptime check
//   M-scan    the retry query and the cap count use the 0013 indexes (EXPLAIN QUERY PLAN), bounded LIMIT 25 / 48 h
//   M-overlap two overlapping cron ticks never send one retry twice (claim + lease)
//   H2        the Worker cron is a second scheduler: failed_deliveries + mail_caps + daily heartbeat to OPS_ALERT_EMAIL
//   B1 (ux)   account pages send a Referrer-Policy under which a browser's same-origin form POST carries its Origin;
//             `Origin: null` is still refused
//   M2 (ux)   the edition switch on Worker pages goes to the other edition's own board origin

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { applyRequest, makeWorld, MIGRATIONS_DIR, NOW, REPO, seedJob, workerModule } from './helpers.mjs';

const LIVE = { DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', CV_STORAGE: 'r2' }; // CV required (4 Dec): the CV is stored, so a failed send stays queued for the cron
const WORKER = resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker');
const TOML = readFileSync(resolve(WORKER, 'wrangler.toml'), 'utf8');

/** A handler over a world's env/db/clock with a controllable transport (and uptime fetch). */
async function handlerFor(w, { transport, uptimeFetch } = {}) {
  const { createHandler } = await workerModule('index.js');
  return createHandler({ mailTransport: transport, uptimeFetch, now: () => new Date(w.clock.now), jwksFetcher: () => async () => ({ keys: [] }) });
}

function envVars(section) {
  const start = TOML.indexOf(`[${section}]`);
  assert.ok(start >= 0, section);
  const end = TOML.indexOf('\n[', start + 5);
  const body = TOML.slice(start, end < 0 ? undefined : end);
  return Object.fromEntries([...body.matchAll(/^([A-Z0-9_]+)\s*=\s*"([^"]*)"/gm)].map((m) => [m[1], m[2]]));
}

const sentToday = (w) => w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'mail.send' AND entity NOT LIKE 'list.%'")[0].n;

// ---------- H1 ----------

test('H1: sign-in links stop at their own line; an application still sends from the reserve', async () => {
  const w = await makeWorld({ ...LIVE, MAIL_DAILY_CAP: '10', APPLY_MAIL_RESERVE: '4', OPS_ALERT_MAIL_RESERVE: '1' });
  const { createMailer, mailLimit } = await workerModule('mail.js');
  assert.deepEqual(['other', 'application', 'alert'].map((k) => mailLimit(w.env, k)), [5, 9, 10]);
  const mailer = createMailer({ transport: async () => ({ ok: true, status: 200 }) });
  const results = [];
  for (let i = 0; i < 8; i++) {
    results.push((await mailer.deliver(w.env, w.db, { to: [`m${i}@example.ie`], subject: 'Sign in' }, { idempotencyKey: `acct-signin:${i}`, now: NOW })).status);
  }
  assert.deepEqual(results, ['sent', 'sent', 'sent', 'sent', 'sent', 'failed', 'failed', 'failed'], 'sign-ins may use only cap - reserves');
  // the real apply path (routes/apply.js deliverApplication) uses the application line
  seedJob(w, { id: 'ie:strat:1001' });
  const r = await w.fetch(applyRequest({ job_id: 'ie:strat:1001' }));
  assert.equal(r.status, 201);
  assert.equal(w.db.q('SELECT delivery_status FROM applications')[0].delivery_status, 'sent');
  assert.equal(w.mail.calls.length, 1, 'the application mail left although sign-ins hit their cap');
});

test('H1: reserves default to 0 = the old single pool (no behaviour change when unset)', async () => {
  const w = await makeWorld({ ...LIVE, MAIL_DAILY_CAP: '7' });
  const { mailLimit } = await workerModule('mail.js');
  assert.deepEqual(['other', 'application', 'alert'].map((k) => mailLimit(w.env, k)), [7, 7, 7]);
  // reserves larger than the cap clamp to it, never negative
  assert.deepEqual(['other', 'application', 'alert'].map((k) => mailLimit({ MAIL_DAILY_CAP: '5', APPLY_MAIL_RESERVE: '9', OPS_ALERT_MAIL_RESERVE: '9' }, k)), [0, 0, 5]);
});

test('H1: production wrangler.toml carries the reserves inside Resend Pro (50,000 / month) and every env declares them', () => {
  const v = envVars('env.production.vars');
  const cap = Number(v.MAIL_DAILY_CAP), apply = Number(v.APPLY_MAIL_RESERVE), alert = Number(v.OPS_ALERT_MAIL_RESERVE);
  assert.ok(31 * cap <= 50_000, 'the total (alerts included) never exceeds Pro');
  assert.ok(apply > 0 && alert > 0 && cap - apply - alert > 0, 'sign-ins keep a positive share');
  assert.equal(v.OPS_CHECKS_ENABLED, '1', 'H2: the second scheduler is on in production');
  for (const s of ['vars', 'env.staging.vars', 'env.staging-uk.vars', 'env.staging-gj.vars', 'env.staging-gj-uk.vars', 'env.production.vars']) {
    const e = envVars(s);
    for (const k of ['APPLY_MAIL_RESERVE', 'OPS_ALERT_MAIL_RESERVE', 'OPS_CHECKS_ENABLED']) assert.ok(k in e, `${s} declares ${k}`);
  }
});

// ---------- M-alert ----------

test('M-alert: an application refused for daily_cap still mails OPS_ALERT_EMAIL from the alert reserve', async () => {
  const w = await makeWorld({ ...LIVE, MAIL_DAILY_CAP: '3', OPS_ALERT_MAIL_RESERVE: '1', OPS_ALERT_EMAIL: 'ops@greenjobs.ie' });
  for (let i = 1; i <= 3; i++) seedJob(w, { id: `ie:strat:${2000 + i}` });
  for (let i = 1; i <= 3; i++) {
    const r = await w.fetch(applyRequest({ job_id: `ie:strat:${2000 + i}`, email: `a${i}@example.ie` }, { ip: `198.51.100.${i}` }));
    assert.equal(r.status, 201);
  }
  const status = w.db.q('SELECT delivery_status FROM applications ORDER BY rowid').map((r) => r.delivery_status);
  assert.deepEqual(status, ['sent', 'sent', 'failed'], 'applications stop one short of the cap (alert reserve)');
  const reasons = w.db.q("SELECT detail_json FROM audit_log WHERE action = 'delivery.failed'").map((r) => JSON.parse(r.detail_json).reason);
  assert.deepEqual(reasons, ['daily_cap']);
  const toOps = w.mail.calls.filter((c) => c.payload.to[0] === 'ops@greenjobs.ie');
  assert.equal(toOps.length, 1, 'the daily_cap alert was mailed');
  assert.match(toOps[0].payload.subject, /daily_cap/);
  assert.equal(sentToday(w), 3, 'the total still stops at MAIL_DAILY_CAP');
});

// ---------- M-sched ----------

test('M-sched: D1 throwing does not stop the uptime check; each failed stage is logged and named', async () => {
  const w = await makeWorld({ ...LIVE, UPTIME_ENABLED: '1', UPTIME_TARGETS: 'https://www.greenjobs.ie/ie/', ALERTS_ENABLED: '1', OPS_CHECKS_ENABLED: '1' });
  const probed = [];
  const h = await handlerFor(w, { transport: async () => ({ ok: true }), uptimeFetch: async (u) => { probed.push(u); return new Response('', { status: 200 }); } });
  w.env.DB = { prepare() { throw new Error('D1_ERROR: database unavailable'); }, batch() { throw new Error('D1_ERROR'); } };
  const errs = [];
  const orig = console.error;
  console.error = (...a) => errs.push(a.join(' '));
  let out;
  try {
    w.clock.now = new Date('2026-12-03T10:00:00Z');
    out = await h.scheduled({}, w.env, {});
  } finally {
    console.error = orig;
  }
  assert.deepEqual(probed, ['https://www.greenjobs.ie/ie/'], 'the uptime check ran with D1 down');
  assert.equal(out.uptime.checked, 1);
  assert.ok(out.errors.includes('retries'), JSON.stringify(out.errors));
  assert.ok(errs.some((e) => /cron: stage failed retries/.test(e)), 'console.error names the failed stage');
});

// ---------- M-scan ----------

function retrySql() {
  const src = readFileSync(resolve(WORKER, 'src/index.js'), 'utf8');
  const m = /prepare\(\s*`(SELECT a\.id, a\.cv_key[\s\S]*?)`/.exec(src);
  assert.ok(m, 'retry query found in index.js');
  return m[1];
}

test('M-scan: the every-minute retry query is bounded and served by applications_delivery (0013)', async () => {
  const sql = retrySql();
  assert.match(sql, /LIMIT 25/);
  assert.match(sql, /created_at >= \?1/);
  assert.ok(readFileSync(resolve(MIGRATIONS_DIR, '0013_delivery_indexes.sql'), 'utf8').includes('CREATE INDEX IF NOT EXISTS applications_delivery'), 'idempotent migration');
  const w = await makeWorld();
  const plan = w.db.sqlite.prepare(`EXPLAIN QUERY PLAN ${sql}`).all('2026-11-05T00:00:00Z', '2026-11-07T00:00:00Z', '2026-11-07T00:00:00Z').map((r) => r.detail);
  assert.ok(plan.some((d) => /\ba\b.*USING INDEX applications_delivery/.test(d)), plan.join(' | '));
  assert.ok(!plan.some((d) => /^SCAN a\b/.test(d)), `no full scan of applications: ${plan.join(' | ')}`);
  const cap = w.db.sqlite.prepare("EXPLAIN QUERY PLAN SELECT COUNT(*) AS n FROM audit_log WHERE action = 'mail.send' AND entity NOT LIKE 'list.%' AND at >= ?1").all('2026-11-07T00:00:00Z').map((r) => r.detail);
  assert.ok(cap.some((d) => /USING (COVERING )?INDEX audit_log_action_at/.test(d)), cap.join(' | '));
  const ops = w.db.sqlite.prepare("EXPLAIN QUERY PLAN SELECT COUNT(*) AS n FROM applications WHERE delivery_status = 'failed' AND created_at >= ?1").all('2026-11-05T00:00:00Z').map((r) => r.detail);
  assert.ok(ops.some((d) => /applications_delivery/.test(d)), ops.join(' | '));
  // re-running the migration is a no-op
  w.db.sqlite.exec(readFileSync(resolve(MIGRATIONS_DIR, '0013_delivery_indexes.sql'), 'utf8'));
});

// ---------- M-overlap ----------

async function failedApplication(w) {
  seedJob(w, { id: 'ie:strat:1001' });
  w.mail.ok = false;
  const r = await w.fetch(applyRequest({ job_id: 'ie:strat:1001' }));
  assert.equal(r.status, 201);
  assert.equal(w.db.q('SELECT delivery_status FROM applications')[0].delivery_status, 'failed');
  w.mail.ok = true;
}

test('M-overlap: two cron ticks in flight at once send a failed application exactly once', async () => {
  const w = await makeWorld(LIVE);
  await failedApplication(w);
  w.advance(5 * 60 * 1000);
  const [a, b] = await Promise.all([w.handler.scheduled({}, w.env, {}), w.handler.scheduled({}, w.env, {})]);
  assert.equal(a.retried + b.retried, 1, `one claim wins: ${JSON.stringify([a, b])}`);
  assert.equal(w.mail.calls.length, 2, 'original attempt + one retry, never two');
  assert.equal(w.db.q('SELECT delivery_status FROM applications')[0].delivery_status, 'sent');
});

test('M-overlap: a retry still in flight is leased; the next minute\'s tick does not send it again', async () => {
  const w = await makeWorld(LIVE);
  await failedApplication(w);
  w.advance(5 * 60 * 1000);
  let release;
  const sends = [];
  const h = await handlerFor(w, { transport: (payload, env, key) => { sends.push(key); return new Promise((r) => { release = () => r({ ok: true, status: 200 }); }); } });
  const first = h.scheduled({}, w.env, {});
  while (!release) await new Promise((r) => setImmediate(r)); // tick 1 is now waiting on the provider
  w.advance(60 * 1000);
  const second = await h.scheduled({}, w.env, {});
  assert.equal(second.retried, 0, 'leased row skipped');
  release();
  assert.equal((await first).retried, 1);
  assert.equal(sends.length, 1);
});

// ---------- H2 ----------

test('H2: the Worker cron checks failed deliveries, mail caps and sends a daily heartbeat to OPS_ALERT_EMAIL', async () => {
  const w = await makeWorld({ ...LIVE, OPS_CHECKS_ENABLED: '1', OPS_ALERT_EMAIL: 'ops@greenjobs.ie', MAIL_DAILY_CAP: '6' });
  await failedApplication(w); // 1 send attempt to the inbox (failed) + 1 delivery-failure alert mail
  const sent = [];
  // the applicant inbox keeps failing; ops mail goes through
  const h = await handlerFor(w, { transport: async (payload) => { sent.push(payload); return { ok: payload.to[0] === 'ops@greenjobs.ie', status: 200 }; } });
  w.clock.now = new Date('2026-11-07T08:05:00Z'); // minute 5 of the heartbeat hour; the row is 22 h old, still retried
  const out = await h.scheduled({}, w.env, {});
  assert.equal(out.ops.failed, 1);
  assert.deepEqual(out.ops.alerted.sort(), ['ops.failed_deliveries', 'ops.heartbeat']);
  const subjects = sent.filter((p) => p.to[0] === 'ops@greenjobs.ie').map((p) => p.subject);
  assert.ok(subjects.some((s) => /1 application deliveries failing/.test(s)) && subjects.some((s) => /Worker cron alive/.test(s)), subjects.join(' | '));
  // same hour again: no duplicate alert (one audit row per key)
  const again = await h.scheduled({}, w.env, {});
  assert.deepEqual(again.ops.alerted, []);
  // mail_caps: today's transactional total (2 ops mails + 2 below + this hour's failed_deliveries alert = 5) at >= 80%
  // of MAIL_DAILY_CAP 6
  for (let i = 0; i < 2; i++) w.db.sqlite.prepare("INSERT INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json) VALUES (?1, 'system', 'mail.send', 'application', ?2, ?3, '{}')").run('2026-11-07T09:00:00Z', `x${i}`, `mail:x${i}`);
  w.clock.now = new Date('2026-11-07T09:05:00Z');
  const caps = await h.scheduled({}, w.env, {});
  assert.ok(caps.ops.alerted.includes('ops.mail_caps'), JSON.stringify(caps.ops));
  // off by default: no 'ops' key, no query
  const off = await makeWorld(LIVE);
  assert.equal('ops' in (await off.handler.scheduled({}, off.env, {})), false);
  // other minutes: skipped
  w.clock.now = new Date('2026-11-07T09:06:00Z');
  assert.deepEqual((await h.scheduled({}, w.env, {})).ops, { skipped: true, reason: 'not_this_tick' });
});

// ---------- B1 (ux audit) ----------

/** The Origin a browser sends on a same-origin <form method="post"> navigation (Fetch "append a request Origin
 *  header": for a non-CORS POST the referrer policy decides; no-referrer -> "null"). */
function browserFormOrigin(policy, pageOrigin) {
  if (!policy || policy === 'no-referrer') return 'null';
  return pageOrigin; // same-origin, strict-origin-when-cross-origin, origin, ... all serialise the origin same-origin
}

test('B1: the account page policy lets a browser\'s same-origin sign-in POST through; Origin: null stays refused', async () => {
  const w = await makeWorld({ ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: 'test-account-signing-key-0123456789abcdef' });
  const page = await w.fetch(new Request('https://greenjobs.ie/ie/account/', { headers: { 'CF-Connecting-IP': '203.0.113.60' } }));
  assert.equal(page.status, 200);
  const policy = page.headers.get('Referrer-Policy');
  assert.equal(policy, 'same-origin');
  assert.match(await page.text(), /<form method="post" action="\/ie\/account\/sign-in"/);
  const post = (origin, ip) => w.fetch(new Request('https://greenjobs.ie/ie/account/sign-in', {
    method: 'POST', body: new URLSearchParams({ email: 'someone@example.ie' }),
    headers: { 'Content-Type': 'application/x-www-form-urlencoded', Origin: origin, 'CF-Connecting-IP': ip },
  }));
  const ok = await post(browserFormOrigin(policy, 'https://greenjobs.ie'), '203.0.113.61');
  assert.notEqual(ok.status, 403, 'a browser-equivalent POST is accepted');
  assert.ok([200, 303].includes(ok.status), `status ${ok.status}`);
  const bad = await post('null', '203.0.113.62');
  assert.equal(bad.status, 403, 'Origin: null is still refused (sameOrigin not weakened)');
  const cross = await post('https://evil.example', '203.0.113.63');
  assert.equal(cross.status, 403);
});

// ---------- M2 (ux audit) ----------

test('M2: the edition switch on a Worker page points at the other edition\'s board origin', async () => {
  const w = await makeWorld({ CANONICAL_ORIGIN_IE: 'https://www.greenjobs.ie', CANONICAL_ORIGIN_UK: 'https://www.greenjobs.co.uk' });
  seedJob(w, { id: 'ie:strat:1001' });
  seedJob(w, { id: 'uk:strat:3001', site: 'uk' });
  for (const [host, site, other, otherOrigin] of [['www.greenjobs.ie', 'ie', 'uk', 'https://www.greenjobs.co.uk'], ['www.greenjobs.co.uk', 'uk', 'ie', 'https://www.greenjobs.ie']]) {
    const r = await w.fetch(new Request(`https://${host}/${site}/jobs/`));
    assert.equal(r.status, 200);
    const html = await r.text();
    const href = (e) => (new RegExp(`<a href="([^"]*)" data-edswitch="${e}"`).exec(html) || [])[1];
    assert.equal(href(other), `${otherOrigin}/${other}/jobs/index.html`, `${site}: switch to ${other}`);
    assert.equal(href(site), `/${site}/jobs/index.html`, `${site}: own edition stays relative`);
  }
  // no CANONICAL_ORIGIN (tests, parity): relative as before
  const plain = await makeWorld();
  seedJob(plain, { id: 'ie:strat:1001' });
  const html = await (await plain.fetch(new Request('https://greenjobs.ie/ie/jobs/'))).text();
  assert.match(html, /<a href="\/uk\/jobs\/index\.html" data-edswitch="uk"/);
});
