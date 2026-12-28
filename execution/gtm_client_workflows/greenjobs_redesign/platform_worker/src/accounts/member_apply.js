// G76 (28 Dec 2026): what a signed-in candidate's application adds to the guest one (routes/apply.js, routes.js applyStored).
// Rule: this only ever ADDS. No session, a session problem or a thrown error = guest apply, never a refused application.

import { accountsEnabled, csrfFor, currentSession, cvStore, readCookie, sameOrigin } from './core.js';
import { nowIso, safeEqual } from '../util.js';

export const SAVED_CV_MESSAGE = 'Your saved CV could not be used. Please attach a CV file (PDF or Word, up to 5 MB).';

/**
 * The account behind a POST /api/apply, or null (= guest). The same checks as every account POST: same origin, live
 * session, CSRF token of that session; plus the session must have been opened on the job's own board.
 * A guest (no session cookie or no csrf field) costs no database read.
 */
export async function applyMember({ env, site, now, request }, form) {
  try {
    const csrf = form.get('csrf');
    if (typeof csrf !== 'string' || !csrf || !accountsEnabled(env) || !readCookie(request) || !sameOrigin(request)) return null;
    const sess = await currentSession(request, env, now);
    if (!sess || sess.site !== site) return null;
    return (await safeEqual(csrf.slice(0, 100), await csrfFor(env, sess.sessionHash))) ? sess.account : null;
  } catch (e) {
    console.error('apply: session ignored', e && e.name ? e.name : 'Error');
    return null;
  }
}

/**
 * The member's saved CV by VERSION NUMBER (never a storage key), looked up inside their own account: not deleted, and not
 * one known to belong to the other board (no account_cv_sites row = board unknown, stored before 0018: allowed). Null = unusable.
 */
export async function savedCv(env, member, version, site) {
  if (!member || !/^[1-9]\d{0,5}$/.test(version)) return null;
  try {
    const row = await env.DB.prepare(`SELECT c.store_key, c.ext, c.content_type FROM account_cvs c
      LEFT JOIN account_cv_sites s ON s.account_id = c.account_id AND s.version = c.version
      WHERE c.account_id = ?1 AND c.version = ?2 AND c.status IN ('current','previous') AND (s.site IS NULL OR s.site = ?3)`).bind(member.id, Number(version), site).first();
    const store = row && cvStore(env);
    const bytes = store ? await store.get(row.store_key) : null;
    return bytes && bytes.length ? { ext: row.ext, type: row.content_type, bytes } : null;
  } catch (e) {
    console.error('apply: saved CV not readable', e && e.name ? e.name : 'Error');
    return null;
  }
}

/**
 * Link a stored application to its account (application_accounts; applications.candidate_id points at the older candidates
 * table). Only when the application carries the account's own address: an application made for somebody else's address is
 * that person's data, and a link would block their erasure (accounts/erase.js, ambiguous_match). A failure is logged only.
 */
export async function linkApplication(env, appId, member, email, now) {
  if (!member || member.email_norm !== email) return;
  try {
    await env.DB.prepare("INSERT INTO application_accounts (application_id, account_id, linked_by, linked_at) VALUES (?1, ?2, 'email', ?3) ON CONFLICT (application_id) DO NOTHING")
      .bind(appId, member.id, nowIso(now)).run();
  } catch (e) {
    console.error('apply: application not linked to its account', appId, e && e.name ? e.name : 'Error');
  }
}
