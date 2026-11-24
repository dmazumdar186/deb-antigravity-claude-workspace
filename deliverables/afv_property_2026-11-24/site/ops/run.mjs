#!/usr/bin/env node
// afv-ops runner for GitHub Actions (or any Node >= 20 box): the same dispatch as the afv-ops Worker (src/index.js), with D1
// reached through the Cloudflare D1 HTTP query API. No dependencies.
//
// usage: node ops/run.mjs [--dry-run] [--at 2026-11-30T08:05:00Z] [--offline]
//   --dry-run  prints what it would do: probes / and /api/health (GET only), reads D1 if credentials are set, turns every
//              DELETE/UPDATE into a SELECT COUNT(*) ("would delete N"), logs every INSERT, sends no Telegram message.
//   --at       pretend the run happens at this UTC time (to see which jobs would fire).
//   --offline  with --dry-run: no D1 at all (an empty in-memory stand-in), for a box without credentials.
// env: CLOUDFLARE_API_TOKEN (D1 edit), CLOUDFLARE_ACCOUNT_ID, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID;
//      optional SITE_URL, RETENTION_DAYS, D1_DATABASE_ID (defaults from ops/wrangler.toml).
// exit: 0 ok; 1 a job failed, an alert could not be sent, or new failed_alerts rows were found (the workflow run turns red, and
//       GitHub's failed-run email is the third alert channel); 2 configuration error. --dry-run never exits 1 for failed_alerts.
import { readFileSync } from 'node:fs';
import { dispatch, stats, telegram } from './src/index.js';

const argv = process.argv.slice(2);
const DRY = argv.includes('--dry-run'), OFFLINE = argv.includes('--offline');
const atIx = argv.indexOf('--at'); const NOW = atIx > -1 ? new Date(argv[atIx + 1]) : new Date();
if (Number.isNaN(NOW.getTime())) { console.error('bad --at value'); process.exit(2); }
if (OFFLINE && !DRY) { console.error('--offline needs --dry-run'); process.exit(2); }

const toml = readFileSync(new URL('./wrangler.toml', import.meta.url), 'utf8');
const tv = (k) => (toml.match(new RegExp(`^${k}\\s*=\\s*"([^"]*)"`, 'm')) || [])[1];
const E = process.env;
const DB_ID = E.D1_DATABASE_ID || tv('database_id');
// tests only: CF_API_BASE may point at a 127.0.0.1 mock (qa/ops_dispatch_test.mjs); anything else means the real API
const CF_API = /^http:\/\/127\.0\.0\.1:\d+$/.test(E.CF_API_BASE || '') ? E.CF_API_BASE : 'https://api.cloudflare.com';

