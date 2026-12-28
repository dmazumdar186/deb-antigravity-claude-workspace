// POST /api/apply (multipart/form-data). Order of gates:
//   origin -> content type/size -> IP rate limit (in parallel with the parse) -> honeypot -> render ts -> fields
//   -> [job lookup | email rate limit | dedupe lookup, in parallel] -> job live + apply mode (link -> 409
//   apply_externally) -> email limit verdict -> dedupe -> routing -> CV sniff (+ R2 only with CV_STORAGE=r2) -> insert
//   -> audit -> mail (dry by default) -> delivery_status.
// A duplicate (same site|job|email) returns 200 "already_received" and sends nothing.
// Latency (QA 2026-11-22 Q-PERF-APPLY, p95 993 ms): the independent reads run concurrently, and the audit rows + the
// delivery run after the answer through ctx.waitUntil (index.js passes `waitUntil`), so the request waits on 3
// round trips (rate | parse, lookups, insert) instead of 8. The one exception stays synchronous: a LIVE send of a
// CV that exists only in this request (CV_STORAGE=attach) must succeed before we answer, because the cron retry
// cannot re-attach it (failed -> row dropped, 502 delivery_failed). A deferred delivery that fails leaves the row
// 'failed' (cron retries it for 48 h, alert on the first failure), exactly as a synchronous failure did.
// The candidate's own "application sent" mail (candidate_mail.js) follows a delivery that was sent; never delays the answer.
// Signed-in candidate (G76, 28 Dec; accounts/member_apply.js): the application is linked to the account, and `saved_cv`
// (a version number) stands in for the file. An uploaded file wins; a session problem = guest apply.
// An unknown job or an external-apply job now also counts against the per-email window (it is read in parallel).

import { buildApplicationEmail, isLive } from '../mail.js';
import { afterAnswer as later, confirmApplication } from '../candidate_mail.js';
import { inboxFor } from '../site.js';
import { err, intVar, json, nowIso, sha256Hex, todayUtc, clientIp } from '../util.js';
import { cvKey, checkRenderTs, isValidEmail, normEmail, safeParam, sniffCv, validateApplication } from '../validate.js';
import { SQL_AUDIT } from './admin.js';
import { liveWhere } from '../live.js';
import { isOldPlatformUrl } from '../oldplatform.js';
import { idOfSlug } from './board.js';
import { applyMember, linkApplication, savedCv, SAVED_CV_MESSAGE } from '../accounts/member_apply.js';

export const SQL_APP_INSERT = `INSERT INTO applications (id, site, source, source_id, job_id, candidate_id, applicant_name, applicant_email, phone, cover_note, cv_key, routed_to, delivery_status, dedupe_key, submitted_at, created_at, updated_at)
VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16, ?16)
ON CONFLICT (dedupe_key) DO NOTHING`;

const FORM_OVERHEAD = 256 * 1024;

/** 'r2' only when CV_STORAGE="r2" and the CVS binding exists; otherwise 'attach' (the CV rides on the mail only). */
export function cvStorage(env) {
  return env.CV_STORAGE === 'r2' && env.CVS ? 'r2' : 'attach';
}

export function dedupeKey(site, jobId, emailNorm) {
  return sha256Hex(`${site}|${jobId}|${emailNorm}`);
}

/**
 * The job row both apply paths load (POST /api/apply and the account one-click apply): one query, with the job's
 * employer company-profile email (employers.contact_email, filled by the Strategies Recruiters import) joined in as
 * `employer_email`, so the profile fallback costs no extra D1 round trip. ?1 job id, ?2 site, ?3 today (UTC).
 */
export const SQL_APPLY_JOB = `SELECT j.id, j.site, j.title, j.apply_mode, j.apply_email, j.apply_url, e.contact_email AS employer_email
FROM jobs j LEFT JOIN employers e ON e.id = j.employer_id
WHERE j.id = ?1 AND j.site = ?2 AND ${liveWhere('j', '?3')}`;

/**
 * Pick the inbox for an email-mode application. Returns {to, fallback: null|reason, via}.
 * Order (Diana, 26 Nov: "if not, we use the email address from their company profile"):
 *   1. a valid job.apply_email (per-client address, Q8)            -> via 'apply_email', fallback null
 *   2. a valid company-profile email (job.employer_email = employers.contact_email)
 *                                                                   -> via 'company_profile_email', fallback
 *      'company_profile_email' (blank apply_email) or 'apply_email_invalid' (invalid apply_email)
 *   3. the site inbox (APPLY_INBOX_IE/UK)                           -> via 'site_inbox'; fallback 'apply_email_invalid'
 *      for an invalid apply_email, 'company_profile_email_invalid' for a blank apply_email with an invalid profile
 *      email, else the APPLY_ROUTING default (inbox -> null; consultant/advertiser -> 'apply_email_missing').
 * Any non-null fallback writes an application.route_fallback audit row (detail carries reason + via). An empty inbox
 * leaves `to` blank: the callers then fail closed (503 routing_not_configured, nothing stored).
 */
