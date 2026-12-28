// Self-registration (migration 0014, operator 3 Dec 2026: the old Strategies sites let new candidates and new
// companies register; the new boards must too). Board host, under /{site}/account/ (accounts/routes.js dispatches):
//   GET  /{site}/account/register            "Create an account" (candidate): name, email, newsletter consent (one
//                                            purpose, OFF by default), privacy notice acknowledgement
//   GET  /{site}/account/register-company    "Register your company": company, contact name, email, phone, website,
//                                            board (ie | uk | both), privacy notice acknowledgement
//   POST /{site}/account/register            one answer whatever the address (no enumeration). Always ONE mail:
//   POST /{site}/account/register-company      new address -> "finish creating your account" / "confirm your company
//                                            registration" link; candidate with an active account -> "you already have
//                                            an account" + a normal sign-in link; account needing staff help -> where
//                                            to write. Throttled (3 links per address per hour, 6 a day, shared with
//                                            sign-in): nothing is mailed and the answer says which cap (the same for
//                                            every address). Global: ACCOUNT_MAIL_DAILY_CAP (mail.js) + per-IP day cap.
//                                            Both carry a bot check (formguard.js): a caught bot gets the same
//                                            answer and nothing is stored or mailed.
//   GET  /{site}/account/register/verify?t=  a button page (a mail scanner's GET never spends the link)
//   POST /{site}/account/register/verify     {t}: signature, expiry, then ONE D1 batch: single-use claim (UPDATE ...
//                                            WHERE used_at IS NULL, payload cleared) + every write below, so a failed
//                                            write never spends the link;
//                                            candidate -> account (active, origin 'signup') + account_registrations
//                                            (site of origin, consent + timestamp) + session; consent ticked -> an
//                                            active newsletter subscription (the address is proven by the link) unless
//                                            suppressed. Employer -> account + one employer row per board (source
//                                            'console', '{site}:gj:{uuid}') + employer_entitlements (pending = 1,
//                                            job_credits = 0) + employer_accounts + employer_registrations 'pending';
//                                            audit-logged; session. Pending or rejected companies cannot post
//                                            (routes/employer.js authenticateEmployer: pending -> 403 pending_approval;
//                                            rejected -> employer_accounts 'disabled' -> 403).
//                                            ONE company per address and board (B13, SQL_OWN_COMPANY): a second link
//                                            from the same address creates nothing and says so (the link proved the
//                                            address, so this tells nobody else anything; the POST above stays neutral).
//                                            Same company name from ANOTHER address: a separate pending company, never
//                                            attached to the first, marked "possible duplicate" for staff.
// Staff (index.js admin(): Cloudflare Access, same-origin Origin, JSON, Idempotency-Key; people only, never a service
// token):
//   GET  /api/admin/registrations[?status=pending|approved|rejected]   this site's company registrations
//   POST /api/admin/registrations/:employer_id/approve {job_credits?}   pending = 0 (+ job credits, default 0: staff
//        assign credits; a ledger 'adjust' row when > 0), "approved" mail; audit
//   POST /api/admin/registrations/:employer_id/reject                   login disabled, "not approved" mail; audit
//   Both only from 'pending' (a second decision answers 409 already_decided and changes nothing).
// Tokens: signLink(ACCOUNT_SIGNING_KEY, ['rg', nonce, exp]); only sha256(token) is stored (account_signups); the
// typed details (payload_json) are cleared when the link is used, and on expiry by the next registration.

import { headerSafe } from '../mail.js';
import { afterAnswer, welcomeCandidate } from '../candidate_mail.js';
import {
  accountHelpEmail, accountKey, accountOrigin, mailFromFor, companyApprovedEmail, companyRejectedEmail, createSession, emailHash, existingAccountEmail,
  issueToken, randomToken, recipientCapped, registerEmail, SIGNIN_HELP, staffAddress, TOKEN_TTL_MIN,
} from './core.js';
import { signLink, verifyLink, isSuppressed } from '../listmail/core.js';
import { clientIp, err, intVar, json, nowIso, sha256Hex, uuidFromSeed } from '../util.js';
import { cleanText, isValidEmail, normEmail, validHttpsUrl } from '../validate.js';
import { esc } from '../render/lib.js';
import { nameNorm, readJson, SQL_AUDIT } from '../routes/admin.js';
import { done, fail, htmlPage, readBody, str, wantsJson } from './routes.js';
import { TICKET_RE } from './admin.js';
import { checkForm, EXPIRED_NOTE, formToken, guardFields } from './formguard.js';

const SITES = new Set(['ie', 'uk', 'both']);
const PHONE_RE = /^[+()0-9 .\-/]{5,40}$/;
const NAME_BAD = /[\u0000-\u001f\u007f<>]/;
const EMP_ID_RE = /^(ie|uk):gj:[0-9a-f-]{36}$/;
export const NEW_EMPLOYER_JOB_CREDITS = 0; // no system default exists for a new employer: staff assign credits

const boardOriginFor = (env, site, url) => accountOrigin(env, site, url);
const linkFor = (c, path, token) => `${accountOrigin(c.env, c.site, c.url)}/${c.site}/account/${path}?t=${encodeURIComponent(token)}`;

/** One "finish registering" link, under the shared per-address cap. {token, throttled}. */
async function issueSignup(env, { email, kind, site, payload, now }) {
  const eh = await emailHash(email);
  const throttled = await recipientCapped(env, eh, now);
  const exp = new Date(now.getTime() + TOKEN_TTL_MIN * 60 * 1000);
  const token = await signLink(accountKey(env), ['rg', randomToken(18), Math.floor(exp.getTime() / 1000)]);
  if (!throttled) {
    const t = nowIso(now);
    await env.DB.batch([
      env.DB.prepare(`INSERT INTO account_signups (token_hash, email_hash, kind, site, payload_json, expires_at, created_at)
        VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)`).bind(await sha256Hex(token), eh, kind, site, JSON.stringify(payload), nowIso(exp), t),
      // data minimisation: what an unused, expired link's requester typed is not kept
      env.DB.prepare("UPDATE account_signups SET payload_json = '{}' WHERE used_at IS NULL AND expires_at < ?1 AND payload_json <> '{}'").bind(t),
    ]);
  }
  return { token, throttled };
}

/**
 * Mail outcome -> the one on-screen answer. 'sent' / 'dry_run' / a known-bounced address ('suppressed') -> msgKey,
 * whose copy never claims a send ("if we can deliver to that address, an email is on its way"): true for every case
 * and it does not reveal suppression. throttled 'hour' | 'day' -> 'throttled' | 'throttled_day'. A spent daily budget
 * (ACCOUNT_MAIL_DAILY_CAP or MAIL_DAILY_CAP) -> "no more emails today" with the staff address; any other failure ->
 * an honest "could not send". Never "we have emailed you" when nothing went.
 */
export function mailAnswer(c, { throttled, status, reason }, msgKey) {
  if (throttled) return done(c, throttled === 'day' ? 'throttled_day' : 'throttled', {}, 200);
  if (status === 'failed' && (reason === 'account_budget' || reason === 'daily_cap')) {
    console.error('accounts: mail budget reached', reason);
    return fail(c, 'mail_budget', 503, `We cannot send any more emails today. Please try again tomorrow, or email ${staffAddress(c.site)} and staff will help.`);
  }
  if (status === 'failed' && reason !== 'suppressed') {
    console.error('accounts: mail failed', reason);
    return fail(c, 'mail_failed', 503, 'We could not send the email just now. Please try again in a few minutes.');
  }
  return done(c, msgKey, {}, 200);
}

/**
 * Per-IP DAILY cap on requests that mail a typed address (sign-in, both registration forms), on top of the 10-minute
 * per-IP window: ACCOUNT_MAIL_PER_IP_DAY (default 30). Needs the client IP (CF-Connecting-IP); without one there is
 * nothing to key on and the global ACCOUNT_MAIL_DAILY_CAP still applies. Returns a Response when refused, else null.
 */
