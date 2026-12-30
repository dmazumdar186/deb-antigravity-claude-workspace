// Account pages on the board host: /{site}/account/... (server-rendered forms, no JS needed; a request with
// Accept: application/json gets JSON instead, which the staging smoke and the tests use).
//   GET  /{site}/account/              signed in: profile, saved jobs, alerts, CV, apply, delete; else the sign-in form
//   POST /{site}/account/sign-in       {email}: one answer whatever the address (no account enumeration), and ALWAYS one
//                                      mail (operator 3 Dec: never "we have emailed you" unless a mail goes): a sign-in
//                                      link, or for an address with no account a "create an account" mail with both
//                                      registration links, or for an account needing staff help where to write
//   GET|POST /{site}/account/register, register-company, register/verify   self-registration (register.js, migration 0014)
//   POST /{site}/account/password      {login, password}: the Strategies password (passwords.js, migration 0008); login =
//                                      email or recruiter username; one answer for every miss (no enumeration)
//   GET  /{site}/account/verify?t=     a "Sign in" button (a mail scanner's GET never spends the single-use link)
//   POST /{site}/account/verify        {t}: consumes the link, sets the session cookie
//   POST /{site}/account/sign-out | profile | saved-jobs | alerts | cv | cv/delete | apply | delete
//   POST /{site}/account/logo | logo/remove    an employer's own company logo (30 Dec, routes/logos.js); needs
//                                      EMPLOYER_POSTING_ENABLED; the company is the session's, never a form field
//   GET  /{site}/account/cv            the current CV (owner only)
//   GET  /{site}/account/applications  the member's own applications (routes/applications.js)
// Every POST but sign-in/verify needs the session + csrf field; every POST needs a same-origin Origin/Referer.
// Old Strategies URLs (candLogin.asp, jobWishList.asp, clientLogin.asp ...) 301 to /{site}/account/; candRegister.asp and
// its variants to /{site}/account/register/ (ops/redirects.py LEGACY_PAGES). Employer users sign in here too; /employer/ then accepts their session.

import {
  accountKey, accountOrigin, accountsEnabled, consumeToken, createSession, csrfFor, currentSession, cvStore, emailHash,
  endSession, issueToken, keepVersions, noAccountEmail, accountHelpEmail, randomToken, sameOrigin, sessionCookie, signInEmail,
  SIGNIN_HELP, staffAddress,
} from './core.js';
import { checkForm, AGAIN_NOTE, guardFields } from './formguard.js';
import { linkApplication } from './member_apply.js';
import { candidateFormHtml, formAgain, ipDayLimit, mailAnswer, registerCandidate, registerCompany, registerPage, registerVerify, registerVerifyPage, registrationsOf } from './register.js';
import { clientIp, err, intVar, json, nowIso, safeEqual, sha256Hex, SECURITY_HEADERS, todayUtc } from '../util.js';
import { cvKey, isValidEmail, normEmail, safeParam, sniffCv, validateApplication } from '../validate.js';
import { empLogo, shellCtx, shellPage } from '../render/pages.js';
import { esc } from '../render/lib.js';
import { SQL_AUDIT } from '../routes/admin.js';
import { cvStorage, dedupeKey, deliverApplication, isLinkMode, mailNotReady, mailNotReadyResponse, MAIL_NOT_READY_MESSAGE, routeApplication, SQL_APP_INSERT, SQL_APPLY_JOB } from '../routes/apply.js';
import { afterAnswer, confirmApplication } from '../candidate_mail.js';
import { idOfSlug, slugOf } from '../routes/board.js';
import { companiesFor, employerPostingEnabled } from '../routes/employer.js';
import { readBytes } from '../routes/jobfile.js';
import { LOGO_MAX_BYTES, ownLogo, removeOwnLogo, setOwnLogo } from '../routes/logos.js';
import { describeQuery } from '../listmail/alerts.js';
import { suppress } from '../listmail/core.js';
import * as Q from '../sql_0003.js';
import { recoverVerified } from './admin.js';
import { employerScopeHint, scopeHintHtml } from './scope_hints.js';
import { candidateApplications } from '../routes/applications.js';
import { loadProfile, profileFormHtml, profileView, profileWrites, readProfileEdits } from './profile.js';
import { MODERN, PASSWORD_MAX, allowedLegacy, dummyWork, hashModern, passwordSignInEnabled, verifyCredential } from './passwords.js';

const PATH = /^\/(ie|uk)\/account(\/.*)?$/;
const FORM_MAX = 16 * 1024;
const PROFILE_FORM_MAX = 128 * 1024; // every profile field (a 20,000-character summary included)
const CV_OVERHEAD = 64 * 1024; // the form around the file (CV or logo)
const NAME_RE = /^[^\u0000-\u001f\u007f<>]{0,60}$/;

// 3 Dec cutover: many imported members' CVs are still at the old vendor (they may arrive later or not at all).
// A member whose imported record names a CV (account_sources.cv_filename) and who has never had one stored here
// is told it has not arrived yet, with the upload; everyone else keeps the plain no-CV wording.
const CV_AWAITING_TEXT = 'Your CV from the old GreenJobs site has not arrived yet. You can upload it again here.';
const CV_NONE_TEXT = 'No CV stored.';
const SQL_CV_AWAITING = `SELECT 1 AS awaiting FROM account_sources s WHERE s.account_id = ?1 AND s.kind = 'candidate' AND s.cv_filename IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM account_cvs c WHERE c.account_id = ?1) LIMIT 1`;

/** True when the member's imported account named a CV at the old vendor and none has ever been stored here. */
async function cvAwaiting(db, accountId) {
  return !!(await db.prepare(SQL_CV_AWAITING).bind(accountId).first());
}

const MESSAGES = {
  // B5 fix pass: the "sent" answers never claim a send (a known-bounced address gets nothing, and the screen must not
  // reveal that), and they name every case the mail can be (sign-in link, "create an account", staff help).
  sent: 'If we can deliver to that address, an email from GreenJobs is on its way: your sign-in link if it has a GreenJobs account (it works once, for 15 minutes), or what to do next if not. Nothing within 5 minutes? Check your spam or junk folder, and check that you used the email address of your account, not your old username.',
  throttled: 'That address already asked for an email from GreenJobs within the last hour, so we did not send another one now. Check your inbox and your spam or junk folder: the newest email from GreenJobs is the one to use. Still nothing? Try again in an hour.',
  throttled_day: 'That address already asked for several emails from GreenJobs in the last 24 hours, so we did not send another one. Check your inbox and your spam or junk folder: the newest email from GreenJobs is the one to use. Still nothing? Try again tomorrow, or email {help} and staff will help.',
  register_sent: 'If we can deliver to that address, an email from GreenJobs is on its way: a link to finish creating your account (it works once, for 15 minutes), or, if the address already has an account, a sign-in link or what to do next. Nothing within 5 minutes? Check your spam or junk folder.',
  company_sent: 'If we can deliver to that address, an email from GreenJobs is on its way: a link to confirm your company registration (it works once, for 15 minutes), or what to do next. Nothing within 5 minutes? Check your spam or junk folder.',
  registered: 'Your account is ready. Add your details and upload your CV below.',
  company_registered: 'Thank you, your email address is confirmed. GreenJobs staff review every new company and email you when yours is approved. Posting a job also needs job credits: a new company starts with 0, and GreenJobs adds credits with your advertising package.',
  company_exists: 'This email address already has a company on GreenJobs, so we did not create a second one. If it is waiting for approval, staff email you when it is approved. To add a different company, or if you cannot see yours, email {help}.',
  signed_out: 'You are signed out.',
  link_invalid: 'That sign-in link is not valid, has expired or was already used. Ask for a new one below.',
  password_wrong: 'That email address or username and password do not match. Try again, or email yourself a sign-in link below.',
  password_locked: 'Too many attempts. Wait 15 minutes, or email yourself a sign-in link below.',
  saved: 'Saved.',
  profile: 'Your profile is saved.',
  cv: 'Your CV is saved.',
  cv_deleted: 'Your CV is deleted.',
  logo: 'Your logo is saved. It can take about 10 minutes to show on your jobs.',
  logo_removed: 'Your uploaded logo is removed. It can take about 10 minutes to disappear from your jobs.',
  applied: 'Application sent with your stored CV.',
  already_applied: 'You had already applied for this job, so nothing was sent twice.',
  alert: 'Your job alert is updated.',
  deleted: 'Your account and its data are deleted.',
};

// SIGNIN_HELP (core.js): where a person who is stuck at sign-in writes. No enumeration: the same copy shows whatever
// address was typed. Re-exported here for existing importers.
export { SIGNIN_HELP };

