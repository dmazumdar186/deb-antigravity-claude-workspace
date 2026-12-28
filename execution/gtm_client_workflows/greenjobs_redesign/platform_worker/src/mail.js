// Mail adapter. DRY BY DEFAULT: a message leaves the Worker only when
//   DRY_RUN === "0" AND LIVE_CONFIRM === "send-applications" AND MAIL_PROVIDER === "resend"
//   AND the RESEND_API_KEY secret is set AND today's send count is under MAIL_DAILY_CAP.
// Otherwise deliver() returns {status:'dry_run'} and the transport is never called.
// Every live send writes an audit_log 'mail.send' row: that is the cost ledger (spend = rows x unit price).
// Alert channel (#21): any live delivery failure (cap, timeout, transport, provider) writes one audit_log
// 'delivery.failed' row per application (ids + reason only, no PII) and, the first time only, attempts one
// alert mail to OPS_ALERT_EMAIL (if set). The alert counts towards MAIL_DAILY_CAP but has the last
// OPS_ALERT_MAIL_RESERVE sends to itself, so a daily_cap failure still alerts (mailLimit below).
// Suppression (migration 0008): a recipient with a scope-'all' mail_suppression row (an imported hard bounce) is never
// sent anything: deliver() fails with reason 'suppressed' (alerted like any failure). listmail/suppression.js.
// Two sending streams (panel 24 Nov, fix 11): sign-in links, applications and ops alerts are the TRANSACTIONAL stream
// (MAIL_FROM_IE / MAIL_FROM_UK by board, else MAIL_FROM, on send.*; operator alerts always MAIL_FROM;
// provider key in the secret named by MAIL_KEY_NAME, default RESEND_API_KEY, capped by
// MAIL_DAILY_CAP counting transactional sends only); job alerts and the newsletter are the LIST stream
// (LIST_FROM_* on alerts.*, LIST_MAIL_PROVIDER, key named by LIST_MAIL_KEY_NAME, default RESEND_ALERTS_API_KEY,
// LIST_MAIL_DAILY_CAP + ramp, listmail/core.js). A bulk send can never use up the quota or the reputation of
// sign-in mail. Provider and plan are config (Resend by default for both); the choice is the client's.

import { intVar, nowIso, todayUtc } from './util.js';
import { escapeHtml, isValidEmail } from './validate.js';
import { mailFromFor } from './site.js';
import { blockedFor } from './listmail/suppression.js';

export const SEND_TIMEOUT_MS = 10000;

/** Per-stream provider config: {provider, keyName}. stream: 'transactional' (default) | 'list'. */
export function streamConfig(env, stream = 'transactional') {
  if (stream === 'list') {
    return {
      provider: env.LIST_MAIL_PROVIDER || env.MAIL_PROVIDER || 'none',
      keyName: env.LIST_MAIL_KEY_NAME || 'RESEND_ALERTS_API_KEY',
    };
  }
  return { provider: env.MAIL_PROVIDER || 'none', keyName: env.MAIL_KEY_NAME || 'RESEND_API_KEY' };
}

export function streamKey(env, stream = 'transactional') {
  const v = env[streamConfig(env, stream).keyName];
  return typeof v === 'string' ? v : '';
}

export function isLive(env, stream = 'transactional') {
  return env.DRY_RUN === '0' && env.LIVE_CONFIRM === 'send-applications' && streamConfig(env, stream).provider === 'resend' && !!streamKey(env, stream);
}

/** Ops alerts (uptime) to the operator's own inbox: live as soon as monitoring is switched on, even while DRY_RUN = "1"
 *  holds every member mail back (go/no-go 14 tests the alert before the 3 Dec switch). Ops-only mail, no member data:
 *  needs UPTIME_ENABLED = "1", a valid OPS_ALERT_EMAIL, MAIL_FROM, and the transactional provider + key. */
export function isOpsLive(env) {
  if (isLive(env)) return true;
  return env.UPTIME_ENABLED === '1' && isValidEmail(env.OPS_ALERT_EMAIL || '') && !!String(env.MAIL_FROM || '').trim()
    && streamConfig(env).provider === 'resend' && !!streamKey(env);
}

