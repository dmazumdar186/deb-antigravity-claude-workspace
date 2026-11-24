#!/usr/bin/env node
// Unit test for afv-ops: time dispatch + once-per-period markers, job-failure alert de-dup + recovery, and ops/run.mjs --dry-run
// against a mock Cloudflare D1 HTTP API. Everything runs offline on 127.0.0.1: one mock server answers the site probes
// (/ and /api/health), the D1 query API (backed by in-memory SQLite, node:sqlite) and Telegram sendMessage (captured, never sent).
// usage: node qa/ops_dispatch_test.mjs   (Node >= 22.5)
import { DatabaseSync } from 'node:sqlite';
import { createServer } from 'node:http';
import { spawn } from 'node:child_process';
import { readFileSync, readdirSync } from 'node:fs';
const SITE = new URL('../site/', import.meta.url).pathname;
const fresh = () => { const d = new DatabaseSync(':memory:'); for (const f of readdirSync(SITE + 'migrations').sort()) d.exec(readFileSync(SITE + 'migrations/' + f, 'utf8')); return d; };
let db = fresh();
const sent = [];
const srv = createServer((req, res) => {
  let body = ''; req.on('data', (c) => { body += c; }); req.on('end', () => {
    const j = (code, o) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(o)); };
    if (req.method === 'GET' && req.url === '/') { res.writeHead(200, { 'content-type': 'text/html' }); return res.end('<title>AFV Property Services</title>'); }
    if (req.method === 'GET' && req.url === '/api/health') return j(200, { ok: true });
    if (/\/bot[^/]+\/sendMessage$/.test(req.url)) { sent.push(JSON.parse(body).text); return j(200, { ok: true }); }
    const m = req.url.match(/^\/client\/v4\/accounts\/[^/]+\/d1\/database\/[^/]+\/query$/);
    if (m && req.method === 'POST') {
      try {
        const { sql, params = [] } = JSON.parse(body); const st = dbHttp.prepare(sql);
        if (/^\s*SELECT/i.test(sql)) return j(200, { success: true, result: [{ results: st.all(...params), meta: {} }] });
        const r = st.run(...params); return j(200, { success: true, result: [{ results: [], meta: { changes: Number(r.changes), last_row_id: Number(r.lastInsertRowid) } }] });
      } catch (e) { return j(400, { success: false, errors: [{ message: e.message }] }); }
    }
    j(404, {});
  });
});
await new Promise((ok) => srv.listen(0, '127.0.0.1', ok));
const MOCK = `http://127.0.0.1:${srv.address().port}`;
let dbHttp = fresh();

let failNext = null; // SQL fragment + bound value that makes the D1 shim throw (simulated D1 outage for one query shape)
const stmt = (sql, args = []) => ({
  bind: (...a) => stmt(sql, a),
  run: async () => { if (failNext && sql.includes(failNext[0]) && args.includes(failNext[1])) throw new Error('D1 unavailable'); const r = db.prepare(sql).run(...args); return { meta: { changes: Number(r.changes), last_row_id: Number(r.lastInsertRowid) } }; },
  first: async () => { if (failNext && sql.includes(failNext[0]) && args.includes(failNext[1])) throw new Error('D1 unavailable'); return db.prepare(sql).get(...args) ?? null; }
});
const env = { DB: { prepare: (s) => stmt(s), batch: async (list) => { const o = []; for (const x of list) o.push(await x.run()); return o; } }, SITE_URL: MOCK, RETENTION_DAYS: '365', TELEGRAM_BOT_TOKEN: 'test-token', TELEGRAM_CHAT_ID: '1', TELEGRAM_API_BASE: MOCK };
const { dispatch, due } = await import(SITE + 'ops/src/index.js');
let fails = 0; const ok = (n, c, d = '') => { console.log(`${c ? 'PASS' : 'FAIL'}  ${n}${d ? `  (${d})` : ''}`); if (!c) fails++; };
const keys = async (t) => Object.keys(await dispatch(env, new Date(t))).filter((k) => k !== 'at');

