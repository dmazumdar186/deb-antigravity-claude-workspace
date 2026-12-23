// Staff erasure of ONE candidate account (GDPR Art. 17 request handled by staff), index.js admin(): staff only, never
// a service token; the same Access JWT + STAFF_EMAILS check, CSRF (same-origin Origin), JSON body and Idempotency-Key
// as every other admin write.
//
//   POST /api/admin/candidates/erase  {email, account_id?}
//        Preview (writes nothing): the single matching account id, the edition(s) it lives on, counts of dependent
//        records, what would be erased vs retained, refusal reasons, and a confirm_token (10 minutes, HMAC bound to the
//        staff member, this site, the account id and the email) when nothing refuses.
//   POST /api/admin/candidates/erase  {email, account_id, confirm_token, apply: true}
//        Erase: the email is re-typed and must match the account exactly; the token must be this staff member's, for
//        this account and site, and unexpired. Exactly one account per call, no wildcard, no bulk.
//
// Refused (409 erase_refused, with reasons): an employer login or recruiter identity, a staff address (STAFF_EMAILS),
// an account that also lives on the other edition (cross_site_account: one tenant per call), more than one account
// tied to the email (ambiguous_match). 404 when no live account on THIS site matches. No legal-hold column exists in
// the schema (checked 2026-12-15); add the check here if one is ever introduced.
//
// Erased: account PII (deleteAccount: profile, sessions, sign-in tokens, passwords, login names, saved jobs, CVs in
// storage, alerts, candidate rows), the person's applications anonymised in place (name, email, phone, cover note, CV
// key, candidate link, dedupe key), application files (R2 objects + rows), screening answers, account links, imported
// source rows of those applications, newsletter subscription, signup payloads, employer CV-folder entries, the address
// on recovery tickets. Retained: the anonymised application rows (employers' applicant counts and job statistics read
// them), the accounts row as a 'deleted' tombstone with no PII, list suppression hashes (so a re-import never mails the
// person again), consent timestamps (account_registrations, no PII), hash-only mail events, and the audit log.
// One audit row per call that reaches execution: account id, counts and outcome; never the email or a name.

import { readJson, SQL_AUDIT } from '../routes/admin.js';
import { err, json, nowIso, safeEqual, sha256Hex } from '../util.js';
import { isValidEmail, normEmail } from '../validate.js';
import { accountKey, cvStore, emailHash } from './core.js';
import { deleteAccount } from './routes.js';
import { suppress } from '../listmail/core.js';

export const ERASE_PATH = '/api/admin/candidates/erase';
export const CONFIRM_TTL_MS = 10 * 60 * 1000;
const ACCT_RE = /^acct:[0-9a-f]{24}$/;
const TOKEN_RE = /^(\d{13})\.([0-9a-f]{64})$/;
const ERASED_NAME = 'Erased candidate';
const ERASED_EMAIL = 'erased@erased.invalid';
const ERASED_ROW = '{"erased":true}';
const SITES = ['ie', 'uk'];
const enc = new TextEncoder();

async function hmacHex(secret, text) {
  const key = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const sig = new Uint8Array(await crypto.subtle.sign('HMAC', key, enc.encode(text)));
  return [...sig].map((b) => b.toString(16).padStart(2, '0')).join('');
}

const tokenText = ({ site, actor, aid, eh, exp }) => `gj-erase|${site}|${actor}|${aid}|${eh}|${exp}`;

async function issueConfirm(env, b) {
  return `${b.exp}.${await hmacHex(accountKey(env), tokenText(b))}`;
}

/** 'ok' | 'invalid' | 'expired'. The signature is checked before the expiry, so a forged token never learns more. */
async function checkConfirm(env, token, b, now) {
  const m = typeof token === 'string' ? TOKEN_RE.exec(token) : null;
  if (!m) return 'invalid';
  const exp = Number(m[1]);
  const want = await hmacHex(accountKey(env), tokenText({ ...b, exp }));
  if (!(await safeEqual(m[2], want))) return 'invalid';
  if (now.getTime() > exp) return 'expired';
  return 'ok';
}

const ids = (rows, k = 'id') => rows.map((r) => r[k]);
const inList = (col) => `${col} IN (SELECT value FROM json_each(?1))`;