export async function ipDayLimit(c) {
  const ip = clientIp(c.request);
  if (!ip || ip === 'unknown') return null;
  const ok = await c.rate(c.env, { scope: 'acct-mail-ip-day', key: await sha256Hex(ip), limit: intVar(c.env, 'ACCOUNT_MAIL_PER_IP_DAY', 30), windowSec: 86400, nowMs: c.now.getTime() });
  return ok ? null : fail(c, 'rate_limited', 429, `Too many requests from your connection today. Please try again tomorrow, or email ${staffAddress(c.site)} and staff will help.`);
}

// ---------- forms ----------

const privacyField = (site, id, on = false) => `<label class="check" for="${id}"><input type="checkbox" id="${id}" name="privacy" value="yes" required${on ? ' checked' : ''}> I have read the <a href="/${site}/privacy/index.html">privacy notice</a></label>`;

// One purpose only (gate MAJOR 4): the box subscribes to the newsletter and nothing else. Job alerts are created per
// search on the board, never from this box.
export const CONSENT_LABEL = 'Email me the GreenJobs newsletter (optional; you can unsubscribe at any time)';

// typed: the form shown again after its token expired, with what the person typed (null = a new form)
const val = (typed, k) => (typed && typed[k] ? ` value="${esc(typed[k])}"` : '');
const expiredNote = (typed) => (typed ? `<p class="note" role="alert">${esc(EXPIRED_NOTE)}</p>\n` : '');

export async function candidateFormHtml(c, typed = null) {
  const { site } = c;
  return `<form method="post" action="/${site}/account/register" class="account__form">
<div class="field"><label for="rg-name">Your name</label><input class="in" id="rg-name" name="name" type="text" required maxlength="120" autocomplete="name"${val(typed, 'name')}></div>
<div class="field"><label for="rg-email">Email address</label><input class="in" id="rg-email" name="email" type="email" required maxlength="254" autocomplete="email"${val(typed, 'email')}></div>
<label class="check" for="rg-consent"><input type="checkbox" id="rg-consent" name="consent" value="yes"${typed && typed.consent ? ' checked' : ''}> ${CONSENT_LABEL}</label>
${privacyField(site, 'rg-privacy', !!typed)}
${await guardFields(c, 'register', !!typed)}
<button class="btn btn--lime" type="submit">Create my account</button>
</form>`;
}

async function candidatePage(c, typed = null, status = 200) {
  return htmlPage(c.env, c.site, c.url, c.now, 'Create an account', `<h1>Create an account</h1>
${expiredNote(typed)}<p class="lede">Save jobs, set up job alerts, store your CV and apply in one click. We email you a link to finish creating your account.</p>
${await candidateFormHtml(c, typed)}
<p class="note">Already have an account? <a href="/${c.site}/account/">Sign in</a>. Hiring? <a href="/${c.site}/account/register-company">Register your company</a>.</p>
<h2>Used GreenJobs before?</h2>
<p>If you registered on the old GreenJobs site, you probably already have an account under the email address you used there: <a href="/${c.site}/account/">sign in</a> with that address instead of creating a new account. No longer use that address? Email <a href="mailto:${esc(SIGNIN_HELP[c.site] || SIGNIN_HELP.ie)}">${esc(SIGNIN_HELP[c.site] || SIGNIN_HELP.ie)}</a> from the address you use now, with your name, and staff will move your account to it.</p>`, status);
}

async function companyPage(c, typed = null, status = 200) {
  const s = c.site;
  const board = (v, label) => `<option value="${v}"${v === ((typed && typed.sites) || s) ? ' selected' : ''}>${label}</option>`;
  return htmlPage(c.env, c.site, c.url, c.now, 'Register your company', `<h1>Register your company</h1>
${expiredNote(typed)}<p class="lede">Post and manage your own jobs on GreenJobs. We email you a link to confirm your address; GreenJobs staff then review every new company and email you when yours is approved.</p>
<p class="note">You can post on the board or boards you choose below. A new company starts with 0 job credits: GreenJobs adds credits with your advertising package (rates from the team).</p>
<form method="post" action="/${s}/account/register-company" class="account__form">
<div class="field"><label for="rc-company">Company name</label><input class="in" id="rc-company" name="company_name" type="text" required maxlength="200" autocomplete="organization"${val(typed, 'company_name')}></div>
<div class="field"><label for="rc-contact">Contact name</label><input class="in" id="rc-contact" name="contact_name" type="text" required maxlength="120" autocomplete="name"${val(typed, 'contact_name')}></div>
<div class="field"><label for="rc-email">Work email address</label><input class="in" id="rc-email" name="email" type="email" required maxlength="254" autocomplete="email"${val(typed, 'email')}></div>
<div class="field"><label for="rc-phone">Phone</label><input class="in" id="rc-phone" name="phone" type="tel" required maxlength="40" autocomplete="tel"${val(typed, 'phone')}></div>
<div class="field"><label for="rc-web">Website (optional)</label><input class="in" id="rc-web" name="website" type="text" maxlength="200" autocomplete="url" placeholder="https://"${val(typed, 'website')}></div>
<div class="field"><label for="rc-sites">Advertise on</label><select class="in" id="rc-sites" name="sites">${board(s, s === 'uk' ? 'greenjobs.co.uk' : 'greenjobs.ie')}${board(s === 'uk' ? 'ie' : 'uk', s === 'uk' ? 'greenjobs.ie' : 'greenjobs.co.uk')}${board('both', 'Both boards')}</select></div>
${privacyField(s, 'rc-privacy', !!typed)}
${await guardFields(c, 'company', !!typed)}
<button class="btn btn--lime" type="submit">Register my company</button>
</form>
<p class="note">Already registered? <a href="/${s}/account/">Sign in</a>. Rather talk to us? Email <a href="mailto:${esc(s === 'uk' ? 'info@greenjobs.co.uk' : 'info@greenjobs.ie')}">${esc(s === 'uk' ? 'info@greenjobs.co.uk' : 'info@greenjobs.ie')}</a>.</p>`, status);
}

export function registerPage(c, which) {
  return which === 'company' ? companyPage(c) : candidatePage(c);
}

// ---------- requests ----------

function badInput(c, fields, text) {
  if (wantsJson(c.request)) return json({ error: 'invalid_input', fields }, 400);
  return fail(c, 'invalid_input', 400, text);
}

async function gate(c) {
  const { env, request, now, rate } = c;
  if (!accountKey(env)) return { res: fail(c, 'auth_unavailable', 503, 'Registration is not available right now. Please try again later.') };
  const ipKey = await sha256Hex(clientIp(request));
  if (!(await rate(env, { scope: 'register-ip', key: ipKey, limit: intVar(env, 'RATE_REGISTER_PER_10MIN', 5), windowSec: 600, nowMs: now.getTime() }))) {
    return { res: fail(c, 'rate_limited', 429, 'Too many requests. Please wait ten minutes and try again.') };
  }
  const day = await ipDayLimit(c);
  if (day) return { res: day };
  const b = await readBody(request);
  if (!b.ok) return { res: fail(c, 'invalid_form', b.status) };
  return { b };
}

/** An old page (formguard.js 'expired'): the form again with what was typed and a token that works at once. */
export async function formExpired(c, form, page) {
  if (wantsJson(c.request)) return json({ error: 'form_expired', form_token: await formToken(c, form, true) }, 400);
  return page();
}

