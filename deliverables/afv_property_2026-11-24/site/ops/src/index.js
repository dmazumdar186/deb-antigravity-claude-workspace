// afv-ops: scheduled jobs for the AFV website. Runs two ways with the same code:
//  - GitHub Actions (.github/workflows/afv_ops.yml, every 15 min) via ops/run.mjs, D1 through the Cloudflare HTTP API (the default:
//    the Cloudflare account has no free cron slot);
//  - optionally as the Cloudflare Worker afv-ops (wrangler.toml, one */15 cron) once a cron slot is free.
// Each run dispatches by UTC time, and ops_runs (migration 0003) makes daily/weekly run once per period. env.DRY_RUN: no Telegram
// sends and no D1 writes (run.mjs turns writes into counts).
//  every run     uptime: GET SITE_URL/ and SITE_URL/api/health; Telegram on the first failure and on recovery (state in ops_state).
//  every run     alerts: new failed_alerts rows since the last check (ops_state last_failed_alert_id) -> one Telegram message, and
//                run.mjs exits 1 so the GitHub run fails and GitHub's failed-run email is a third channel (no Telegram/Gmail needed).
//  UTC hour 03   daily (first run in the hour): retention deletes (RETENTION_DAYS, default 365), ip_hash purge after 2 days, rate_log purge,
//                records a D1 Time Travel restore point (the last 7: the free-plan Time Travel window).
//  Mon UTC hour 08 weekly heartbeat (first run in the hour): counts only (visits, form starts, enquiries, callbacks, failed alerts), never personal data.