export function routeApplication(env, site, job) {
  const inbox = inboxFor(env, site);
  const own = job.apply_email;
  if (own && isValidEmail(own)) return { to: normEmail(own), fallback: null, via: 'apply_email' };
  const ownInvalid = Boolean(own);
  const profile = job.employer_email;
  if (profile && isValidEmail(profile)) {
    return { to: normEmail(profile), fallback: ownInvalid ? 'apply_email_invalid' : 'company_profile_email', via: 'company_profile_email' };
  }
  if (ownInvalid) return { to: inbox, fallback: 'apply_email_invalid', via: 'site_inbox' };
  if (profile) return { to: inbox, fallback: 'company_profile_email_invalid', via: 'site_inbox' };
  const mode = env.APPLY_ROUTING || 'inbox';
  if (mode === 'consultant' || mode === 'advertiser') return { to: inbox, fallback: 'apply_email_missing', via: 'site_inbox' };
  return { to: inbox, fallback: mode === 'inbox' ? null : 'unknown_routing', via: 'site_inbox' };
}

/** True when the job applies on an external ATS ('url' is the pre-migration-0001 spelling). */
export function isLinkMode(job) {
  // A link into the retired Strategies platform is treated as email mode (the job's address, else the inbox).
  return (job.apply_mode === 'link' || job.apply_mode === 'url') && !isOldPlatformUrl(job.apply_url);
}

/**
 * Mail-not-ready gate (audit fw2, 1 Dec): the environment is MEANT to be live (DRY_RUN "0" and LIVE_CONFIRM
 * "send-applications") but mail cannot actually leave (isLive false: sending key missing, provider not resend). A
 * mistyped LIVE_CONFIRM keeps the dry-by-default contract (accepted, 'dry_run'; release.py check-config --golive
 * refuses that value for production). With
 * CV_STORAGE="attach" the CV exists only in this request, so accepting the application would record it 'dry_run'
 * and lose the CV bytes. Both apply paths refuse with 503 mail_not_ready before anything is stored, rate-counted or
 * audited; the candidate keeps the filled form and tries again. Staging / DRY_RUN "1" is unchanged (dry_run accepted).
 */
/** Operator 4 Dec: the on-site application form needs a CV (one-click apply already requires a stored one). */
export const CV_REQUIRED_MESSAGE = 'Please attach your CV (PDF or Word, up to 5 MB).';

export const MAIL_NOT_READY_MESSAGE = "We're finishing an update. Please try again in a minute.";

export function mailNotReady(env) {
  return env.DRY_RUN === '0' && env.LIVE_CONFIRM === 'send-applications' && !isLive(env);
}

export function mailNotReadyResponse(extra = {}) {
  return json({ error: 'mail_not_ready', message: MAIL_NOT_READY_MESSAGE }, 503, { ...extra, 'Retry-After': '60' });
}

function field(form, name) {
  const v = form.get(name);
  return typeof v === 'string' ? v : v === null ? undefined : '';
}

