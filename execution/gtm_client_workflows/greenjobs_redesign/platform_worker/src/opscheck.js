// Second, independent alert scheduler (go-live audit 1 Dec, H2): the Worker cron itself runs the go-live monitor's
// core checks inside GreenJobs' own Cloudflare account, so failed deliveries and a hit mail cap still reach the
// operator if the cloud "ops runner" session (ops/go_live_monitor.py -> Telegram) stops. OFF unless
// OPS_CHECKS_ENABLED = "1". Once an hour, at minute OPS_CHECK_MINUTE (default 5, clear of the uptime ticks):
//   failed_deliveries  applications still 'failed' inside the 48 h retry window (same meaning as the monitor's check)
//   mail_caps          today's 'daily_cap' delivery failures, or the transactional total at >= 80% of MAIL_DAILY_CAP
//   heartbeat          once a day at OPS_HEARTBEAT_HOUR_UTC (default 8): "Worker cron alive" plus the counts, so a
//                      missing morning mail is itself the dead-man signal for this scheduler
// Each alert goes through mailer.opsAlert to OPS_ALERT_EMAIL (one audit row + at most one mail per key: per hour for
// failures, per day for caps and heartbeat), on the 'alert' budget line (mail.js mailLimit), live mail only.
// Telegram is not wired here: the Worker has no TELEGRAM_* secret (ops/telegram_alert.py stays the runner's channel).
// Never throws.

import { transactionalSentToday } from './mail.js';
import { intVar, nowIso, todayUtc } from './util.js';

const RETRY_WINDOW_H = 48;

function minuteVar(env, name, fallback, max) {
  const n = Number.parseInt(env[name] ?? '', 10);
  return Number.isInteger(n) && n >= 0 && n <= max ? n : fallback;
}

/** Returns {skipped:true[, reason]} or {failed, daily_cap, sent_today, alerted:[...]}. */
export async function runOpsChecks(env, { mailer, now }) {
  if (env.OPS_CHECKS_ENABLED !== '1') return { skipped: true };
  if (now.getUTCMinutes() !== minuteVar(env, 'OPS_CHECK_MINUTE', 5, 59)) return { skipped: true, reason: 'not_this_tick' };
  const db = env.DB;
  const hour = now.toISOString().slice(0, 13);
  const day = todayUtc(now);
  const out = { failed: null, daily_cap: null, sent_today: null, alerted: [] };
  const alert = async (action, key, detail, subject, lines) => {
    if (!mailer || !db) return;
    const ok = await mailer.opsAlert(env, db, { action, entity: 'ops', key, detail, email: { subject, text: lines.join('\n') } }, now);
    if (ok) out.alerted.push(action);
  };
  try {
    const since = nowIso(new Date(now.getTime() - RETRY_WINDOW_H * 3600 * 1000));
    const r = await db
      .prepare("SELECT COUNT(*) AS n FROM applications WHERE delivery_status = 'failed' AND created_at >= ?1")
      .bind(since)
      .first();
    out.failed = r?.n || 0;
    if (out.failed > 0) {
      console.error('opscheck: failed_deliveries', out.failed);
      await alert('ops.failed_deliveries', hour, { count: out.failed }, `GreenJobs: ${out.failed} application deliveries failing`,
        [`${out.failed} applications are in 'failed' inside the ${RETRY_WINDOW_H} h retry window.`, 'The cron retries them every minute; check Resend status and audit_log delivery.failed.', `Checked: ${now.toISOString()}`]);
    }
  } catch (e) {
    console.error('opscheck: failed_deliveries check error', e && e.name ? e.name : 'Error');
  }
  try {
    const c = await db
      .prepare("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'delivery.failed' AND at >= ?1 AND detail_json LIKE '%\"daily_cap\"%'")
      .bind(`${day}T00:00:00Z`)
      .first();
    out.daily_cap = c?.n || 0;
    out.sent_today = await transactionalSentToday(db, now);
    const cap = intVar(env, 'MAIL_DAILY_CAP', 200);
    if (out.daily_cap > 0 || out.sent_today >= Math.floor(cap * 0.8)) {
      console.error('opscheck: mail_caps', out.daily_cap, out.sent_today, cap);
      await alert('ops.mail_caps', day, { daily_cap: out.daily_cap, sent_today: out.sent_today, cap }, `GreenJobs: transactional mail at ${out.sent_today}/${cap} today`,
        [`Transactional sends today: ${out.sent_today} of MAIL_DAILY_CAP ${cap}.`, `daily_cap delivery failures today: ${out.daily_cap}.`, 'Raise MAIL_DAILY_CAP with the Resend plan by a committed change + release.py promote.']);
    }
  } catch (e) {
    console.error('opscheck: mail_caps check error', e && e.name ? e.name : 'Error');
  }
  if (now.getUTCHours() === minuteVar(env, 'OPS_HEARTBEAT_HOUR_UTC', 8, 23)) {
    await alert('ops.heartbeat', day, { failed: out.failed, daily_cap: out.daily_cap, sent_today: out.sent_today }, 'GreenJobs: Worker cron alive',
      ['The Worker cron (second scheduler) ran its hourly checks.', `Failing deliveries: ${out.failed ?? 'check error'}; daily_cap failures today: ${out.daily_cap ?? 'check error'}; transactional sent today: ${out.sent_today ?? 'check error'}.`, 'No mail tomorrow morning = this scheduler stopped.']);
  }
  return out;
}