// Header values: every control char and Unicode line/paragraph separator collapses to one space.
const HEADER_UNSAFE_RE = new RegExp('[\\u0000-\\u001F\\u007F\\u2028\\u2029]+', 'g');

export function headerSafe(s, max = 200) {
  return String(s ?? '').replace(HEADER_UNSAFE_RE, ' ').trim().slice(0, max);
}

/** Staging-only recipient guard (2 Dec 2026, live mail test on staging-gj): when MAIL_RECIPIENT_ALLOWLIST (comma list)
 *  is set, a message with ANY recipient (to / cc / bcc) outside it is refused before the provider is called: deliver()
 *  answers {status:'refused'} with an audit_log 'mail.refused' row, opsAlert() returns false, and resendTransport()
 *  itself refuses (so the list stream and expiry reminders are covered too). Unset or empty = no guard: production
 *  (release.py check-config pins it empty there; a staging env with MAIL_PROVIDER resend must set it). */
export function recipientAllowlist(env) {
  const raw = String((env && env.MAIL_RECIPIENT_ALLOWLIST) || '').trim();
  if (!raw) return null;
  return new Set(raw.split(',').map((s) => s.trim().toLowerCase()).filter(Boolean));
}

/** Recipients of a payload that the allow-list refuses (empty = send allowed or no guard). A payload with no
 *  recipient at all is refused while the guard is on. */
export function refusedRecipients(env, payload) {
  const allow = recipientAllowlist(env);
  if (!allow) return [];
  const all = ['to', 'cc', 'bcc'].flatMap((k) => {
    const v = payload && payload[k];
    return v == null ? [] : Array.isArray(v) ? v : [v];
  }).map((a) => {
    const s = String(a ?? '').trim().toLowerCase();
    const m = s.match(/<([^>]*)>\s*$/);
    return m ? m[1].trim() : s;
  });
  if (!all.length) return ['(none)'];
  return all.filter((a) => !allow.has(a));
}

const PROVIDER_URL = 'https://api.resend.com/emails';

/** timeoutMs is injectable for tests; a hung provider aborts (TimeoutError) instead of leaving the row 'pending'. */
export function resendTransport(fetchImpl = (...a) => fetch(...a), { timeoutMs = SEND_TIMEOUT_MS, stream = 'transactional' } = {}) {
  return async (payload, env, idempotencyKey) => {
    if (refusedRecipients(env, payload).length) return { ok: false, status: 0, refused: true }; // never reaches the provider
    const res = await fetchImpl(PROVIDER_URL, {
      method: 'POST',
      signal: AbortSignal.timeout(timeoutMs),
      headers: {
        Authorization: `Bearer ${streamKey(env, stream)}`,
        'Content-Type': 'application/json',
        // The provider de-duplicates on this key for 24 h: a cron retry after a lost status update cannot double-send.
        'Idempotency-Key': idempotencyKey,
      },
      body: JSON.stringify(payload),
    });
    return { ok: res.ok, status: res.status };
  };
}

function bytesToB64(bytes) {
  let bin = '';
  const b = new Uint8Array(bytes);
  for (let i = 0; i < b.length; i += 0x8000) bin += String.fromCharCode(...b.subarray(i, i + 0x8000));
  return btoa(bin);
}

/** "Monday 30th November 2026" (UTC) from an ISO timestamp; '' when absent or unparseable. */
export function longDate(iso) {
  const d = iso ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return '';
  const n = d.getUTCDate();
  const suffix = n % 100 >= 11 && n % 100 <= 13 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th';
  const day = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'][d.getUTCDay()];
  const month = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][d.getUTCMonth()];
  return `${day} ${n}${suffix} ${month} ${d.getUTCFullYear()}`;
}

const SITE_HOME = { ie: 'https://www.greenjobs.ie', uk: 'https://www.greenjobs.co.uk' };
/** The one HTML shell of the transactional templates (application notification, candidate_mail.js). `inner` is HTML:
 *  every value in it must already be escaped. */