/** The on-screen text for a message key, with the board's staff address filled in. */
export function messageText(key, site) {
  const m = MESSAGES[key];
  return m ? m.replace('{help}', staffAddress(site)) : '';
}

function helpHtml(site) {
  const to = SIGNIN_HELP[site] || SIGNIN_HELP.ie;
  return `<p class="note">Used a username on the old site? Sign in with the email address of that account instead. If you are not sure which address it is, try the one you use for job alerts or applications.</p>
<p class="note">No email within 5 minutes? Check your spam or junk folder. Still nothing, or you no longer use that address? Email <a href="mailto:${esc(to)}">${esc(to)}</a> from the address you use now, with your name and company (employers), and staff will move your account to it.</p>`;
}

export function isAccountPath(path) {
  return PATH.test(path);
}

export const wantsJson = (request) => /application\/json/i.test(request.headers.get('Accept') || '') && !/^text\/html/i.test(request.headers.get('Accept') || '');

// UX audit 1 Dec (B1, go-live blocker): every account page carries same-origin POST forms checked by sameOrigin(). Under
// the shared 'no-referrer' (util.js SECURITY_HEADERS) Chrome sends `Origin: null` on a form POST, so every sign-in was
// refused. 'same-origin' makes the browser send the real Origin on same-origin POSTs and still sends nothing (no token
// URL) cross-origin. sameOrigin() itself is NOT relaxed: `Origin: null` stays refused.
export const ACCOUNT_REFERRER_POLICY = 'same-origin';

// D3 6 Dec: account pages carry sign-in tokens in the URL (?t=), so they render the no-tracking shell (reqHost '').
export function htmlPage(env, site, url, now, title, content, status = 200, extra = {}) {
  const root = `${accountOrigin(env, site, url)}/`;
  const ctx = shellCtx(site, { page: 'account', title: `${title} | GreenJobs`, desc: title, nJobs: 0, today: todayUtc(now), indexable: false, reqHost: '', root });
  return new Response(shellPage(ctx, `<div class="wrap pagehead account">${content}</div>`, []), {
    status, headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store', ...SECURITY_HEADERS, 'Referrer-Policy': ACCOUNT_REFERRER_POLICY, ...extra },
  });
}

export function done(c, msgKey, extra = {}, status = 200, headers = {}) {
  if (wantsJson(c.request)) return json({ ok: status < 400, message: msgKey, ...extra }, status, headers);
  return new Response(null, { status: 303, headers: { Location: `/${c.site}/account/?m=${msgKey}`, 'Cache-Control': 'no-store', ...SECURITY_HEADERS, ...headers } });
}

export function fail(c, code, status, text) {
  if (wantsJson(c.request)) return err(code, status);
  return htmlPage(c.env, c.site, c.url, c.now, 'Not done', `<h1>Not done</h1><p class="lede" role="alert">${esc(text || 'That did not work. Please go back and try again.')}</p><p><a class="btn" href="/${c.site}/account/">Back to your account</a></p>`, status);
}

export async function readBody(request, max = FORM_MAX) {
  const ct = (request.headers.get('Content-Type') || '').toLowerCase();
  const len = Number(request.headers.get('Content-Length') || 0);
  if (len > max) return { ok: false, status: 413 };
  let src = request;
  try {
    if (!len && request.body) { // no stated length: stop reading at the limit instead of holding the whole body
      const bytes = await readBytes(request, max);
      if (!bytes) return { ok: false, status: 413 };
      src = new Response(bytes, { headers: { 'Content-Type': request.headers.get('Content-Type') || '' } });
    }
    if (ct.startsWith('application/json')) {
      const text = await src.text();
      if (text.length > max) return { ok: false, status: 413 };
      const b = JSON.parse(text || '{}');
      return b && typeof b === 'object' && !Array.isArray(b)
        ? { ok: true, get: (k) => (b[k] === undefined || b[k] === null ? '' : b[k]), has: (k) => Object.hasOwn(b, k) && b[k] !== null, form: null }
        : { ok: false, status: 400 };
    }
    if (ct.startsWith('application/x-www-form-urlencoded') || ct.startsWith('multipart/form-data')) {
      const f = await src.formData();
      return { ok: true, get: (k) => { const v = f.get(k); return v === null ? '' : v; }, has: (k) => f.has(k), form: f };
    }
  } catch {
    return { ok: false, status: 400 };
  }
  return { ok: false, status: 415 };
}

export const str = (v, max = 300) => (typeof v === 'string' ? v.trim().slice(0, max) : '');
const audit = (env, now, actor, action, entityId, requestId, detail) =>
  env.DB.prepare(SQL_AUDIT).bind(nowIso(now), actor, action, 'account', entityId, requestId, JSON.stringify(detail || {}));

// ---------- sign-in ----------

// typedEmail: the sign-in link form shown again (formguard.js 'again')
async function signInForm(c, note = '', typedEmail = '') {
  const pw = passwordSignInEnabled(c.env);
  return `<h1>Sign in to your account</h1>
<p class="note">New here? <a href="/${c.site}/account/register">Create an account</a>. Registering a company? <a href="/${c.site}/account/register-company">Register your company</a>.</p>
<p class="lede">GreenJobs has moved to a new site. Used the old site? Your candidate or employer account moved with you. ${pw
    ? 'Sign in with your usual email address (or employer username) and password, or ask us to email you a sign-in link.'
    : 'Enter the email address of your account (not a username) and we will email you a sign-in link.'}</p>
${note ? `<p class="note" role="status">${esc(note)}</p>` : ''}
${pw ? `<form method="post" action="/${c.site}/account/password" class="account__form">
<div class="field"><label for="ac-login">Email address or username</label><input class="in" id="ac-login" name="login" type="text" required maxlength="254" autocomplete="username"></div>
<div class="field"><label for="ac-password">Password</label><input class="in" id="ac-password" name="password" type="password" required maxlength="${PASSWORD_MAX}" autocomplete="current-password"></div>
<button class="btn btn--lime" type="submit">Sign in</button>
</form>
<h2>Or sign in with an email link</h2>` : ''}
<form method="post" action="/${c.site}/account/sign-in" class="account__form">
<div class="field"><label for="ac-email">Email address</label><input class="in" id="ac-email" name="email" type="email" required maxlength="254" autocomplete="email"${typedEmail ? ` value="${esc(typedEmail)}"` : ''}></div>
${await guardFields(c, 'signin', !!typedEmail)}
<button class="btn btn--lime" type="submit">Email me a sign-in link</button>
</form>
${helpHtml(c.site)}
<h2 id="register">New to GreenJobs? Create an account</h2>
<p>Save jobs, set up job alerts, store your CV and apply in one click.</p>
${await candidateFormHtml(c)}
<h2>Hiring?</h2>
<p>Register your company to post and manage your own jobs. Already registered? Sign in above with your email address.</p>
<p><a class="btn" href="/${c.site}/account/register-company">Register your company</a></p>
<h2>Job alerts, saved jobs and leaving GreenJobs</h2>
<p>Job alerts: set one up from any <a href="/${c.site}/jobs/index.html">job search</a>; sign in to see, change or stop yours. Saved jobs are in your account once you sign in.
To stop an email, use the unsubscribe link at the bottom of it. To delete your account, sign in and choose "Delete my account", or email <a href="mailto:${esc(SIGNIN_HELP[c.site] || SIGNIN_HELP.ie)}">${esc(SIGNIN_HELP[c.site] || SIGNIN_HELP.ie)}</a> from the address of your account.</p>`;
}