/** An optional website as typed ("example.ie", "http://..."): {ok, value} with value an https URL or null when blank. */
function websiteOf(w) {
  if (!w) return { ok: true, value: null };
  const u = validHttpsUrl(/^https?:\/\//i.test(w) ? w.replace(/^http:/i, 'https:') : `https://${w}`);
  return u.ok && u.value.length <= 200 ? { ok: true, value: u.value } : { ok: false, value: null };
}

function personName(raw) {
  const v = cleanText(typeof raw === 'string' ? raw : '', { min: 1, max: 120, header: true });
  if (!v.ok || NAME_BAD.test(v.value)) return null;
  const [first, ...rest] = v.value.split(' ');
  const last = rest.join(' ');
  if (first.length > 60 || last.length > 60) return null;
  return { full: v.value, first, last: last || null };
}

/** The one mail for a registration request, by the address's state. */
// Every mail here is on the 'account' budget line (mail.js ACCOUNT_MAIL_DAILY_CAP): the address may not be the requester's.
async function sendFor(c, { email, kind, payload }) {
  const { env, site, now } = c;
  const acct = await env.DB.prepare('SELECT id, status FROM accounts WHERE email_norm = ?1').bind(email).first();
  if (acct && acct.status !== 'active') {
    const t = await issueToken(env, { email, accountId: null, site, now }); // the same work and cap; never usable
    if (t.throttled) return { throttled: t.throttled };
    return c.mailer.deliver(env, env.DB, accountHelpEmail(env, { to: email, site, help: SIGNIN_HELP[site] }), { idempotencyKey: `acct-help:${await sha256Hex(t.token)}`, now, kind: 'account' });
  }
  if (acct && kind === 'candidate') {
    const t = await issueToken(env, { email, accountId: acct.id, site, now });
    if (t.throttled) return { throttled: t.throttled };
    const msg = existingAccountEmail(env, { to: email, site, link: linkFor(c, 'verify', t.token), consent: payload.consent === true, origin: accountOrigin(env, site, c.url) });
    return c.mailer.deliver(env, env.DB, msg, { idempotencyKey: `acct-reg-existing:${await sha256Hex(t.token)}`, now, kind: 'account' });
  }
  // a new address (or, for a company, an existing account adding a company: the link proves the address first)
  const t = await issueSignup(env, { email, kind, site, payload, now });
  if (t.throttled) return { throttled: t.throttled };
  const msg = registerEmail(env, { to: email, site, kind, link: linkFor(c, 'register/verify', t.token) });
  return c.mailer.deliver(env, env.DB, msg, { idempotencyKey: `acct-register:${await sha256Hex(t.token)}`, now, kind: 'account' });
}

export async function registerCandidate(c) {
  const g = await gate(c);
  if (g.res) return g.res;
  const b = g.b;
  const bad = [];
  const raw = str(b.get('email'), 300);
  if (!isValidEmail(raw)) bad.push('email');
  const name = personName(b.get('name'));
  if (!name) bad.push('name');
  const consent = str(b.get('consent'), 10);
  if (consent !== '' && consent !== 'yes') bad.push('consent');
  if (str(b.get('privacy'), 10) !== 'yes') bad.push('privacy');
  if (bad.length) return badInput(c, bad, 'Please give your name and a valid email address, and tick the box to say you have read the privacy notice.');
  const bot = await checkForm(c, b, 'register');
  if (bot === 'expired') return formExpired(c, 'register', () => candidatePage(c, { name: name.full, email: raw, consent: consent === 'yes' }, 400));
  if (bot) return done(c, 'register_sent', {}, 200);
  const email = normEmail(raw);
  const r = await sendFor(c, { email, kind: 'candidate', payload: { email, first: name.first, last: name.last, consent: consent === 'yes' } });
  return mailAnswer(c, r, 'register_sent');
}

export async function registerCompany(c) {
  const g = await gate(c);
  if (g.res) return g.res;
  const b = g.b;
  const bad = [];
  const raw = str(b.get('email'), 300);
  if (!isValidEmail(raw)) bad.push('email');
  const company = cleanText(typeof b.get('company_name') === 'string' ? b.get('company_name') : '', { min: 2, max: 200, header: true });
  if (!company.ok || NAME_BAD.test(company.value)) bad.push('company_name');
  const contact = personName(b.get('contact_name'));
  if (!contact) bad.push('contact_name');
  const phone = cleanText(typeof b.get('phone') === 'string' ? b.get('phone') : '', { min: 5, max: 40, header: true });
  if (!phone.ok || !PHONE_RE.test(phone.value)) bad.push('phone');
  const web = websiteOf(str(b.get('website'), 250));
  if (!web.ok) bad.push('website');
  const website = web.value;
  const sites = str(b.get('sites'), 10) || c.site;
  if (!SITES.has(sites)) bad.push('sites');
  if (str(b.get('privacy'), 10) !== 'yes') bad.push('privacy');
  if (bad.length) return badInput(c, bad, 'Some details were missing or not valid. Please go back, check the form and tick the privacy notice box.');
  const bot = await checkForm(c, b, 'company');
  if (bot === 'expired') {
    return formExpired(c, 'company', () => companyPage(c, { company_name: company.value, contact_name: contact.full, email: raw, phone: phone.value, website: website || '', sites }, 400));
  }
  if (bot) return done(c, 'company_sent', {}, 200);
  const email = normEmail(raw);
  const payload = { email, company: company.value, contact: contact.full, first: contact.first, last: contact.last, phone: phone.value, website, sites };
  const r = await sendFor(c, { email, kind: 'employer', payload });
  return mailAnswer(c, r, 'company_sent');
}

export function registerVerifyPage(c) {
  const tok = str(c.url.searchParams.get('t') || '', 600);
  return htmlPage(c.env, c.site, c.url, c.now, 'Confirm your email address', `<h1>Confirm your email address</h1><p class="lede">Press the button to finish registering.</p>
<form method="post" action="/${c.site}/account/register/verify"><input type="hidden" name="t" value="${esc(tok)}"><button class="btn btn--lime" type="submit">Finish registering</button></form>`);
}

const LINK_INVALID = 'That link is not valid, has expired or was already used. You can register again, or sign in if you already finished.';

const LINK_USED_COMPANY = 'This link was already used, so your company registration has reached GreenJobs. You do not need to register again. Sign in to see it.';

function linkInvalid(c, reason, kind) {
  if (wantsJson(c.request)) return json({ error: 'link_invalid', reason }, 400);
  if (reason === 'used' && kind === 'employer') { // a double press: never send the person round to register a second time (B13)
    return htmlPage(c.env, c.site, c.url, c.now, 'Link already used', `<h1>Link already used</h1><p class="lede" role="alert">${esc(LINK_USED_COMPANY)}</p>
<p><a class="btn" href="/${c.site}/account/">Sign in</a></p>`, 400);
  }
  return htmlPage(c.env, c.site, c.url, c.now, 'Link not valid', `<h1>Link not valid</h1><p class="lede" role="alert">${esc(LINK_INVALID)}</p>
<p><a class="btn" href="/${c.site}/account/">Sign in</a> <a class="btn" href="/${c.site}/account/register">Create an account</a> <a class="btn" href="/${c.site}/account/register-company">Register your company</a></p>`, 400);
}

/**
 * Check a registration link (signature, expiry, unused) WITHOUT spending it: {ok, kind, site, payload, tokenHash, claim}
 * or {ok:false, reason}. `claim` is the single-use UPDATE; the caller runs it FIRST in the same D1 batch as the writes
 * (gate MINOR 6: a failed write rolls the claim back, so the link still works), and a claim that changed 0 rows
 * means another request used the link first.
 */
async function checkSignup(env, token, now) {
  const parts = await verifyLink(accountKey(env), token);
  if (!parts || parts[0] !== 'rg' || parts.length !== 3) return { ok: false, reason: 'invalid' };
  if (Number(parts[2]) * 1000 < now.getTime()) return { ok: false, reason: 'expired' };
  const th = await sha256Hex(token);
  const row = await env.DB.prepare('SELECT kind, site, payload_json, expires_at, used_at FROM account_signups WHERE token_hash = ?1').bind(th).first();
  if (!row) return { ok: false, reason: 'invalid' };
  if (row.used_at) return { ok: false, reason: 'used', kind: row.kind };
  if (row.expires_at < nowIso(now)) return { ok: false, reason: 'expired' };
  let p = {};
  try { p = JSON.parse(row.payload_json); } catch { p = {}; }
  if (!p || !isValidEmail(p.email || '')) return { ok: false, reason: 'invalid' };
  const claim = env.DB.prepare("UPDATE account_signups SET used_at = ?2, payload_json = '{}' WHERE token_hash = ?1 AND used_at IS NULL").bind(th, nowIso(now));
  return { ok: true, kind: row.kind, site: row.site, payload: p, tokenHash: th, claim };
}

/** Same id seed as accounts_import.py acct_id("email|<email>") and admin.js addColleague (a re-import converges). */
const acctIdFor = async (email) => `acct:${(await sha256Hex(`email|${email}`)).slice(0, 24)}`;

/**
 * The account for a verified address: the existing active one, or a new one (a deleted account's row with the same id
 * is re-used, empty). {ok, id, created, stmts} (stmts: the writes, run in the caller's batch) or {ok:false} (the
 * address's account needs staff help).
 */
async function accountFor(env, p, kind, site, now, consent) {
  const db = env.DB;
  const existing = await db.prepare('SELECT id, status FROM accounts WHERE email_norm = ?1').bind(p.email).first();
  if (existing) return existing.status === 'active' ? { ok: true, id: existing.id, created: false, stmts: [] } : { ok: false };
  const id = await acctIdFor(p.email);
  const clash = await db.prepare('SELECT status, email_norm FROM accounts WHERE id = ?1').bind(id).first();
  // Created between the two reads by the same person's other press: that is their account, not a case for staff (B13).
  if (clash && clash.status === 'active' && clash.email_norm === p.email) return { ok: true, id, created: false, stmts: [] };
  if (clash && clash.status !== 'deleted') return { ok: false };
  const t = nowIso(now);
  const stmts = [
    db.prepare(`INSERT INTO accounts (id, email_norm, status, first_name, last_name, origin, created_at, updated_at)
      VALUES (?1, ?2, 'active', ?3, ?4, 'signup', ?5, ?5)
      ON CONFLICT (id) DO UPDATE SET email_norm = excluded.email_norm, status = 'active', first_name = excluded.first_name,
        last_name = excluded.last_name, sectors_json = '[]', recovery_reason = NULL, deleted_at = NULL, updated_at = excluded.updated_at
      WHERE accounts.status = 'deleted'`).bind(id, p.email, p.first || null, p.last || null, t),
    db.prepare(`INSERT INTO account_registrations (account_id, site, kind, marketing_consent, consent_at, privacy_ack_at, created_at, updated_at)
      VALUES (?1, ?2, ?3, ?4, ?5, ?5, ?5, ?5)
      ON CONFLICT (account_id) DO UPDATE SET site = excluded.site, kind = excluded.kind, marketing_consent = excluded.marketing_consent,
        consent_at = excluded.consent_at, privacy_ack_at = excluded.privacy_ack_at, updated_at = excluded.updated_at`).bind(id, site, kind, consent ? 1 : 0, t),
  ];
  return { ok: true, id, created: true, stmts };
}

/**
 * The company an address (?1) can already use on a board (?2) at a time (?3): its login is active and staff have not
 * switched the company off. Pending counts. A rejected, switched-off or lapsed one does not: that person may register
 * again, and staff see the new one marked as a possible duplicate.
 */
const SQL_OWN_COMPANY = `SELECT ea.employer_id FROM employer_accounts ea JOIN employers own ON own.id = ea.employer_id
  WHERE ea.email_norm = ?1 AND own.site = ?2 AND ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > ?3)
    AND NOT EXISTS (SELECT 1 FROM employer_status st WHERE st.employer_id = ea.employer_id AND st.disabled = 1)`;

export async function registerVerify(c) {
  const { env, request, now, rate } = c;
  if (!accountKey(env)) return fail(c, 'auth_unavailable', 503);
  const ipKey = await sha256Hex(clientIp(request));
  if (!(await rate(env, { scope: 'verify-ip', key: ipKey, limit: 20, windowSec: 600, nowMs: now.getTime() }))) return fail(c, 'rate_limited', 429);
  const b = await readBody(request);
  if (!b.ok) return fail(c, 'invalid_form', b.status);
  const r = await checkSignup(env, str(b.get('t'), 600), now);
  if (!r.ok) return linkInvalid(c, r.reason, r.kind);
  const p = r.payload;
  const site = r.site; // the board the registration was made on (site of origin)
  const consent = r.kind === 'candidate' && p.consent === true;
  const a = await accountFor(env, p, r.kind, site, now, consent);
  if (!a.ok) return fail(c, 'account_needs_help', 409, `This address needs a quick check by GreenJobs staff. Please email ${SIGNIN_HELP[site]}.`);
  const db = env.DB;
  const t = nowIso(now);
  const rid = `register:${r.tokenHash.slice(0, 32)}`;
  const stmts = [r.claim, ...a.stmts]; // the claim first: one transaction with every write
  const boardsAsked = []; // [{eid, at}]: `at` = the index of its employers INSERT, which decides whether it was created
  if (r.kind === 'candidate') {
    if (a.created && consent && !(await isSuppressed(db, site, p.email, ['newsletter_unsubscribed']))) {
      const nl = `${site}:nl:${(await sha256Hex(`${site}|${p.email}`)).slice(0, 24)}`;
      stmts.push(db.prepare(`INSERT INTO newsletter_subscribers (id, site, email_norm, status, consent_at, created_at, updated_at)
        VALUES (?1, ?2, ?3, 'active', ?4, ?4, ?4)
        ON CONFLICT (id) DO UPDATE SET status = 'active', consent_at = excluded.consent_at, confirm_token_hash = NULL, confirm_expires_at = NULL,
          updated_at = excluded.updated_at WHERE newsletter_subscribers.status = 'pending'`).bind(nl, site, p.email, t));
    }
    stmts.push(db.prepare(SQL_AUDIT).bind(t, 'account', 'account.register', 'account', a.id, rid,
      JSON.stringify({ site, kind: 'candidate', created: a.created, marketing_consent: a.created ? consent : null })));
  } else {
    const boards = p.sites === 'both' ? ['ie', 'uk'] : [p.sites === 'uk' ? 'uk' : 'ie'];
    for (const s of boards) {
      const uuid = await uuidFromSeed(`employer.register|${s}|${r.tokenHash}`);
      const eid = `${s}:gj:${uuid}`;
      boardsAsked.push({ eid, at: stmts.length });
      // The guard sits INSIDE the batch (one transaction), so two links pressed at the same moment cannot both pass it.
      // Every later row is written only for a company that is there.
      const made = 'WHERE EXISTS (SELECT 1 FROM employers WHERE id = ';
      stmts.push(
        db.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, contact_name, contact_email, phone, website, created_at, updated_at)
          SELECT ?4, ?2, 'console', ?5, ?6, ?7, ?8, ?1, ?9, ?10, ?3, ?3 WHERE NOT EXISTS (${SQL_OWN_COMPANY}) ON CONFLICT DO NOTHING`)
          .bind(p.email, s, t, eid, `reg-${uuid}`, p.company, nameNorm(p.company) || p.company.toLowerCase(), p.contact, p.phone, p.website || null),
        db.prepare(`INSERT INTO employer_entitlements (employer_id, site, job_credits, pending, source, created_at, updated_at)
          SELECT ?1, ?2, ?3, 1, 'console', ?4, ?4 ${made}?1) ON CONFLICT DO NOTHING`).bind(eid, s, NEW_EMPLOYER_JOB_CREDITS, t),
        db.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at)
          SELECT ?1, ?2, 'active', NULL, 'self-registration', ?3, ?3 ${made}?2) ON CONFLICT DO NOTHING`).bind(p.email, eid, t),
        db.prepare(`INSERT INTO employer_registrations (employer_id, site, account_id, email_norm, company_name, contact_name, phone, website,
          sites_requested, status, created_at, updated_at) SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, 'pending', ?10, ?10 ${made}?1) ON CONFLICT DO NOTHING`)
          .bind(eid, s, a.id, p.email, p.company, p.contact, p.phone, p.website || null, p.sites, t),
        db.prepare(`INSERT OR IGNORE INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json)
          SELECT ?1, 'account', 'employer.register', 'employer', ?2, ?3, ?4 ${made}?2)`)
          .bind(t, eid, rid, JSON.stringify({ account_id: a.id, site_of_origin: site, sites: p.sites, status: 'pending' })),
        db.prepare(`INSERT OR IGNORE INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json)
          SELECT ?3, 'account', 'employer.register_exists', 'employer', employer_id, ?5, ?6 FROM (${SQL_OWN_COMPANY} ORDER BY ea.created_at, ea.employer_id LIMIT 1)
          WHERE NOT EXISTS (SELECT 1 FROM employers WHERE id = ?4)`)
          .bind(p.email, s, t, eid, rid, JSON.stringify({ account_id: a.id, site_of_origin: site, sites: p.sites })),
      );
    }
  }
  const res = await db.batch(stmts);
  // another request spent the link between our check and this batch: its writes (same ids, ON CONFLICT) stand; ours were no-ops
  if ((res[0].meta?.changes ?? 0) !== 1) return linkInvalid(c, 'used', r.kind);
  const created = boardsAsked.filter((x) => (res[x.at].meta?.changes ?? 0) === 1).map((x) => x.eid);
  if (created.length) await notifyStaff(c, p, created, now);
  const s = await createSession(env, a.id, c.site, now);
  const cookie = { 'Set-Cookie': s.cookie };
  if (r.kind === 'candidate' && a.created) await afterAnswer(c.waitUntil, () => welcomeCandidate(env, c.mailer, { accountId: a.id, to: p.email, site }, now));
  if (r.kind === 'candidate') return done(c, a.created ? 'registered' : 'signed_in', { created: a.created }, 200, cookie);
  if (!created.length) return done(c, 'company_exists', { employers: [], status: 'exists' }, 200, cookie);
  return done(c, 'company_registered', { employers: created, status: 'pending' }, 200, cookie);
}