export const MAIL_CELL = 'padding:4px 16px 4px 0;vertical-align:top;';
export function mailHtml(title, inner) {
  return [
    '<!doctype html><html><body style="margin:0;padding:16px;font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.5;color:#222;">',
    `<h1 style="font-size:22px;margin:0 0 16px;">${escapeHtml(title)}</h1>`,
    ...inner,
    '</body></html>',
  ].join('');
}
export const mailTable = (trs) => `<table role="presentation" cellpadding="0" cellspacing="0" style="border-collapse:collapse;margin:0 0 16px;">${trs.join('')}</table>`;

// No recipient contact name is stored for the routed inbox, so the greeting is a neutral team salutation.
export const APPLICATION_GREETING = 'Dear Recruitment Team,';

export function buildApplicationEmail(env, { app, job, cv }) {
  // Wording, fields and layout follow the previous platform's employer notification (client ticket 176, "Old"
  // screenshot): heading, greeting, two intro sentences, a bold-label table, then the covering note.
  const sent = longDate(app.submitted_at);
  const intro2 = cv ? "Please find the member's CV attached and details of their application below." : 'Please find details of their application below.';
  const rows = [
    ['Job', job.title],
    ...(app.job_ref ? [['Job Reference', app.job_ref]] : []),
    ...(sent ? [['Date Sent', sent]] : []),
    ["Member's Name", app.applicant_name],
    ['Email', app.applicant_email],
    ['Tel', app.phone || 'NA'],
  ];
  const lines = [
    'Job Application',
    '',
    APPLICATION_GREETING,
    '',
    'You have received an application for a job posted on GreenJobs.',
    intro2,
    '',
    ...rows.map(([k, v]) => `${k}: ${v}`),
    '',
    ...(app.cover_note ? ['The member left the following covering note:', app.cover_note, ''] : []),
    cv ? 'CV attached.' : 'No CV uploaded.',
    `Application id: ${app.id}`,
  ];
  const site = job.site || String(app.id || '').split(':')[0];
  const home = SITE_HOME[site] || SITE_HOME.ie;
  const e = escapeHtml;
  const cell = MAIL_CELL;
  const tr = ([k, v]) => {
    const val = k === 'Email' && isValidEmail(String(v)) ? `<a href="mailto:${e(v)}">${e(v)}</a>` : e(v);
    return `<tr><td style="${cell}font-weight:bold;white-space:nowrap;">${e(k)}:</td><td style="${cell}">${val}</td></tr>`;
  };
  const html = mailHtml('Job Application', [
    `<p style="margin:0 0 12px;">${e(APPLICATION_GREETING)}</p>`,
    `<p style="margin:0 0 4px;">You have received an application for a job posted on <a href="${home}">GreenJobs</a>.</p>`,
    `<p style="margin:0 0 16px;">${e(intro2)}</p>`,
    mailTable(rows.map(tr)),
    ...(app.cover_note
      ? ['<p style="margin:0 0 4px;font-weight:bold;">The member left the following covering note:</p>',
        `<p style="margin:0 0 16px;white-space:pre-wrap;">${e(app.cover_note)}</p>`]
      : []),
    `<p style="margin:0 0 4px;">${cv ? 'CV attached.' : 'No CV uploaded.'}</p>`,
    `<p style="margin:0;color:#666;font-size:12px;">Application id: ${e(app.id)}</p>`,
  ]);
  const payload = {
    from: headerSafe(mailFromFor(env, site)),
    to: [headerSafe(app.routed_to, 254)],
    reply_to: headerSafe(app.applicant_email, 254),
    subject: headerSafe(`Application: ${job.title} - ${app.applicant_name}`),
    text: lines.join('\n'),
    html,
  };
  if (cv) payload.attachments = [{ filename: `cv.${cv.ext}`, content: bytesToB64(cv.bytes) }];
  return payload;
}

const SQL_AUDIT_ROW = 'INSERT OR IGNORE INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)';