async function signIn(c) {
  const { env, site, request, now, rate } = c;
  if (!accountKey(env)) return fail(c, 'auth_unavailable', 503, 'Sign-in is not available right now. Please try again later.');
  const ipKey = await sha256Hex(clientIp(request));
  if (!(await rate(env, { scope: 'signin-ip', key: ipKey, limit: intVar(env, 'RATE_SIGNIN_PER_10MIN', 5), windowSec: 600, nowMs: now.getTime() }))) {
    return fail(c, 'rate_limited', 429, 'Too many requests. Please wait ten minutes and try again.');
  }
  const day = await ipDayLimit(c);
  if (day) return day;
  const b = await readBody(request);
  if (!b.ok) return fail(c, 'invalid_form', b.status);
  const raw = str(b.get('email'), 300);
  if (!isValidEmail(raw)) return fail(c, 'invalid_input', 400, 'Please enter a valid email address.');
  const bot = await checkForm(c, b, 'signin');
  if (bot === 'again') return formAgain(c, 'signin', async () => htmlPage(env, site, c.url, now, 'Sign in', await signInForm(c, AGAIN_NOTE, raw), 400));
  if (bot) return done(c, 'sent', {}, 200);
  const email = normEmail(raw);
  const acct = await env.DB.prepare("SELECT id FROM accounts WHERE email_norm = ?1 AND status = 'active'").bind(email).first();
  const t = await issueToken(env, { email, accountId: acct ? acct.id : null, site, now });
  if (t.throttled) return mailAnswer(c, { throttled: t.throttled }, 'sent');
  // Every address gets exactly one mail (operator 3 Dec): the screen says "we have emailed that address" only because
  // it is true. Which mail it was is known only to the mailbox holder (no enumeration).
  const origin = accountOrigin(env, site, c.url);
  // A sign-in link for a real account stays on the 'other' line; the two mails a stranger can trigger for any address
  // are on the 'account' line (mail.js ACCOUNT_MAIL_DAILY_CAP), keyed acct-help: / acct-noacct:.
  let msg;
  let key = 'acct-signin';
  if (acct) msg = signInEmail(env, { to: email, link: `${origin}/${site}/account/verify?t=${encodeURIComponent(t.token)}`, site });
  else if (await env.DB.prepare("SELECT 1 AS x FROM accounts WHERE email_norm = ?1 AND status <> 'active'").bind(email).first()) {
    msg = accountHelpEmail(env, { to: email, site, help: SIGNIN_HELP[site] || SIGNIN_HELP.ie });
    key = 'acct-help';
  } else {
    msg = noAccountEmail(env, { to: email, site, origin });
    key = 'acct-noacct';
  }
  const r = await c.mailer.deliver(env, env.DB, msg, { idempotencyKey: `${key}:${await sha256Hex(t.token)}`, now, kind: acct ? 'other' : 'account' });
  return mailAnswer(c, r, 'sent');
}

// ---------- password sign-in (migration 0008) ----------

const PW_FAIL_LIMIT = 5;
const PW_WINDOW_MS = 15 * 60 * 1000;

async function pwFailures(env, identHash, now) {
  const r = await env.DB.prepare('SELECT failures, window_start FROM account_password_failures WHERE ident_hash = ?1').bind(identHash).first();
  if (!r || Date.parse(r.window_start) + PW_WINDOW_MS <= now.getTime()) return 0;
  return r.failures;
}

async function pwFailed(env, identHash, now) {
  const t = nowIso(now);
  const reset = nowIso(new Date(now.getTime() - PW_WINDOW_MS));
  await env.DB.prepare(`INSERT INTO account_password_failures (ident_hash, failures, window_start, updated_at) VALUES (?1, 1, ?2, ?2)
    ON CONFLICT (ident_hash) DO UPDATE SET failures = CASE WHEN account_password_failures.window_start <= ?3 THEN 1 ELSE account_password_failures.failures + 1 END,
      window_start = CASE WHEN account_password_failures.window_start <= ?3 THEN ?2 ELSE account_password_failures.window_start END, updated_at = ?2`)
    .bind(identHash, t, reset).run();
}

/** The active account a typed login names: an email address, else a Strategies recruiter username. */
async function accountForLogin(env, site, login) {
  if (isValidEmail(login)) {
    const a = await env.DB.prepare("SELECT id FROM accounts WHERE email_norm = ?1 AND status = 'active'").bind(normEmail(login)).first();
    if (a) return a;
  }
  return env.DB.prepare(`SELECT a.id FROM account_login_names n JOIN accounts a ON a.id = n.account_id
    WHERE n.site = ?1 AND n.login_norm = ?2 AND a.status = 'active' AND a.email_norm IS NOT NULL`).bind(site, login).first();
}

async function passwordSignIn(c) {
  const { env, site, request, now, rate } = c;
  if (!passwordSignInEnabled(env)) return err('not_found', 404);
  if (!accountKey(env)) return fail(c, 'auth_unavailable', 503, 'Sign-in is not available right now. Please try again later.');
  const ipKey = await sha256Hex(clientIp(request));
  if (!(await rate(env, { scope: 'password-ip', key: ipKey, limit: intVar(env, 'RATE_PASSWORD_PER_10MIN', 10), windowSec: 600, nowMs: now.getTime() }))) {
    return fail(c, 'rate_limited', 429, 'Too many requests. Please wait ten minutes and try again.');
  }
  const b = await readBody(request);
  if (!b.ok) return fail(c, 'invalid_form', b.status);
  const login = str(b.get('login'), 254).toLowerCase();
  const password = typeof b.get('password') === 'string' ? b.get('password') : '';
  const wrong = async (status = 401, key = 'password_wrong') => (wantsJson(request)
    ? json({ error: key }, status)
    : htmlPage(env, site, c.url, now, 'Sign in', await signInForm(c, messageText(key, site)), status));
  if (!login || !password || password.length > PASSWORD_MAX) return wrong(400);
  // Keyed on the typed identifier, known or not: a locked and an unknown login look the same.
  const identHash = await sha256Hex(`gj-pw|${login}`);
  if ((await pwFailures(env, identHash, now)) >= PW_FAIL_LIMIT) {
    await dummyWork(env, { bcrypt: true });
    return wrong(429, 'password_locked');
  }
  const acct = await accountForLogin(env, site, login);
  const creds = acct ? (await env.DB.prepare('SELECT cred_id, scheme, hash, salt, iterations FROM account_passwords WHERE account_id = ?1 ORDER BY cred_id').bind(acct.id).all()).results : [];
  const legacyOk = allowedLegacy(env);
  let matched = null;
  let ranPbkdf2 = false;
  let ranBcrypt = false;
  for (const cr of creds) {
    if (cr.scheme !== MODERN && !legacyOk.has(cr.scheme)) continue;
    if (cr.scheme === MODERN || cr.scheme.startsWith('pbkdf2-')) ranPbkdf2 = true;
    if (cr.scheme === 'bcrypt') ranBcrypt = true;
    if (await verifyCredential(env, cr, password)) {
      matched = cr;
      break;
    }
  }
  if (!matched) {
    await dummyWork(env, { pbkdf2: !ranPbkdf2, bcrypt: !ranBcrypt });
    await pwFailed(env, identHash, now);
    return wrong();
  }
  const t = nowIso(now);
  const stmts = [env.DB.prepare('DELETE FROM account_password_failures WHERE ident_hash = ?1').bind(identHash)];
  const rehash = matched.scheme !== MODERN;
  if (rehash) {
    // first good legacy sign-in: every legacy hash of the account goes, one modern hash stays
    const h = await hashModern(password);
    stmts.push(
      env.DB.prepare('DELETE FROM account_passwords WHERE account_id = ?1').bind(acct.id),
      env.DB.prepare(`INSERT INTO account_passwords (account_id, cred_id, scheme, hash, salt, iterations, origin, created_at, updated_at)
        VALUES (?1, 'gj', ?2, ?3, ?4, ?5, 'rehash', ?6, ?6)`).bind(acct.id, h.scheme, h.hash, h.salt, h.iterations, t),
    );
  } else {
    await dummyWork(env, { pbkdf2: false, bcrypt: !ranBcrypt });
  }
  stmts.push(audit(env, now, 'account', 'account.sign_in', acct.id, `signin:${randomToken(9)}`, { site, via: 'password', rehashed: rehash }));
  await env.DB.batch(stmts);
  const s = await createSession(env, acct.id, site, now);
  return done(c, 'signed_in', {}, 200, { 'Set-Cookie': s.cookie });
}

async function verifyPage(c) {
  const tok = str(c.url.searchParams.get('t') || '', 600);
  return htmlPage(c.env, c.site, c.url, c.now, 'Sign in', `<h1>Sign in</h1><p class="lede">Press the button to finish signing in.</p>
<form method="post" action="/${c.site}/account/verify"><input type="hidden" name="t" value="${esc(tok)}"><button class="btn btn--lime" type="submit">Sign in to GreenJobs</button></form>`);
}