export async function apply(ctx) {
  const { env, site, now, request, cors, rate, mailer } = ctx;
  const ct = request.headers.get('Content-Type') || '';
  if (!ct.toLowerCase().startsWith('multipart/form-data')) return err('unsupported_media_type', 415, cors);
  const maxCv = intVar(env, 'MAX_CV_BYTES', 5 * 1024 * 1024);
  const len = Number(request.headers.get('Content-Length') || 0);
  if (len > maxCv + FORM_OVERHEAD) return err('cv_too_large', 413, cors);
  if (mailNotReady(env)) {
    console.error('apply: mail_not_ready', site);
    return mailNotReadyResponse(cors);
  }

  const limit = intVar(env, 'RATE_APPLY_PER_10MIN', 5);
  const nowMs = now.getTime();
  const ipKey = await sha256Hex(clientIp(request));
  const form = await request.formData().catch(() => null);
  if (!form) return err('invalid_form', 400, cors);
  // CV required (operator 4 Dec): a form with no CV file is refused before the rate counters, so a candidate who
  // forgot the file is not locked out of the retry by the 5 / 10 min limit.
  const cvPart = form.get('cv');
  const hasCv = cvPart && typeof cvPart === 'object' && typeof cvPart.arrayBuffer === 'function' && (cvPart.size > 0 || cvPart.name);
  const member = await applyMember(ctx, form);
  const savedV = hasCv ? '' : field(form, 'saved_cv') || '';
  if (!hasCv && !savedV) return json({ error: 'cv_required', message: CV_REQUIRED_MESSAGE, fields: ['cv'] }, 400, cors);
  const saved = savedV ? await savedCv(env, member, savedV, site) : null;
  if (savedV && !saved) return json({ error: 'saved_cv_unavailable', message: SAVED_CV_MESSAGE, fields: ['cv'] }, 400, cors);
  if (!(await rate(env, { scope: 'apply-ip', key: ipKey, limit, windowSec: 600, nowMs, binding: env.APPLY_LIMITER }))) {
    return err('rate_limited', 429, { ...cors, 'Retry-After': '600' });
  }
  if ((field(form, 'website') || '') !== '') return err('rejected', 400, cors);
  const ts = checkRenderTs(field(form, 'ts'), nowMs);
  if (!ts.ok) return err(ts.error, 400, cors);

  const v = validateApplication({
    name: field(form, 'name'),
    email: field(form, 'email'),
    phone: field(form, 'phone'),
    cover_note: field(form, 'cover_note'),
    consent: field(form, 'consent'),
  });
  if (!v.ok) return json({ error: 'invalid_input', fields: v.errors }, 400, cors);

  // The static boards render the page id ('11501460', 'gaia-9360'); the Worker's own pages render the D1 id
  // ('ie:strat:11501460'). Both name the same job: a page id is mapped with the board route's idOfSlug (eye r2 N1).
  const rawId = field(form, 'job_id') || '';
  const jid = safeParam(rawId.includes(':') ? rawId : idOfSlug(site, rawId) || '');
  if (!jid.ok) return err('invalid_id', 400, cors);
  // jobs.id = ?1 is an exact match, so job.id === jid.value: the dedupe key can be computed before the job row arrives.
  const [emailKey, dkey] = await Promise.all([sha256Hex(v.value.email), dedupeKey(site, jid.value, v.value.email)]);
  const [job, emailOk, dup] = await Promise.all([
    env.DB.prepare(SQL_APPLY_JOB)
      .bind(jid.value, site, nowIso(now))
      .first(),
    rate(env, { scope: 'apply-email', key: emailKey, limit, windowSec: 600, nowMs, binding: env.APPLY_LIMITER }),
    env.DB.prepare('SELECT id FROM applications WHERE dedupe_key = ?1').bind(dkey).first(),
  ]);
  if (!job) return err('job_not_found', 404, cors);
  if (isLinkMode(job)) return json({ error: 'apply_externally', apply_url: job.apply_url }, 409, cors);
  if (!emailOk) return err('rate_limited', 429, { ...cors, 'Retry-After': '600' });
  if (dup) return json({ ok: true, status: 'already_received' }, 200, cors);

  const route = routeApplication(env, site, job);
  if (!route.to || !isValidEmail(route.to)) {
    console.error('apply: routing_not_configured', site);
    return err('routing_not_configured', 503, cors);
  }

  // CV: REQUIRED (operator 4 Dec): no file, or the browser's unnamed empty part, is refused with cv_required before
  // anything is stored; validated (size, magic bytes) and ATTACHED to the application mail (eye r3 R3-1). Nothing is persisted unless CV_STORAGE="r2" AND an R2 binding (CVS) exists; then the key is built from
  // site/date/uuid only (never the client file name). Only metadata (type, size) is ever logged, never content.
  let cv = null;
  const file = form.get('cv');
  // A zero-byte file the candidate chose is refused, never silently treated as "no CV" (#6). The one exception
  // is the unnamed empty part a browser sends for an optional file input left blank: that is genuinely no CV.
  if (file && typeof file === 'object' && typeof file.arrayBuffer === 'function' && file.size === 0 && file.name) {
    return err('cv_empty', 400, cors);
  }
  if (!saved && (!file || typeof file !== 'object' || typeof file.arrayBuffer !== 'function' || file.size === 0)) {
    return json({ error: 'cv_required', message: CV_REQUIRED_MESSAGE, fields: ['cv'] }, 400, cors);
  }
  if (saved || (file && typeof file === 'object' && typeof file.arrayBuffer === 'function' && file.size > 0)) {
    if (!saved && file.size > maxCv) return err('cv_too_large', 413, cors);
    const bytes = saved ? saved.bytes : new Uint8Array(await file.arrayBuffer());
    if (bytes.length > maxCv) return err('cv_too_large', 413, cors);
    const kind = saved ? { ext: saved.ext, type: saved.type } : sniffCv(bytes);
    if (!kind) return err('cv_type', 415, cors);
    const store = cvStorage(env);
    cv = { ...kind, bytes, size: bytes.length, key: store === 'r2' ? cvKey(site, now, crypto.randomUUID(), kind.ext) : null };
    if (cv.key) await env.CVS.put(cv.key, bytes, { httpMetadata: { contentType: kind.type } });
    console.log('apply: cv', JSON.stringify({ site, type: kind.ext, bytes: cv.size, storage: store, dry_run: !isLive(env) }));
  }

  const appId = `${site}:apply:${crypto.randomUUID()}`;
  const ts2 = nowIso(now);
  const res = await env.DB.prepare(SQL_APP_INSERT)
    .bind(appId, site, 'apply', null, job.id, null, v.value.name, v.value.email, v.value.phone, v.value.cover_note,
      cv ? cv.key : null, route.to, 'pending', dkey, ts2, ts2)
    .run();
  if (!res.meta || res.meta.changes === 0) {
    // Lost a race with an identical submit: keep the first, drop this CV.
    if (cv && cv.key) await env.CVS.delete(cv.key);
    return json({ ok: true, status: 'already_received' }, 200, cors);
  }

  await linkApplication(env, appId, member, v.value.email, now);
  const requestId = request.headers.get('cf-ray') || appId;
  const present = ['job_id', 'name', 'email', 'phone', 'cover_note', 'consent'].filter((k) => field(form, k));
  if (cv) present.push('cv');
  const audits = [
    env.DB.prepare(SQL_AUDIT).bind(ts2, 'public', 'application.create', 'application', appId, requestId, JSON.stringify({ fields: present, flags: v.flags })),
  ];
  if (route.fallback) {
    audits.push(env.DB.prepare(SQL_AUDIT).bind(ts2, 'public', 'application.route_fallback', 'application', appId, requestId, JSON.stringify({ reason: route.fallback, via: route.via, routing: env.APPLY_ROUTING || 'inbox' })));
  }
  const afterAnswer = async () => {
    await env.DB.batch(audits);
    return deliverApplication(ctx.env, mailer, appId, job, cv, now);
  };
  const live = isLive(env);
  if (ctx.waitUntil && !(live && cv && !cv.key)) {
    ctx.waitUntil(afterAnswer().then((s) => confirmApplication(env, mailer, appId, s, now)).catch((e) => console.error('apply: deferred delivery error', appId, e && e.name ? e.name : 'Error')));
    return json({ ok: true, status: 'received', delivery: live ? 'queued' : 'dry_run' }, 201, cors);
  }
  const status = await afterAnswer();
  if (status === 'failed' && cv && !cv.key) {
    // The CV exists only in this request: a cron retry could not attach it. Drop the row (the audit rows stay) so the
    // candidate can send again, and say so loudly instead of answering "queued".
    await env.DB.prepare('DELETE FROM applications WHERE id = ?1').bind(appId).run();
    return err('delivery_failed', 502, cors);
  }
  await later(ctx.waitUntil, () => confirmApplication(env, mailer, appId, status, now));
  return json({ ok: true, status: 'received', delivery: status === 'failed' ? 'queued' : status }, 201, cors);
}

/** Send one stored application and record its delivery_status. Used by POST /api/apply and the cron retry. */
export async function deliverApplication(env, mailer, appId, job, cv, now) {
  const app = await env.DB.prepare('SELECT a.id, a.applicant_name, a.applicant_email, a.phone, a.cover_note, a.routed_to, a.submitted_at, (SELECT m.job_ref FROM job_strategies_meta m WHERE m.job_id = a.job_id) AS job_ref FROM applications a WHERE a.id = ?1').bind(appId).first();
  if (!app) return 'failed';
  const payload = buildApplicationEmail(env, { app, job, cv });
  const r = await mailer.deliver(env, env.DB, payload, { idempotencyKey: appId, now, kind: 'application' });
  await env.DB.prepare("UPDATE applications SET delivery_status = ?2, updated_at = ?3 WHERE id = ?1 AND delivery_status IN ('pending','failed')")
    .bind(appId, r.status === 'refused' ? 'dry_run' : r.status, nowIso(now))
    .run();
  if (r.status === 'failed') console.error('apply: delivery_failed', appId, r.reason || '');
  return r.status;
}
