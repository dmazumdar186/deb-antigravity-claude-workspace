// Accounts core (migration 0006): one-time sign-in links, sessions, CSRF, the CV store and the sign-in mail.
//
// Operator ruling 2026-11-21: nobody loses access to their account at the switch. Every account (candidate or employer
// user) can sign in with a one-time link mailed to its address; an imported Strategies password works too
// (passwords.js, migration 0008, behind PASSWORD_SIGNIN_ENABLED) and this link is its fallback:
//   token  = signLink(ACCOUNT_SIGNING_KEY, ['si', nonce, exp])  (HMAC-SHA256; a forged or altered token fails before D1)
//   stored = sha256(token) only, 15 minutes, single use (UPDATE ... WHERE used_at IS NULL: a replay changes 0 rows)
// Enumeration: an address with no account gets the same work (a token row with account_id NULL) and the same answer;
// nothing is mailed to it. Session: random 32 bytes in a __Host- cookie (Secure, HttpOnly, SameSite=Lax), sha256 at
// rest, 30 days. CSRF: every account form carries csrf = HMAC(key, 'csrf|' + session hash) and the Origin (or Referer)
// must be this origin. No secret, address, token or CV byte is ever logged.
// Mail: mail.js mailer.deliver(): DRY BY DEFAULT (staging DRY_RUN="1", MAIL_PROVIDER="none": never sent).

import { signLink, verifyLink } from '../listmail/core.js';
import { intVar, nowIso, sha256Hex } from '../util.js';
import { headerSafe } from '../mail.js';
import { boardOrigin } from '../formpage.js';

export const TOKEN_TTL_MIN = 15;
export const SESSION_DAYS = 30;
export const COOKIE = '__Host-gj_acct';
export const PER_EMAIL_PER_HOUR = 3;
export const PER_EMAIL_PER_DAY = 6;

// Panel 24 Nov (fix 4): where a person who is stuck at sign-in writes. IE: Rashieda (customer accounts, ruling in
// the 24 Nov plan); UK: the board's published contact address (site_assets SHELL.uk.contact). B5 fix pass: the same
// address is the Reply-To of every self-registration mail and is named wherever a screen or mail says "contact us".
export const SIGNIN_HELP = { ie: 'rashieda.ely@greenjobs.ie', uk: 'info@greenjobs.co.uk' };
export const staffAddress = (site) => SIGNIN_HELP[site] || SIGNIN_HELP.ie;
const enc = new TextEncoder();

export function accountsEnabled(env) {
  return env.ACCOUNTS_ENABLED === '1';
}

/** wrangler secret ACCOUNT_SIGNING_KEY (>= 32 chars) or null: no key = sign-in fails closed (503). */
export function accountKey(env) {
  const k = env.ACCOUNT_SIGNING_KEY;
  return typeof k === 'string' && k.length >= 32 ? k : null;
}

export const emailHash = (email) => sha256Hex(`gj-acct|${String(email).trim().toLowerCase()}`);