async function verify(c) {
  const { env, site, request, now, rate } = c;
  if (!accountKey(env)) return fail(c, 'auth_unavailable', 503);
  const ipKey = await sha256Hex(clientIp(request));
  if (!(await rate(env, { scope: 'verify-ip', key: ipKey, limit: 20, windowSec: 600, nowMs: now.getTime() }))) return fail(c, 'rate_limited', 429);
  const b = await readBody(request);
  if (!b.ok) return fail(c, 'invalid_form', b.status);
  const r = await consumeToken(env, str(b.get('t'), 600), now);
  if (!r.ok) {
    if (wantsJson(request)) return json({ error: 'link_invalid', reason: r.reason }, 400);
    return htmlPage(env, site, c.url, now, 'Sign in', await signInForm(c, MESSAGES.link_invalid), 400);
  }
  if (r.purpose === 'recover') {
    const rv = await recoverVerified(env, r.recoveryId, r.accountId, now);
    if (!rv.ok) return fail(c, rv.code, 409, 'That address is already used by another account. Please contact GreenJobs.');
  }
  const acct = await env.DB.prepare("SELECT id FROM accounts WHERE id = ?1 AND status = 'active' AND email_norm IS NOT NULL").bind(r.accountId).first();
  if (!acct) return fail(c, 'link_invalid', 400, MESSAGES.link_invalid);
  const s = await createSession(env, acct.id, site, now);
  await env.DB.batch([audit(env, now, 'account', 'account.sign_in', acct.id, `signin:${randomToken(9)}`, { site, via: r.purpose })]);
  return done(c, 'signed_in', {}, 200, { 'Set-Cookie': s.cookie });
}

// ---------- signed-in views ----------

async function summary(env, account, site, now) {
  const db = env.DB;
  const saved = (await db.prepare(`SELECT s.job_id, s.saved_at, j.title, j.site, j.status, j.closing_at FROM account_saved_jobs s LEFT JOIN jobs j ON j.id = s.job_id
    WHERE s.account_id = ?1 ORDER BY s.saved_at DESC LIMIT 200`).bind(account.id).all()).results;
  const today = todayUtc(now);
  const alerts = (await db.prepare(`SELECT id, site, query_json, frequency, status FROM alert_subscriptions WHERE email_norm = ?1 AND status <> 'unsubscribed'
    ORDER BY site, created_at LIMIT 100`).bind(account.email_norm).all()).results;
  // Every live CV with its source edition (account_cv_sites; no row = unknown). This edition's CVs first, then unknown, then the
  // other edition's; newest first inside each group. The headline CV is the first of the list.
  const cvs = (await db.prepare(`SELECT c.version, c.bytes, c.ext, c.uploaded_at, c.origin, c.status, s.site FROM account_cvs c
    LEFT JOIN account_cv_sites s ON s.account_id = c.account_id AND s.version = c.version
    WHERE c.account_id = ?1 AND c.status IN ('current','previous')`).bind(account.id).all()).results
    .map((r) => ({ version: r.version, bytes: r.bytes, ext: r.ext, uploaded_at: r.uploaded_at, origin: r.origin, site: r.site || null, current: r.status === 'current' }));
  const rank = (x) => (x.site === site ? 0 : x.site ? 2 : 1);
  cvs.sort((a, b) => rank(a) - rank(b) || b.version - a.version);
  const cv = cvs[0] || null;
  const versions = cvs.length;
  const registrations = await registrationsOf(db, account.id);
  const held = new Set(registrations.filter((r) => r.status !== 'approved').map((r) => r.employer_id)); // not postable yet
  const scope = env.EMPLOYER_POSTING_ENABLED === '1' ? (await db.prepare(Q.EMPLOYER_SCOPE).bind(account.email_norm, nowIso(now), site).all()).results : [];
  // approved self-registered companies with 0 job credits: approved, but cannot post until staff add credits.
  // Only companies this login can still post for (active link = in scope): 10 Dec CHM incident, a duplicate whose link
  // staff disabled kept telling the client "you have no job credits" next to the real company that had 22.
  const inScope = new Set(scope.map((e) => e.employer_id));
  const noCredits = [];
  for (const r of registrations.filter((x) => x.status === 'approved' && x.site === site && inScope.has(x.employer_id))) {
    const e = await db.prepare('SELECT job_credits FROM employer_entitlements WHERE employer_id = ?1').bind(r.employer_id).first();
    if (e && e.job_credits === 0) noCredits.push(r.company);
  }
  const employers = scope.filter((e) => !held.has(e.employer_id));
  // 9 Dec incident: no scope on this board -> say where the employer account is (flagged, fail open, message only)
  const hint = scope.length ? null : await employerScopeHint(env, { email: account.email_norm, site, now, hasScopeHere: false });
  const parse = (s) => { try { return JSON.parse(s || '{}'); } catch { return {}; } };
  const profile = profileView(await loadProfile(db, account.id, site));
  return {
    account: { id: account.id, email: account.email_norm, first_name: account.first_name, last_name: account.last_name, phone: account.phone,
      location: account.location, headline: account.headline },
    profile,
    saved_jobs: saved.map((r) => ({ job_id: r.job_id, title: r.title || null, site: r.site || null,
      live: r.status === 'live' && (!r.closing_at || r.closing_at.slice(0, 10) >= today), saved_at: r.saved_at })),
    alerts: alerts.map((r) => ({ id: r.id, site: r.site, label: describeQuery(parse(r.query_json)), frequency: r.frequency, status: r.status })),
    cv: cv ? { version: cv.version, bytes: cv.bytes, ext: cv.ext, uploaded_at: cv.uploaded_at, origin: cv.origin, site: cv.site } : null,
    cvs,
    cv_versions: versions,
    cv_awaiting: cv ? false : await cvAwaiting(db, account.id),
    employer: { posting: employers.length > 0, employers: employers.map((e) => ({ id: e.employer_id, name: e.name })), no_credits: noCredits, ...(hint ? { hint } : {}) },
    registrations,
  };
}

const LOGO_ERRORS = {
  logo_missing: 'Choose a logo file first.',
  logo_too_large: 'That logo is too large. Please choose a file of up to 1 MB.',
  unsupported_image: 'That file cannot be used as a logo. Please choose a PNG, JPG or WebP picture.',
  invalid_dimensions: 'That picture is too small or too large. Each side must be between 16 and 4096 pixels.',
  logo_store_unavailable: 'Logos cannot be saved right now. Please try again later.',
  pending_approval: 'GreenJobs staff have not approved your company yet. You can add a logo once it is approved.',
  forbidden: 'This sign-in cannot change a company logo. If you think it should, email {help}.',
  several_companies: 'Your sign-in covers more than one company. To change a logo, email it with the company name to {help}.',
  logo_daily_limit: 'This company logo was changed too many times today. Please try again tomorrow.',
  rate_limited: 'Too many tries in a short time. Please wait a minute and try again.',
};
const logoError = (code, site) => (LOGO_ERRORS[code] || '').replace('{help}', staffAddress(site));

/**
 * The Company logo block of an employer's account page ('' for anyone who may not change one). A sign-in with several
 * companies gets the staff address: the company is never taken from the form, so nothing could say which one.
 */
async function logoHtml(c, email, csrf) {
  const { env, site } = c;
  const own = await companiesFor(env, email, site, c.now.getTime());
  if (!own.ok) return '';
  const head = '<h2 id="logo">Company logo</h2>';
  if (own.employers.length > 1) return `${head}<p>${esc(logoError('several_companies', site))}</p>`;
  const l = await ownLogo(env, site, own.employers[0].employer_id);
  if (!l) return '';
  const hid = `<input type="hidden" name="csrf" value="${esc(csrf)}">`;
  const shown = Boolean(l.logo && l.logo.logo);
  return `${head}<p>Shown on your jobs and your company page.${shown ? '' : ' No logo yet.'}</p>${shown ? empLogo(l.logo, l.name) : ''}
<form method="post" action="/${site}/account/logo" enctype="multipart/form-data">${hid}<div class="field"><label for="ac-logo">${shown ? 'Replace' : 'Upload'} the logo of ${esc(l.name)} (PNG, JPG or WebP, up to 1 MB)</label><input class="in in--file" id="ac-logo" name="logo" type="file" accept="image/png,image/jpeg,image/webp" required></div><button class="btn" type="submit">Save logo</button></form>
${l.uploaded ? `<form method="post" action="/${site}/account/logo/remove">${hid}<button class="btn btn--small" type="submit">Remove my logo</button></form>` : ''}`;
}