/**
 * Every new pending company is mailed to staff (REGISTRATION_NOTIFY_EMAIL, else OPS_ALERT_EMAIL, the address the
 * delivery-failure alerts use). One mail per registration (idempotency key = the employer rows); a failed send is
 * alerted by mailer.deliver like every other failed mail. Staff decide in /admin/accounts (Pending companies).
 */
async function notifyStaff(c, p, employerIds, now) {
  const { env } = c;
  const dup = [];
  try {
    for (const id of employerIds) dup.push(...((await possibleDuplicates(env.DB, id.slice(0, 2), id)).get(id) || []));
  } catch (e) { // advice only: the mail itself must still go out
    console.error('accounts: duplicate check for the staff mail failed', e?.message);
  }
  // a comma-separated list: the GreenJobs staff who approve new companies (+ ops), each address validated
  const to = String(env.REGISTRATION_NOTIFY_EMAIL || env.OPS_ALERT_EMAIL || '').split(',').map((s) => s.trim()).filter((s) => s && isValidEmail(s));
  if (!to.length) {
    console.error('accounts: no staff address for new company registrations (REGISTRATION_NOTIFY_EMAIL / OPS_ALERT_EMAIL)');
    return;
  }
  const one = (v) => String(v || '').replace(/[\r\n]+/g, ' ').slice(0, 200);
  const boards = employerIds.map((id) => (id.startsWith('uk:') ? 'greenjobs.co.uk' : 'greenjobs.ie')).join(' and ');
  const msg = {
    from: headerSafe(mailFromFor(env, c.site)), to: to.map((a) => headerSafe(a, 254)),
    subject: headerSafe(`GreenJobs: new company waiting for approval (${one(p.company).slice(0, 80)})`),
    text: [
      `A company registered itself and confirmed its email address. It cannot post until staff approve it.`, '',
      `Company: ${one(p.company)}`, `Contact: ${one(p.contact)}`, `Email: ${one(p.email)}`, `Phone: ${one(p.phone)}`,
      `Website: ${one(p.website) || '-'}`, `Boards: ${boards}`, '',
      ...(dup.length ? ['POSSIBLE DUPLICATE: a company with the same name or contact email is already on the board. Please check before you approve:',
        ...dup.map((d) => `${one(d.name)} (${d.id}, ${d.state})`), ''] : []),
      'Approve or reject (with the job credits to give) in the staff console:',
      ...employerIds.map((id) => `${boardOriginFor(env, id.slice(0, 2), c.url)}/admin/accounts#pending-companies (${id})`),
    ].join('\n'),
  };
  const r = await c.mailer.deliver(env, env.DB, msg, { idempotencyKey: `emp-pending:${employerIds.join('|')}`, now });
  if (r.status === 'failed') console.error('accounts: staff registration mail failed', r.reason);
}