/** Distinct live accounts tied to this address: by its own email, or through imported application links. */
async function matches(db, email) {
  const own = (await db.prepare("SELECT id FROM accounts WHERE email_norm = ?1 AND status <> 'deleted'").bind(email).all()).results;
  const linked = (await db.prepare(`SELECT DISTINCT aa.account_id AS id FROM application_accounts aa JOIN applications a ON a.id = aa.application_id
      JOIN accounts ac ON ac.id = aa.account_id WHERE a.applicant_email = ?1 AND ac.status <> 'deleted'`).bind(email).all()).results;
  return [...new Set([...ids(own), ...ids(linked)])];
}

/** The editions an account (and the address typed for it) appears on. */
async function sitesOf(db, aid, email, apps) {
  // One table per statement: Cloudflare D1 refuses a compound SELECT with more than 5 terms
  // ("too many terms in compound SELECT"), and local SQLite does not, so a UNION here passes tests and fails live.
  const byAccount = ['account_sources', 'account_registrations', 'account_cv_sites'];
  const byEmail = ['candidates', 'alert_subscriptions', 'newsletter_subscribers'];
  const siteRows = [];
  for (const t of byAccount) siteRows.push(...(await db.prepare(`SELECT DISTINCT site FROM ${t} WHERE account_id = ?1`).bind(aid).all()).results);
  for (const t of byEmail) siteRows.push(...(await db.prepare(`SELECT DISTINCT site FROM ${t} WHERE email_norm = ?1`).bind(email).all()).results);
  return [...new Set([...ids(siteRows, 'site'), ...apps.map((a) => a.site)])].filter((s) => SITES.includes(s)).sort();
}

const appsOf = async (db, aid, email) => (await db.prepare(`SELECT id, site, cv_key FROM applications
      WHERE id IN (SELECT application_id FROM application_accounts WHERE account_id = ?1) OR applicant_email = ?2
         OR candidate_id IN (SELECT id FROM candidates WHERE email_norm = ?2) ORDER BY id`).bind(aid, email).all()).results;

// CV-folder entries of this person: by account, or imported before the account existed (account_id NULL, matched by the
// candidate's source id on the folder's own edition; accounts_import.py cv_folders).
const CV_FOLDER_WHERE = `account_id = ?1 OR (account_id IS NULL AND candidate_source_id IS NOT NULL AND EXISTS (
      SELECT 1 FROM account_sources s JOIN employer_cv_folders f ON f.id = employer_cv_folder_items.folder_id AND f.site = s.site
      WHERE s.account_id = ?1 AND s.kind = 'candidate' AND s.source_id = employer_cv_folder_items.candidate_source_id))`;