function dashboardHtml(c, s, csrf, msg, logoBlock) {
  const { site } = c;
  const hid = `<input type="hidden" name="csrf" value="${esc(csrf)}">`;
  const a = s.account;
  const f = (name, label, val, max, type = 'text') => `<div class="field"><label for="ac-${name}">${label}</label><input class="in" id="ac-${name}" name="${name}" type="${type}" maxlength="${max}" value="${esc(val || '')}"></div>`;
  const savedRows = s.saved_jobs.length ? s.saved_jobs.map((j) => `<li>${j.live && j.site ? `<a href="/${esc(j.site)}/jobs/${esc(slugOf(j.job_id))}/">${esc(j.title || j.job_id)}</a>` : `${esc(j.title || 'A job')} <span class="note">(closed)</span>`}
<form method="post" action="/${site}/account/saved-jobs" class="inline">${hid}<input type="hidden" name="job_id" value="${esc(j.job_id)}"><input type="hidden" name="action" value="remove"><button class="btn btn--small" type="submit">Remove</button></form>
${j.live && j.site === site ? `<form method="post" action="/${site}/account/apply" class="inline">${hid}<input type="hidden" name="job_id" value="${esc(j.job_id)}"><input type="hidden" name="consent" value="yes">${s.cv ? '<button class="btn btn--small btn--lime" type="submit">Apply with my CV</button>' : ''}</form>${s.cv ? '' : ` <a class="btn btn--small" href="/${site}/account/#cv">Upload your CV to apply</a>`}` : ''}</li>`).join('') : '<li>No saved jobs yet.</li>';
  const alertRows = s.alerts.length ? s.alerts.map((al) => `<li>${esc(al.label)} (${al.site.toUpperCase()}, ${esc(al.frequency)}, ${al.status === 'pending' ? 'waiting for your confirmation' : 'on'})
<form method="post" action="/${site}/account/alerts" class="inline">${hid}<input type="hidden" name="alert_id" value="${esc(al.id)}">${al.status === 'pending'
    ? '<label class="check"><input type="checkbox" name="consent" value="yes" required> Email me these jobs</label><button class="btn btn--small" type="submit" name="action" value="confirm">Confirm</button>' : ''}
<button class="btn btn--small" type="submit" name="action" value="unsubscribe">Stop this alert</button></form></li>`).join('') : '<li>No job alerts.</li>';
  return `<h1>Your account</h1>${msg ? `<p class="note" role="status">${esc(msg)}</p>` : ''}
<p>Signed in as ${esc(a.email)}. <form method="post" action="/${site}/account/sign-out" class="inline">${hid}<button class="btn btn--small" type="submit">Sign out</button></form></p>
${s.registrations.filter((r) => r.status !== 'approved').map((r) => `<p class="note" role="status">${esc(r.company)} (${r.site === 'uk' ? 'greenjobs.co.uk' : 'greenjobs.ie'}): ${r.status === 'pending'
    ? 'GreenJobs staff review every new company; you will get an email when this one is approved. Posting a job also needs job credits: a new company starts with 0, and GreenJobs adds credits with your advertising package.'
    : `GreenJobs could not approve this company registration. If you think this is a mistake, email ${esc(staffAddress(site))}.`}</p>`).join('')}
${(s.employer.no_credits || []).map((n) => `<p class="note" role="status">${esc(n)}: approved. You have no job credits yet, so you cannot post a job until GreenJobs staff add credits with your advertising package. Email <a href="mailto:${esc(staffAddress(site))}">${esc(staffAddress(site))}</a> to arrange them.</p>`).join('')}
${scopeHintHtml(c.env, site, c.url, s.employer.hint)}
${s.employer.posting ? `<p><a class="btn" href="/employer/">Post and manage your jobs</a> (${s.employer.employers.map((e) => esc(e.name)).join(', ')})</p>` : ''}
${logoBlock}<h2>Profile</h2><form method="post" action="/${site}/account/profile">${hid}${f('first_name', 'First name', a.first_name, 60)}${f('last_name', 'Last name', a.last_name, 60)}${f('phone', 'Phone', a.phone, 40, 'tel')}${f('location', 'Preferred work area', a.location, 120)}${f('headline', 'Job title or headline', a.headline, 200)}
${profileFormHtml(s.profile.filter((x) => x.key !== 'first_name' && x.key !== 'last_name'))}
<button class="btn" type="submit">Save profile</button></form>
<h2>Applications</h2><p><a href="/${site}/account/applications">See every job you have applied for</a></p>
<h2>Saved jobs</h2><ul class="account__list">${savedRows}</ul>
<h2>Job alerts</h2><ul class="account__list">${alertRows}</ul>
<h2 id="cv">CV</h2>${s.cvs.length ? `<ul class="account__list">${s.cvs.map((v) => `<li>${esc(v.ext.toUpperCase())}, ${Math.ceil(v.bytes / 1024)} KB, uploaded ${esc(v.uploaded_at.slice(0, 10))}${v.site ? ` (${v.site === 'uk' ? 'UK' : 'Ireland'} site)` : ''}${v.current ? ' (used for one-click apply)' : ''}. <a href="/${site}/account/cv?v=${v.version}">Download</a></li>`).join('')}</ul>` : ''}<p${s.cv_awaiting ? ' class="note" role="status"' : ''}>${s.cv ? ''
    : s.cv_awaiting ? `${esc(CV_AWAITING_TEXT.replace(/ here\.$/, ''))} <a href="#ac-cv">here</a>.` : CV_NONE_TEXT}</p>
<form method="post" action="/${site}/account/cv" enctype="multipart/form-data">${hid}<div class="field"><label for="ac-cv">${s.cv ? 'Replace' : 'Upload'} CV (PDF or Word, up to 5 MB)</label><input class="in in--file" id="ac-cv" name="cv" type="file" accept=".pdf,.doc,.docx" required></div><button class="btn" type="submit">Save CV</button></form>
${s.cv ? `<form method="post" action="/${site}/account/cv/delete">${hid}<button class="btn btn--small" type="submit">Delete my CV</button></form>` : ''}
<h2>Delete my account</h2><p>This deletes your profile, saved jobs, job alerts and CV. Applications already sent stay with the employers you sent them to.</p>
<form method="post" action="/${site}/account/delete">${hid}<label class="check"><input type="checkbox" name="confirm" value="delete" required> Yes, delete my account</label><button class="btn" type="submit">Delete my account</button></form>`;
}

async function home(c) {
  const { env, site, request, url, now } = c;
  const sess = await currentSession(request, env, now);
  const m = messageText(url.searchParams.get('m') || '', site);
  if (!sess) {
    if (wantsJson(request)) return json({ signed_in: false }, 200);
    return htmlPage(env, site, url, now, 'Sign in', await signInForm(c, m));
  }
  const s = await summary(env, sess.account, site, now);
  const csrf = await csrfFor(env, sess.sessionHash);
  if (wantsJson(request)) return json({ signed_in: true, csrf, session_site: sess.site, ...s }, 200);
  return htmlPage(env, site, url, now, 'Your account', dashboardHtml(c, s, csrf, m, s.employer.posting ? await logoHtml(c, sess.account.email_norm, csrf) : ''));
}

/** Session + CSRF gate for every signed-in POST. Returns {ok, sess, body} or {ok:false, res}. */
async function guard(c, max = FORM_MAX) {
  const sess = await currentSession(c.request, c.env, c.now);
  if (!sess) return { ok: false, res: fail(c, 'unauthenticated', 401, 'Please sign in again.') };
  const b = await readBody(c.request, max);
  if (!b.ok) return { ok: false, res: fail(c, 'invalid_form', b.status) };
  const want = await csrfFor(c.env, sess.sessionHash);
  if (!(await safeEqual(str(b.get('csrf'), 100), want))) return { ok: false, res: fail(c, 'csrf', 403, 'This form expired. Please reload the page and try again.') };
  return { ok: true, sess, body: b };
}

async function signOut(c) {
  const g = await guard(c);
  if (!g.ok) return g.res;
  await endSession(c.env, g.sess.sessionHash);
  return done(c, 'signed_out', {}, 200, { 'Set-Cookie': sessionCookie('', 0) });
}