/** The signed-in account's company registrations (any board), for the account page. */
export async function registrationsOf(db, accountId) {
  const { results } = await db.prepare(`SELECT employer_id, site, company_name, status FROM employer_registrations WHERE account_id = ?1
    ORDER BY created_at, employer_id LIMIT 20`).bind(accountId).all();
  return results.map((x) => ({ employer_id: x.employer_id, site: x.site, company: x.company_name, status: x.status }));
}

// ---------- staff: Pending companies ----------

export const REGISTRATIONS_PATH = '/api/admin/registrations';
export const REGISTRATION_DECIDE = /^\/api\/admin\/registrations\/([^/]+)\/(approve|reject)$/;

/**
 * Companies already on the board with the same normalised name, or the same contact email, as a PENDING registration:
 * Map(employer_id -> [{id, name, state}], at most 5 each). Advice for the staff decision, worked out on read (nothing
 * stored); two offices or two firms with one name are legitimate, so nothing is blocked or joined up.
 */
export async function possibleDuplicates(db, site, onlyId = null) {
  const { results } = await db.prepare(`SELECT r.employer_id, e.id, e.name,
      CASE WHEN st.disabled = 1 THEN 'switched off' WHEN er.status = 'rejected' THEN 'rejected' WHEN en.pending = 1 THEN 'waiting for approval' ELSE 'on the board' END AS state
    FROM employer_registrations r JOIN employers me ON me.id = r.employer_id
    JOIN employers e ON e.site = r.site AND e.id <> r.employer_id AND (e.name_norm = me.name_norm OR lower(trim(e.contact_email)) = r.email_norm)
    LEFT JOIN employer_status st ON st.employer_id = e.id
    LEFT JOIN employer_registrations er ON er.employer_id = e.id
    LEFT JOIN employer_entitlements en ON en.employer_id = e.id
    WHERE r.site = ?1 AND r.status = 'pending' AND (?2 IS NULL OR r.employer_id = ?2)
    ORDER BY r.employer_id, e.created_at, e.id LIMIT 1000`).bind(site, onlyId).all();
  const out = new Map();
  for (const x of results) {
    const l = out.get(x.employer_id) || [];
    if (l.length < 5) l.push({ id: x.id, name: x.name, state: x.state });
    out.set(x.employer_id, l);
  }
  return out;
}

export async function staffListRegistrations(ctx) {
  const status = new URL(ctx.request.url).searchParams.get('status') || 'pending';
  if (!['pending', 'approved', 'rejected'].includes(status)) return json({ error: 'invalid_input', fields: ['status'] }, 400);
  const { results } = await ctx.env.DB.prepare(`SELECT employer_id, site, email_norm, company_name, contact_name, phone, website, sites_requested,
    status, decided_by, decided_at, created_at FROM employer_registrations WHERE site = ?1 AND status = ?2 ORDER BY created_at, employer_id LIMIT 200`)
    .bind(ctx.site, status).all();
  if (status !== 'pending' || !results.length) return json({ registrations: results });
  const dup = await possibleDuplicates(ctx.env.DB, ctx.site);
  return json({ registrations: results.map((x) => ({ ...x, possible_duplicates: dup.get(x.employer_id) || [] })) });
}