function b64url(bytes) {
  let bin = '';
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function randomToken(n = 32) {
  return b64url(crypto.getRandomValues(new Uint8Array(n)));
}

async function hmacHex(secret, text) {
  const key = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const sig = new Uint8Array(await crypto.subtle.sign('HMAC', key, enc.encode(text)));
  return [...sig].map((b) => b.toString(16).padStart(2, '0')).join('');
}

// ---------- one-time links ----------

/**
 * Per-RECIPIENT cap on every account mail (panel 3 Dec): sign-in / recovery links (account_login_tokens) plus
 * registration links (account_signups, migration 0014), PER_EMAIL_PER_HOUR an hour and PER_EMAIL_PER_DAY a day,
 * whatever the kind of link and whether or not the address has an account. Returns false (send) or which cap stopped
 * it: 'hour' or 'day' (send nothing; the screen says which, so "try again in an hour" is never said for the day cap).
 */
export async function recipientCapped(env, eh, now) {
  const hour = nowIso(new Date(now.getTime() - 3600 * 1000));
  const day = nowIso(new Date(now.getTime() - 86400 * 1000));
  const r = await env.DB.prepare(`SELECT
      (SELECT COUNT(*) FROM account_login_tokens WHERE email_hash = ?1 AND created_at >= ?2)
    + (SELECT COUNT(*) FROM account_signups WHERE email_hash = ?1 AND created_at >= ?2) AS h,
      (SELECT COUNT(*) FROM account_login_tokens WHERE email_hash = ?1 AND created_at >= ?3)
    + (SELECT COUNT(*) FROM account_signups WHERE email_hash = ?1 AND created_at >= ?3) AS d`).bind(eh, hour, day).first();
  if ((r?.d || 0) >= PER_EMAIL_PER_DAY) return 'day';
  if ((r?.h || 0) >= PER_EMAIL_PER_HOUR) return 'hour';
  return false;
}

/**
 * Issue a sign-in (or recovery) token for `email`. Always writes one row (account_id NULL when there is no active
 * account), so a known and an unknown address cost the same. Returns {token, accountId, throttled}.
 * throttled = false, or the cap the address reached (recipientCapped: 'hour' = 3 an hour, 'day' = 6 a day; nothing is mailed then).
 */
export async function issueToken(env, { email, accountId, site, now, purpose = 'sign_in', recoveryId = null }) {
  const key = accountKey(env);
  const eh = await emailHash(email);
  const throttled = await recipientCapped(env, eh, now);
  const exp = new Date(now.getTime() + TOKEN_TTL_MIN * 60 * 1000);
  const token = await signLink(key, [purpose === 'recover' ? 'rc' : 'si', randomToken(18), Math.floor(exp.getTime() / 1000)]);
  if (!throttled) {
    await env.DB.prepare(`INSERT INTO account_login_tokens (token_hash, email_hash, account_id, purpose, recovery_id, site, expires_at, created_at)
      VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)`).bind(await sha256Hex(token), eh, accountId || null, purpose, recoveryId, site, nowIso(exp), nowIso(now)).run();
  }
  return { token, accountId: accountId || null, throttled };
}

/**
 * Consume a token: signature, then expiry, then the single-use claim. Returns
 * {ok:true, accountId, purpose, recoveryId} or {ok:false, reason: 'invalid'|'expired'|'used'}.
 */
export async function consumeToken(env, token, now) {
  const key = accountKey(env);
  const parts = await verifyLink(key, token);
  if (!parts || (parts[0] !== 'si' && parts[0] !== 'rc') || parts.length !== 3) return { ok: false, reason: 'invalid' };
  if (Number(parts[2]) * 1000 < now.getTime()) return { ok: false, reason: 'expired' };
  const th = await sha256Hex(token);
  const row = await env.DB.prepare('SELECT account_id, purpose, recovery_id, expires_at, used_at FROM account_login_tokens WHERE token_hash = ?1').bind(th).first();
  if (!row) return { ok: false, reason: 'invalid' };
  if (row.used_at) return { ok: false, reason: 'used' };
  if (row.expires_at < nowIso(now)) return { ok: false, reason: 'expired' };
  const res = await env.DB.prepare('UPDATE account_login_tokens SET used_at = ?2 WHERE token_hash = ?1 AND used_at IS NULL').bind(th, nowIso(now)).run();
  if (!res.meta || res.meta.changes !== 1) return { ok: false, reason: 'used' };
  if (!row.account_id) return { ok: false, reason: 'invalid' }; // an address with no account: the same "link not valid" page
  return { ok: true, accountId: row.account_id, purpose: row.purpose, recoveryId: row.recovery_id };
}

// ---------- sessions ----------

export function readCookie(request, name = COOKIE) {
  const raw = request.headers.get('Cookie') || '';
  for (const part of raw.split(';')) {
    const i = part.indexOf('=');
    if (i > 0 && part.slice(0, i).trim() === name) return part.slice(i + 1).trim();
  }
  return null;
}

export function sessionCookie(value, maxAgeS) {
  return `${COOKIE}=${value}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=${maxAgeS}`;
}

export async function createSession(env, accountId, site, now) {
  const value = randomToken(32);
  const exp = new Date(now.getTime() + SESSION_DAYS * 86400 * 1000);
  const t = nowIso(now);
  await env.DB.batch([
    env.DB.prepare('INSERT INTO account_sessions (session_hash, account_id, site, created_at, expires_at, last_seen_at) VALUES (?1, ?2, ?3, ?4, ?5, ?4)')
      .bind(await sha256Hex(value), accountId, site, t, nowIso(exp)),
    env.DB.prepare('UPDATE accounts SET last_sign_in_at = ?2, updated_at = ?2 WHERE id = ?1').bind(accountId, t),
    env.DB.prepare('DELETE FROM account_sessions WHERE account_id = ?1 AND expires_at < ?2').bind(accountId, t),
  ]);
  return { cookie: sessionCookie(value, SESSION_DAYS * 86400) };
}

/** The signed-in, active account for this request, or null. {account, sessionHash}. */
export async function currentSession(request, env, now) {
  const v = readCookie(request);
  if (!v || !/^[A-Za-z0-9_-]{20,100}$/.test(v)) return null;
  const sh = await sha256Hex(v);
  const row = await env.DB.prepare(`SELECT s.session_hash, s.expires_at, s.site AS session_site, a.* FROM account_sessions s JOIN accounts a ON a.id = s.account_id
    WHERE s.session_hash = ?1`).bind(sh).first();
  if (!row || row.expires_at < nowIso(now) || row.status !== 'active' || !row.email_norm) return null;
  const { session_hash: _h, expires_at: _e, session_site: site, ...account } = row;
  return { account, sessionHash: sh, site }; // site = the board the session was opened on
}

export async function endSession(env, sessionHash) {
  await env.DB.prepare('DELETE FROM account_sessions WHERE session_hash = ?1').bind(sessionHash).run();
}

export async function csrfFor(env, sessionHash) {
  return (await hmacHex(accountKey(env), `csrf|${sessionHash}`)).slice(0, 40);
}

/** Same-origin check for every account POST: Origin, else Referer, must be this request's origin. */
export function sameOrigin(request) {
  const self = new URL(request.url).origin;
  const o = request.headers.get('Origin');
  if (o) return o === self;
  const r = request.headers.get('Referer');
  if (!r) return false;
  try {
    return new URL(r).origin === self;
  } catch {
    return false;
  }
}

// ---------- CV store ----------
// R2 (binding CVS) when ACCOUNT_CV_STORE="r2"; D1 parts when "d1" (staging without R2); anything else = no store (503).

const PART = 1000000; // base64 chars per D1 row (D1 row limit 2 MB)

function toB64(bytes) {
  let bin = '';
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

function fromB64(s) {
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export function cvStore(env) {
  const mode = env.ACCOUNT_CV_STORE;
  if (mode === 'r2' && env.CVS && typeof env.CVS.put === 'function') {
    return {
      kind: 'r2',
      put: (key, bytes, { contentType, sha256 }) => env.CVS.put(key, bytes, { httpMetadata: { contentType }, customMetadata: { sha256 } }),
      async get(key) {
        const o = await env.CVS.get(key);
        return o ? new Uint8Array(await o.arrayBuffer()) : null;
      },
      del: (key) => env.CVS.delete(key),
    };
  }
  if (mode === 'd1') {
    return {
      kind: 'd1',
      async put(key, bytes) {
        const b64 = toB64(bytes);
        const stmts = [env.DB.prepare('DELETE FROM account_cv_blobs WHERE store_key = ?1').bind(key)];
        for (let i = 0, part = 0; i < b64.length; i += PART, part++) {
          stmts.push(env.DB.prepare('INSERT INTO account_cv_blobs (store_key, part, data) VALUES (?1, ?2, ?3)').bind(key, part, b64.slice(i, i + PART)));
        }
        await env.DB.batch(stmts);
      },
      async get(key) {
        const { results } = await env.DB.prepare('SELECT data FROM account_cv_blobs WHERE store_key = ?1 ORDER BY part').bind(key).all();
        return results.length ? fromB64(results.map((r) => r.data).join('')) : null;
      },
      del: (key) => env.DB.prepare('DELETE FROM account_cv_blobs WHERE store_key = ?1').bind(key).run(),
    };
  }
  return null;
}

export function keepVersions(env) {
  return Math.min(5, intVar(env, 'ACCOUNT_CV_KEEP_VERSIONS', 2));
}

// ---------- mail ----------

export function accountOrigin(env, site, url) {
  return boardOrigin(env, site) || url.origin;
}

/** The sign-in sender for a board: MAIL_FROM_IE / MAIL_FROM_UK by site, else MAIL_FROM (one sender per board). */
export function mailFromFor(env, site) {
  const own = site === 'ie' || site === 'uk' ? String(env[`MAIL_FROM_${site.toUpperCase()}`] || '').trim() : '';
  return own || env.MAIL_FROM;
}

export function signInEmail(env, { to, link, recover, site }) {
  // site: the board the link signs in to; when a caller leaves it out, read it from the link (/{ie|uk}/account/...)
  const board = site || (/\/(ie|uk)\/account\//.exec(String(link || '')) || [])[1];
  const lines = recover
    ? ['GreenJobs staff asked to move your account to this email address.', '', 'Open this link within 15 minutes to confirm it is yours and sign in:', link,
      '', 'If you did not ask GreenJobs for this, ignore this email: nothing changes.']
    : ['Use this link to sign in to your GreenJobs account. It works once, for 15 minutes:', link,
      '', 'If you did not ask to sign in, ignore this email: nobody can sign in without it.'];
  return {
    from: headerSafe(mailFromFor(env, board)),
    to: [headerSafe(to, 254)],
    subject: recover ? 'Confirm your new GreenJobs sign-in address' : 'Your GreenJobs sign-in link',
    text: lines.join('\n'),
  };
}

// ---------- self-registration mail (migration 0014, accounts/register.js) ----------
// Operator 3 Dec: the page never says "we have emailed you" unless a mail really goes. Every sign-in or registration
// request therefore mails the address whatever its state (a sign-in link, a "create an account" invitation, a
// "finish creating your account" link or a "you already have an account" sign-in link). The screen answer stays
// the same for every address (no enumeration): only the holder of the mailbox learns which case it was.

// Every B5 mail is sent from a no-reply sender, so each one carries Reply-To = the board's staff address (a reply
// reaches a person) and never says "reply" without it.
function mailOf(env, site, to, subject, lines) {
  return { from: headerSafe(mailFromFor(env, site)), to: [headerSafe(to, 254)], reply_to: headerSafe(staffAddress(site), 254), subject, text: lines.join('\n') };
}

/** Sign-in asked for an address with no GreenJobs account: tell them, with both registration entry points. */
export function noAccountEmail(env, { to, site, origin }) {
  return mailOf(env, site, to, 'Create your GreenJobs account', [
    'Someone (we hope you) asked to sign in to GreenJobs with this email address, but no GreenJobs account uses it yet.', '',
    'Looking for work? Create a candidate account here:', `${origin}/${site}/account/register`, '',
    'Hiring? Register your company here:', `${origin}/${site}/account/register-company`, '',
    'Used the old GreenJobs site with another email address? Sign in with that address instead.',
    'If you did not ask for this, ignore this email: nothing has been created.',
  ]);
}

/** Sign-in or registration for an address whose account needs staff help (needs_recovery): where to write. */
export function accountHelpEmail(env, { to, site, help }) {
  return mailOf(env, site, to, 'Your GreenJobs account', [
    'Someone (we hope you) asked to sign in to or register with GreenJobs with this email address.', '',
    `The account for this address needs a quick check by GreenJobs staff before it can be used. Please email ${help}`,
    'from this address, with your name (and company, for employers), and staff will sort it out.', '',
    'If you did not ask for this, ignore this email: nothing changes.',
  ]);
}

/** Candidate registration for an address that already has an account: no second account, a sign-in link instead. */
export function existingAccountEmail(env, { to, site, link, consent = false, origin = '' }) {
  return mailOf(env, site, to, 'You already have a GreenJobs account', [
    'Someone (we hope you) asked to create a GreenJobs account with this email address. You already have an account,',
    'so nothing new was created.', '',
    'Here is your sign-in link. It works once, for 15 minutes:', link, '',
    // the form's newsletter box is not applied to an existing account (a new consent needs its own confirmation)
    ...(consent ? ['The newsletter box was ticked, but your newsletter settings were not changed. You can sign up for the newsletter',
      '(with a job alert) on the GreenJobs home page:', `${origin}/${site}/#h-alert`, ''] : []),
    'If you did not ask for this, ignore this email: nobody can sign in without it.',
  ]);
}

/** "Finish creating your account" (candidate) or "confirm your company registration" (employer). */
export function registerEmail(env, { to, site, link, kind }) {
  return kind === 'employer'
    ? mailOf(env, site, to, 'Confirm your GreenJobs company registration', [
      'Thank you for registering your company with GreenJobs.', '',
      'Open this link within 15 minutes to confirm your email address. It works once:', link, '',
      'GreenJobs staff then check the registration and email you when your company is approved.',
      `Questions? Email ${staffAddress(site)}.`,
      'If you did not ask for this, ignore this email: nothing is created without it.',
    ])
    : mailOf(env, site, to, 'Finish creating your GreenJobs account', [
      'Thank you for joining GreenJobs.', '',
      'Open this link within 15 minutes to finish creating your account. It works once:', link, '',
      'If you did not ask for this, ignore this email: nothing is created without it.',
    ]);
}

export const boardName = (site) => (site === 'uk' ? 'greenjobs.co.uk' : 'greenjobs.ie');
const oneLine = (v) => String(v).replace(/[\r\n]+/g, ' ').slice(0, 200);

/** Staff approved a company registration. Posting needs job credits: the mail says how many it has (0 = none yet). */
export function companyApprovedEmail(env, { to, site, origin, company, credits = 0 }) {
  const help = staffAddress(site);
  return mailOf(env, site, to, 'Your GreenJobs company account is approved', [
    `Good news: GreenJobs has approved ${oneLine(company)} on ${boardName(site)}.`, '',
    ...(credits > 0
      ? [`Your company has ${credits} job credit${credits === 1 ? '' : 's'} (one per job posted). Sign in with your email address to post and manage your jobs:`]
      : ['Your company has no job credits yet, so you cannot post a job until GreenJobs staff add credits with your advertising package.',
        `To arrange credits and rates, email ${help} (or reply to this email). You can sign in here:`]),
    `${origin}/${site}/account/`, '',
    `Questions about job credits or advertising rates? Reply to this email or write to ${help}.`,
  ]);
}

/** Staff rejected a company registration: say so, and where to write (no silent dead end). */
export function companyRejectedEmail(env, { to, site, company }) {
  const help = staffAddress(site);
  return mailOf(env, site, to, 'Your GreenJobs company registration', [
    `GreenJobs could not approve the registration of ${oneLine(company)} on ${boardName(site)}, so it cannot post jobs there.`, '',
    `If you think this is a mistake, or you would like to talk about advertising, reply to this email or write to ${help}.`,
  ]);
}
