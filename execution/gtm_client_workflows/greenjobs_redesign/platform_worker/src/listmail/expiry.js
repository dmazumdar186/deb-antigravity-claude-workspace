// Job expiry reminder to employers (DATA_INVENTORY E17; migration 0010): the Strategies Recruiters column expiryEmail
// says who gets "your job is about to expire" today. accounts_import.py writes it to employer_mail_prefs:
//   expiry_reminder = 1 and expiry_to = an address  -> the reminder goes to that address
//   expiry_reminder = 1 and expiry_to IS NULL        -> to the employer's active login addresses (employer_accounts)
//   expiry_reminder = 0 (blank or "no")              -> no reminder (nothing new is sent to anyone)
// When: once per (job, closing date) for a LIVE job whose closing_at falls within EXPIRY_REMINDER_DAYS (default 3;
// Strategies to confirm its timing) from now. A renewed job (new closing date) gets a new reminder; a re-run never a
// second one (job_expiry_reminders primary key). Runs from the cron via runAlerts (alerts.js), so it runs whenever the
// list mail block of the cron runs. EXPIRY_REMINDERS_ENABLED = "0" turns it off.
// DRY BY DEFAULT: a mail leaves only when mail.js isLive(env); otherwise the ledger row is 'dry_run' (a later live run
// sends it once). Caps: the run's shared LIST_MAIL_RUN_CAP counter and EXPIRY_MAIL_DAILY_CAP (default 50) live sends per UTC day.
// Suppression: a hard bounce / complaint (mail_suppression scope 'all') blocks it ('skipped'); it is a service mail to
// the employer about their own job, not list mail, so a newsletter or alert unsubscribe does not stop it.
// Never throws: a failure is logged and counted; deliveries and alerts carry on.

import { headerSafe, isLive, resendTransport } from '../mail.js';
import { intVar, nowIso, todayUtc } from '../util.js';
import { board, esc, MAX_ATTEMPTS } from './core.js';
import { blockedFor } from './suppression.js';

const DUE_SQL = `SELECT j.id, j.site, j.title, j.closing_at, j.employer_id, p.expiry_to, r.status AS sent_status, r.attempts
  FROM jobs j JOIN employer_mail_prefs p ON p.employer_id = j.employer_id AND p.expiry_reminder = 1
  LEFT JOIN job_expiry_reminders r ON r.job_id = j.id AND r.closing_at = j.closing_at
  WHERE j.status = 'live' AND j.closing_at IS NOT NULL AND j.closing_at > ?1 AND j.closing_at <= ?2
    AND (r.job_id IS NULL OR (r.status = 'failed' AND r.attempts < ${MAX_ATTEMPTS}) OR (r.status = 'dry_run' AND ?3 = 1))
  ORDER BY j.closing_at, j.id LIMIT 100`;

/** The reminder mail (plain text + HTML). */
export function expiryEmail(b, { to, job, days }) {
  const when = String(job.closing_at || '').slice(0, 10);
  const url = b.jobUrl(job.id);
  const manage = `${b.base}/employer/`;
  const subject = `Your job "${job.title}" expires on ${when}`;
  return {
    from: b.from,
    to: [...new Set(to)].map((t) => headerSafe(t, 254)),
    subject: headerSafe(subject, 150),
    text: `Your job advert "${job.title}" on ${b.name} expires on ${when}${days ? ` (in ${days} day${days === 1 ? '' : 's'})` : ''}.\n\n`
      + `View it: ${url}\nRenew or edit it in your account: ${manage}\n\n--\n${b.name}`,
    html: `<!doctype html><html><body style="font-family:Arial,sans-serif;max-width:640px"><p>Your job advert <strong>${esc(job.title)}</strong> on ${esc(b.name)} expires on ${esc(when)}.</p>`
      + `<p><a href="${esc(url)}">View the job</a> &middot; <a href="${esc(manage)}">Renew or edit it in your account</a></p><p>${esc(b.name)}</p></body></html>`,
  };
}

async function recipients(db, job, nowStr) {
  if (job.expiry_to) return [job.expiry_to];
  const { results } = await db.prepare(`SELECT email_norm FROM employer_accounts WHERE employer_id = ?1 AND status = 'active'
    AND (expires_at IS NULL OR expires_at > ?2) ORDER BY email_norm LIMIT 10`).bind(job.employer_id, nowStr).all();
  return results.map((r) => r.email_norm);
}

