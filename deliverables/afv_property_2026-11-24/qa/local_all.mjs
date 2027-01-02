// One command for the whole local test suite (never touches production): test build, four local servers with their own throwaway
// databases, a mock Telegram, every suite side by side, then a clean rebuild ready to deploy.
// usage (from site/): npm test            logs: <tmp>/afv-local-*/<suite>.log
import { spawn, spawnSync } from 'node:child_process';
import { createServer } from 'node:http';
import { mkdtempSync, openSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
const QA = dirname(fileURLToPath(import.meta.url)), SITE = join(QA, '..', 'site'), T = mkdtempSync(join(tmpdir(), 'afv-local-'));
const sh = (env, ...a) => { const r = spawnSync(a[0], a.slice(1), { cwd: SITE, encoding: 'utf8', env: { ...process.env, ...env } }); if (r.status) { console.error(r.stdout, r.stderr); process.exit(1); } };
let msgs = [], failing = false;
const mock = createServer((q, r) => { let b = ''; q.on('data', (c) => { b += c; }); q.on('end', () => {
  const u = new URL(q.url, 'http://x'); const send = (s, j) => { r.writeHead(s, { 'content-type': 'application/json' }); r.end(JSON.stringify(j)); };
  if (u.pathname === '/reset') { msgs = []; return send(200, {}); }
  if (u.pathname === '/fail') { failing = u.searchParams.get('on') === '1'; return send(200, {}); }
  if (u.pathname === '/msgs') return send(200, msgs);
  if (failing) return send(500, { ok: false });
  msgs.push(String(JSON.parse(b || '{}').text)); send(200, { ok: true, result: { message_id: msgs.length } }); }); }).listen(8799, '127.0.0.1');
sh({ TURNSTILE_SITEKEY: '1x00000000000000000000AA' }, 'node', 'build/build.mjs');
const good = (secret) => ['AFV_DEV=1', 'TOKEN_SECRET=local-token', 'IP_SALT=local-salt', `TURNSTILE_SECRET=${secret}`, 'ENQUIRY_RATE_MAX=14', 'TELEGRAM_BOT_TOKEN=local', 'TELEGRAM_CHAT_ID=1', 'TELEGRAM_API_BASE=http://127.0.0.1:8799', 'MOCK_EMAIL=ok'];
const PASS = '1x0000000000000000000000000000000AA', BLOCK = '2x0000000000000000000000000000000AA';
const state = [join(T, 'api'), join(T, 'web')];
for (const s of state) sh({}, 'npx', 'wrangler', 'd1', 'migrations', 'apply', 'afv-enquiries', '--local', '--persist-to', s);
const servers = [];
const startServer = (port, st, v) => { const log = openSync(join(T, `server-${port}.log`), 'w');
  servers.push(spawn('npx', ['wrangler', 'pages', 'dev', 'public', '--port', String(port), '--inspector-port', String(port + 1000), '--persist-to', st, ...v.flatMap((x) => ['--binding', x])], { cwd: SITE, detached: true, stdio: ['ignore', log, log] })); };
const stop = () => { for (const s of servers) try { process.kill(-s.pid); } catch {} mock.close(); };
process.on('SIGTERM', () => { stop(); process.exit(1); });
const waitUp = async (p) => { for (let i = 0; i < 80; i++) { try { if ((await fetch(`http://127.0.0.1:${p}/robots.txt`)).ok) return; } catch {} await new Promise((r) => setTimeout(r, 500)); }
  console.error(`server ${p} did not start: ${readFileSync(join(T, `server-${p}.log`), 'utf8').slice(-800)}`); stop(); process.exit(1); };
// servers that share a database folder start one after another: starting together can fail with SQLITE_BUSY
await Promise.all([
  (async () => { for (const [p, v] of [[8791, good(PASS)], [8789, good(BLOCK)], [8790, []]]) { startServer(p, state[0], v); await waitUp(p); } })(),
  (async () => { startServer(8788, state[1], good(PASS)); await waitUp(8788); })()
]);
const suites = { api: ['fix_r1_api.mjs', '--state', state[0]], ...Object.fromEntries(['desktop', 'iphone13', 'pixel7', 'reduced', 'columns'].map((x) => [x, ['functional.mjs', '--forms', '--part', x]])), wow: ['wow.mjs', '--base', 'http://127.0.0.1:8788'], ops: ['ops_dispatch_test.mjs'], about: ['about_page.mjs'], spec: ['spec_about.mjs'] };
const done = await Promise.all(Object.entries(suites).map(([n, [f, ...a]]) => new Promise((ok) => { const t0 = Date.now(); let o = ''; const c = spawn('node', [join(QA, f), ...a], { cwd: SITE }); c.stdout.on('data', (d) => { o += d; }); c.stderr.on('data', (d) => { o += d; }); c.on('close', (code) => { writeFileSync(join(T, `${n}.log`), o); const bad = o.split('\n').filter((l) => /^FAIL|Error:/.test(l)); console.log(`${code ? 'FAIL' : 'PASS'} ${n} (${Math.round((Date.now() - t0) / 1000)} s) ${join(T, `${n}.log`)}${bad.length ? '\n  ' + bad.slice(0, 15).map((x) => x.slice(0, 400)).join('\n  ') : ''}`); ok(code); }); })));
stop(); sh({}, 'node', 'build/build.mjs');
process.exit(done.some(Boolean) ? 1 : 0);
