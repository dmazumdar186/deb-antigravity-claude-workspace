/* GreenJobs drill: an application survives a mail outage and the cron delivers it once (applications.backups[0]).

description: Runs the real platform Worker in workerd (wrangler dev --local) with an empty local D1 (schema.sql + every
  migration) and local R2. The provider is a stand-in on 127.0.0.1: the entry shim passes the product's own
  resendTransport() a fetch that can only reach that address. Sequence: provider down (503); one synthetic application
  posted to /api/apply; Worker process stopped and started again; the cron fired once a minute through workerd's
  scheduled event with the real clock (5 min retry lease); provider up after the first failed retry; two more ticks.
  Pass: row 'failed' after posting and after the restart, then 'sent'; exactly one mail accepted, with the CV attached;
  every attempt with the same idempotency key; nothing more sent by the later ticks. Synthetic data only, no
  Cloudflare credentials in the child environment, no real mail, spend 0.00. Takes about 13 minutes (real lease).
inputs: --wrangler PATH (wrangler's bin/wrangler.js) [--work DIR, default .tmp/drill_application_retry, wiped]
  [--evidence PATH]
outputs: stdout progress, evidence JSON (counts and statuses). Exit 0 pass, 1 fail.

Directive: directives/gtm_client_workflows/greenjobs_redesign.md */
import { execFileSync, spawn } from 'node:child_process';
import { mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '../../../..');
const WORKER = path.resolve(HERE, '../platform_worker');
const D1 = path.join(REPO, 'deliverables/greenjobs_migration_2026-11-06/build/d1');
const arg = (n, d) => { const i = process.argv.indexOf(`--${n}`); return i > 0 ? process.argv[i + 1] : d; };
const WRANGLER = arg('wrangler');
const WORK = path.resolve(arg('work', path.join(REPO, '.tmp/drill_application_retry')));
const EVIDENCE = arg('evidence');
if (!WRANGLER) { console.error('--wrangler PATH is required'); process.exit(1); }
const PORT = 8791, SINK = 8792, STATE = path.join(WORK, 'state'), JOB = 'ie:gj:drill1';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const t0 = Date.now();
const log = [];
const note = (step, detail) => { const e = { t_s: Math.round((Date.now() - t0) / 1000), step, ...detail }; log.push(e); console.log(JSON.stringify(e)); };

rmSync(WORK, { recursive: true, force: true });
mkdirSync(WORK, { recursive: true });

const env = {};
for (const k of ['PATH', 'LANG', 'TMPDIR']) if (process.env[k]) env[k] = process.env[k];
Object.assign(env, { HOME: WORK, WRANGLER_SEND_METRICS: 'false', CI: '1' });

let toml = readFileSync(path.join(WORKER, 'wrangler.toml'), 'utf8').split('\n');
toml = toml.slice(0, toml.findIndex((l) => l.startsWith('[env.'))).join('\n');
const set = (re, to) => { if (!re.test(toml)) throw new Error(`wrangler.toml target not found: ${re}`); toml = toml.replace(re, to); };
set(/^main = .*$/m, `main = ${JSON.stringify(path.join(WORK, 'entry.js'))}`);
set(/^HOST_SITE_MAP = .*$/m, `HOST_SITE_MAP = '{"localhost":"ie"}'`);
set(/^database_id = .*$/m, 'database_id = "00000000-0000-4000-8000-000000000000"');
set(/^DRY_RUN = "1"/m, 'DRY_RUN = "0"');
set(/^LIVE_CONFIRM = ""/m, 'LIVE_CONFIRM = "send-applications"');
set(/^MAIL_PROVIDER = "none"/m, 'MAIL_PROVIDER = "resend"');
set(/^MAIL_FROM = ""/m, 'MAIL_FROM = "Drill <drill@example.com>"');
set(/^APPLY_INBOX_IE = ""/m, 'APPLY_INBOX_IE = "inbox@example.com"');
writeFileSync(path.join(WORK, 'wrangler.toml'), `${toml}\n`);
writeFileSync(path.join(WORK, '.dev.vars'), 'RESEND_API_KEY=local-placeholder\nMAIL_RECIPIENT_ALLOWLIST=inbox@example.com\n');
writeFileSync(path.join(WORK, 'entry.js'), `
import { createHandler } from ${JSON.stringify(path.join(WORKER, 'src/index.js'))};
import { resendTransport } from ${JSON.stringify(path.join(WORKER, 'src/mail.js'))};
export { RateCounter } from ${JSON.stringify(path.join(WORKER, 'src/rate_counter.js'))};
const h = createHandler({ mailTransport: resendTransport((url, init) => fetch('http://127.0.0.1:${SINK}/emails', init)) });
export default { fetch: (r, e, c) => h.fetch(r, e, c), async scheduled(ev, e, c) { console.log('CRON ' + JSON.stringify(await h.scheduled(ev, e, c))); } };
`);