/** One cron tick. ctx = {env, db, now, run, transport}. Returns counts; never throws. */
export async function runExpiryReminders(ctx) {
  const { env, db, now, run } = ctx;
  const out = { due: 0, sent: 0, dry_run: 0, skipped: 0, failed: 0, capped: false };
  if (env.EXPIRY_REMINDERS_ENABLED === '0') return { ...out, off: true };
  try {
    const live = isLive(env);
    const t = nowIso(now);
    const days = intVar(env, 'EXPIRY_REMINDER_DAYS', 3);
    const until = nowIso(new Date(now.getTime() + days * 86400000));
    const day = todayUtc(now);
    const { results } = await db.prepare(DUE_SQL).bind(t, until, live ? 1 : 0).all();
    out.due = results.length;
    const cap = intVar(env, 'EXPIRY_MAIL_DAILY_CAP', 50);
    // Audit fw2 (1 Dec): only reminders actually sent or attempted live count against EXPIRY_MAIL_DAILY_CAP; a held
    // 'dry_run' row never consumes the day's budget (it is re-sent once live, then counts once). A dry tick is bounded
    // by the run cap and DUE_SQL's LIMIT.
    const used = await db.prepare("SELECT COUNT(*) AS n FROM job_expiry_reminders WHERE day = ?1 AND status IN ('sent','sending')").bind(day).first();
    let today = used?.n || 0;
    const send = ctx.transport || resendTransport();
    for (const job of results) {
      const runFull = !!run && run.count >= run.cap;
      if (runFull || today >= cap) {
        out.capped = true;
        // H39 (29 Dec 2026): only the limit shared by the whole run may pause the job alerts and newsletters that
        // run after this step. The reminders' own daily cap must not: it stopped every digest for a day.
        if (runFull) run.capped = true;
        break;
      }
      const claim = await db.prepare(`INSERT INTO job_expiry_reminders (job_id, closing_at, site, status, attempts, day, created_at, updated_at)
        VALUES (?1, ?2, ?3, 'sending', 0, ?4, ?5, ?5)
        ON CONFLICT (job_id, closing_at) DO UPDATE SET status = 'sending', reason = NULL, day = excluded.day, updated_at = excluded.updated_at
        WHERE (job_expiry_reminders.status = 'failed' AND job_expiry_reminders.attempts < ${MAX_ATTEMPTS})
           OR (job_expiry_reminders.status = 'dry_run' AND ?6 = 1)`).bind(job.id, job.closing_at, job.site, day, t, live ? 1 : 0).run();
      if (!(claim && claim.meta && claim.meta.changes > 0)) continue;
      if (run) run.count++;
      if (live) today++;
      const set = (status, add, reason = null) => db.prepare(`UPDATE job_expiry_reminders SET status = ?3, attempts = attempts + ?4, reason = ?5,
        updated_at = ?6 WHERE job_id = ?1 AND closing_at = ?2`).bind(job.id, job.closing_at, status, add, reason, t).run();
      const to = await recipients(db, job, t);
      if (!to.length || (await blockedFor(db, null, to, 'transactional'))) {
        await set('skipped', 0, to.length ? 'suppressed' : 'no_recipient');
        out.skipped++;
        continue;
      }
      const b = board(env, job.site);
      const left = Math.max(0, Math.ceil((Date.parse(job.closing_at) - now.getTime()) / 86400000));
      const payload = expiryEmail(b, { to, job, days: left });
      if (!live) {
        await set('dry_run', 0);
        out.dry_run++;
        continue;
      }
      if (!payload.from) {
        await set('failed', MAX_ATTEMPTS, 'no_sender');
        out.failed++;
        continue;
      }
      let ok = false;
      let reason = 'provider';
      try {
        const r = await send(payload, env, `expiry:${job.id}:${job.closing_at}`);
        ok = !!(r && r.ok);
      } catch (e) {
        reason = e && (e.name === 'TimeoutError' || e.name === 'AbortError') ? 'timeout' : 'transport';
      }
      if (ok) {
        await set('sent', 1);
        out.sent++;
      } else {
        await set('failed', 1, reason);
        console.error('expiry: send_failed', reason);
        out.failed++;
      }
    }
  } catch (e) {
    console.error('expiry: run_failed', e && e.message ? e.message.slice(0, 120) : 'Error');
    out.error = true;
  }
  return out;
}
