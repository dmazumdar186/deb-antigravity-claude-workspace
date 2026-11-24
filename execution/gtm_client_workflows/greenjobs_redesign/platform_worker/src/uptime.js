// Scheduled uptime check, run by this Worker's cron inside the Controller's own Cloudflare account (no member data:
// public board pages only). The Worker-side twin of ops/uptime_probe.py's http checks, so monitoring needs no machine
// of the Processor's. OFF until the Controller's account is configured: UPTIME_ENABLED = "1" and UPTIME_TARGETS (comma
// list of https URLs) in wrangler.toml [env.production.vars]. A target is up when it answers 2xx/3xx within
// UPTIME_TIMEOUT_MS. A down target writes one audit_log 'uptime.down' row per target per UTC hour and, on that row
// only, mails OPS_ALERT_EMAIL through mailer.opsAlert (live mail only, under MAIL_DAILY_CAP), as ops alerts already do.
// D1 backups need no schedule here: D1 Time Travel keeps 30 days of point-in-time restore automatically.

const DEFAULT_TIMEOUT_MS = 10000;
const MAX_TARGETS = 30;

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
    return { url, ok: r.status >= 200 && r.status < 400, status: r.status };
  } catch (e) {
    return { url, ok: false, status: 0, error: e && e.name === 'TimeoutError' ? 'timeout' : 'network' };
  }
}

/** Returns {skipped:true} when off, else {checked, down:[url...], alerted}. Never throws. */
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
    console.error('uptime: down', d.url, d.status || d.error);
    if (mailer && env.DB) {
      const ok = await mailer.opsAlert(env, env.DB, {
        action: 'uptime.down',
        entity: 'uptime',
        key: `${d.url}@${hour}`,
        detail: { status: d.status, error: d.error || null },
        email: {
          subject: `GreenJobs: ${new URL(d.url).host} is down (${d.status || d.error})`,
          text: [`URL: ${d.url}`, `Answer: ${d.status || d.error}`, `Checked: ${now.toISOString()}`, `The Worker cron checks every ${every} minutes; one alert per URL per hour.`].join('\n'),
        },
      }, now);
      if (ok) alerted++;
    }
  }
  return { checked: results.length, down: down.map((d) => d.url), alerted };
}