export const stats = { alertFailures: 0 }; // read by run.mjs: a failed alert turns the GitHub run red
export async function telegram(env, text) {
  if (env.DRY_RUN) { console.log(`[dry-run] would send Telegram: ${text}`); return true; }
  const ok = await send(env, text); if (!ok) stats.alertFailures++; return ok;
}
async function send(env, text) {
  if (!env.TELEGRAM_BOT_TOKEN || !env.TELEGRAM_CHAT_ID) { console.error('telegram not configured'); return false; }
  const base = /^http:\/\/127\.0\.0\.1:\d+$/.test(env.TELEGRAM_API_BASE || '') ? env.TELEGRAM_API_BASE : 'https://api.telegram.org';
  try {
    const r = await fetch(`${base}/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ chat_id: env.TELEGRAM_CHAT_ID, text, disable_web_page_preview: true }), signal: AbortSignal.timeout(8000)
    });
    if (!r.ok) console.error('telegram http', r.status);
    return r.ok;
  } catch (e) { console.error('telegram error', e && e.message); return false; }
}
const getState = async (env, key) => (await env.DB.prepare('SELECT value FROM ops_state WHERE key = ?').bind(key).first())?.value ?? null;
const setState = (env, key, value) => env.DB.prepare(`INSERT INTO ops_state (key, value) VALUES (?, ?)
  ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')`).bind(key, value).run();
const daysAgo = (d) => new Date(Date.now() - d * 86400000).toISOString();

async function probe(url, check) {
  try {
    const r = await fetch(url, { headers: { 'user-agent': 'afv-ops-monitor' }, redirect: 'follow', signal: AbortSignal.timeout(10000), cf: { cacheTtl: 0 } });
    const body = await r.text();
    if (!r.ok) return `${url} HTTP ${r.status}`;
    return check(body) ? null : `${url} unexpected body`;
  } catch (e) { return `${url} ${e && e.name === 'TimeoutError' ? 'timeout' : (e && e.message) || 'error'}`; }
}

export async function uptime(env) {
  const site = env.SITE_URL.replace(/\/$/, '');
  const problems = (await Promise.all([
    probe(`${site}/`, (b) => b.includes('AFV Property Services')),
    probe(`${site}/api/health`, (b) => { try { return JSON.parse(b).ok === true; } catch { return false; } })
  ])).filter(Boolean);
  const prev = JSON.parse((await getState(env, 'uptime')) || '{"status":"up"}');
  const now = new Date().toISOString();
  if (problems.length && prev.status !== 'down') {
    const sent = await telegram(env, `AFV website DOWN (${now.slice(0, 16)} UTC): ${problems.join('; ')}`);
    await setState(env, 'uptime', JSON.stringify({ status: 'down', since: now, alerted: sent }));
  } else if (problems.length && prev.status === 'down' && !prev.alerted) { // retry an alert that failed to send
    const sent = await telegram(env, `AFV website still DOWN since ${prev.since.slice(0, 16)} UTC: ${problems.join('; ')}`);
    if (sent) await setState(env, 'uptime', JSON.stringify({ ...prev, alerted: true }));
  } else if (!problems.length && prev.status === 'down') {
    const mins = Math.round((Date.parse(now) - Date.parse(prev.since)) / 60000);
    await telegram(env, `AFV website RECOVERED (${now.slice(0, 16)} UTC), down about ${mins} min.`);
    await setState(env, 'uptime', JSON.stringify({ status: 'up', since: now }));
  } else if (!problems.length && prev.since === undefined) {
    await setState(env, 'uptime', JSON.stringify({ status: 'up', since: now }));
  }
  return { problems };
}

export async function daily(env) {
  const days = Math.max(30, Number(env.RETENTION_DAYS) || 365); // floor 30 days so a typo cannot wipe recent enquiries
  const cut = daysAgo(days), cut2 = daysAgo(2);
  const db = env.DB;
  const res = await db.batch([
    db.prepare('DELETE FROM callbacks WHERE enquiry_id IN (SELECT id FROM enquiries WHERE created_at < ?)').bind(cut),
    db.prepare('DELETE FROM enquiries WHERE created_at < ?').bind(cut),
    db.prepare('DELETE FROM events WHERE ts < ?').bind(cut),
    db.prepare('DELETE FROM event_counts WHERE minute < ?').bind(cut.slice(0, 16)),
    db.prepare('DELETE FROM failed_alerts WHERE ts < ?').bind(cut),
    db.prepare('UPDATE enquiries SET ip_hash = NULL WHERE ip_hash IS NOT NULL AND created_at < ?').bind(cut2),
    db.prepare('DELETE FROM rate_log WHERE ts < ?').bind(cut2)
  ]);
  const deleted = { callbacks: res[0].meta.changes, enquiries: res[1].meta.changes, events: res[2].meta.changes, ip_hash_cleared: res[5].meta.changes };
  // D1 Time Travel keeps point-in-time history; record a restore point (timestamp) for the runbook.
  const point = new Date().toISOString();
  const pts = JSON.parse((await getState(env, 'restore_points')) || '[]'); pts.unshift(point);
  await setState(env, 'restore_points', JSON.stringify(pts.slice(0, 7))); // older points fall outside the free-plan Time Travel window
  await setState(env, 'last_daily', JSON.stringify({ at: point, retention_days: days, ...deleted }));
  return { deleted, restore_point: point };
}

// every run: failed_alerts rows newer than the last check. The marker (ops_state last_failed_alert_id) moves past every row it has
// reported, so a row alerts once (idempotent re-runs). First run ever: only rows from the last 24 h count, older ones are baselined.
// Returns { new: n }; n > 0 makes run.mjs exit 1 (even when the Telegram message went out) so GitHub emails the failed run.
export async function failedAlerts(env) {
  const db = env.DB;
  const last = await getState(env, 'last_failed_alert_id');
  const where = last === null ? 'ts >= ?' : 'id > ?';
  const arg = last === null ? daysAgo(1) : Number(last) || 0;
  const r = await db.prepare(`SELECT COUNT(*) AS n, MAX(id) AS m, GROUP_CONCAT(DISTINCT enquiry_id) AS ids FROM failed_alerts WHERE ${where}`).bind(arg).first();
  const n = (r && r.n) || 0;
  if (n > 0) {
    const ids = String(r.ids || '').split(',').filter(Boolean).slice(0, 10).join(', ');
    await telegram(env, `AFV: ${n} alert delivery failure(s)${ids ? `, enquiry id(s) ${ids}` : ''}. Read the enquiries in D1 afv-enquiries (failed_alerts table) and contact the people directly.`);
    await setState(env, 'last_failed_alert_id', String(r.m));
  } else if (last === null) {
    const mx = await db.prepare('SELECT COALESCE(MAX(id), 0) AS m FROM failed_alerts').first();
    await setState(env, 'last_failed_alert_id', String((mx && mx.m) || 0));
  }
  return { new: n };
}

export async function weekly(env) {
  // counts only (site/ops/kpi.sql defines the same KPIs); page_view and form_start are floors (event.js samples above 20/min)
  const since = daysAgo(7), db = env.DB;
  const [v, s, e, c, f] = await Promise.all([
    db.prepare("SELECT COALESCE(SUM(n), 0) AS n FROM event_counts WHERE name = 'page_view' AND minute >= ?").bind(since.slice(0, 16)).first(),
    db.prepare("SELECT COALESCE(SUM(n), 0) AS n FROM event_counts WHERE name = 'form_start' AND minute >= ?").bind(since.slice(0, 16)).first(),
    db.prepare("SELECT COUNT(*) AS n FROM enquiries WHERE created_at >= ? AND status != 'test'").bind(since).first(),
    db.prepare("SELECT COUNT(*) AS n FROM callbacks c JOIN enquiries e ON e.id = c.enquiry_id WHERE c.created_at >= ? AND e.status != 'test'").bind(since).first(),
    db.prepare('SELECT COUNT(*) AS n FROM failed_alerts WHERE ts >= ?').bind(since).first()
  ]);
  const up = JSON.parse((await getState(env, 'uptime')) || '{"status":"unknown"}');
  const n = (r) => Number((r && r.n) || 0);
  const counts = { visits: n(v), form_starts: n(s), enquiries: n(e), callbacks: n(c), failed_alerts: n(f), site: up.status };
  const pct = (a, b) => (b ? `${((100 * a) / b).toFixed(1)}%` : 'n/a');
  await telegram(env, `AFV weekly heartbeat (last 7 days): ${counts.visits} visits, ${counts.form_starts} form starts, ${counts.enquiries} enquiries (step-1 rate ${pct(counts.enquiries, counts.visits)}), ${counts.callbacks} callback requests (callback rate ${pct(counts.callbacks, counts.enquiries)}), ${counts.failed_alerts} failed alerts. Site is ${counts.site}.`);
  return counts;
}

// claim a (job, period) marker; true only for the first run in that period (dry-run: only checks, writes nothing)
async function claim(env, job, period) {
  if (env.DRY_RUN) return !(await env.DB.prepare('SELECT 1 AS x FROM ops_runs WHERE job = ? AND period = ?').bind(job, period).first());
  const r = await env.DB.prepare('INSERT OR IGNORE INTO ops_runs (job, period) VALUES (?, ?)').bind(job, period).run();
  return r.meta.changes === 1;
}
// The whole hour is the window (GitHub's schedule can start a run many minutes late or skip one); the ops_runs marker
// makes the first run inside the hour do the job and every later run skip it.
export function due(now) {
  const h = now.getUTCHours(), day = now.toISOString().slice(0, 10);
  return { daily: h === 3 ? day : null, weekly: now.getUTCDay() === 1 && h === 8 ? day : null };
}
// job-failure alerts are de-duplicated in ops_state (job_fail:<name>) with a RECOVERED message; if D1 itself is unreachable
// the alert goes out at most once an hour (the run in minutes 0-14).
async function jobFailed(env, name, msg, now) {
  let prev;
  try { prev = await getState(env, `job_fail:${name}`); } catch { prev = undefined; }
  if (prev === undefined) { if (now.getUTCMinutes() < 15) return telegram(env, `afv-ops job ${name} FAILED (state store unreachable): ${msg}`); return true; }
  if (prev) return true; // already alerted for this outage
  const sent = await telegram(env, `afv-ops job ${name} FAILED: ${msg}`);
  if (sent) try { await setState(env, `job_fail:${name}`, JSON.stringify({ since: now.toISOString(), msg })); } catch {}
  return sent;
}
async function jobOk(env, name) {
  try {
    const prev = await getState(env, `job_fail:${name}`); if (!prev) return;
    if (await telegram(env, `afv-ops job ${name} RECOVERED (failing since ${JSON.parse(prev).since.slice(0, 16)} UTC).`)) await env.DB.prepare('DELETE FROM ops_state WHERE key = ?').bind(`job_fail:${name}`).run();
  } catch {}
}
export async function dispatch(env, now = new Date()) {
  const out = { at: now.toISOString() };
  const run = async (name, fn) => {
    try { out[name] = await fn(env); await jobOk(env, name); }
    catch (e) { console.error('afv-ops job failed', name, e && e.message); out[name] = { error: String(e && e.message) }; await jobFailed(env, name, String(e && e.message).slice(0, 200), now); }
  };
  await run('uptime', uptime);
  await run('alerts', failedAlerts);
  const d = due(now);
  if (d.daily && await claim(env, 'daily', d.daily)) await run('daily', daily);
  if (d.weekly && await claim(env, 'weekly', d.weekly)) await run('weekly', weekly);
  console.log(JSON.stringify(out));
  return out;
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(dispatch(env, new Date(event.scheduledTime || Date.now())));
  },
  // no public HTTP surface (workers_dev = false); answer 404 if a route is ever attached
  async fetch() { return new Response('Not found', { status: 404 }); }
};