// ---- due(): the whole UTC hour is the window (GitHub's schedule runs late); markers stop repeats
ok('due: 03:00 daily', due(new Date('2026-11-29T03:00:00Z')).daily === '2026-11-29');
ok('due: 03:59 daily (late GitHub run still inside the hour)', due(new Date('2026-11-29T03:59:00Z')).daily === '2026-11-29');
ok('due: 02:59 and 04:00 not daily', !due(new Date('2026-11-29T02:59:00Z')).daily && !due(new Date('2026-11-29T04:00:00Z')).daily);
ok('due: Mon 08:47 weekly', due(new Date('2026-11-30T08:47:00Z')).weekly === '2026-11-30');
ok('due: Mon 09:00 and Sun 08:00 not weekly', !due(new Date('2026-11-30T09:00:00Z')).weekly && !due(new Date('2026-11-29T08:00:00Z')).weekly);

// ---- dispatch + ops_runs markers
ok('03:00 Sun: uptime + daily', (await keys('2026-11-29T03:00:00Z')).join() === 'uptime,alerts,daily');
ok('03:00 Sun again: daily not repeated', (await keys('2026-11-29T03:00:30Z')).join() === 'uptime,alerts');
ok('03:45: uptime only (daily already done)', (await keys('2026-11-29T03:45:00Z')).join() === 'uptime,alerts');
ok('10:00: uptime only', (await keys('2026-11-29T10:00:00Z')).join() === 'uptime,alerts');
ok('Mon 08:00: uptime + weekly', (await keys('2026-11-30T08:00:00Z')).join() === 'uptime,alerts,weekly');
ok('Mon 08:05 again: weekly not repeated', (await keys('2026-11-30T08:05:00Z')).join() === 'uptime,alerts');
ok('Tue 08:00: no weekly', (await keys('2026-12-01T08:00:00Z')).join() === 'uptime,alerts');
ok('next day 03:00: daily runs again', (await keys('2026-11-30T03:00:00Z')).join() === 'uptime,alerts,daily');
ok('first run of the day at 03:52 (late schedule): daily runs', (await keys('2026-12-02T03:52:00Z')).join() === 'uptime,alerts,daily');
ok('Mon first run at 08:58: weekly runs', (await keys('2026-12-07T08:58:00Z')).join() === 'uptime,alerts,weekly');
ok('ops_runs holds 5 markers', db.prepare('SELECT COUNT(job) AS n FROM ops_runs').get().n === 5);
ok('weekly heartbeat is counts only', sent.filter((t) => /weekly heartbeat/.test(t)).length === 2 && sent.every((t) => !/@/.test(t)));

ok('weekly heartbeat carries KPI counts (visits, form starts, step-1 rate, callback rate)', sent.filter((t) => /weekly heartbeat/.test(t)).every((t) => /\d+ visits, \d+ form starts, \d+ enquiries \(step-1 rate [^)]+\), \d+ callback requests \(callback rate [^)]+\)/.test(t)), sent.find((t) => /weekly/.test(t)));

// ---- failed_alerts: checked on EVERY run (not only daily); each new row alerts once; old rows baselined on the first check
sent.length = 0;
db.prepare("INSERT INTO failed_alerts (enquiry_id, kind, channel, error, ts) VALUES (41, 'enquiry', 'telegram', 'x', '2026-11-01T00:00:00.000Z')").run(); // marker already set by earlier runs, so any new id counts
let o1 = await dispatch(env, new Date('2026-12-03T10:15:00Z'));
ok('new failed_alerts row: reported on the next 15-min run (non-daily hour)', o1.alerts && o1.alerts.new === 1 && sent.some((t) => /1 alert delivery failure\(s\), enquiry id\(s\) 41/.test(t)), JSON.stringify(o1.alerts) + JSON.stringify(sent));
sent.length = 0;
o1 = await dispatch(env, new Date('2026-12-03T10:30:00Z'));
ok('same row not reported twice (marker in ops_state)', o1.alerts.new === 0 && !sent.some((t) => /delivery failure/.test(t)));
db.prepare("INSERT INTO failed_alerts (enquiry_id, kind, channel, error) VALUES (42, 'enquiry', 'telegram', 'x'), (42, 'enquiry', 'email', 'y')").run();
o1 = await dispatch(env, new Date('2026-12-03T10:45:00Z'));
ok('two more rows (one enquiry): one message, count 2, id listed once', o1.alerts.new === 2 && sent.filter((t) => /2 alert delivery failure\(s\), enquiry id\(s\) 42\./.test(t)).length === 1, JSON.stringify(sent));
{ const d2 = fresh(); const env2 = { ...env, DB: { prepare: (q) => { const st = (sql, args = []) => ({ bind: (...a) => st(sql, a), run: async () => { const r = d2.prepare(sql).run(...args); return { meta: { changes: Number(r.changes) } }; }, first: async () => d2.prepare(sql).get(...args) ?? null }); return st(q); }, batch: async () => [] } };
  d2.prepare("INSERT INTO failed_alerts (enquiry_id, kind, channel, ts) VALUES (7, 'enquiry', 'email', '2020-01-01T00:00:00.000Z')").run();
  sent.length = 0; const o2 = await dispatch(env2, new Date('2026-12-03T10:00:00Z'));
  ok('first check ever: rows older than 24 h are baselined, not alerted', o2.alerts.new === 0 && !sent.some((t) => /delivery failure/.test(t)) && d2.prepare("SELECT value FROM ops_state WHERE key = 'last_failed_alert_id'").get().value === '1'); }