export async function staffDecideRegistration(ctx, rawId, action, mailer) {
  const { env, site, now, actor, idemKey } = ctx;
  const db = env.DB;
  const id = String(rawId || '');
  if (!EMP_ID_RE.test(id) || !id.startsWith(`${site}:`)) return err('not_found', 404);
  const rb = await readJson(ctx.request);
  if (!rb.ok) return rb.res;
  let credits = NEW_EMPLOYER_JOB_CREDITS;
  if (action === 'approve' && rb.body.job_credits !== undefined) {
    const n = rb.body.job_credits;
    if (!Number.isInteger(n) || n < 0 || n > 1000) return json({ error: 'invalid_input', fields: ['job_credits'] }, 400);
    credits = n;
  }
  const reg = await db.prepare('SELECT employer_id, email_norm, company_name, status FROM employer_registrations WHERE employer_id = ?1 AND site = ?2').bind(id, site).first();
  if (!reg) return err('not_found', 404);
  if (reg.status !== 'pending') return json({ error: 'already_decided', status: reg.status }, 409);
  const t = nowIso(now);
  const next = action === 'approve' ? 'approved' : 'rejected';
  const stmts = [
    db.prepare(`UPDATE employer_registrations SET status = ?2, decided_by = ?3, decided_at = ?4, updated_at = ?4
      WHERE employer_id = ?1 AND status = 'pending'`).bind(id, next, actor, t),
  ];
  // every later write runs only if THIS request moved the row out of 'pending' (a concurrent decision changes nothing)
  const mine = `EXISTS (SELECT 1 FROM employer_registrations WHERE employer_id = ?1 AND status = '${next}' AND decided_at = ?2 AND decided_by = ?3)`;
  if (action === 'approve') {
    stmts.push(
      db.prepare(`UPDATE employer_entitlements SET pending = 0, job_credits = ?4, source = 'console', version = version + 1, updated_at = ?2
        WHERE employer_id = ?1 AND ${mine}`).bind(id, t, actor, credits),
    ); // the company's login was created active at registration; only the pending hold is lifted
    if (credits > 0) {
      stmts.push(db.prepare(`INSERT INTO employer_entitlement_ledger (employer_id, kind, ref, delta, actor, created_at)
        SELECT ?1, 'adjust', ?4, ?5, ?3, ?2 WHERE ${mine} ON CONFLICT (employer_id, kind, ref) DO NOTHING`).bind(id, t, actor, idemKey, credits));
    }
  } else {
    stmts.push(db.prepare(`UPDATE employer_accounts SET status = 'disabled', updated_at = ?2 WHERE employer_id = ?1 AND ${mine}`).bind(id, t, actor));
  }
  stmts.push(db.prepare(SQL_AUDIT).bind(t, actor, `employer.registration_${action}`, 'employer', id, idemKey, JSON.stringify(action === 'approve' ? { job_credits: credits } : {})));
  const res = await db.batch(stmts);
  if ((res[0].meta?.changes ?? 0) !== 1) {
    const cur = await db.prepare('SELECT status FROM employer_registrations WHERE employer_id = ?1').bind(id).first();
    return json({ error: 'already_decided', status: cur ? cur.status : null }, 409);
  }
  let mail = null;
  if (action === 'approve') {
    const origin = accountOrigin(env, site, new URL(ctx.request.url));
    const r = await mailer.deliver(env, db, companyApprovedEmail(env, { to: reg.email_norm, site, origin, company: reg.company_name, credits }), { idempotencyKey: `emp-approved:${id}`, now });
    mail = r.status;
    if (r.status === 'failed') console.error('accounts: approved mail failed', r.reason);
  } else {
    // a rejected company is told (no silent dead end), with where to write
    const r = await mailer.deliver(env, db, companyRejectedEmail(env, { to: reg.email_norm, site, company: reg.company_name }), { idempotencyKey: `emp-rejected:${id}`, now });
    mail = r.status;
    if (r.status === 'failed') console.error('accounts: rejected mail failed', r.reason);
  }
  return json({ employer_id: id, status: next, job_credits: action === 'approve' ? credits : null, mail }, 200);
}

// ---------- staff: Create company (Diana, 10 Dec 2026) ----------
//   POST /api/admin/accounts/create-company {company_name, website?, contact_name?, contact_email?, job_credits?, ticket?}
//   (staff only, never a service token; index.js admin(): Access, same-origin Origin, JSON, Idempotency-Key).
//   Creates an APPROVED company on THIS site in one D1 batch: the duplicate-guard claims (employer_dedupe_keys, migration
//   0019: name_norm, website domain) FIRST, then the employers row (source 'console', '{site}:gj:{uuid}'),
//   employer_entitlements (pending = 0, job_credits, default 0), a ledger 'adjust' row when credits > 0, and, only when
//   contact_email is given, the contact's account + employer_accounts login; audit row employer.console_create (ids,
//   ticket, credits; never the address). A login gets ONE mail: the existing "approved" mail pointing at the board's
//   sign-in page (the normal email-link sign-in; staff never type a password). Nothing is created on a match:
//   409 company_exists {match: name|domain, employer} (the existing record: use Add colleague); 409 login_disabled when a
//   login or account of that address is not active (never re-enabled here); 409 email_in_use {employer_id?} when the
//   address already has an account or login (the addColleague rule). Idempotent on Idempotency-Key: a replay answers the
//   same ids (replayed: true) and mails nothing; a double submit with fresh keys loses at the claim (409, 1 row).

export const CREATE_COMPANY_PATH = '/api/admin/accounts/create-company';
const CREATE_ACTION = 'employer.console_create';

/** The form's fields, all mandatory (operator 10 Dec 2026). job_credits is a JSON integer 0..1000; the rest are strings. */
export const CREATE_FIELDS = ['company_name', 'website', 'contact_name', 'contact_email', 'phone', 'job_credits', 'ticket'];
const CREATE_TEXT_FIELDS = CREATE_FIELDS.filter((k) => k !== 'job_credits');
/** Length caps after trimming (the form's maxlength attributes are the same numbers). */
export const FIELD_MAX = { company_name: 200, website: 200, contact_name: 120, contact_email: 254, phone: 20, ticket: 64 };
/** Console phone: digits, + - ( ) and spaces only, 7 to 20 characters after trimming, at least 7 digits. Stored in
 *  employers.phone, the column self-registration already writes. */