// ---- D1 over HTTP: the subset of the D1 binding API that src/index.js uses (prepare/bind/run/first, batch)
async function d1Query(sql, params) {
  const url = `${CF_API}/client/v4/accounts/${E.CLOUDFLARE_ACCOUNT_ID}/d1/database/${DB_ID}/query`;
  for (let attempt = 1; ; attempt++) {
    let r, j;
    try {
      r = await fetch(url, { method: 'POST', headers: { authorization: `Bearer ${E.CLOUDFLARE_API_TOKEN}`, 'content-type': 'application/json' }, body: JSON.stringify({ sql, params }), signal: AbortSignal.timeout(20000) });
      j = await r.json().catch(() => null);
    } catch (e) { if (attempt < 3) { await new Promise((ok) => setTimeout(ok, attempt * 2000)); continue; } throw new Error(`D1 API ${e.name === 'TimeoutError' ? 'timeout' : e.message}`); }
    if ((r.status === 429 || r.status >= 500) && attempt < 3) { await new Promise((ok) => setTimeout(ok, attempt * 2000)); continue; }
    if (!r.ok || !j || !j.success) throw new Error(`D1 API HTTP ${r.status}: ${((j && j.errors) || []).map((x) => x.message).join('; ').slice(0, 200)}`); // never echoes the token
    const res = j.result[0] || {};
    return { results: res.results || [], meta: res.meta || {} };
  }
}
// dry-run rewrite: DELETE FROM t WHERE c -> SELECT COUNT(*) FROM t WHERE c; UPDATE t SET ... WHERE c -> SELECT COUNT(*) FROM t WHERE c
function asCount(sql) {
  const s = sql.trim().replace(/\s+/g, ' ');
  let m = s.match(/^DELETE FROM (\w+)( WHERE .*)?$/i); if (m) return `SELECT COUNT(*) AS n FROM ${m[1]}${m[2] || ''}`;
  m = s.match(/^UPDATE (\w+) SET .*?( WHERE .*)$/i); if (m) return `SELECT COUNT(*) AS n FROM ${m[1]}${m[2]}`;
  return null;
}
const countParams = (sql, params) => { // UPDATE ... SET a = ? ... WHERE: drop the SET placeholders
  const s = sql.replace(/\s+/g, ' '); const m = s.match(/^\s*UPDATE \w+ SET (.*?) WHERE /i);
  return m ? params.slice((m[1].match(/\?/g) || []).length) : params;
};
function httpDb({ dry }) {
  const exec = async (sql, params) => {
    const write = !/^\s*SELECT/i.test(sql);
    if (dry && write) {
      const c = asCount(sql);
      if (c) { const n = (await d1Query(c, countParams(sql, params))).results[0]?.n ?? 0; console.log(`[dry-run] would change ${n} row(s): ${sql.trim().replace(/\s+/g, ' ').slice(0, 110)}`); return { results: [], meta: { changes: n } }; }
      console.log(`[dry-run] would write: ${sql.trim().replace(/\s+/g, ' ').slice(0, 110)}`); return { results: [], meta: { changes: 0 } };
    }
    return d1Query(sql, params);
  };
  return dbApi(exec);
}
function offlineDb() { // empty database stand-in: every SELECT finds nothing (counts are 0), every write is only printed
  return dbApi(async (sql) => {
    if (/^\s*SELECT COUNT/i.test(sql)) return { results: [{ n: 0 }], meta: {} };
    if (/^\s*SELECT/i.test(sql)) return { results: [], meta: {} };
    console.log(`[dry-run offline] would run: ${sql.trim().replace(/\s+/g, ' ').slice(0, 110)}`); return { results: [], meta: { changes: 0 } };
  });
}
function dbApi(exec) {
  const stmt = (sql, params = []) => ({
    bind: (...a) => stmt(sql, a),
    run: async () => { const r = await exec(sql, params); return { meta: { changes: Number(r.meta.changes || 0), last_row_id: r.meta.last_row_id } }; },
    first: async () => (await exec(sql, params)).results[0] ?? null,
    all: async () => ({ results: (await exec(sql, params)).results })
  });
  // sequential, in the given order (index.js deletes callbacks before their enquiries)
  return { prepare: (sql) => stmt(sql), batch: async (list) => { const out = []; for (const s of list) out.push(await s.run()); return out; } };
}

// ---- main
const haveCf = !!(E.CLOUDFLARE_API_TOKEN && E.CLOUDFLARE_ACCOUNT_ID && DB_ID);
if (!OFFLINE && !haveCf) {
  console.error('CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID missing: cannot reach D1 (use --dry-run --offline to preview without them)');
  if (!DRY && NOW.getUTCMinutes() < 15) await telegram(E, 'afv-ops (GitHub Actions) cannot run: Cloudflare credentials missing.'); // loud, at most hourly
  process.exit(2);
}
const env = {
  DB: OFFLINE ? offlineDb() : httpDb({ dry: DRY }),
  SITE_URL: E.SITE_URL || tv('SITE_URL'), RETENTION_DAYS: E.RETENTION_DAYS || tv('RETENTION_DAYS') || '365',
  TELEGRAM_BOT_TOKEN: E.TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID: E.TELEGRAM_CHAT_ID, DRY_RUN: DRY,
  TELEGRAM_API_BASE: E.TELEGRAM_API_BASE // tests only: honoured by src/index.js send() only when it is a 127.0.0.1 URL
};
if (DRY) console.log(`[dry-run] at ${NOW.toISOString()} site ${env.SITE_URL} retention ${env.RETENTION_DAYS} d, D1 ${OFFLINE ? 'offline stand-in' : 'read-only via HTTP API'}`);
const out = await dispatch(env, NOW);
const failed = Object.entries(out).filter(([, v]) => v && v.error).map(([k]) => k);
const newFailed = (out.alerts && out.alerts.new) || 0;
if (newFailed && DRY) console.log(`[dry-run] would exit 1: ${newFailed} new failed_alerts row(s)`);
if (failed.length || stats.alertFailures || (newFailed && !DRY)) {
  console.error(`afv-ops: ${failed.length ? `job(s) failed: ${failed.join(', ')}. ` : ''}${stats.alertFailures ? `${stats.alertFailures} Telegram alert(s) not sent. ` : ''}${newFailed && !DRY ? `${newFailed} new alert delivery failure(s) in failed_alerts (enquiries may be unseen).` : ''}`);
  process.exit(1);
}