// ---- job-failure alert: one FAILED, no repeat while failing, one RECOVERED
sent.length = 0;
failNext = ['ops_state WHERE key = ?', 'uptime'];
await keys('2026-12-03T11:00:00Z'); await keys('2026-12-03T11:15:00Z'); await keys('2026-12-03T11:30:00Z');
ok('uptime job failing 3 runs: exactly one FAILED alert', sent.filter((t) => /job uptime FAILED/.test(t)).length === 1, JSON.stringify(sent));
failNext = null;
await keys('2026-12-03T11:45:00Z'); await keys('2026-12-03T12:00:00Z');
ok('then recovers: exactly one RECOVERED alert', sent.filter((t) => /job uptime RECOVERED/.test(t)).length === 1, JSON.stringify(sent));
ok('failure marker cleared', !db.prepare("SELECT 1 AS x FROM ops_state WHERE key = 'job_fail:uptime'").get());

// ---- site down: one DOWN, no repeat, one RECOVERED (state in ops_state)
sent.length = 0;
const down = { ...env, SITE_URL: 'http://127.0.0.1:9' };
await dispatch(down, new Date('2026-12-03T13:00:00Z')); await dispatch(down, new Date('2026-12-03T13:15:00Z'));
await dispatch(env, new Date('2026-12-03T13:30:00Z'));
ok('site down twice then up: one DOWN + one RECOVERED', sent.filter((t) => /website DOWN/.test(t)).length === 1 && sent.filter((t) => /website RECOVERED/.test(t)).length === 1, JSON.stringify(sent));

// ---- ops/run.mjs --dry-run against the mock D1 HTTP API: counts, deletes nothing, sends nothing, writes no marker
dbHttp.prepare("INSERT INTO enquiries (page, category, name, email, status, created_at) VALUES ('/qa', 'selling', 'Old', 'old@example.com', 'test', '2024-01-01T00:00:00.000Z')").run();
dbHttp.prepare("INSERT INTO enquiries (page, category, name, email, status) VALUES ('/qa', 'selling', 'New', 'new@example.com', 'test')").run();
sent.length = 0;
// async spawn: the mock server in this process must keep answering while run.mjs runs
const runOps = (args, extra) => new Promise((done) => {
  const p = spawn(process.execPath, [SITE + 'ops/run.mjs', ...args], { env: { PATH: process.env.PATH, ...extra } });
  let o = '', e = ''; p.stdout.on('data', (c) => { o += c; }); p.stderr.on('data', (c) => { e += c; }); p.on('close', (code) => done({ code, o: o + e, stdout: o, stderr: e }));
});
const runOut = await runOps(['--dry-run', '--at', '2026-11-30T03:20:00Z'], { CF_API_BASE: MOCK, CLOUDFLARE_API_TOKEN: 'test', CLOUDFLARE_ACCOUNT_ID: 'acct', SITE_URL: MOCK, TELEGRAM_BOT_TOKEN: 'test-token', TELEGRAM_CHAT_ID: '1' });
ok('dry-run exits 0', runOut.code === 0, runOut.o.slice(-300));
ok('dry-run reports it would delete 1 old enquiry', /would change 1 row\(s\): DELETE FROM enquiries WHERE created_at < \?/.test(runOut.o));
ok('dry-run deleted nothing', dbHttp.prepare('SELECT COUNT(*) AS n FROM enquiries').get().n === 2);
ok('dry-run wrote no ops_runs marker and no ops_state', dbHttp.prepare('SELECT COUNT(*) AS n FROM ops_runs').get().n === 0 && dbHttp.prepare('SELECT COUNT(*) AS n FROM ops_state').get().n === 0);
ok('dry-run sent no Telegram message', sent.length === 0 && /would send Telegram|would change/.test(runOut.o));
const off = await runOps(['--dry-run', '--offline', '--at', '2026-11-30T08:10:00Z'], { SITE_URL: MOCK });
ok('dry-run --offline (no credentials) previews uptime + weekly', off.code === 0 && /"weekly"/.test(off.stdout) && /would send Telegram: AFV weekly heartbeat/.test(off.stdout), off.stderr.slice(0, 200));
const nocred = await runOps(['--dry-run'], {});
ok('no Cloudflare credentials: exit 2, fails loud', nocred.code === 2 && /CLOUDFLARE_API_TOKEN/.test(nocred.stderr));

