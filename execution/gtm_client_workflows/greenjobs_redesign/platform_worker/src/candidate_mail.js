// The two mails a candidate gets (B8 / F10, Dec 2026), on the transactional stream (mail.js):
//   1. "application sent": once per stored application, after the application itself was SENT (never for a dry run, a
//      refused or a failed delivery), to the address on the application. Guests get it too.
//   2. "welcome": once per candidate account, when the registration link proves the address (accounts/register.js).
// Off unless CANDIDATE_MAILS_ENABLED = "1" (wrangler.toml), so the mails can be switched off without a code change.
// At most once: a claim row in audit_log (INSERT OR IGNORE on a stable request_id, no migration) is written BEFORE the
// send, so a retry, a double submit, a repeated link or two racing requests never mail twice. A mail that fails is not
// retried. Nothing here ever throws or changes an answer: callers run it after the answer (ctx.waitUntil).
// Content: only the job, the company, the board and the date. No CV, no covering note, no phone, and not the typed name
// (a guest form can carry anyone's address, so the mail must not carry free text a stranger wrote).

import { headerSafe, isLive, longDate, MAIL_CELL, mailHtml, mailTable } from './mail.js';
import { accountsEnabled, boardName, mailFromFor, staffAddress } from './accounts/core.js';
import { boardOrigin } from './formpage.js';
import { inboxFor } from './site.js';
import { nowIso } from './util.js';
import { escapeHtml as e, isValidEmail, normEmail } from './validate.js';

const FALLBACK_ORIGIN = { ie: 'https://www.greenjobs.ie', uk: 'https://www.greenjobs.co.uk' };
const originOf = (env, site) => boardOrigin(env, site) || FALLBACK_ORIGIN[site];
const p = (html) => `<p style="margin:0 0 12px;">${html}</p>`;
const link = (url) => `<a href="${e(url)}">${e(url)}</a>`;
const small = (text) => `<p style="margin:0;color:#666;font-size:12px;">${e(text)}</p>`;

function payload(env, site, to, subject, text, html) {
  return {
    from: headerSafe(mailFromFor(env, site)), to: [headerSafe(to, 254)], reply_to: headerSafe(staffAddress(site), 254),
    subject: headerSafe(subject), text: text.join('\n'), html,
  };
}

/** app: {site, applicant_email, routed_to, submitted_at, title, employer}. Says who really received the application:
 *  the employer, or the GreenJobs team when it was routed to the board's own inbox (routeApplication fallbacks). */
export function applicationSentEmail(env, app) {
  const { site } = app;
  const title = headerSafe(app.title);
  const employer = headerSafe(app.employer);
  const toBoard = normEmail(app.routed_to) === normEmail(inboxFor(env, site));
  const who = toBoard ? 'the GreenJobs team' : employer || 'the employer';
  const intro = `Your application on ${boardName(site)} was sent to ${who}.`;
  const sent = longDate(app.submitted_at);
  const rows = [['Job', title], ...(employer ? [['Company', employer]] : []), ...(sent ? [['Date sent', sent]] : [])];
  const see = accountsEnabled(env) ? 'If you have a GreenJobs account with this email address, sign in to see your applications:' : '';
  const url = `${originOf(env, site)}/${site}/account/applications`;
  const last = `If you did not apply for this job, or you have a question about this email, write to ${staffAddress(site)}.`;
  return payload(env, site, app.applicant_email, `Your application: ${title}`,
    ['Application sent', '', intro, '', ...rows.map(([k, v]) => `${k}: ${v}`), '', ...(see ? [see, url, ''] : []), last],
    mailHtml('Application sent', [
      p(e(intro)),
      mailTable(rows.map(([k, v]) => `<tr><td style="${MAIL_CELL}font-weight:bold;white-space:nowrap;">${e(k)}:</td><td style="${MAIL_CELL}">${e(v)}</td></tr>`)),
      ...(see ? [p(`${e(see)}<br>${link(url)}`)] : []),
      small(last),
    ]));
}

export function welcomeEmail(env, { to, site }) {
  const url = `${originOf(env, site)}/${site}/account/`;
  const intro = `Your email address is confirmed and your candidate account on ${boardName(site)} is ready.`;
  const use = 'In your account you can add your CV and see the jobs you have applied for:';
  const how = 'To sign in, enter this email address on that page and press "Email me a sign-in link".';
  const last = `Questions, or you did not create this account? Write to ${staffAddress(site)}.`;
  return payload(env, site, to, 'Your GreenJobs account is ready',
    ['Welcome to GreenJobs', '', intro, '', use, url, '', how, '', last],
    mailHtml('Welcome to GreenJobs', [p(e(intro)), p(`${e(use)}<br>${link(url)}`), p(e(how)), small(last)]));
}

const on = (env) => env.CANDIDATE_MAILS_ENABLED === '1' && isLive(env);

/** Claim, then send. Returns the delivery status, or 'skipped' when this event was already claimed. */
async function once(env, mailer, now, { key, entity, id, build }) {
  const claim = await env.DB.prepare(`INSERT OR IGNORE INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json)
    VALUES (?1, 'system', 'candidate.mail', ?2, ?3, ?4, '{}')`).bind(nowIso(now), entity, id, key).run();
  if (!(claim?.meta?.changes > 0)) return 'skipped';
  return (await mailer.deliver(env, env.DB, build(), { idempotencyKey: key, now, kind: 'candidate' })).status;
}

async function quiet(what, id, fn) {
  try {
    return await fn();
  } catch (x) {
    console.error('candidate mail:', what, id, x && x.name ? x.name : 'Error');
    return 'failed';
  }
}

/** After deliverApplication answered `status`: confirm to the candidate, only if the application was sent. */
export function confirmApplication(env, mailer, appId, status, now) {
  if (status !== 'sent' || !on(env)) return Promise.resolve('off');
  return quiet('application', appId, async () => {
    const app = await env.DB.prepare(`SELECT a.site, a.applicant_email, a.routed_to, a.submitted_at, j.title, e.name AS employer
      FROM applications a JOIN jobs j ON j.id = a.job_id LEFT JOIN employers e ON e.id = j.employer_id WHERE a.id = ?1`).bind(appId).first();
    if (!app || !isValidEmail(app.applicant_email)) return 'skipped';
    return once(env, mailer, now, { key: `cand-apply:${appId}`, entity: 'application', id: appId, build: () => applicationSentEmail(env, app) });
  });
}

/** After a registration link created a candidate account. */
export function welcomeCandidate(env, mailer, { accountId, to, site }, now) {
  if (!on(env)) return Promise.resolve('off');
  return quiet('welcome', accountId, () => once(env, mailer, now, { key: `cand-welcome:${accountId}`, entity: 'account', id: accountId, build: () => welcomeEmail(env, { to, site }) }));
}

/** Run a never-rejecting job after the answer (waitUntil); without one (tests, scripts) wait for it. */
export function afterAnswer(waitUntil, job) {
  if (!waitUntil) return job();
  waitUntil(job());
  return undefined;
}