/** Everything the erasure would touch, the editions the person appears on, and why it must be refused (if at all). */
async function plan(env, account, email) {
  const db = env.DB;
  const aid = account.id;
  const eh = await emailHash(email);
  const apps = await appsOf(db, aid, email);
  const appIds = JSON.stringify(ids(apps));
  const files = (await db.prepare(`SELECT application_id, store_key FROM application_files WHERE ${inList('application_id')}`).bind(appIds).all()).results;
  const one = async (sql, ...p) => Number((await db.prepare(sql).bind(...p).first('n')) || 0);
  const sites = await sitesOf(db, aid, email, apps);
  const counts = {
    applications: apps.length,
    application_files: files.length,
    application_answers: await one(`SELECT COUNT(*) AS n FROM application_answers WHERE ${inList('application_id')}`, appIds),
    application_source_rows: await one(`SELECT COUNT(*) AS n FROM strategies_source_rows WHERE ${inList('target_id')}`, appIds),
    application_cv_objects: apps.filter((a) => a.cv_key).length + files.filter((f) => f.store_key).length,
    account_cvs: await one("SELECT COUNT(*) AS n FROM account_cvs WHERE account_id = ?1 AND status <> 'deleted'", aid),
    sessions: await one('SELECT COUNT(*) AS n FROM account_sessions WHERE account_id = ?1', aid),
    login_tokens: await one('SELECT COUNT(*) AS n FROM account_login_tokens WHERE account_id = ?1', aid),
    passwords: await one('SELECT COUNT(*) AS n FROM account_passwords WHERE account_id = ?1', aid),
    saved_jobs: await one('SELECT COUNT(*) AS n FROM account_saved_jobs WHERE account_id = ?1', aid),
    profile_fields: await one('SELECT COUNT(*) AS n FROM account_profile_fields WHERE account_id = ?1', aid),
    alerts: await one('SELECT COUNT(*) AS n FROM alert_subscriptions WHERE email_norm = ?1', email),
    newsletter: await one('SELECT COUNT(*) AS n FROM newsletter_subscribers WHERE email_norm = ?1', email),
    candidate_rows: await one('SELECT COUNT(*) AS n FROM candidates WHERE email_norm = ?1', email),
    cv_folder_items: await one(`SELECT COUNT(*) AS n FROM employer_cv_folder_items WHERE ${CV_FOLDER_WHERE}`, aid),
    signups: await one('SELECT COUNT(*) AS n FROM account_signups WHERE email_hash = ?1', eh),
  };
  const refusals = [];
  const staff = String(env.STAFF_EMAILS || '').split(',').map((e) => e.trim().toLowerCase()).filter(Boolean);
  if (staff.includes(email)) refusals.push('staff_account');
  const employer = (await one("SELECT COUNT(*) AS n FROM account_sources WHERE account_id = ?1 AND kind = 'employer'", aid))
    + (await one('SELECT COUNT(*) AS n FROM employer_accounts WHERE email_norm = ?1', email))
    + (await one('SELECT COUNT(*) AS n FROM employer_registrations WHERE account_id = ?1 OR email_norm = ?2', aid, email));
  if (employer) refusals.push('employer_account');
  const foreign = await one(`SELECT COUNT(*) AS n FROM application_accounts WHERE ${inList('application_id')} AND account_id <> ?2`, appIds, aid);
  if (foreign) refusals.push('ambiguous_match');
  return { apps, files, sites, counts, refusals, eh };
}

const ERASES = ['account profile and sign-in data', 'sessions and sign-in links', 'stored CVs (account and applications)', 'application name, email, phone, cover note, CV link',
  'application files and screening answers', 'imported source rows of those applications', 'job alerts, newsletter subscription, signup payloads', 'employer CV-folder entries', 'address on recovery tickets'];
const RETAINS = ['anonymised application rows (employer applicant counts and job statistics)', 'accounts row as a deleted tombstone without PII',
  'list suppression hashes (no re-mailing after a re-import)', 'consent timestamps without PII', 'hash-only mail delivery events', 'audit log'];