// ---- live (non-dry) run.mjs against the mock: a new failed_alerts row -> Telegram + exit 1 (GitHub failure email); re-run -> exit 0
const liveEnv = { CF_API_BASE: MOCK, CLOUDFLARE_API_TOKEN: 'test', CLOUDFLARE_ACCOUNT_ID: 'acct', SITE_URL: MOCK, TELEGRAM_BOT_TOKEN: 'test-token', TELEGRAM_CHAT_ID: '1', TELEGRAM_API_BASE: MOCK };
const base = await runOps(['--at', '2026-11-30T10:05:00Z'], liveEnv);
ok('run.mjs live, no failures: exit 0, marker baselined', base.code === 0 && dbHttp.prepare("SELECT value FROM ops_state WHERE key = 'last_failed_alert_id'").get()?.value === '0', base.o.slice(-300));
dbHttp.prepare("INSERT INTO failed_alerts (enquiry_id, kind, channel, error) VALUES (2, 'enquiry', 'telegram', 'x')").run();
sent.length = 0;
const red = await runOps(['--at', '2026-11-30T10:20:00Z'], liveEnv);
ok('run.mjs live, new failed_alerts row: Telegram sent AND exit 1', red.code === 1 && sent.some((t) => /1 alert delivery failure/.test(t)) && /new alert delivery failure/.test(red.stderr), `${red.code} ${red.stderr.slice(0, 200)}`);
const again = await runOps(['--at', '2026-11-30T10:35:00Z'], liveEnv);
ok('run.mjs live re-run: same row not re-alerted, exit 0 (idempotent)', again.code === 0 && sent.filter((t) => /delivery failure/.test(t)).length === 1, again.o.slice(-200));
dbHttp.prepare("INSERT INTO failed_alerts (enquiry_id, kind, channel, error) VALUES (2, 'enquiry', 'email', 'y')").run();
const dryRed = await runOps(['--dry-run', '--at', '2026-11-30T10:50:00Z'], liveEnv);
ok('run.mjs --dry-run with a new row: reports "would exit 1", exits 0, moves no marker', dryRed.code === 0 && /would exit 1: 1 new failed_alerts/.test(dryRed.o) && dbHttp.prepare("SELECT value FROM ops_state WHERE key = 'last_failed_alert_id'").get().value === '1', dryRed.o.slice(-300));

// ---- site/ops/kpi.sql: every named query runs on the migrated schema and returns rows
{ const k = fresh(); const blocks = readFileSync(SITE + 'ops/kpi.sql', 'utf8').split(/^-- name: /m).slice(1); const bad = [];
  for (const b of blocks) { const name = b.split(/\s/)[0]; try { k.prepare(b.slice(b.indexOf('\n') + 1).trim()).all(); } catch (e) { bad.push(`${name}: ${e.message}`); } }
  ok(`kpi.sql: ${blocks.length} named queries run on the schema`, blocks.length >= 10 && !bad.length, bad.join('; ')); }

srv.close();
console.log(`\n${fails ? 'FAILED' : 'PASSED'}: ${fails} failure(s)`);
process.exit(fails ? 1 : 0);