/** The transactional stream's own daily cap: list sends (entity 'list.*') never count against it.
 *  Tiered so the revenue path is never starved (go-live audit 1 Dec, H1 + M-alert): every transactional send counts
 *  towards one total (MAIL_DAILY_CAP, the provider-plan ceiling), but each kind may only fill it up to its own line:
 *    'other' (sign-in links, recovery, colleague invites)  < MAIL_DAILY_CAP - APPLY_MAIL_RESERVE - OPS_ALERT_MAIL_RESERVE
 *    'application'                                          < MAIL_DAILY_CAP - OPS_ALERT_MAIL_RESERVE
 *    'alert' (OPS_ALERT_EMAIL: delivery failure, uptime)    < MAIL_DAILY_CAP
 *  so sign-ins can never use the last APPLY_MAIL_RESERVE + OPS_ALERT_MAIL_RESERVE sends and applications can never use
 *  the last OPS_ALERT_MAIL_RESERVE. Reserves default 0 (= the old single pool). The total never exceeds MAIL_DAILY_CAP. */
export function mailLimit(env, kind = 'other') {
  const cap = intVar(env, 'MAIL_DAILY_CAP', 200);
  const alertRes = Math.min(intVar(env, 'OPS_ALERT_MAIL_RESERVE', 0), cap);
  const applyRes = Math.min(intVar(env, 'APPLY_MAIL_RESERVE', 0), cap - alertRes);
  if (kind === 'alert') return cap;
  if (kind === 'application') return cap - alertRes;
  return cap - alertRes - applyRes;
}

export async function transactionalSentToday(db, now) {
  const row = await db
    .prepare("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'mail.send' AND entity NOT LIKE 'list.%' AND at >= ?1")
    .bind(`${todayUtc(now)}T00:00:00Z`)
    .first();
  return row?.n || 0;
}

/** B5 fix pass (gate MAJOR 2): sign-in and registration mail ANY typed address, so the mails a stranger can trigger
 *  for an address that may not be theirs ("create an account", "account needs staff help", "finish registering",
 *  "you already have an account") have their own daily line, ACCOUNT_MAIL_DAILY_CAP (default 150), counted from the
 *  send ledger by idempotency-key prefix. It sits INSIDE the 'other' line and far below it, so abuse can never use up
 *  the sends that sign-in links for real accounts (acct-signin:) and applications need. */
export const ACCOUNT_BUDGET_KEYS = ['acct-noacct:', 'acct-help:', 'acct-reg-existing:', 'acct-register:'];
export const ACCOUNT_MAIL_DAILY_CAP_DEFAULT = 150;

export async function accountMailSentToday(db, now) {
  const row = await db
    .prepare(`SELECT COUNT(*) AS n FROM audit_log WHERE action = 'mail.send' AND at >= ?1 AND (${ACCOUNT_BUDGET_KEYS.map((_, i) => `request_id LIKE ?${i + 2}`).join(' OR ')})`)
    .bind(`${todayUtc(now)}T00:00:00Z`, ...ACCOUNT_BUDGET_KEYS.map((k) => `mail:${k}%`))
    .first();
  return row?.n || 0;
}

/** B8: the two candidate mails (candidate_mail.js: "application sent", "welcome"). The confirmation goes to whatever
 *  address was typed in the form, so both have their own daily line, CANDIDATE_MAIL_DAILY_CAP (default 150, ~3x the
 *  busiest real day of applications), INSIDE the 'other' line: they can never use up the sends that applications and
 *  sign-in links need. A mail over the line is dropped quietly (no delivery.failed alert each, which would eat the
 *  alert reserve); ops get one alert a day. */
export const CANDIDATE_BUDGET_KEY = 'cand-';
export const CANDIDATE_MAIL_DAILY_CAP_DEFAULT = 150;

export async function candidateMailSentToday(db, now) {
  const row = await db.prepare("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'mail.send' AND at >= ?1 AND request_id LIKE ?2")
    .bind(`${todayUtc(now)}T00:00:00Z`, `mail:${CANDIDATE_BUDGET_KEY}%`).first();
  return row?.n || 0;
}

async function underCap(env, db, now, kind = 'other') {
  return (await transactionalSentToday(db, now)) < mailLimit(env, kind);
}

function ledgerRow(db, now, entity, key, requestId) {
  return db.prepare(SQL_AUDIT_ROW).bind(nowIso(now), 'system', 'mail.send', entity, key, requestId, JSON.stringify({ provider: 'resend', units: 1 })).run();
}