async function profile(c) {
  const g = await guard(c, PROFILE_FORM_MAX);
  if (!g.ok) return g.res;
  const b = g.body;
  const vals = {};
  const bad = [];
  for (const [k, max] of [['first_name', 60], ['last_name', 60], ['phone', 40], ['location', 120], ['headline', 200]]) {
    const v = typeof b.get(k) === 'string' ? b.get(k).replace(/\s+/g, ' ').trim() : '';
    if (v.length > max || /[\u0000-\u001f\u007f<>]/.test(v) || (k.endsWith('_name') && !NAME_RE.test(v))) bad.push(k);
    vals[k] = v || null;
  }
  if (vals.phone && !/^[+()0-9 .\-/]{5,40}$/.test(vals.phone)) bad.push('phone');
  const stored = await loadProfile(c.env.DB, g.sess.account.id, c.site);
  const pe = readProfileEdits(b, stored);
  if (!pe.ok) bad.push(...pe.bad.map((k) => `pf_${k}`));
  if (bad.length) return wantsJson(c.request) ? json({ error: 'invalid_input', fields: bad }, 400) : fail(c, 'invalid_input', 400, 'Some fields were not valid.');
  // the name fields are also profile fields of this site: keep both in step (the holder's edit, origin 'account')
  const changes = pe.changes;
  for (const k of ['first_name', 'last_name']) {
    if (b.has(k) && (vals[k] || '') !== (stored[k] ? stored[k].value : '') && !(k in changes)) changes[k] = vals[k] || '';
  }
  const t = nowIso(c.now);
  await c.env.DB.batch([
    c.env.DB.prepare('UPDATE accounts SET first_name = ?2, last_name = ?3, phone = ?4, location = ?5, headline = ?6, updated_at = ?7 WHERE id = ?1')
      .bind(g.sess.account.id, vals.first_name, vals.last_name, vals.phone, vals.location, vals.headline, t),
    ...profileWrites(c.env.DB, g.sess.account.id, c.site, changes, c.now),
    audit(c.env, c.now, 'account', 'account.profile', g.sess.account.id, `profile:${randomToken(9)}`, { fields: Object.keys(vals), profile_fields: Object.keys(changes).sort() }),
  ]);
  return done(c, 'profile');
}

function jobIdOf(raw, site) {
  const s = str(raw, 200);
  const p = safeParam(s.includes(':') ? s : idOfSlug(site, s) || '');
  return p.ok ? p.value : null;
}

async function savedJobs(c) {
  const g = await guard(c);
  if (!g.ok) return g.res;
  const id = jobIdOf(g.body.get('job_id'), c.site);
  const action = str(g.body.get('action'), 10) || 'save';
  if (!id || !['save', 'remove'].includes(action)) return fail(c, 'invalid_input', 400);
  const db = c.env.DB;
  if (action === 'remove') {
    await db.prepare('DELETE FROM account_saved_jobs WHERE account_id = ?1 AND job_id = ?2').bind(g.sess.account.id, id).run();
    return done(c, 'saved', { saved: false });
  }
  const job = await db.prepare('SELECT id FROM jobs WHERE id = ?1').bind(id).first();
  if (!job) return fail(c, 'job_not_found', 404, 'That job was not found.');
  const n = (await db.prepare('SELECT COUNT(*) AS n FROM account_saved_jobs WHERE account_id = ?1').bind(g.sess.account.id).first())?.n || 0;
  if (n >= 200) return fail(c, 'too_many_saved', 409, 'You can save up to 200 jobs. Remove some first.');
  await db.prepare("INSERT INTO account_saved_jobs (account_id, job_id, origin, saved_at) VALUES (?1, ?2, 'account', ?3) ON CONFLICT DO NOTHING")
    .bind(g.sess.account.id, id, nowIso(c.now)).run();
  return done(c, 'saved', { saved: true, job_id: id });
}

async function alerts(c) {
  const g = await guard(c);
  if (!g.ok) return g.res;
  const db = c.env.DB;
  const id = str(g.body.get('alert_id'), 120);
  const action = str(g.body.get('action'), 20);
  const sub = await db.prepare('SELECT id, site, status FROM alert_subscriptions WHERE id = ?1 AND email_norm = ?2').bind(id, g.sess.account.email_norm).first();
  if (!sub) return fail(c, 'not_found', 404);
  const t = nowIso(c.now);
  if (action === 'confirm') {
    // Re-confirmation with recorded consent (the same rule as the emailed double opt-in): the holder proved the
    // address by the sign-in link and ticks the consent box now.
    if (str(g.body.get('consent'), 10) !== 'yes') return fail(c, 'consent_required', 400, 'Tick the box to confirm you want these emails.');
    if (sub.status !== 'pending') return done(c, 'alert', { status: sub.status });
    await db.batch([
      db.prepare("UPDATE alert_subscriptions SET status = 'active', consent_at = ?2, confirm_token_hash = NULL, updated_at = ?2 WHERE id = ?1 AND status = 'pending'").bind(id, t),
      db.prepare(`INSERT INTO alert_meta (sub_id, confirmed_at, last_digest_at, created_at, updated_at) VALUES (?1, ?2, ?2, ?2, ?2)
        ON CONFLICT (sub_id) DO UPDATE SET confirmed_at = excluded.confirmed_at, last_digest_at = excluded.last_digest_at, confirm_expires_at = NULL, updated_at = excluded.updated_at`).bind(id, t),
      audit(c.env, c.now, 'account', 'alert.confirm', id, `alert:${randomToken(9)}`, { via: 'account' }),
    ]);
    return done(c, 'alert', { status: 'active' });
  }
  if (action === 'unsubscribe') {
    await db.batch([
      db.prepare("UPDATE alert_subscriptions SET status = 'unsubscribed', confirm_token_hash = NULL, updated_at = ?2 WHERE id = ?1").bind(id, t),
      db.prepare(`INSERT INTO alert_meta (sub_id, unsubscribed_at, created_at, updated_at) VALUES (?1, ?2, ?2, ?2)
        ON CONFLICT (sub_id) DO UPDATE SET unsubscribed_at = COALESCE(alert_meta.unsubscribed_at, excluded.unsubscribed_at), updated_at = excluded.updated_at`).bind(id, t),
      audit(c.env, c.now, 'account', 'alert.unsubscribe', id, `alert:${randomToken(9)}`, { via: 'account' }),
    ]);
    return done(c, 'alert', { status: 'unsubscribed' });
  }
  if (action === 'frequency') {
    const fq = str(g.body.get('frequency'), 10);
    if (!['daily', 'weekly'].includes(fq)) return fail(c, 'invalid_input', 400);
    await db.prepare('UPDATE alert_subscriptions SET frequency = ?2, updated_at = ?3 WHERE id = ?1').bind(id, fq, t).run();
    return done(c, 'alert', { frequency: fq });
  }
  return fail(c, 'invalid_input', 400);
}

// ---------- CV (versioned) ----------