export const CONSOLE_PHONE_RE = /^[0-9+()\- ]{7,20}$/;
export const isConsolePhone = (v) => CONSOLE_PHONE_RE.test(v) && (v.match(/[0-9]/g) || []).length >= 7;
const ENTITY_RE = /&(?:#[0-9]{1,7}|#x[0-9a-f]{1,6}|[a-z][a-z0-9]{1,31});/i;
const SCRIPT_URL_RE = /(?:java|vb)script\s*:|data\s*:\s*text\/html/i;
const CONTROL_RE = /[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069\ufeff]/;
/** true when a raw value carries markup: < or >, an HTML entity (&amp; &#60; &#x3c;), a script URL, or a control
 *  / bidi / zero-width character. A plain "&" (Bee & Co) is not markup. */
export function hasMarkup(v) {
  const s = String(v);
  return /[<>]/.test(s) || ENTITY_RE.test(s) || SCRIPT_URL_RE.test(s) || CONTROL_RE.test(s);
}

/** Every GreenJobs admin who gets the "company created" mail: the staff allow-list STAFF_EMAILS (who can sign in to
 *  the console) plus the new-company list REGISTRATION_NOTIFY_EMAIL, de-duplicated, each address validated; when both
 *  are empty, OPS_ALERT_EMAIL. Config only: no address lives in code. */
export function adminRecipients(env) {
  const csv = (v) => String(v || '').split(',').map((x) => x.trim().toLowerCase()).filter((x) => x && isValidEmail(x));
  const all = [...new Set([...csv(env.STAFF_EMAILS), ...csv(env.REGISTRATION_NOTIFY_EMAIL)])];
  return all.length ? all : csv(env.OPS_ALERT_EMAIL);
}

/** A value for a text/plain mail line: one line, no angle brackets, capped (input is already markup-free). */
export const mailText = (v, max = 254) => String(v ?? '').replace(/[\u0000-\u001f\u007f]+/g, ' ').replace(/[<>]/g, '').trim().slice(0, max);

/** The admin mail for one created company (text/plain, every value through mailText). */
export function companyCreatedStaffEmail(env, { to, site, origin, eid, company, website, contact, email, phone, credits, ticket, actor }) {
  return {
    from: headerSafe(mailFromFor(env, site)), to: [headerSafe(to, 254)],
    subject: headerSafe(`GreenJobs: company created in the console (${mailText(company, 80)})`),
    text: [
      `A GreenJobs staff member created a company account on ${site === 'uk' ? 'greenjobs.co.uk' : 'greenjobs.ie'}. It is approved and the contact has been sent the sign-in email.`, '',
      `Site: ${site === 'uk' ? 'UK (greenjobs.co.uk)' : 'IE (greenjobs.ie)'}`,
      `Company: ${mailText(company, 200)}`, `Website: ${mailText(website, 200)}`, `Contact: ${mailText(contact, 120)}`, `Contact email: ${mailText(email)}`,
      `Phone: ${mailText(phone, 20)}`,
      `Job credits: ${credits}`, `Ticket: ${mailText(ticket, 64)}`, `Created by: ${mailText(actor)}`, `Company id: ${eid}`, '',
      `Staff console: ${origin}/admin/accounts`,
    ].join('\n'),
  };
}

/** Website host for the duplicate check: lower case, no "www.", no port. null when absent. */
export function websiteDomain(url) {
  try {
    const h = new URL(url).hostname.toLowerCase().replace(/^www\./, '').replace(/\.$/, '');
    return h || null;
  } catch {
    return null;
  }
}

// Hosts many unrelated organisations share, so a matching host is not the same company (live 10 Dec: 15 UK employers
// on gov.uk, 3 IE on gov.ie, placeholders on greenjobs.ie / greenjobs.co.uk / example.com). Exact: the apex only
// (somerset.gov.uk stays one council). Suffix: the host or any subdomain (uk.linkedin.com, m.facebook.com).
const SHARED_HOSTS_EXACT = new Set(['gov.uk', 'gov.ie', 'gov.scot', 'gov.wales', 'nhs.uk', 'nhs.scot', 'greenjobs.ie',
  'greenjobs.co.uk', 'example.com', 'example.org', 'example.net']);
const SHARED_HOSTS_SUFFIX = ['linkedin.com', 'facebook.com', 'fb.com', 'instagram.com', 'twitter.com', 'x.com',
  'youtube.com', 'tiktok.com', 'google.com', 'gmail.com', 'googlemail.com', 'outlook.com', 'hotmail.com', 'live.com',
  'yahoo.com', 'icloud.com', 'eircom.net', 'indeed.com', 'glassdoor.com', 'welcometothejungle.com', 'monster.com',
  'monster.ie', 'monster.co.uk', 'irishjobs.ie', 'jobs.ie', 'linktr.ee', 'bit.ly'];

/** Host used for the duplicate-by-website rule: websiteDomain, or null for a shared host (then only the name rule applies). */
export function dedupeDomain(url) {
  const h = websiteDomain(url);
  if (!h || SHARED_HOSTS_EXACT.has(h) || SHARED_HOSTS_SUFFIX.some((s) => h === s || h.endsWith(`.${s}`))) return null;
  return h;
}

/**
 * The one field check for a staff-entered company (Create company AND Edit company, so both refuse the same input):
 * each of `keys` must be a non-blank string without markup / control characters (hasMarkup), trimmed length <= FIELD_MAX;
 * then company_name (2+ chars, no < > or controls), website (https URL <= 200), contact_name (a person's name),
 * contact_email and phone get their own rules. Returns {bad: [field...], raw, company, web, contact}.
 */
export function checkCompanyFields(b, keys) {
  const bad = [];
  const raw = {};
  for (const k of keys) {
    const v = b[k];
    if (typeof v !== 'string' || v.trim() === '' || hasMarkup(v) || v.trim().length > FIELD_MAX[k]) bad.push(k);
    else raw[k] = v.trim();
  }
  const company = raw.company_name !== undefined ? cleanText(raw.company_name, { min: 2, max: FIELD_MAX.company_name, header: true }) : { ok: false };
  if (raw.company_name !== undefined && (!company.ok || NAME_BAD.test(company.value))) bad.push('company_name');
  const web = raw.website !== undefined ? websiteOf(raw.website) : { ok: false, value: null };
  if (raw.website !== undefined && !web.ok) bad.push('website');
  const contact = raw.contact_name !== undefined ? personName(raw.contact_name) : null;
  if (raw.contact_name !== undefined && !contact) bad.push('contact_name');
  if (raw.contact_email !== undefined && !isValidEmail(raw.contact_email)) bad.push('contact_email');
  if (raw.phone !== undefined && !isConsolePhone(raw.phone)) bad.push('phone');
  return { bad, raw, company, web, contact };
}

/**
 * The duplicate rule for a company on a board (Create company AND Edit company): same normalised name, or the same
 * website host (dedupeDomain: shared hosts such as gov.uk or LinkedIn never count), or a 0019 claim on either.
 * `selfId` (edit) never matches itself. Returns {match: 'name'|'domain', employer} or null.
 */
export async function findCompanyDuplicate(db, site, norm, domain, selfId = null) {
  const byName = await db.prepare('SELECT id, name, website FROM employers WHERE site = ?1 AND name_norm = ?2 AND id IS NOT ?3 ORDER BY id LIMIT 1').bind(site, norm, selfId).first();
  if (byName) return { match: 'name', employer: employerView(byName) };
  if (domain) {
    // narrow with instr, then compare the exact normalised host (no false match on a longer or shorter domain)
    const { results } = await db.prepare('SELECT id, name, website FROM employers WHERE site = ?1 AND website IS NOT NULL AND instr(lower(website), ?2) > 0 ORDER BY id LIMIT 50')
      .bind(site, domain).all();
    const hit = results.find((e) => e.id !== selfId && websiteDomain(/^https?:\/\//i.test(e.website) ? e.website : `https://${e.website}`) === domain);
    if (hit) return { match: 'domain', employer: employerView(hit) };
  }
  // the 0019 claims (backfilled from every employer, plus each console create): checked with or without a website,
  // so a claim whose employer was renamed answers 409 company_exists, never a 503 from the batch's PRIMARY KEY
  const claim = await db.prepare('SELECT kind, employer_id FROM employer_dedupe_keys WHERE site = ?1 AND ((kind = \'name\' AND key = ?2) OR (kind = \'domain\' AND key = ?3)) AND employer_id IS NOT ?4 ORDER BY kind DESC LIMIT 1')
    .bind(site, norm, domain, selfId).first();
  if (claim) return { match: claim.kind, employer: employerView(await db.prepare('SELECT id, name, website FROM employers WHERE id = ?1').bind(claim.employer_id).first()) || { id: claim.employer_id } };
  return null;
}

const employerView = (e) => (e ? { id: e.id, name: e.name, website: e.website || null } : null);

export async function staffCreateCompany(ctx, mailer) {
  const { env, site, now, actor, idemKey } = ctx;
  const db = env.DB;
  const rb = await readJson(ctx.request);
  if (!rb.ok) return rb.res;
  const b = rb.body;
  // Operator 10 Dec: EVERY field is mandatory and none may carry markup. Each value must be a string (job_credits an
  // integer), is checked raw for markup / control characters (hasMarkup), then trimmed and length-capped (FIELD_MAX).
  const { bad, raw, company, web, contact } = checkCompanyFields(b, CREATE_TEXT_FIELDS);
  const wantsLogin = true; // contact_email is mandatory: every created company gets its contact's login and one mail
  const credits = b.job_credits;
  if (!Number.isInteger(credits) || credits < 0 || credits > 1000) bad.push('job_credits');
  const ticket = raw.ticket !== undefined ? raw.ticket : null;
  if (ticket !== null && !TICKET_RE.test(ticket)) bad.push('ticket');
  bad.sort((x, y) => CREATE_FIELDS.indexOf(x) - CREATE_FIELDS.indexOf(y));
  if (bad.length) return json({ error: 'invalid_input', fields: [...new Set(bad)] }, 400);

  // a replayed Idempotency-Key answers what the first request did (no second write, no second mail)
  const prior = await db.prepare('SELECT entity_id, detail_json FROM audit_log WHERE request_id = ?1 AND action = ?2 AND actor = ?3 ORDER BY id LIMIT 1')
    .bind(idemKey, CREATE_ACTION, actor).first();
  if (prior) {
    let d = {};
    try { d = JSON.parse(prior.detail_json); } catch { d = {}; }
    return json({ status: 'created', replayed: true, employer_id: prior.entity_id, account_id: d.account_id || null, job_credits: d.job_credits ?? null, mail: null }, 200);
  }

  const norm = nameNorm(company.value) || company.value.toLowerCase();
  const domain = dedupeDomain(web.value);
  const existing = () => findCompanyDuplicate(db, site, norm, domain);
  const dup = await existing();
  if (dup) return json({ error: 'company_exists', ...dup, employer_id: dup.employer.id }, 409);

  let email = null;
  let accountId = null;
  let linkExisting = false;
  if (wantsLogin) {
    email = normEmail(b.contact_email);
    const holder = await db.prepare('SELECT id, status FROM accounts WHERE email_norm = ?1').bind(email).first();
    const off = await db.prepare("SELECT 1 AS x FROM employer_accounts WHERE email_norm = ?1 AND status <> 'active' LIMIT 1").bind(email).first();
    if (off || (holder && holder.status !== 'active')) return err('login_disabled', 409); // re-enabling is a separate staff decision
    accountId = await acctIdFor(email);
    const link = await db.prepare('SELECT employer_id FROM employer_accounts WHERE email_norm = ?1 ORDER BY employer_id LIMIT 1').bind(email).first();
    if (holder || link || (await db.prepare('SELECT 1 AS x FROM accounts WHERE id = ?1').bind(accountId).first())) {
      // 10 Dec gap 3: the contact already signs in for a company on the OTHER board only (an active account whose every
      // company login is active and on the other site). That one account is linked to the new company too
      // (link_existing: true, the console asks first); never a second account. Anything else stays refused.
      const other = site === 'ie' ? 'uk' : 'ie';
      const links = holder && holder.status === 'active' && link
        ? (await db.prepare('SELECT employer_id, status FROM employer_accounts WHERE email_norm = ?1 LIMIT 50').bind(email).all()).results : [];
      const linkable = links.length > 0 && links.every((l) => l.status === 'active' && String(l.employer_id).startsWith(`${other}:`));
      if (!linkable) return json({ error: 'email_in_use', employer_id: link ? link.employer_id : null }, 409); // candidate, same-board login, deleted row
      if (b.link_existing !== true) return json({ error: 'email_in_use', employer_id: link.employer_id, linkable: true, other_site: other }, 409);
      accountId = holder.id;
      linkExisting = true;
    }
  }

  const uuid = await uuidFromSeed(`employer.console_create|${site}|${actor}|${idemKey}`);
  const eid = `${site}:gj:${uuid}`;
  const sid = `staff-${uuid}`;
  const t = nowIso(now);
  // the claims are plain INSERTs: a same-name / same-domain company created meanwhile aborts the WHOLE batch
  const stmts = [db.prepare('INSERT INTO employer_dedupe_keys (site, kind, key, employer_id, created_at) VALUES (?1, \'name\', ?2, ?3, ?4)').bind(site, norm, eid, t)];
  if (domain) stmts.push(db.prepare('INSERT INTO employer_dedupe_keys (site, kind, key, employer_id, created_at) VALUES (?1, \'domain\', ?2, ?3, ?4)').bind(site, domain, eid, t));
  stmts.push(
    db.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, contact_name, contact_email, phone, website, created_at, updated_at)
      VALUES (?1, ?2, 'console', ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?10)`)
      .bind(eid, site, sid, company.value, norm, contact ? contact.full : null, email, raw.phone, web.value, t),
    db.prepare(`INSERT INTO employer_entitlements (employer_id, site, job_credits, pending, source, created_at, updated_at)
      VALUES (?1, ?2, ?3, 0, 'console', ?4, ?4)`).bind(eid, site, credits, t),
  );
  if (wantsLogin) {
    if (!linkExisting) {
      stmts.push(db.prepare(`INSERT INTO accounts (id, email_norm, status, first_name, last_name, origin, created_at, updated_at)
        VALUES (?1, ?2, 'active', ?3, ?4, 'signup', ?5, ?5)`).bind(accountId, email, contact ? contact.first : null, contact ? contact.last : null, t));
    }
    stmts.push(
      db.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at)
        VALUES (?1, ?2, 'active', NULL, ?3, ?4, ?4)`).bind(email, eid, actor, t),
    );
  }
  if (credits > 0) {
    stmts.push(db.prepare(`INSERT INTO employer_entitlement_ledger (employer_id, kind, ref, delta, actor, created_at)
      VALUES (?1, 'adjust', ?2, ?3, ?4, ?5)`).bind(eid, idemKey, credits, actor, t));
  }
  stmts.push(db.prepare(SQL_AUDIT).bind(t, actor, CREATE_ACTION, 'employer', eid, idemKey,
    JSON.stringify({ account_id: accountId, ticket, job_credits: credits, login: wantsLogin, linked_existing: linkExisting, email_hash: email ? (await sha256Hex(email)).slice(0, 12) : null })));
  try {
    await db.batch(stmts);
  } catch (e) {
    // a constraint lost a race (same name/domain claimed, or the address taken meanwhile): nothing was written
    const won = await existing();
    if (won) return json({ error: 'company_exists', ...won, employer_id: won.employer.id }, 409);
    if (email && !linkExisting && (await db.prepare('SELECT 1 AS x FROM accounts WHERE email_norm = ?1').bind(email).first())) return json({ error: 'email_in_use', employer_id: null }, 409);
    console.error('accounts: create company failed', String(e && e.message || e).slice(0, 200));
    return err('write_failed', 503);
  }
  // Mail never undoes the company: the batch above is committed. Every outcome other than sent / dry_run is logged loudly
  // (console.error + an audit_log row with counts only; mailer.deliver adds its delivery.failed row and ops alert).
  const origin = accountOrigin(env, site, new URL(ctx.request.url));
  const deliver = async (msg, key) => {
    try {
      return await mailer.deliver(env, db, msg, { idempotencyKey: key, now });
    } catch (e) {
      return { status: 'failed', reason: 'exception' };
    }
  };
  const r = await deliver(companyApprovedEmail(env, { to: email, site, origin, company: company.value, credits }), `emp-created:${eid}`);
  const mail = r.status;
  const admins = adminRecipients(env);
  const staffMail = { to: admins.length, sent: 0, dry_run: 0, failed: 0 };
  for (const to of admins) {
    const sr = await deliver(companyCreatedStaffEmail(env, { to, site, origin, eid, company: company.value, website: web.value, contact: contact.full,
      email, phone: raw.phone, credits, ticket, actor }), `emp-created-staff:${eid}:${(await sha256Hex(to)).slice(0, 12)}`);
    staffMail[sr.status === 'sent' || sr.status === 'dry_run' ? sr.status : 'failed'] += 1;
  }
  const mailOk = (mail === 'sent' || mail === 'dry_run') && admins.length > 0 && staffMail.failed === 0;
  if (!mailOk) {
    console.error('accounts: COMPANY CREATED BUT MAIL NOT DELIVERED', JSON.stringify({ employer_id: eid, client: mail, client_reason: r.reason || null, staff: staffMail }));
    try {
      await db.prepare(SQL_AUDIT).bind(nowIso(now), actor, 'employer.console_create_mail_failed', 'employer', eid, `${idemKey}:mail`,
        JSON.stringify({ client: mail, staff: staffMail })).run();
    } catch {
      console.error('accounts: create company mail-failure audit row failed', eid);
    }
  }
  return json({ status: 'created', replayed: false, employer_id: eid, account_id: accountId, linked_existing: linkExisting, job_credits: credits, mail, staff_mail: staffMail }, 201);
}