/** Only job applications ('ie:apply:'/'uk:apply:' keys) sit in the applications table that the cron retries;
 *  account and other mails are sent once, so their alert must not promise a retry (H20, 12 Dec 2026). */
export function isApplicationKey(key) {
  return /^(ie|uk):apply:/.test(String(key || ''));
}

export function buildAlertEmail(env, appId, reason, status) {
  const app = isApplicationKey(appId);
  const what = app ? 'application' : String(appId || '').startsWith('acct-') ? 'account email' : String(appId || '').startsWith(CANDIDATE_BUDGET_KEY) ? 'candidate email' : 'email';
  return {
    from: headerSafe(env.MAIL_FROM),
    to: [headerSafe(env.OPS_ALERT_EMAIL, 254)],
    subject: headerSafe(`GreenJobs: ${what} delivery failed (${reason})`),
    text: [
      `${app ? 'Application id' : 'Mail key'}: ${appId}`,
      `Reason: ${reason}${status ? ` (provider HTTP ${status})` : ''}`,
      app
        ? 'The cron retries every 10 minutes for 48 h. Check the inbox and Resend status.'
        : 'This email is not retried automatically. Check Resend status.',
    ].join('\n'),
  };
}

export function createMailer({ transport } = {}) {
  /** One 'delivery.failed' row per application (stable request_id); the alert goes only on the first. Never throws. */
  async function onFailure(env, db, send, key, reason, now, status) {
    try {
      const res = await db.prepare(SQL_AUDIT_ROW)
        .bind(nowIso(now), 'system', 'delivery.failed', 'application', key, `delivery.failed:${key}`, JSON.stringify({ reason }))
        .run();
      const first = !!(res && res.meta && res.meta.changes > 0);
      const to = env.OPS_ALERT_EMAIL || '';
      if (!first || !to || !isValidEmail(to) || !isLive(env)) return;
      if (!(await underCap(env, db, now, 'alert'))) return;
      const r = await send(buildAlertEmail(env, key, reason, status), env, `alert:${key}`);
      if (r && r.ok) await ledgerRow(db, now, 'alert', key, `mail:alert:${key}`);
    } catch {
      console.error('mail: alert_failed', key);
    }
  }

  return {
    /** Returns {status: 'dry_run'|'sent'|'failed', reason?}. kind: 'application' (deliverApplication) | 'other'
     *  (sign-in links and every other transactional mail): picks the budget line (mailLimit). 'account' and
     *  'candidate' have their own smaller daily line inside 'other'. */
    async deliver(env, db, payload, { idempotencyKey, now, kind = 'other' }) {
      if (!isLive(env)) return { status: 'dry_run' };
      const refused = refusedRecipients(env, payload);
      if (refused.length) {
        try {
          await db.prepare(SQL_AUDIT_ROW)
            .bind(nowIso(now), 'system', 'mail.refused', kind === 'application' ? 'application' : 'mail', idempotencyKey,
              `mail.refused:${idempotencyKey}`, JSON.stringify({ reason: 'recipient_not_allowlisted', count: refused.length }))
            .run();
        } catch {
          console.error('mail: refused_row_failed');
        }
        return { status: 'refused', reason: 'recipient_not_allowlisted' };
      }
      const send = transport || resendTransport();
      const fail = async (reason, status) => {
        if (kind === 'candidate') {
          // Courtesy mails: one ops alert a day, never one each, so they cannot use up the alert reserve that uptime
          // and application failures need (audit of 28 Dec 2026).
          console.error('mail: candidate_failed', idempotencyKey, reason);
          const day = todayUtc(now);
          await opsAlert(env, db, { action: 'ops.candidate_mail_failed', entity: 'mail', key: day, detail: { first: idempotencyKey, reason },
            email: { subject: `GreenJobs: a candidate mail could not be sent (${reason})`,
              text: [`First one today: ${idempotencyKey}${status ? ` (provider HTTP ${status})` : ''}. More may have failed; this alert goes once a day.`,
                'It was an "application sent" or welcome mail. It is not retried. The application or account itself is not affected.'].join('\n') } }, now);
        } else await onFailure(env, db, send, idempotencyKey, reason, now, status);
        return { status: 'failed', reason };
      };
      if (db && (await blockedFor(db, null, payload && payload.to, 'transactional'))) return fail('suppressed');
      if (kind === 'candidate') {
        const cap = intVar(env, 'CANDIDATE_MAIL_DAILY_CAP', CANDIDATE_MAIL_DAILY_CAP_DEFAULT);
        const [mine, room] = await Promise.all([candidateMailSentToday(db, now), underCap(env, db, now, 'other')]);
        if (mine >= cap || !room) {
          const day = todayUtc(now);
          await opsAlert(env, db, { action: 'ops.candidate_mail_budget', entity: 'mail', key: day, detail: { cap, sent: mine },
            email: { subject: `GreenJobs: candidate mail budget reached (${day})`,
              text: ['No more "application sent" or welcome mails go to candidates until midnight UTC',
                `(CANDIDATE_MAIL_DAILY_CAP ${cap}, sent today ${mine}; they also stop when the sign-in line of MAIL_DAILY_CAP is full).`,
                'Applications themselves and sign-in links are not affected. Check for abuse before raising the cap.'].join('\n') } }, now);
          return { status: 'failed', reason: 'candidate_budget' };
        }
      }
      if (!(await underCap(env, db, now, kind === 'application' ? 'application' : 'other'))) return fail('daily_cap');
      if (kind === 'account') {
        const cap = intVar(env, 'ACCOUNT_MAIL_DAILY_CAP', ACCOUNT_MAIL_DAILY_CAP_DEFAULT);
        if ((await accountMailSentToday(db, now)) >= cap) {
          const day = todayUtc(now);
          await opsAlert(env, db, { action: 'ops.account_mail_budget', entity: 'mail', key: day, detail: { cap },
            email: { subject: `GreenJobs: account mail budget reached (${day})`,
              text: [`Sign-in and registration mails to addresses without a usable account reached ACCOUNT_MAIL_DAILY_CAP (${cap}) today.`,
                'Until midnight UTC those requests are told on screen that no more emails can be sent today. Sign-in links for',
                'existing accounts and applications still go. Check for abuse (many addresses from few IPs) before raising the cap.'].join('\n') } }, now);
          return { status: 'failed', reason: 'account_budget' };
        }
      }
      let r;
      try {
        r = await send(payload, env, idempotencyKey);
      } catch (e) {
        const name = e && e.name;
        return fail(name === 'TimeoutError' || name === 'AbortError' ? 'timeout' : 'transport');
      }
      if (!r || !r.ok) return fail('provider', r && Number.isInteger(r.status) && r.status > 0 ? r.status : undefined);
      await ledgerRow(db, now, 'application', idempotencyKey, `mail:${idempotencyKey}`);
      return { status: 'sent' };
    },

    opsAlert,
  };

  /** Ops alert (uptime.js): one audit_log row per (action, key); the alert mail goes on the first row only, live
   *  only, to OPS_ALERT_EMAIL, on the 'alert' budget line (mailLimit), exactly like a delivery-failure alert. Returns true if mailed. */
  async function opsAlert(env, db, { action, entity, key, detail, email }, now) {
      try {
        const res = await db.prepare(SQL_AUDIT_ROW)
          .bind(nowIso(now), 'system', action, entity, key, `${action}:${key}`, JSON.stringify(detail || {}))
          .run();
        const first = !!(res && res.meta && res.meta.changes > 0);
        const to = env.OPS_ALERT_EMAIL || '';
        if (!first || !to || !isValidEmail(to) || !isOpsLive(env)) return false;
        if (!(await underCap(env, db, now, 'alert'))) return false;
        const send = transport || resendTransport();
        const payload = { from: headerSafe(env.MAIL_FROM), to: [headerSafe(to, 254)], subject: headerSafe(email.subject), text: email.text };
        if (refusedRecipients(env, payload).length) return false;
        const r = await send(payload, env, `alert:${action}:${key}`);
        if (r && r.ok) await ledgerRow(db, now, 'alert', key, `mail:alert:${action}:${key}`);
        return !!(r && r.ok);
      } catch {
        console.error('mail: ops_alert_failed', action);
        return false;
      }
  }
}