async function cvUpload(c) {
  const maxCv = intVar(c.env, 'MAX_CV_BYTES', 5 * 1024 * 1024);
  if (Number(c.request.headers.get('Content-Length') || 0) > maxCv + CV_OVERHEAD) return fail(c, 'cv_too_large', 413, 'The CV is too large. Please choose a file under 5 MB.');
  const store = cvStore(c.env);
  if (!store) return fail(c, 'cv_storage_unavailable', 503, 'CV storage is not available right now.');
  const g = await guard(c, maxCv + CV_OVERHEAD);
  if (!g.ok) return g.res;
  const file = g.body.form ? g.body.form.get('cv') : null;
  if (!file || typeof file !== 'object' || typeof file.arrayBuffer !== 'function' || !file.size) return fail(c, 'cv_missing', 400, 'Choose a CV file.');
  if (file.size > maxCv) return fail(c, 'cv_too_large', 413);
  const bytes = new Uint8Array(await file.arrayBuffer());
  if (bytes.length > maxCv) return fail(c, 'cv_too_large', 413);
  const kind = sniffCv(bytes);
  if (!kind) return fail(c, 'cv_type', 415, 'Please upload a PDF or Word document.');
  const db = c.env.DB;
  const aid = g.sess.account.id;
  const sha = [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map((x) => x.toString(16).padStart(2, '0')).join('');
  const last = await db.prepare('SELECT MAX(version) AS v FROM account_cvs WHERE account_id = ?1').bind(aid).first();
  const version = (last?.v || 0) + 1;
  const key = `accounts/${aid.replace(/[^a-z0-9:-]/gi, '')}/cv/v${version}-${randomToken(9)}.${kind.ext}`;
  await store.put(key, bytes, { contentType: kind.type, sha256: sha });
  const t = nowIso(c.now);
  try {
    await db.batch([
      db.prepare("UPDATE account_cvs SET status = 'previous', updated_at = ?2 WHERE account_id = ?1 AND status = 'current'").bind(aid, t),
      db.prepare(`INSERT INTO account_cvs (account_id, version, store_key, sha256, bytes, ext, content_type, origin, status, uploaded_at, updated_at)
        VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, 'upload', 'current', ?8, ?8)`).bind(aid, version, key, sha, bytes.length, kind.ext, kind.type, t),
      db.prepare('INSERT OR REPLACE INTO account_cv_sites (account_id, version, site) VALUES (?1, ?2, ?3)').bind(aid, version, c.site),
      audit(c.env, c.now, 'account', 'cv.upload', aid, `cv:${key}`, { version, type: kind.ext, bytes: bytes.length }),
    ]);
  } catch {
    await store.del(key); // a concurrent upload took this version number: keep theirs, drop ours
    return fail(c, 'conflict', 409, 'Another upload finished first. Please reload the page.');
  }
  // Keep the newest ACCOUNT_CV_KEEP_VERSIONS of the user's OWN uploads (current + previous); older upload objects are deleted.
  // Imported Strategies CVs (origin 'import') are never pruned: they are the candidate's old-site history (P0 10 Dec 2026).
  const old = (await db.prepare("SELECT version, store_key FROM account_cvs WHERE account_id = ?1 AND status = 'previous' AND origin = 'upload' ORDER BY version DESC").bind(aid).all()).results;
  for (const o of old.slice(Math.max(0, keepVersions(c.env) - 1))) {
    await store.del(o.store_key);
    await db.prepare("UPDATE account_cvs SET status = 'deleted', updated_at = ?3 WHERE account_id = ?1 AND version = ?2").bind(aid, o.version, t).run();
  }
  console.log('accounts: cv stored', JSON.stringify({ type: kind.ext, bytes: bytes.length, store: store.kind }));
  return done(c, 'cv', { version, sha256: sha, bytes: bytes.length });
}

async function deleteAllCvs(env, aid, now) {
  const store = cvStore(env);
  const rows = (await env.DB.prepare("SELECT version, store_key FROM account_cvs WHERE account_id = ?1 AND status <> 'deleted'").bind(aid).all()).results;
  if (rows.length && !store) return false;
  for (const r of rows) await store.del(r.store_key);
  await env.DB.prepare("UPDATE account_cvs SET status = 'deleted', updated_at = ?2 WHERE account_id = ?1 AND status <> 'deleted'").bind(aid, nowIso(now)).run();
  await env.DB.prepare('DELETE FROM account_cv_sites WHERE account_id = ?1').bind(aid).run();
  return true;
}

async function cvDelete(c) {
  const g = await guard(c);
  if (!g.ok) return g.res;
  if (!(await deleteAllCvs(c.env, g.sess.account.id, c.now))) return fail(c, 'cv_storage_unavailable', 503);
  await c.env.DB.batch([audit(c.env, c.now, 'account', 'cv.delete', g.sess.account.id, `cvdel:${randomToken(9)}`, {})]);
  return done(c, 'cv_deleted');
}

/** POST /account/logo and /account/logo/remove: the signed-in employer's own company, decided from the session alone. */
async function logoPost(c, remove) {
  const { env, site, now, request } = c;
  if (!employerPostingEnabled(env)) return err('not_found', 404);
  const no = (code, status) => fail(c, code, status, logoError(code, site));
  // the same counter as every other employer write (routes/employer.js employerRoute)
  if (!(await c.rate(env, { scope: 'employer', key: clientIp(request), limit: intVar(env, 'RATE_ADMIN_PER_MIN', 60), windowSec: 60, nowMs: now.getTime() }))) {
    const res = no('rate_limited', 429);
    res.headers.set('Retry-After', '60');
    return res;
  }
  const max = remove ? FORM_MAX : LOGO_MAX_BYTES + CV_OVERHEAD;
  if (!remove && Number(request.headers.get('Content-Length') || 0) > max) return no('logo_too_large', 400);
  const g = await guard(c, max);
  if (!g.ok) return g.res;
  const email = g.sess.account.email_norm;
  const own = await companiesFor(env, email, site, now.getTime());
  if (!own.ok) return no(own.code, own.status);
  if (own.employers.length > 1) return no('several_companies', 409);
  const id = own.employers[0].employer_id;
  const ctx = { env, site, now, actor: email, requestId: `logo:${randomToken(9)}` };
  // each stored upload keeps a file, so a company gets a number per day (UTC), whatever address it comes from; a file
  // that is refused (type, size) does not count
  const allow = () => c.rate(env, { scope: 'logo-day', key: id, limit: intVar(env, 'LOGO_UPLOADS_PER_DAY', 20), windowSec: 86400, nowMs: now.getTime() });
  const r = remove ? await removeOwnLogo(ctx, id) : await setOwnLogo({ ...ctx, allow }, id, g.body.form ? g.body.form.get('logo') : null);
  if (!r.ok) return no(r.code, r.status);
  return remove ? done(c, 'logo_removed', { removed: r.removed }) : done(c, 'logo', { logo_url: r.url });
}

async function currentCv(env, aid, version = null) {
  const row = version
    ? await env.DB.prepare("SELECT store_key, ext, content_type, sha256 FROM account_cvs WHERE account_id = ?1 AND version = ?2 AND status IN ('current','previous')").bind(aid, version).first()
    : await env.DB.prepare("SELECT store_key, ext, content_type, sha256 FROM account_cvs WHERE account_id = ?1 AND status = 'current'").bind(aid).first();
  if (!row) return null;
  const store = cvStore(env);
  const bytes = store ? await store.get(row.store_key) : null;
  return bytes ? { ...row, bytes } : null;
}

/** One-click apply with no stored CV: the upload, never a dead end (JSON: cv_missing + where to upload). */
function cvMissing(c, awaiting) {
  const upload = `/${c.site}/account/#cv`;
  if (wantsJson(c.request)) return json({ error: 'cv_missing', cv_awaiting: awaiting, upload_url: upload }, 409);
  const text = awaiting ? CV_AWAITING_TEXT : 'To apply in one click, upload your CV first. You can then apply with it.';
  return htmlPage(c.env, c.site, c.url, c.now, 'Upload your CV', `<h1>Upload your CV</h1><p class="lede" role="alert">${esc(text)}</p>`
    + `<p><a class="btn btn--lime" href="${esc(upload)}">Upload your CV</a></p>`, 409);
}

async function cvDownload(c) {
  const sess = await currentSession(c.request, c.env, c.now);
  if (!sess) return fail(c, 'unauthenticated', 401);
  const v = c.url.searchParams.get('v');
  if (v !== null && !/^\d{1,6}$/.test(v)) return fail(c, 'not_found', 404, 'No CV stored.');
  const cv = await currentCv(c.env, sess.account.id, v === null ? null : Number(v));
  if (!cv) return fail(c, 'not_found', 404, 'No CV stored.');
  return new Response(cv.bytes, { status: 200, headers: { 'Content-Type': cv.content_type, 'Content-Disposition': `attachment; filename="cv.${cv.ext}"`, 'Cache-Control': 'no-store', ...SECURITY_HEADERS } });
}

// ---------- one-click apply ----------

async function applyStored(c) {
  const g = await guard(c);
  if (!g.ok) return g.res;
  const { env, site, now, request, rate } = c;
  const a = g.sess.account;
  // Live-intended but mail cannot send (no key yet): refuse before anything is stored or rate-counted (apply.js).
  if (mailNotReady(env)) return wantsJson(request) ? mailNotReadyResponse() : fail(c, 'mail_not_ready', 503, MAIL_NOT_READY_MESSAGE);
  if (str(g.body.get('consent'), 10) !== 'yes') return fail(c, 'consent_required', 400);
  const id = jobIdOf(g.body.get('job_id'), site);
  if (!id) return fail(c, 'invalid_id', 400);
  const nowMs = now.getTime();
  const limit = intVar(env, 'RATE_APPLY_PER_10MIN', 5);
  // per signed-in account (the holder is known; an IP limit would also count the anonymous form's applies)
  if (!(await rate(env, { scope: 'apply-account', key: await sha256Hex(a.id), limit, windowSec: 600, nowMs, binding: env.APPLY_LIMITER }))) return fail(c, 'rate_limited', 429);
  const job = await env.DB.prepare(SQL_APPLY_JOB)
    .bind(id, site, todayUtc(now)).first();
  if (!job) return fail(c, 'job_not_found', 404, 'That job is closed or was not found.');
  if (isLinkMode(job)) return wantsJson(request) ? json({ error: 'apply_externally', apply_url: job.apply_url }, 409) : fail(c, 'apply_externally', 409, 'This employer takes applications on their own site.');
  const name = [a.first_name, a.last_name].filter(Boolean).join(' ');
  const v = validateApplication({ name, email: a.email_norm, phone: a.phone || '', cover_note: str(g.body.get('cover_note'), 5000), consent: 'yes' });
  if (!v.ok) return wantsJson(request) ? json({ error: 'profile_incomplete', fields: v.errors }, 400) : fail(c, 'profile_incomplete', 400, 'Add your name (and a valid phone, if any) to your profile first.');
  const dkey = await dedupeKey(site, job.id, v.value.email);
  if (await env.DB.prepare('SELECT id FROM applications WHERE dedupe_key = ?1').bind(dkey).first()) return done(c, 'already_applied', { status: 'already_received' });
  const cvRow = await currentCv(env, a.id);
  if (!cvRow) return cvMissing(c, await cvAwaiting(env.DB, a.id));
  const route = routeApplication(env, site, job);
  if (!route.to || !isValidEmail(route.to)) return fail(c, 'routing_not_configured', 503);
  const appId = `${site}:apply:${crypto.randomUUID()}`;
  const t = nowIso(now);
  // CV_STORAGE="r2": the application keeps its own copy of the CV (the account's versions are pruned/deletable), so the
  // employer's applicants page lists it exactly as for the anonymous form (4 Dec P0, old-site parity).
  const appCvKey = cvStorage(env) === 'r2' ? cvKey(site, now, crypto.randomUUID(), cvRow.ext) : null;
  if (appCvKey) await env.CVS.put(appCvKey, cvRow.bytes, { httpMetadata: { contentType: cvRow.content_type } });
  const res = await env.DB.prepare(SQL_APP_INSERT).bind(appId, site, 'apply', null, job.id, null, v.value.name, v.value.email, v.value.phone, v.value.cover_note,
    appCvKey, route.to, 'pending', dkey, t, t).run();
  if (!res.meta || res.meta.changes === 0) {
    if (appCvKey) await env.CVS.delete(appCvKey);
    return done(c, 'already_applied', { status: 'already_received' });
  }
  await linkApplication(env, appId, a, v.value.email, now);
  const audits = [env.DB.prepare(SQL_AUDIT).bind(t, 'account', 'application.create', 'application', appId, appId, JSON.stringify({ fields: ['job_id', 'cv'], via: 'account_one_click', cv_version: 'current' }))];
  // Same route_fallback row as POST /api/apply, in the same batch (no extra round trip).
  if (route.fallback) audits.push(env.DB.prepare(SQL_AUDIT).bind(t, 'account', 'application.route_fallback', 'application', appId, appId, JSON.stringify({ reason: route.fallback, via: route.via, routing: env.APPLY_ROUTING || 'inbox' })));
  await env.DB.batch(audits);
  const cv = { ext: cvRow.ext, type: cvRow.content_type, bytes: cvRow.bytes, size: cvRow.bytes.length, key: appCvKey };
  const status = await deliverApplication(env, c.mailer, appId, job, cv, now);
  if (status === 'failed') {
    await env.DB.prepare('DELETE FROM applications WHERE id = ?1').bind(appId).run();
    if (appCvKey) await env.CVS.delete(appCvKey);
    return fail(c, 'delivery_failed', 502, 'The application could not be sent. Please try again.');
  }
  await afterAnswer(c.waitUntil, () => confirmApplication(env, c.mailer, appId, status, now));
  return done(c, 'applied', { status: 'received', delivery: status, application_id: appId }, wantsJson(request) ? 201 : 200);
}

// ---------- delete my account ----------

// opts (staff erasure, accounts/erase.js): extra = statements appended to the same atomic batch; auditStmt replaces the
// default account.delete row (one audit row per erasure).
export async function deleteAccount(env, account, now, actor = 'account', opts = {}) {
  const db = env.DB;
  const aid = account.id;
  if (!(await deleteAllCvs(env, aid, now))) return false;
  const t = nowIso(now);
  const email = account.email_norm;
  const stmts = [
    db.prepare('DELETE FROM account_saved_jobs WHERE account_id = ?1').bind(aid),
    db.prepare('DELETE FROM account_profile_fields WHERE account_id = ?1').bind(aid),
    db.prepare('DELETE FROM account_sessions WHERE account_id = ?1').bind(aid),
    // links of on-site applications (G76): a leftover link would make a later account with this address an ambiguous match
    db.prepare("DELETE FROM application_accounts WHERE account_id = ?1 AND application_id IN (SELECT id FROM applications WHERE source = 'apply')").bind(aid),
    db.prepare('DELETE FROM account_login_tokens WHERE account_id = ?1').bind(aid),
    db.prepare('DELETE FROM account_passwords WHERE account_id = ?1').bind(aid),
    db.prepare('DELETE FROM account_login_names WHERE account_id = ?1').bind(aid),
    db.prepare('DELETE FROM account_cv_sites WHERE account_id = ?1').bind(aid),
    db.prepare('DELETE FROM account_cv_blobs WHERE store_key IN (SELECT store_key FROM account_cvs WHERE account_id = ?1)').bind(aid),
    db.prepare('UPDATE account_sources SET source_email_hash = NULL, cv_filename = NULL WHERE account_id = ?1').bind(aid),
    db.prepare(`UPDATE accounts SET email_norm = NULL, first_name = NULL, last_name = NULL, phone = NULL, location = NULL, headline = NULL,
      sectors_json = '[]', status = 'deleted', recovery_reason = NULL, deleted_at = ?2, updated_at = ?2 WHERE id = ?1`).bind(aid, t),
    opts.auditStmt || audit(env, now, actor, 'account.delete', aid, `delete:${aid}`, {}),
    ...(opts.extra || []),
  ];
  if (email) {
    stmts.push(
      db.prepare('DELETE FROM alert_meta WHERE sub_id IN (SELECT id FROM alert_subscriptions WHERE email_norm = ?1)').bind(email),
      db.prepare('DELETE FROM alert_subscriptions WHERE email_norm = ?1').bind(email),
      db.prepare("UPDATE employer_accounts SET status = 'disabled', updated_at = ?2 WHERE email_norm = ?1").bind(email, t),
      db.prepare('UPDATE applications SET candidate_id = NULL WHERE candidate_id IN (SELECT id FROM candidates WHERE email_norm = ?1)').bind(email),
      db.prepare('DELETE FROM candidates WHERE email_norm = ?1').bind(email),
    );
  }
  await db.batch(stmts);
  // A re-import must not quietly re-subscribe: the suppression mark (hash only) stops any later alert mail.
  if (email) for (const s of ['ie', 'uk']) await suppress(db, s, email, 'alerts_unsubscribed', now);
  return true;
}

async function deleteMine(c) {
  const g = await guard(c);
  if (!g.ok) return g.res;
  if (str(g.body.get('confirm'), 10) !== 'delete') return fail(c, 'confirm_required', 400, 'Tick the box to confirm.');
  if (!(await deleteAccount(c.env, g.sess.account, c.now))) return fail(c, 'cv_storage_unavailable', 503);
  return done(c, 'deleted', {}, 200, { 'Set-Cookie': sessionCookie('', 0) });
}

// ---------- router ----------

export async function accountRoute({ request, env, site, url, now, rate, mailer, waitUntil = null }) {
  if (!accountsEnabled(env)) return err('not_found', 404);
  const m = PATH.exec(url.pathname);
  if (!m || m[1] !== site) return err('not_found', 404);
  const sub = m[2] || '';
  const c = { request, env, site, url, now, rate, mailer, waitUntil };
  const method = request.method;
  if (method === 'GET' || method === 'HEAD') {
    if (sub === '') return new Response(null, { status: 301, headers: { Location: `/${site}/account/`, 'Cache-Control': 'no-store' } });
    if (sub === '/' || sub === '/index.html') return home(c);
    if (sub === '/verify') return verifyPage(c);
    if (sub === '/register' || sub === '/register/' || sub === '/register/index.html') return registerPage(c, 'candidate');
    if (sub === '/register-company' || sub === '/register-company/' || sub === '/register-company/index.html') return registerPage(c, 'company');
    if (sub === '/register/verify') return registerVerifyPage(c);
    if (sub === '/cv') return cvDownload(c);
    if (sub === '/applications') return candidateApplications(c);
    return err('not_found', 404);
  }
  if (method !== 'POST') return err('method_not_allowed', 405);
  if (!sameOrigin(request)) return fail(c, 'csrf', 403, 'This form must be sent from the GreenJobs site.');
  switch (sub) {
    case '/sign-in': return signIn(c);
    case '/verify': return verify(c);
    case '/password': return passwordSignIn(c);
    case '/register': return registerCandidate(c);
    case '/register-company': return registerCompany(c);
    case '/register/verify': return registerVerify(c);
    case '/sign-out': return signOut(c);
    case '/profile': return profile(c);
    case '/saved-jobs': return savedJobs(c);
    case '/alerts': return alerts(c);
    case '/cv': return cvUpload(c);
    case '/cv/delete': return cvDelete(c);
    case '/logo': return logoPost(c, false);
    case '/logo/remove': return logoPost(c, true);
    case '/apply': return applyStored(c);
    case '/delete': return deleteMine(c);
    default: return err('not_found', 404);
  }
}

export { emailHash };