/** POST /api/admin/candidates/erase (staff only: index.js refuses a service token before calling this). */
export async function eraseCandidate(ctx) {
  const { env, site, now, actor, idemKey } = ctx;
  const db = env.DB;
  if (!accountKey(env)) return err('auth_unavailable', 503);
  const rb = await readJson(ctx.request);
  if (!rb.ok) return rb.res;
  const b = rb.body;
  const bad = [];
  if (typeof b.email !== 'string' || !isValidEmail(b.email) || /[*%?]/.test(b.email)) bad.push('email');
  if (b.account_id !== undefined && (typeof b.account_id !== 'string' || !ACCT_RE.test(b.account_id))) bad.push('account_id');
  const execute = b.apply === true;
  if (execute) {
    if (typeof b.account_id !== 'string') bad.push('account_id');
    if (typeof b.confirm_token !== 'string') bad.push('confirm_token');
  }
  if (bad.length) return json({ error: 'invalid_input', fields: [...new Set(bad)] }, 400);
  const email = normEmail(b.email);

  const found = await matches(db, email);
  if (found.length === 0) return err('not_found', 404);
  // tenant isolation first: an account not on this site is 404 before any 409, so no host learns of another edition
  for (const id of found) if (!(await sitesOf(db, id, email, await appsOf(db, id, email))).includes(site)) return err('not_found', 404);
  if (found.length > 1) return json({ error: 'erase_refused', reasons: ['ambiguous_match'], matches: found.length }, 409);
  const aid = found[0];
  if (b.account_id !== undefined && b.account_id !== aid) return err('account_mismatch', 409);
  const account = await db.prepare('SELECT id, email_norm, status FROM accounts WHERE id = ?1').bind(aid).first();
  // exact identity: the typed address must be the account's own (an address only linked through applications is not)
  if (!account || !account.email_norm || !(await safeEqual(account.email_norm, email))) return err('account_mismatch', 409);
  const p = await plan(env, account, email);
  // one tenant per call: the account must live only on this site
  if (!p.sites.includes(site)) return err('not_found', 404);
  if (p.sites.some((s) => s !== site)) p.refusals.push('cross_site_account');
  const view = { account_id: aid, status: account.status, sites: p.sites, counts: p.counts, erases: ERASES, retains: RETAINS };

  if (!execute) {
    if (p.refusals.length) return json({ error: 'erase_refused', dry_run: true, reasons: p.refusals, ...view }, 409);
    const exp = now.getTime() + CONFIRM_TTL_MS;
    const confirm_token = await issueConfirm(env, { site, actor, aid, eh: p.eh, exp });
    return json({ dry_run: true, ...view, confirm_token, confirm_expires_at: nowIso(new Date(exp)) });
  }

  const tok = await checkConfirm(env, b.confirm_token, { site, actor, aid, eh: p.eh }, now);
  if (tok !== 'ok') return err(tok === 'expired' ? 'confirm_expired' : 'confirm_invalid', 403);
  const t = nowIso(now);
  if (p.refusals.length) {
    await db.prepare(SQL_AUDIT).bind(t, actor, 'account.erase_refused', 'account', aid, idemKey, JSON.stringify({ outcome: 'refused', reasons: p.refusals })).run();
    return json({ error: 'erase_refused', reasons: p.refusals, ...view }, 409);
  }

  // Storage first (fail loud): a retry converges, and no object is ever left without the row that points at it.
  const keys = [...p.apps.map((a) => a.cv_key), ...p.files.map((f) => f.store_key)].filter(Boolean);
  if (keys.length && !(env.CVS && typeof env.CVS.delete === 'function')) return err('cv_storage_unavailable', 503);
  // deleteAccount needs the account CV store; check it now, so a misconfigured store deletes nothing at all
  if (p.counts.account_cvs && !cvStore(env)) return err('cv_storage_unavailable', 503);
  for (const k of keys) await env.CVS.delete(k);

  const appIds = JSON.stringify(ids(p.apps));
  const erasedSha = await sha256Hex(ERASED_ROW);
  const extra = [
    db.prepare(`UPDATE applications SET applicant_name = ?2, applicant_email = ?3, phone = NULL, cover_note = NULL, cv_key = NULL, candidate_id = NULL,
      dedupe_key = 'erased:' || id, updated_at = ?4 WHERE ${inList('id')}`).bind(appIds, ERASED_NAME, ERASED_EMAIL, t),
    db.prepare(`DELETE FROM application_files WHERE ${inList('application_id')}`).bind(appIds),
    db.prepare(`DELETE FROM application_answers WHERE ${inList('application_id')}`).bind(appIds),
    db.prepare(`DELETE FROM application_accounts WHERE ${inList('application_id')} OR account_id = ?2`).bind(appIds, aid),
    db.prepare(`UPDATE strategies_source_rows SET row_json = ?2, row_sha256 = ?3 WHERE ${inList('target_id')}`).bind(appIds, ERASED_ROW, erasedSha),
    db.prepare('DELETE FROM newsletter_subscribers WHERE email_norm = ?1').bind(email),
    db.prepare(`DELETE FROM employer_cv_folder_items WHERE ${CV_FOLDER_WHERE}`).bind(aid),
    db.prepare('DELETE FROM account_signups WHERE email_hash = ?1').bind(p.eh),
    db.prepare('UPDATE account_recoveries SET new_email_norm = NULL WHERE account_id = ?1').bind(aid),
  ];
  const detail = { outcome: 'erased', site, counts: p.counts };
  const auditStmt = db.prepare(SQL_AUDIT).bind(t, actor, 'account.erase', 'account', aid, idemKey, JSON.stringify(detail));
  if (!(await deleteAccount(env, account, now, actor, { extra, auditStmt }))) return err('cv_storage_unavailable', 503);
  // deleteAccount suppresses alerts; the newsletter gets the same hash-only mark so a re-import never re-subscribes.
  for (const s of SITES) await suppress(db, s, email, 'newsletter_unsubscribed', now);
  return json({ erased: true, ...view, status: 'deleted' });
}
