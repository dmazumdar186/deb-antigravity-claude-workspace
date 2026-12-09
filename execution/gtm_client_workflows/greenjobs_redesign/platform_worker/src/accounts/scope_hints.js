// Employer scope hints (incident 9 Dec 2026): an employer login linked only to the 'ie' employer row signed in on
// greenjobs.co.uk, EMPLOYER_SCOPE (employers.site = session site) came back empty, and the account page looked like a
// candidate account with no word of why. Behind EMPLOYER_SCOPE_HINTS_ENABLED ("1" = on; anything else = off) and only
// where EMPLOYER_POSTING_ENABLED is "1" (the posting page the hint points to exists). In order, first match wins:
//   company_here:   the account is linked (any status) to an employer on the other board whose company (name_norm) also
//                   has an employer row on THIS board -> "ask your colleague to add you, or contact GreenJobs" (never
//                   send them to the other board when the company is here)
//   other_site:     an active, unexpired link on the other board to a usable employer (not pending approval, not
//                   metered at 0 job credits) -> "Your employer account is on <board>" + link
//   company_domain: only with employer intent (asked for /employer/, or any employer_accounts row, any status), the
//                   address's domain (never public webmail) matches an employers.contact_email domain on this board
// Candidates with no employer link get no hint and cost one primary-key probe. Message only: a hint never grants access.
// Privacy: the text names only a board, never an employer or another address. Fail open: any error is caught and logged
// with a tag (no PII); the page renders as before. Every query is LIMIT 1 on an index: employer_accounts primary key
// (email_norm, ...), employers primary key, employers_name_norm (site, name_norm), employers_contact_domain (migration 0017).

import { esc } from '../render/lib.js';
import { nowIso } from '../util.js';
import { boardOrigin } from '../formpage.js';

export const SCOPE_HINT_TEXT = {
  other_site: (board) => `Your employer account is on ${board}.`,
  other_site_action: (board) => `To post and manage your jobs, sign in on ${board} with this email address.`,
  company_domain: 'It looks like your company already has an employer account on GreenJobs. Ask your colleague to add you, or',
};

export const boardName = (site) => (site === 'uk' ? 'greenjobs.co.uk' : 'greenjobs.ie');
const otherSite = (site) => (site === 'uk' ? 'ie' : 'uk');

// Public mailbox providers: a shared domain there says nothing about the company.
const WEBMAIL = new Set([
  'gmail.com', 'googlemail.com', 'outlook.com', 'outlook.ie', 'hotmail.com', 'hotmail.co.uk', 'hotmail.ie', 'live.com',
  'live.ie', 'live.co.uk', 'msn.com', 'yahoo.com', 'yahoo.co.uk', 'yahoo.ie', 'ymail.com', 'rocketmail.com', 'icloud.com',
  'me.com', 'mac.com', 'aol.com', 'aol.co.uk', 'eircom.net', 'iol.ie', 'indigo.ie', 'vodafone.ie', 'btinternet.com',
  'btopenworld.com', 'sky.com', 'virginmedia.com', 'ntlworld.com', 'talktalk.net', 'tiscali.co.uk', 'blueyonder.co.uk',
  'proton.me', 'protonmail.com', 'pm.me', 'gmx.com', 'gmx.net', 'gmx.co.uk', 'mail.com', 'zoho.com', 'yandex.com',
  'tutanota.com', 'fastmail.com', 'hey.com', 'greenjobs.ie', 'greenjobs.co.uk',
]);
const WEBMAIL_BRAND = /^(gmail|googlemail|hotmail|outlook|live|yahoo|icloud|aol|gmx|proton(mail)?)\./;

/** The lower-case domain of an address, or null when there is none or it is a public webmail domain. */
export function companyDomain(email) {
  const at = String(email || '').lastIndexOf('@');
  if (at < 1) return null;
  const d = String(email).slice(at + 1).trim().toLowerCase();
  if (!/^[a-z0-9.-]+\.[a-z]{2,}$/.test(d) || WEBMAIL.has(d) || WEBMAIL_BRAND.test(d)) return null;
  return d;
}

export function scopeHintsEnabled(env) {
  return env.EMPLOYER_SCOPE_HINTS_ENABLED === '1' && env.EMPLOYER_POSTING_ENABLED === '1';
}

