// Scheduled uptime check, run by this Worker's cron inside the Controller's own Cloudflare account (no member data:
// public board pages only). The Worker-side twin of ops/uptime_probe.py's http checks, so monitoring needs no machine
// of the Processor's. OFF until the Controller's account is configured: UPTIME_ENABLED = "1" and UPTIME_TARGETS (comma
// list of https URLs) in wrangler.toml [env.production.vars]. A target is up when it answers 2xx/3xx within
// UPTIME_TIMEOUT_MS (default 20 s). Every failed check writes one audit_log 'uptime.slow' row; the second failed check in
// a row (the row of the check before is there) is an outage: one 'uptime.down' row per target per UTC hour and, on that
// row only, a mail to OPS_ALERT_EMAIL through mailer.opsAlert (live mail only, under MAIL_DAILY_CAP). So one slow answer
// mails nobody and a real outage alerts within two checks, 20 minutes (G79). When the 'uptime.slow' row cannot be read
// or written the first failed check alerts: a doubt is never silent.
// H28: a board that answers 200 with a stored or as-built page because its live read failed (x-gj-render below) counts
// as a failed check too, so the fallback never hides the failure.
// D1 backups need no schedule here: D1 Time Travel keeps 30 days of point-in-time restore automatically.

import { nowIso } from './util.js';

const DEFAULT_TIMEOUT_MS = 20000;
const MAX_TARGETS = 30;
const DEGRADED = ['stale-copy', 'static-fallback', 'static-unstamped'];

export function uptimeTargets(env) {
  return String(env.UPTIME_TARGETS || '')
    .split(',')
    .map((s) => s.trim())
    .filter((s) => /^https:\/\/[a-z0-9.-]+(\/[^\s]*)?$/i.test(s))
    .slice(0, MAX_TARGETS);
}

async function check(url, fetchImpl, timeoutMs) {
  try {
    const r = await fetchImpl(url, { method: 'GET', redirect: 'manual', signal: AbortSignal.timeout(timeoutMs) });
    const render = r.headers?.get('x-gj-render') || '';
    if (r.status === 200 && DEGRADED.includes(render)) return { url, ok: false, status: 200, error: render };
    return { url, ok: r.status >= 200 && r.status < 400, status: r.status };
  } catch (e) {
    return { url, ok: false, status: 0, error: e && e.name === 'TimeoutError' ? 'timeout' : 'network' };
  }
}

/** Log this failed check; true when the check before it failed too, or when that cannot be told. */
async function failedTwice(db, d, now, every) {
  const tick = new Date(Math.floor(now.getTime() / 60000) * 60000); // the cron fired twice in a minute = one check
  try {
    const prev = await db.prepare("SELECT 1 AS x FROM audit_log WHERE action = ?1 AND entity = 'uptime' AND entity_id = ?2 AND at >= ?3 AND at < ?4 LIMIT 1")
      .bind('uptime.slow', d.url, nowIso(new Date(tick.getTime() - every * 60000)), nowIso(tick)).first();
    await db.prepare('INSERT OR IGNORE INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)')
      .bind(nowIso(now), 'system', 'uptime.slow', 'uptime', d.url, `uptime.slow:${d.url}@${nowIso(tick)}`, JSON.stringify({ status: d.status, error: d.error || null })).run();
    return !!prev;
  } catch {
    console.error('uptime: audit_failed', d.url);
    return true;
  }
}

/** Returns {skipped:true} when off, else {checked, down:[url...], alerted} (down = failed this check). Never throws. */
export async function runUptime(env, { fetchImpl = (...a) => fetch(...a), mailer, now }) {
  if (env.UPTIME_ENABLED !== '1') return { skipped: true };
  const every = Number(env.UPTIME_EVERY_MIN) > 0 ? Number(env.UPTIME_EVERY_MIN) : 10; // production cron ticks every minute
  if (now.getUTCMinutes() % every !== 0) return { skipped: true, reason: 'not_this_tick' };
  const targets = uptimeTargets(env);
  if (!targets.length) return { skipped: true, reason: 'no_targets' };
  const timeoutMs = Number(env.UPTIME_TIMEOUT_MS) > 0 ? Number(env.UPTIME_TIMEOUT_MS) : DEFAULT_TIMEOUT_MS;
  const results = await Promise.all(targets.map((u) => check(u, fetchImpl, timeoutMs)));
  const down = results.filter((r) => !r.ok);
  const hour = now.toISOString().slice(0, 13);
  let alerted = 0;
  for (const d of down) {
    const why = d.error || d.status;
    console.error('uptime: down', d.url, why);
    if (mailer && env.DB && (await failedTwice(env.DB, d, now, every))) {
      const ok = await mailer.opsAlert(env, env.DB, {
        action: 'uptime.down',
        entity: 'uptime',
        key: `${d.url}@${hour}`,
        detail: { status: d.status, error: d.error || null },
        email: {
          subject: `GreenJobs: ${new URL(d.url).host} ${d.status === 200 ? 'cannot read its live jobs' : 'is down'} (${why})`,
          text: [`URL: ${d.url}`, `Answer: ${why}`, `Checked: ${now.toISOString()}`, `Sent after two failed checks in a row (one every ${every} minutes, ${timeoutMs / 1000} s limit each), or after one when the check log is unreadable; one alert per URL per hour.`].join('\n'),
        },
      }, now);
      if (ok) alerted++;
    }
  }
  return { checked: results.length, down: down.map((d) => d.url), alerted };
}