const wr = (args) => execFileSync(process.execPath, [WRANGLER, ...args], { cwd: WORK, env, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
const d1 = (...a) => wr(['d1', 'execute', 'greenjobs', '--local', '--persist-to', STATE, '--json', ...a]);
const q = (sql) => JSON.parse(d1('--command', sql))[0].results;
const row = () => q('SELECT delivery_status, cv_key IS NOT NULL AS cv_stored FROM applications');

let up = false;
const calls = [];
const sink = http.createServer((req, res) => {
  let b = '';
  req.on('data', (c) => { b += c; });
  req.on('end', () => {
    const m = JSON.parse(b);
    calls.push({ accepted: up, key: req.headers['idempotency-key'], attachments: (m.attachments || []).length });
    res.writeHead(up ? 200 : 503, { 'Content-Type': 'application/json' });
    res.end(up ? '{"id":"drill"}' : '{"message":"down"}');
  });
});

let child, out = '';
async function start() {
  child = spawn(process.execPath, [WRANGLER, 'dev', '--local', '--test-scheduled', '--port', String(PORT), '--persist-to', STATE],
    { cwd: WORK, env, detached: true, stdio: ['ignore', 'pipe', 'pipe'] });
  for (const s of [child.stdout, child.stderr]) s.on('data', (d) => { out += d; });
  for (let i = 0; i < 60; i++) {
    await sleep(1000);
    try { if ((await fetch(`http://localhost:${PORT}/api/jobs`)).status === 200) return; } catch { /* starting */ }
  }
  throw new Error(`worker did not start: ${out.slice(-800)}`);
}
async function stop() {
  if (!child) return;
  const c = child; child = null;
  const gone = new Promise((r) => c.once('exit', r));
  try { process.kill(-c.pid, 'SIGTERM'); } catch { return; }
  await Promise.race([gone, sleep(8000)]);
  try { process.kill(-c.pid, 'SIGKILL'); } catch { /* gone */ }
}
async function tick() {
  const from = out.length;
  const r = await fetch(`http://localhost:${PORT}/__scheduled?cron=*+*+*+*+*`);
  await r.text();
  await sleep(1500);
  const m = out.slice(from).match(/CRON (\{.*\})/);
  return m ? JSON.parse(m[1]) : null;
}

let pass = false, error = null;
const checks = {};
try {
  await new Promise((r) => sink.listen(SINK, '127.0.0.1', r));
  d1('--file', path.join(D1, 'schema.sql'));
  const skipped = [];
  for (const f of readdirSync(path.join(D1, 'migrations')).filter((x) => x.endsWith('.sql')).sort()) {
    try { d1('--file', path.join(D1, 'migrations', f)); } catch (e) {
      const why = `${e.stdout || ''}${e.stderr || ''}`;
      if (!/duplicate column name/.test(why)) throw new Error(`migration ${f}: ${why.slice(-300)}`);
      skipped.push(f); // schema.sql already carries it
    }
  }
  const at = new Date().toISOString().replace(/\.\d+Z$/, 'Z');
  const closing = new Date(Date.now() + 30 * 86400e3).toISOString().slice(0, 10);
  d1('--command', `INSERT INTO employers (id, site, source, name, name_norm, created_at, updated_at) VALUES ('ie:e','ie','console','Drill Employer','drill employer','${at}','${at}');
INSERT INTO jobs (id, site, source, employer_id, title, location, description, apply_mode, status, posted_at, closing_at, created_by, created_at, updated_at)
VALUES ('${JOB}','ie','console','ie:e','Drill Role','Dublin','A synthetic role used only for this drill.','email','live','${at}','${closing}','drill','${at}','${at}')`);
  note('database ready', { migrations_already_in_schema: skipped });

  await start();
  const fd = new FormData();
  for (const [k, v] of Object.entries({ job_id: JOB, name: 'Drill Person', email: 'applicant@example.com', consent: 'yes', website: '', ts: String(Date.now() - 60_000) })) fd.append(k, v);
  fd.append('cv', new File([new TextEncoder().encode('%PDF-1.7\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF')], 'cv.pdf', { type: 'application/pdf' }));
  const r = await fetch(`http://localhost:${PORT}/api/apply`, { method: 'POST', body: fd });
  const j = await r.json();
  note('applied, provider down', { http: r.status, delivery: j.delivery, provider_calls: calls.length });
  await stop();
  const afterStop = row();
  note('worker stopped', { rows: afterStop });
  checks.stored_failed_after_restart = r.status === 201 && afterStop.length === 1 && afterStop[0].delivery_status === 'failed' && afterStop[0].cv_stored === 1;
  await start();
  note('worker started again', {});

  let sentAt = 0;
  for (let i = 1; i <= 16; i++) {
    const res = await tick();
    note(`cron tick ${i}`, { result: res, provider_up: up, provider_calls: calls.length, accepted: calls.filter((c) => c.accepted).length });
    if (!up && res && res.failed === 1) { checks.failed_retry_kept_for_later = true; up = true; note('provider up again', {}); }
    if (!sentAt && calls.some((c) => c.accepted)) sentAt = i;
    if (sentAt && i >= sentAt + 2) break;
    await sleep(58_000);
  }
  await stop();
  const end = row();
  const ok = calls.filter((c) => c.accepted);
  note('end', { rows: end, provider_calls: calls.length, accepted: ok.length });
  checks.row_sent = end.length === 1 && end[0].delivery_status === 'sent';
  checks.one_mail_accepted_with_cv = ok.length === 1 && ok[0].attachments === 1;
  checks.same_idempotency_key = calls.length >= 3 && new Set(calls.map((c) => c.key)).size === 1 && !!calls[0].key;
  pass = ['stored_failed_after_restart', 'failed_retry_kept_for_later', 'row_sent', 'one_mail_accepted_with_cv', 'same_idempotency_key'].every((k) => checks[k]);
} catch (e) {
  error = String(e.message || e).slice(0, 600);
  console.error(error);
} finally {
  await stop();
  sink.close();
  rmSync(WORK, { recursive: true, force: true });
}
if (EVIDENCE) writeFileSync(EVIDENCE, `${JSON.stringify({ drill: 'ops/drill_application_retry.mjs', at: new Date(t0).toISOString(), pass, error, checks, log }, null, 1)}\n`);
console.log(pass ? 'PASS' : 'FAIL');
process.exit(pass ? 0 : 1);