export const SQL_ANY_LINK = 'SELECT 1 AS x FROM employer_accounts WHERE email_norm = ?1 LIMIT 1';
export const SQL_SCOPE_ON_SITE = `SELECT 1 AS x FROM employer_accounts ea JOIN employers e ON e.id = ea.employer_id
WHERE ea.email_norm = ?1 AND ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > ?2) AND e.site = ?3 LIMIT 1`;
export const SQL_COMPANY_HERE = `SELECT 1 AS x FROM employer_accounts ea JOIN employers o ON o.id = ea.employer_id
JOIN employers h ON h.site = ?2 AND h.name_norm = o.name_norm
WHERE ea.email_norm = ?1 AND o.site = ?3 AND NOT EXISTS (SELECT 1 FROM employer_accounts x WHERE x.email_norm = ?1 AND x.employer_id = h.id) LIMIT 1`;
export const SQL_USABLE_ON_SITE = `SELECT 1 AS x FROM employer_accounts ea JOIN employers e ON e.id = ea.employer_id
LEFT JOIN employer_entitlements en ON en.employer_id = e.id
WHERE ea.email_norm = ?1 AND ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > ?2) AND e.site = ?3
AND COALESCE(en.pending, 0) = 0 AND (en.job_credits IS NULL OR en.job_credits > 0) LIMIT 1`;
// The expression is migration 0017's employers_contact_domain, character for character.
export const SQL_DOMAIN_ON_SITE = `SELECT 1 AS x FROM employers WHERE site = ?1
AND lower(substr(trim(contact_email), instr(trim(contact_email), '@') + 1)) = ?2 LIMIT 1`;

/**
 * The hint for a signed-in address on `site`, or null. `hasScopeHere` = the caller already knows whether the address
 * has active scope on this board (true: no hint, no query; false: skip that query). `intent` = the person asked for an
 * employer page (/employer/). Never throws.
 */
export async function employerScopeHint(env, { email, site, now, hasScopeHere = null, intent = false }) {
  if (!scopeHintsEnabled(env) || !email || hasScopeHere === true) return null;
  try {
    const db = env.DB;
    const linked = !!(await db.prepare(SQL_ANY_LINK).bind(email).first());
    if (!linked && !intent) return null; // a candidate: no hint
    const t = nowIso(now);
    if (hasScopeHere === null && (await db.prepare(SQL_SCOPE_ON_SITE).bind(email, t, site).first())) return null;
    const other = otherSite(site);
    if (linked) {
      if (await db.prepare(SQL_COMPANY_HERE).bind(email, site, other).first()) return { kind: 'company_here', site };
      if (await db.prepare(SQL_USABLE_ON_SITE).bind(email, t, other).first()) return { kind: 'other_site', site: other };
    }
    const d = companyDomain(email);
    if (d && (await db.prepare(SQL_DOMAIN_ON_SITE).bind(site, d).first())) return { kind: 'company_domain', site };
    return null;
  } catch (e) {
    console.error('accounts: scope_hint_failed', JSON.stringify({ site, error: (e && e.name) || 'Error' }));
    return null;
  }
}

/** The notice for a hint ('' for none), in the account page's notice style; every value escaped. */
export function scopeHintHtml(env, site, url, hint) {
  if (!hint) return '';
  if (hint.kind === 'other_site') {
    const board = boardName(hint.site);
    const href = `${boardOrigin(env, hint.site) || url.origin}/${hint.site}/account/`;
    return `<p class="note" role="status" id="employer-scope-hint"><strong>${esc(SCOPE_HINT_TEXT.other_site(board))}</strong> ${esc(SCOPE_HINT_TEXT.other_site_action(board))} <a href="${esc(href)}">Go to your account on ${esc(board)}</a>.</p>`;
  }
  if (hint.kind === 'company_domain' || hint.kind === 'company_here') {
    return `<p class="note" role="status" id="employer-scope-hint">${esc(SCOPE_HINT_TEXT.company_domain)} <a href="/${esc(site)}/contact/index.html">contact GreenJobs</a>.</p>`;
  }
  return '';
}

/** For /employer/ refusals (routes/employer.js refusedPage): the notice for a signed-in address with no scope here. */
export async function employerScopeHintHtml(env, { email, site, now, url }) {
  try {
    return scopeHintHtml(env, site, url, await employerScopeHint(env, { email, site, now, intent: true }));
  } catch {
    console.error('accounts: scope_hint_failed', JSON.stringify({ site, error: 'render' }));
    return '';
  }
}
