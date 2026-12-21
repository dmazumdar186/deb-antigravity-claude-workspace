// Employer self-posting. Behind EMPLOYER_POSTING_ENABLED ("0" = every /employer and /api/employer path is 404). ON at
// the switch in staging and production (operator ruling 2026-11-21: customers see no change; employers keep posting).
//
// Auth: the same Cloudflare Access JWT check as staff (verifyAccessJwt: RS256, JWKS, aud, iss, exp, nbf).
// Authorisation: staff (STAFF_EMAILS) see and edit everything on the site; anyone else must have an active,
// unexpired employer_accounts row mapping their email to an employer row OF THIS SITE (the board allow-list).
// Scope: list / create / edit / close only jobs whose employer_id is in that set; another employer's job -> 403.
//   GET  /employer/                       posting page (the staff console's page, pointed at /api/employer)
//   GET  /api/employer/jobs               own jobs on this site
//   POST /api/employer/jobs               create ({employer_id} needed only when the email maps to several)
//   PUT  /api/employer/jobs/:id           edit (admin.js editJob after the scope check: version lock, audit)
//   POST /api/employer/jobs/:id/close     close (admin.js closeJob after the scope check)
//   POST /api/employer/jobs/:id/promote   Featured / Premium within allowance (accounts/entitlements.js, migration 0007)
//   GET  /employer/tools/, /api/employer/entitlements, /api/employer/cvs[/:account]   balances + CV search (same module)
//   GET  /employer/applications/[?job=ID], /api/employer/jobs/:id/applications, /api/employer/applications/:id/files/:n
//        past and new applicants per job (live AND closed jobs: every imported job stays in its employer's console),
//        /api/employer/application-files/manifest (staff): routes/applications.js, read only (migration 0009)
//   GET  /api/employer/jobs?offset=N          own jobs, 200 per page (next_offset), each with its views, searches and
//        application counts as the Strategies Job Manager shows them (U-S2): imported baseline (job_strategies_meta,
//        migration 0009) + counted since the switch (job_counters / applications, migration 0010)
// Migration 0010 (2026-11-22), staff (Access) may use every path below for any employer of the site (?employer=ID):
//   GET  /employer/credits/, /api/employer/credit-history[?employer=ID]     job / CV credit usage per month (E19):
//        imported history (employer_credit_history) + usage since the switch (employer_entitlement_ledger)
//   GET  /employer/folders/, /api/employer/folders[/:id]                    saved-candidate folders, "Manage Folders" (E21)
//   POST /api/employer/folders {name}  PUT /api/employer/folders/:id {name}  POST /api/employer/folders/:id/delete
//   POST /api/employer/folders/:id/items {account_id, note}  POST /api/employer/folders/:id/items/remove {item_key}
//   A recruiter whose Recruiters row is Pending (employer_entitlements.pending = 1, imported by accounts_import.py)
//   is refused (403 pending_approval) until staff approve it (pending = 0 in the staff allowances console) (E17).
// Job credits: an employer-posted job uses one JobCredit (NULL = not metered); staff never pay.
// Also (operator ruling 2026-11-21, migration 0006): an employer user signed in with the one-time email link
// (/{site}/account/, accounts/core.js session cookie) is authorised exactly as an Access identity with that email:
// the same employer_accounts scope; never staff (staff are Access only).
// Writes need the same CSRF (same-origin Origin), JSON content type and Idempotency-Key as the staff console.

import { verifyAccessJwt } from '../auth.js';
import { clientIp, CONSOLE_CSP, csvList, err, intVar, json, nowIso, SECURITY_HEADERS, todayUtc, UUID_RE, uuidFromSeed } from '../util.js';
import { safeParam, validateJob } from '../validate.js';
import * as Q from '../sql_0003.js';
import { closeJob, editJob, parseJobId, publicUrl, readJson, SQL_AUDIT, titleQuery, TITLE_MATCH } from './admin.js';
import { boardOrigin, wantsHtml } from '../formpage.js';
import { SQL_FACETS_UPSERT, consoleFacets, facetsParams, validatePicks } from '../facets.js';
import { consoleAsset, consoleHtml } from './console.js';
import { accountsEnabled, currentSession, staffAddress } from '../accounts/core.js';
import { htmlPage } from '../accounts/routes.js';
import { employerScopeHintHtml } from '../accounts/scope_hints.js';
import { candidateFolderAddAllowed, cvAccessActive, employerEntitlementRoute, entitlementRow, folderVisibleIds, promoteJob } from '../accounts/entitlements.js';
import { jobCreditGate, jobCreditSpend } from '../accounts/job_credit.js';
import { employerApplicationsRoute } from './applications.js';

const JOB_PATH = /^\/api\/employer\/jobs\/([^/]+)$/;
const CLOSE_PATH = /^\/api\/employer\/jobs\/([^/]+)\/close$/;
const PROMOTE_PATH = /^\/api\/employer\/jobs\/([^/]+)\/promote$/;
// B3 D1: the posting page reuses the staff console, which always sends workplace, featured, sites and region_by_site.
const CREATABLE = new Set(['title', 'employer', 'employer_id', 'location', 'region', 'regions', 'region_by_site', 'regions_by_site', 'sites', 'workplace', 'featured', 'job_type', 'description', 'summary', 'sal_min', 'sal_max', 'currency', 'period', 'sal_text', 'sectors', 'apply_mode', 'apply_email', 'apply_url', 'closing', 'status']);

export function employerPostingEnabled(env) {
  return env.EMPLOYER_POSTING_ENABLED === '1';
}

/** {ok, email, staff, employers: [{employer_id, name}]} or {ok:false, status, code}. */
// E17: employers whose Recruiters row is Pending (awaiting GreenJobs approval) are not usable until staff approve.
async function approvedOnly(db, results) {
  if (!results.length) return { employers: results, pending: false };
  const ids = JSON.stringify(results.map((r) => r.employer_id));
  const { results: p } = await db.prepare(
    'SELECT employer_id FROM employer_entitlements WHERE pending = 1 AND employer_id IN (SELECT value FROM json_each(?1))',
  ).bind(ids).all();
  // 0020: a company staff disabled cannot post either (it is not "pending": the answer stays 403 forbidden)
  const { results: off } = await db.prepare(
    'SELECT employer_id FROM employer_status WHERE disabled = 1 AND employer_id IN (SELECT value FROM json_each(?1))',
  ).bind(ids).all();
  const held = new Set(p.map((r) => r.employer_id));
  const disabled = new Set(off.map((r) => r.employer_id));
  const employers = results.filter((r) => !held.has(r.employer_id) && !disabled.has(r.employer_id));
  return { employers, pending: held.size > 0 && !employers.length };
}

export async function authenticateEmployer(request, env, { getKey, nowMs, site }) {
  const token = request.headers.get('Cf-Access-Jwt-Assertion');
  if (!token) {
    const sess = accountsEnabled(env) ? await currentSession(request, env, new Date(nowMs)) : null;
    if (!sess) return { ok: false, status: 401, code: 'unauthenticated' };
    const { results } = await env.DB.prepare(Q.EMPLOYER_SCOPE).bind(sess.account.email_norm, nowIso(new Date(nowMs)), site).all();
    if (!results.length) return { ok: false, status: 403, code: 'forbidden', email: sess.account.email_norm };
    const ap = await approvedOnly(env.DB, results);
    if (!ap.employers.length) return { ok: false, status: 403, code: ap.pending ? 'pending_approval' : 'forbidden', email: sess.account.email_norm };
    return { ok: true, email: sess.account.email_norm, staff: false, employers: ap.employers, via: 'account' };
  }
  const r = await verifyAccessJwt(token, env, { getKey, nowMs });
  if (!r.ok) {
    if (r.reason === 'not_configured' || r.reason === 'jwks_unavailable') return { ok: false, status: 503, code: 'auth_unavailable' };
    return { ok: false, status: 401, code: 'unauthenticated' };
  }
  if (r.service || !r.email) return { ok: false, status: 403, code: 'forbidden' }; // service tokens never post as an employer
  const staff = csvList(env.STAFF_EMAILS).map((e) => e.toLowerCase()).includes(r.email);
  if (staff) return { ok: true, email: r.email, staff: true, employers: [] };
  const { results } = await env.DB.prepare(Q.EMPLOYER_SCOPE).bind(r.email, nowIso(new Date(nowMs)), site).all();
  if (!results.length) return { ok: false, status: 403, code: 'forbidden', email: r.email };
  const ap = await approvedOnly(env.DB, results);
  if (!ap.employers.length) return { ok: false, status: 403, code: ap.pending ? 'pending_approval' : 'forbidden', email: r.email };
  return { ok: true, email: r.email, staff: false, employers: ap.employers };
}

async function jobInScope(db, site, id, who) {
  const row = await db.prepare('SELECT id, employer_id FROM jobs WHERE id = ?1 AND site = ?2').bind(id, site).first();
  if (!row) return { ok: false, res: err('not_found', 404) };
  if (!who.staff && !who.employers.some((e) => e.employer_id === row.employer_id)) return { ok: false, res: err('forbidden', 403) };
  return { ok: true };
}

const LIST_PAGE = 200;

/**
 * U-S2: the counts the Strategies Job Manager shows per job. Views / searches = the imported baseline (NoViews,
 * NoSearches) + counted on the new board since the switch (job_counters). Applications = the larger of every stored
 * application and the imported NoApplications + applications made since the switch (an imported job whose
 * applications are only partly in the export still shows the number the employer saw).
 */
export function jobCounts(r) {
  const appsAll = Number(r.apps_all || 0);
  const apps = Math.max(appsAll, Number(r.base_apps || 0) + Number(r.apps_new || 0));
  return {
    views: Number(r.base_views || 0) + Number(r.new_views || 0),
    searches: Number(r.base_searches || 0) + Number(r.new_searches || 0),
    applications: apps,
  };
}

/** Count one job-page view / search appearance after the switch (call from the board's job page). Never throws. */
export async function recordJobView(env, site, jobId, now, { searches = 0, views = 1 } = {}) {
  try {
    await env.DB.prepare(`INSERT INTO job_counters (job_id, site, views, searches, updated_at) VALUES (?1, ?2, ?3, ?4, ?5)
      ON CONFLICT (job_id) DO UPDATE SET views = job_counters.views + excluded.views, searches = job_counters.searches + excluded.searches,
      updated_at = excluded.updated_at`).bind(jobId, site, views, searches, nowIso(now)).run();
    return true;
  } catch {
    console.error('employer: job_counter_failed'); // advice only: a missed count never breaks a job page
    return false;
  }
}

async function listOwn(ctx, who) {
  const { env, site } = ctx;
  const ids = who.staff ? null : JSON.stringify(who.employers.map((e) => e.employer_id));
  // every imported job, closed ones included (zero data loss, 2026-11-22): paged so a long history is never cut off
  const params = new URL(ctx.request.url).searchParams;
  const offset = Math.max(0, Math.min(1e6, Number.parseInt(params.get('offset') || '0', 10) || 0));
  // B5.4.1: the console asks for one page of 50 (?limit=); without it a caller keeps the old 200-row page
  const page = Math.max(1, Math.min(LIST_PAGE, Number.parseInt(params.get('limit') || String(LIST_PAGE), 10) || LIST_PAGE));
  // B5.3 (Diana Lupu, 3 Dec: "no filter on the names of the jobs"): ?q= title search and ?status= filter, server-side
  const status = params.get('status') || null;
  if (status && !['draft', 'live', 'closed'].includes(status)) return err('invalid_status', 400);
  const title = titleQuery(params);
  if (title === false) return err('invalid_q', 400);
  const { results: rows } = await env.DB.prepare(
    `SELECT j.id, j.title, e.name AS employer, j.location, j.status, j.closing_at, j.version, j.apply_mode, j.apply_url,
            j.job_type, j.sal_text, j.summary, j.description, j.sectors_json, j.employer_id,
            j.apply_email, j.sal_min, j.sal_max, j.currency, j.period, j.region, fc.regions_json AS f_regions, fc.workplace AS f_workplace,
            COALESCE(f.featured, 0) AS featured, COALESCE(p.premium, 0) AS premium,
            (SELECT COUNT(*) FROM applications a WHERE a.job_id = j.id) AS apps_all,
            (SELECT COUNT(*) FROM applications a WHERE a.job_id = j.id AND a.source = 'apply') AS apps_new,
            m.no_applications AS base_apps, m.no_views AS base_views, m.no_searches AS base_searches,
            COALESCE(c.views, 0) AS new_views, COALESCE(c.searches, 0) AS new_searches
       FROM jobs j LEFT JOIN employers e ON e.id = j.employer_id
       LEFT JOIN job_flags f ON f.job_id = j.id LEFT JOIN job_promotions p ON p.job_id = j.id
       LEFT JOIN job_strategies_meta m ON m.job_id = j.id LEFT JOIN job_counters c ON c.job_id = j.id
       LEFT JOIN job_facets fc ON fc.job_id = j.id
      WHERE j.site = ?1 AND (?2 IS NULL OR j.employer_id IN (SELECT value FROM json_each(?2)))
        AND (?4 IS NULL OR j.status = ?4) AND ${TITLE_MATCH('j', '?5')}
      ORDER BY j.updated_at DESC, j.id LIMIT ?6 OFFSET ?3`,
  )
    .bind(site, ids, offset, status, title, page + 1)
    .all();
  const results = rows.slice(0, page);
  return json({
    next_offset: rows.length > page ? offset + page : null, offset, limit: page,
    jobs: results.map((r) => ({
      id: r.id, title: r.title, employer: r.employer || '', location: r.location, status: r.status, version: r.version,
      closing: r.closing_at ? r.closing_at.slice(0, 10) : '', apply_mode: r.apply_mode, apply_url: r.apply_url,
      job_type: r.job_type, sal_text: r.sal_text, summary: r.summary, description: r.description,
      employer_id: r.employer_id, featured: r.featured === 1, premium: r.premium === 1, ...jobCounts(r),
      // B3 D1: every field the posting form fills on Edit, so a Save never blanks the apply email, salary or region
      apply_email: r.apply_email, sal_min: r.sal_min, sal_max: r.sal_max, currency: r.currency, period: r.period,
      region: (() => { try { return JSON.parse(r.f_regions || '[]')[0] || r.region; } catch { return r.region; } })(),
      regions: (() => { try { const a = JSON.parse(r.f_regions || '[]'); return Array.isArray(a) && a.length ? a : (r.region ? [r.region] : []); } catch { return r.region ? [r.region] : []; } })(),
      workplace: r.f_workplace || 'unspecified', url: publicUrl(env, r.id),
      sectors: (() => { try { return JSON.parse(r.sectors_json || '[]'); } catch { return []; } })(),
    })),
    employers: who.staff ? null : who.employers.map((e) => ({ id: e.employer_id, name: e.name })),
  });
}

// Job credits (DECISION 1): the create batch's job, audit and facets writes, as SQL that runs only with the batch's
// own gate. The shapes are asserted, so a change to the base SQL fails loud instead of silently dropping the gate.
function guardedJobInsert(gate) {
  const tail = '?23, ?23)\nON CONFLICT (id) DO NOTHING';
  const sql = Q.EMPLOYER_JOB_INSERT;
  if (!sql.includes('\nVALUES (') || !sql.endsWith(tail)) throw new Error('employer: job insert shape changed');
  return sql.replace('\nVALUES (', '\nSELECT ').replace(tail, `?23, ?23\n  WHERE ${gate}\nON CONFLICT (id) DO NOTHING`);
}

function auditWithJob() {
  const from = 'VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)';
  if (!SQL_AUDIT.endsWith(from)) throw new Error('employer: audit insert shape changed');
  return SQL_AUDIT.replace(from, 'SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7 WHERE EXISTS (SELECT 1 FROM jobs WHERE id = ?5)');
}

function facetsWithJob() {
  const list = Array.from({ length: 18 }, (_, i) => `?${i + 1}`).join(', ');
  const from = `VALUES (${list})\nON CONFLICT`;
  if (!SQL_FACETS_UPSERT.includes(from)) throw new Error('employer: facets upsert shape changed');
  return SQL_FACETS_UPSERT.replace(from, `SELECT ${list} WHERE EXISTS (SELECT 1 FROM jobs WHERE id = ?1)\nON CONFLICT`);
}

async function createOwn(ctx, who) {
  const { env, site, now, idemKey } = ctx;
  const db = env.DB;
  const rb = await readJson(ctx.request);
  if (!rb.ok) return rb.res;
  const body = rb.body;
  const unknown = Object.keys(body).filter((k) => !CREATABLE.has(k));
  if (unknown.length) return json({ error: 'unknown_field', fields: unknown.slice(0, 20).map((k) => String(k).slice(0, 40)) }, 400);
  let emp;
  if (body.employer_id !== undefined) {
    const p = safeParam(body.employer_id, /^(ie|uk):[a-z]{1,12}:[A-Za-z0-9-]{1,64}$/);
    if (!p.ok) return json({ error: 'invalid_input', fields: ['employer_id'] }, 400);
    if (who.staff) {
      emp = await db.prepare('SELECT id AS employer_id, name FROM employers WHERE id = ?1 AND site = ?2').bind(p.value, site).first();
      if (!emp) return json({ error: 'invalid_input', fields: ['employer_id'] }, 400);
    } else {
      emp = who.employers.find((e) => e.employer_id === p.value);
      if (!emp) return err('forbidden', 403); // another employer, or an employer row of another board
    }
  } else if (!who.staff && who.employers.length === 1) {
    emp = who.employers[0];
  } else {
    return json({ error: 'invalid_input', fields: ['employer_id'] }, 400);
  }
  // B3 D1: the console body. An employer posts to this site only; its region is region_by_site[site]; the featured
  // checkbox is ignored (Featured is the paid promote path, D2); workplace + picks are stored as job_facets like admin.
  if (body.sites !== undefined && !(Array.isArray(body.sites) && body.sites.length === 1 && body.sites[0] === site)) {
    return json({ error: 'invalid_input', fields: ['sites'] }, 400);
  }
  const rbs = body.region_by_site;
  if (rbs !== undefined && (rbs === null || typeof rbs !== 'object' || Array.isArray(rbs) || Object.keys(rbs).some((k) => k !== site))) {
    return json({ error: 'invalid_input', fields: ['region_by_site'] }, 400);
  }
  const rgs = body.regions_by_site;
  if (rgs !== undefined && (rgs === null || typeof rgs !== 'object' || Array.isArray(rgs) || Object.keys(rgs).some((k) => k !== site))) {
    return json({ error: 'invalid_input', fields: ['regions_by_site'] }, 400);
  }
  const input = { ...body, employer: emp.name, ...(rbs && rbs[site] !== undefined ? { region: rbs[site] } : {}), ...(rgs && rgs[site] !== undefined ? { regions: rgs[site] } : {}) };
  for (const k of ['employer_id', 'sites', 'region_by_site', 'regions_by_site', 'featured', 'workplace']) delete input[k];
  const v = validateJob(input, { site, today: todayUtc(now) });
  const consoleShaped = body.workplace !== undefined || rbs !== undefined || input.regions !== undefined;
  const pk = consoleShaped ? validatePicks({ ...input, workplace: body.workplace }, site) : null;
  if (!v.ok || (pk && !pk.ok)) return json({ error: 'invalid_input', fields: [...new Set([...(v.ok ? [] : v.errors), ...(pk ? pk.errors : [])])] }, 400);
  const j = pk ? { ...v.value, region: pk.value.region, job_type: pk.value.job_type, sectors: pk.value.sectors } : v.value;
  const id = `${site}:gj:${await uuidFromSeed(`employer.job.create|${site}|${who.email}|${idemKey}`)}`;
  const ts = nowIso(now);
  // Job credits (migration 0007, Recruiters JobCredits, DECISION 1 2026-12-11): a job uses one credit only when it goes
  // live; a draft and a staff post spend nothing. The spend, the job insert, the audit row and the facets rows share one
  // D1 batch: the spend runs first, the job insert is gated on its ledger row, and the audit and facets rows are written
  // only alongside the job. So a publish with no credit writes nothing (409), and a replay of the same Idempotency-Key
  // is never charged twice (the ledger row is UNIQUE per job id).
  const charges = !who.staff && j.status === 'live';
  const stmts = charges ? jobCreditSpend(db, { employerId: emp.employer_id, jobId: id, actor: who.email, now, guard: 'NOT EXISTS (SELECT 1 FROM jobs WHERE id = ?3)' }) : [];
  const jobAt = stmts.length;
  stmts.push(db.prepare(charges ? guardedJobInsert(jobCreditGate('?3', '?1')) : Q.EMPLOYER_JOB_INSERT).bind(
    id, site, emp.employer_id, j.title, j.location, j.region, j.job_type, j.sal_min, j.sal_max, j.currency, j.period, j.sal_text,
    JSON.stringify(j.sectors), j.summary, j.description, j.apply_mode, j.apply_email, j.apply_url, j.status,
    j.status === 'live' ? ts : null, j.closing ? `${j.closing}T23:59:59Z` : null, who.email, ts,
  ));
  stmts.push(db.prepare(auditWithJob()).bind(ts, who.email, 'job.create', 'job', id, idemKey,
    JSON.stringify({ fields: Object.keys(body).sort(), employer_id: emp.employer_id, via: who.staff ? 'staff' : 'employer', flags: v.flags })));
  // workplace + taxonomy picks, stored like the staff console (a replay re-writes the same row)
  if (pk) stmts.push(db.prepare(facetsWithJob()).bind(...facetsParams(id, consoleFacets(site, j, pk.value), 'console', ts)));
  const res = await db.batch(stmts);
  const created = (res[jobAt].meta?.changes ?? 0) > 0;
  // not created and no job row: the credit gate refused the publish (a replay finds its job and is a 200 below)
  if (!created && !(await db.prepare('SELECT 1 AS x FROM jobs WHERE id = ?1').bind(id).first())) return json({ error: 'no_job_credits' }, 409);
  const url = publicUrl(env, id);
  return json({ id, version: 1, employer_id: emp.employer_id, url, urls: [url], replayed: !created }, created ? 201 : 200);
}

/**
 * B5.1: the page a signed-in person gets on an employer page they may not use (GET, browser). The text follows the
 * state truthfully: pending (waiting for staff approval, an email follows), rejected (where to write) or no approved
 * company on this board. Every value is escaped; the account-page shell gives it the same look.
 */
export async function refusedPage(env, site, request, now, who) {
  const help = staffAddress(site);
  const mail = `<a href="mailto:${esc(help)}">${esc(help)}</a>`;
  let reg = null;
  if (who.email) {
    reg = await env.DB.prepare(`SELECT status, company_name FROM employer_registrations WHERE email_norm = ?1 AND site = ?2
      ORDER BY created_at DESC, employer_id LIMIT 1`).bind(who.email, site).first();
  }
  const co = reg ? `<strong>${esc(reg.company_name)}</strong>` : 'Your company';
  let title;
  let body;
  if (who.code === 'pending_approval') {
    title = 'Waiting for approval';
    body = `<p class="lede" role="status">${co} is waiting for approval by GreenJobs staff. GreenJobs staff review every new company; you will get an email when it is approved.</p>
<p>Posting a job also needs job credits: a new company starts with 0, and GreenJobs staff add credits with your advertising package. Questions? Email ${mail}.</p>`;
  } else if (reg && reg.status === 'rejected') {
    title = 'Registration not approved';
    body = `<p class="lede" role="status">GreenJobs could not approve the registration of ${co}, so this account cannot post jobs. If you think this is a mistake, email ${mail}.</p>`;
  } else {
    title = 'No company to post for';
    // 9 Dec incident: say where the employer account is, or that the company is already here (registering it again
    // would make a duplicate: register.js has no duplicate-company check). Flagged, fail open, message only (still 403).
    const hint = who.email ? await employerScopeHintHtml(env, { email: who.email, site, now, url: new URL(request.url) }) : '';
    body = `<p class="lede" role="status">This account (${esc(who.email || 'not known')}) is not linked to an approved company on this board, so it cannot post jobs here.</p>
${hint || `<p>Hiring? <a href="/${site}/account/register-company">Register your company</a>. Already advertise with GreenJobs under another email address? Sign in with that address, or email ${mail}.</p>`}`;
  }
  return htmlPage(env, site, new URL(request.url), now, title, `<h1>${title}</h1>${body}<p><a class="btn" href="/${site}/account/">Back to your account</a></p>`, 403);
}

/** B5.1: an approved company whose every employer row has 0 job credits (metered) is told so on its console page. */
async function noCreditsNote(db, site, who) {
  if (who.staff || !who.employers.length) return '';
  const ids = JSON.stringify(who.employers.map((e) => e.employer_id));
  const { results } = await db.prepare('SELECT employer_id, job_credits FROM employer_entitlements WHERE employer_id IN (SELECT value FROM json_each(?1))').bind(ids).all();
  const zero = new Set(results.filter((r) => r.job_credits === 0).map((r) => r.employer_id));
  if (!who.employers.every((e) => zero.has(e.employer_id))) return '';
  const help = staffAddress(site);
  return `<p id="credits-note" role="status"><strong>Your company is approved, but has no job credits left</strong>, so a new job cannot be posted until GreenJobs staff add credits: email <a href="mailto:${esc(help)}">${esc(help)}</a>. You can still edit and close your jobs.</p>`;
}

export async function employerRoute({ request, env, site, path, now, getKey, rate }) {
  if (!employerPostingEnabled(env)) return err('not_found', 404);
  const allowed = await rate(env, {
    scope: 'employer', key: clientIp(request), limit: intVar(env, 'RATE_ADMIN_PER_MIN', 60), windowSec: 60, nowMs: now.getTime(),
  });
  if (!allowed) return err('rate_limited', 429, { 'Retry-After': '60' });
  const who = await authenticateEmployer(request, env, { getKey, nowMs: now.getTime(), site });
  if (!who.ok) {
    // B3 F04: a signed-out browser opening an employer page (the expiry reminder links /employer/) goes to sign-in;
    // API callers keep the JSON 401.
    if (who.status === 401 && (request.method === 'GET' || request.method === 'HEAD') && !path.startsWith('/api/') && wantsHtml(request)) {
      return new Response(null, { status: 302, headers: { Location: `${boardOrigin(env, site) || ''}/${site}/account/`, 'Cache-Control': 'no-store', ...SECURITY_HEADERS } });
    }
    // B5.1 (prod E2E 3 Dec): a person (pending or rejected company, or no company) gets a page that says why, not JSON.
    if (who.status === 403 && (request.method === 'GET' || request.method === 'HEAD') && !path.startsWith('/api/') && wantsHtml(request)) {
      return refusedPage(env, site, request, now, who);
    }
    return err(who.code, who.status);
  }
  const method = request.method;
  const ctx = { env, site, now, request, actor: who.email };

  if (method === 'GET') {
    if (path === '/employer') return new Response(null, { status: 301, headers: { Location: '/employer/' } });
    if (path === '/employer/') {
      const page = await consoleHtml(site, who.email).text();
      const note = await noCreditsNote(env.DB, site, who);
      const html = page.replace('/admin/console.js', '/employer/console.js').replace('/admin/console.css', '/employer/console.css')
        .replace(/GreenJobs posting console/g, 'GreenJobs employer posting')
        .replace('<th>Closing</th><th></th>', '<th>Closing</th><th>Views</th><th>Applications</th><th></th>')
        .replace(/<label id="company-box">[\s\S]*?<\/label>/, '') // B5.4.1: the Company filter is staff-only (own jobs here)
        .replace('<option value="live" selected>Live</option>', '<option value="live">Live</option>') // employer default stays All
        .replace('<input type="checkbox" name="featured" value="1">', '<input type="checkbox" name="featured" value="1" disabled>') // B3 D2: Featured is bought on the tools page
        .replace(`<input type="checkbox" name="site_${site === 'ie' ? 'uk' : 'ie'}"`, `<input type="checkbox" disabled name="site_${site === 'ie' ? 'uk' : 'ie'}"`) // B3 D1: own site only
        .replace('</header>', () => `${note}<p><a href="/employer/tools/">Featured and Premium jobs, credits and CV search</a> &middot; <a href="/employer/applications/">Applicants (every job, live and closed)</a> &middot; <a href="/employer/folders/">Manage Folders</a> &middot; <a href="/employer/credits/">Credit history</a></p></header>`);
      return new Response(html, { status: 200, headers: consoleHtml(site, who.email).headers });
    }
    if (path === '/employer/console.js') {
      const a = consoleAsset('console.js');
      const js = consoleCountsJs((await a.text()).replaceAll('/api/admin/jobs', '/api/employer/jobs'));
      return new Response(js, { status: 200, headers: a.headers });
    }
    if (path === '/employer/console.css') return consoleAsset('console.css');
    if (path === '/api/employer/jobs') return listOwn(ctx, who);
    const extra = await extrasGet(ctx, who, path, new URL(request.url));
    if (extra) return extra;
    const apps = await employerApplicationsRoute({ ...ctx, path }, who, path, new URL(request.url));
    if (apps) return apps;
    const ent = await employerEntitlementRoute(ctx, who, path, method, new URL(request.url));
    if (ent) return ent;
    return err('not_found', 404);
  }
  if (method !== 'POST' && method !== 'PUT') return err('method_not_allowed', 405);
  if (request.headers.get('Origin') !== new URL(request.url).origin) return err('csrf', 403);
  if (!(request.headers.get('Content-Type') || '').toLowerCase().startsWith('application/json')) return err('unsupported_media_type', 415);
  const idemKey = request.headers.get('Idempotency-Key') || '';
  if (!UUID_RE.test(idemKey)) return err('idempotency_key_required', 400);
  ctx.idemKey = idemKey.toLowerCase();

  if (method === 'POST' && path === '/api/employer/jobs') return createOwn(ctx, who);
  const fw = await foldersWrite(ctx, who, method, path);
  if (fw) return fw;
  const promote = PROMOTE_PATH.exec(path);
  if (method === 'POST' && promote) {
    const pp = parseJobId(promote[1], site);
    if (!pp.ok) return pp.res;
    const sc = await jobInScope(env.DB, site, pp.id, who);
    if (!sc.ok) return sc.res;
    return promoteJob(ctx, who, pp.id);
  }
  const close = CLOSE_PATH.exec(path);
  const edit = JOB_PATH.exec(path);
  const raw = method === 'POST' && close ? close[1] : method === 'PUT' && edit ? edit[1] : null;
  if (!raw) return err('not_found', 404);
  const p = parseJobId(raw, site);
  if (!p.ok) return p.res;
  const scope = await jobInScope(env.DB, site, p.id, who);
  if (!scope.ok) return scope.res;
  // B3 D2: an employer edit never sets featured (the promote path charges for it) and never moves the job to
  // another employer row; staff on /employer keep the staff behaviour.
  return close ? closeJob(ctx, raw, { employer: !who.staff }) : editJob(ctx, raw, { employer: !who.staff });
}


// ---------- migration 0010: per-job counts in the console, credit history, saved-candidate folders ----------

const COUNTS_FROM = 'cell(j.status), cell(j.closing));';
/** The posting console's job row + the Views and Applications columns (fails loud: a console.js change breaks a test). */
export function consoleCountsJs(js) {
  if (!js.includes(COUNTS_FROM)) {
    console.error('employer: console row shape changed; counts not shown');
    return js;
  }
  return js.replace(COUNTS_FROM, "cell(j.status), cell(j.closing), cell(String(j.views ?? '')), cell(String(j.applications ?? '')));");
}

const PAGE_HEADERS = { ...SECURITY_HEADERS, 'Content-Security-Policy': CONSOLE_CSP, 'Cache-Control': 'no-store', 'Content-Type': 'text/html; charset=utf-8' };
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (ch) => `&#${ch.charCodeAt(0)};`);
const EMP_RE = /^(ie|uk):[a-z]{1,12}:[A-Za-z0-9-]{1,64}$/;
const FOLDER_RE = /^(ie|uk):fld:[0-9a-f]{24,32}$/;
const ACCT_RE = /^acct:[0-9a-f]{24}$/;
const FOLDER_PATH = /^\/api\/employer\/folders\/([^/]+)$/;
const FOLDER_ACTION = /^\/api\/employer\/folders\/([^/]+)\/(delete|items|items\/remove)$/;

/** The employer the request is about: own (one, or ?employer= among own), or any employer of the site for staff. */
async function targetEmployer(ctx, who, raw) {
  if (raw) {
    const p = safeParam(raw, EMP_RE);
    if (!p.ok) return null;
    if (who.staff) return ctx.env.DB.prepare('SELECT id AS employer_id, name FROM employers WHERE id = ?1 AND site = ?2').bind(p.value, ctx.site).first();
    return who.employers.find((e) => e.employer_id === p.value) || null;
  }
  return !who.staff && who.employers.length === 1 ? who.employers[0] : null;
}

function extrasPage(site, email, title, bodyHtml) {
  return new Response(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GreenJobs ${esc(title)} (${esc(site)})</title><link rel="stylesheet" href="/employer/console.css"></head>
<body data-site="${esc(site)}"><header><h1>${esc(title)}</h1><p>Site <strong>${esc(site)}</strong> &middot; signed in as ${esc(email)} &middot; <a href="/employer/">Posting console</a></p></header>
<main>${bodyHtml}</main><script src="/employer/extras.js" defer></script></body></html>`, { status: 200, headers: PAGE_HEADERS });
}

const EMP_PICK = '<form id="pick"><label>Employer (staff: employer id; employers with one company leave it blank) <input name="employer" maxlength="80"></label><button type="submit">Show</button></form>';

async function creditHistory(ctx, who, url) {
  const emp = await targetEmployer(ctx, who, url.searchParams.get('employer'));
  if (!emp) return json({ error: 'invalid_input', fields: ['employer'] }, 400);
  const db = ctx.env.DB;
  const { results: imp } = await db.prepare(`SELECT period, kind, SUM(quantity) AS used, COUNT(*) AS n FROM employer_credit_history
    WHERE employer_id = ?1 GROUP BY period, kind`).bind(emp.employer_id).all();
  const { results: live } = await db.prepare(`SELECT substr(created_at, 1, 7) AS period,
      CASE kind WHEN 'job_credit' THEN 'job' ELSE 'cv' END AS kind, -SUM(delta) AS used, COUNT(*) AS n
    FROM employer_entitlement_ledger WHERE employer_id = ?1 AND kind IN ('job_credit','cv_view') GROUP BY 1, 2`).bind(emp.employer_id).all();
  const months = new Map();
  for (const [rows, origin] of [[imp, 'imported'], [live, 'new']]) {
    for (const r of rows) {
      const m = months.get(r.period) || { month: r.period, job_credits_used: 0, cv_credits_used: 0, sources: [] };
      m[r.kind === 'job' ? 'job_credits_used' : 'cv_credits_used'] += Number(r.used || 0);
      if (!m.sources.includes(origin)) m.sources.push(origin);
      months.set(r.period, m);
    }
  }
  const { results: events } = await db.prepare(`SELECT at, kind, quantity, ref FROM employer_credit_history WHERE employer_id = ?1
    ORDER BY at DESC, id LIMIT 500`).bind(emp.employer_id).all();
  return json({
    employer_id: emp.employer_id,
    months: [...months.values()].sort((a, b) => (a.month < b.month ? 1 : -1)),
    imported_events: events,
  });
}

async function folderInScope(ctx, who, raw) {
  const p = safeParam(raw, FOLDER_RE);
  if (!p.ok) return { ok: false, res: json({ error: 'invalid_input', fields: ['folder'] }, 400) };
  const f = await ctx.env.DB.prepare('SELECT * FROM employer_cv_folders WHERE id = ?1 AND site = ?2').bind(p.value, ctx.site).first();
  if (!f) return { ok: false, res: err('not_found', 404) };
  if (!who.staff && !who.employers.some((e) => e.employer_id === f.employer_id)) return { ok: false, res: err('forbidden', 403) };
  return { ok: true, folder: f };
}

async function listFolders(ctx, who, url) {
  const emp = await targetEmployer(ctx, who, url.searchParams.get('employer'));
  if (!emp) return json({ error: 'invalid_input', fields: ['employer'] }, 400);
  const { results } = await ctx.env.DB.prepare(`SELECT f.id, f.name, f.origin, f.created_at,
      (SELECT COUNT(*) FROM employer_cv_folder_items i WHERE i.folder_id = f.id) AS items
    FROM employer_cv_folders f WHERE f.employer_id = ?1 AND f.site = ?2 ORDER BY lower(f.name), f.id LIMIT 500`).bind(emp.employer_id, ctx.site).all();
  return json({ employer_id: emp.employer_id, folders: results });
}

async function getFolder(ctx, who, raw) {
  const sc = await folderInScope(ctx, who, raw);
  if (!sc.ok) return sc.res;
  const db = ctx.env.DB;
  const { results } = await db.prepare(`SELECT i.item_key, i.account_id, i.candidate_source_id, i.note, i.added_at, i.origin,
      a.first_name, a.last_name, a.headline, a.status AS account_status
    FROM employer_cv_folder_items i LEFT JOIN accounts a ON a.id = i.account_id
    WHERE i.folder_id = ?1 ORDER BY i.added_at DESC, i.item_key LIMIT 2000`).bind(sc.folder.id).all();
  // GJ-ADR-R19: a stored item shows the candidate only while CV search would show them to this organisation now
  // (active CV access, staff bypass as in cvAccessFor; candidate still listed on this board). Otherwise the item keeps
  // its key, note and date so the recruiter can remove it, and nothing about the candidate.
  const access = who.staff || cvAccessActive(await entitlementRow(db, sc.folder.employer_id), ctx.now);
  const visible = access ? await folderVisibleIds(db, ctx.site, sc.folder.id) : new Set();
  return json({
    folder: { id: sc.folder.id, name: sc.folder.name, employer_id: sc.folder.employer_id, origin: sc.folder.origin },
    items: results.map((r) => {
      const shown = r.account_status !== 'deleted' && visible.has(r.account_id);
      return {
        item_key: r.item_key, account_id: shown ? r.account_id : null,
        candidate_ref: r.candidate_source_id, note: r.note || '', added_at: (r.added_at || '').slice(0, 10), origin: r.origin,
        // as CV search shows a candidate: first name + initial (a deleted, hidden or no-longer-listed candidate shows nothing)
        name: shown ? [r.first_name, r.last_name ? `${r.last_name.slice(0, 1)}.` : ''].filter(Boolean).join(' ') : '',
        headline: shown ? r.headline || '' : '',
        available: shown,
      };
    }),
  });
}

async function extrasGet(ctx, who, path, url) {
  if (path === '/employer/credits' || path === '/employer/folders') return new Response(null, { status: 301, headers: { Location: `${path}/` } });
  if (path === '/employer/credits/') {
    return extrasPage(ctx.site, who.email, 'Credit history', `${who.staff ? EMP_PICK : ''}<section><h2>Job and CV credits used per month</h2>
<table><thead><tr><th>Month</th><th>Job credits used</th><th>CV credits used</th></tr></thead><tbody id="credits"></tbody></table><p id="msg" role="status"></p></section>`);
  }
  if (path === '/employer/folders/') {
    return extrasPage(ctx.site, who.email, 'Manage Folders', `${who.staff ? EMP_PICK : ''}<section><h2>Your candidate folders</h2>
<form id="newfolder"><label>New folder name <input name="name" maxlength="120" required></label><button type="submit">Create folder</button></form>
<ul id="folders"></ul><p id="msg" role="status"></p></section><section id="folder" hidden><h2 id="fname"></h2>
<form id="rename"><label>Rename <input name="name" maxlength="120" required></label><button type="submit">Rename</button> <button type="button" id="delfolder">Delete folder</button></form>
<form id="additem"><label>Add a candidate (candidate id from CV search) <input name="account_id" maxlength="40" required></label><label>Note <input name="note" maxlength="2000"></label><button type="submit">Add</button></form>
<table><thead><tr><th>Candidate</th><th>Headline</th><th>Note</th><th>Added</th><th></th></tr></thead><tbody id="items"></tbody></table></section>`);
  }
  if (path === '/employer/extras.js') return new Response(EXTRAS_JS, { status: 200, headers: { 'Content-Type': 'text/javascript; charset=utf-8', 'Cache-Control': 'no-store', ...SECURITY_HEADERS } });
  if (path === '/api/employer/credit-history') return creditHistory(ctx, who, url);
  if (path === '/api/employer/folders') return listFolders(ctx, who, url);
  const m = FOLDER_PATH.exec(path);
  if (m) return getFolder(ctx, who, m[1]);
  return null;
}

function folderName(v) {
  const n = typeof v === 'string' ? v.replace(/[\u0000-\u001f\u007f]/g, '').trim() : '';
  return n.length >= 1 && n.length <= 120 ? n : null;
}

const AUDIT = SQL_AUDIT;

async function foldersWrite(ctx, who, method, path) {
  const { env, site, now, idemKey } = ctx;
  const db = env.DB;
  const create = method === 'POST' && path === '/api/employer/folders';
  const one = FOLDER_PATH.exec(path);
  const act = FOLDER_ACTION.exec(path);
  if (!create && !(method === 'PUT' && one) && !(method === 'POST' && act)) return null;
  const rb = await readJson(ctx.request);
  if (!rb.ok) return rb.res;
  const body = rb.body;
  const ts = nowIso(now);
  const audit = (action, id, detail) => db.prepare(AUDIT).bind(ts, who.email, action, 'cv_folder', id, idemKey, JSON.stringify(detail));
  if (create) {
    const emp = await targetEmployer(ctx, who, body.employer_id);
    if (!emp) return json({ error: 'invalid_input', fields: ['employer_id'] }, 400);
    const name = folderName(body.name);
    if (!name) return json({ error: 'invalid_input', fields: ['name'] }, 400);
    const id = `${site}:fld:${(await uuidFromSeed(`employer.folder|${site}|${who.email}|${idemKey}`)).replace(/-/g, '')}`;
    const dup = await db.prepare('SELECT id FROM employer_cv_folders WHERE employer_id = ?1 AND name = ?2').bind(emp.employer_id, name).first();
    if (dup) return json({ id: dup.id, replayed: dup.id === id }, dup.id === id ? 200 : 409);
    await db.batch([
      db.prepare(`INSERT INTO employer_cv_folders (id, employer_id, site, name, origin, source_id, created_at, updated_at)
        VALUES (?1, ?2, ?3, ?4, 'console', NULL, ?5, ?5) ON CONFLICT DO NOTHING`).bind(id, emp.employer_id, site, name, ts),
      audit('folder.create', id, { employer_id: emp.employer_id }),
    ]);
    return json({ id, name }, 201);
  }
  const sc = await folderInScope(ctx, who, (one || act)[1]);
  if (!sc.ok) return sc.res;
  const f = sc.folder;
  if (one) {
    const name = folderName(body.name);
    if (!name) return json({ error: 'invalid_input', fields: ['name'] }, 400);
    const dup = await db.prepare('SELECT id FROM employer_cv_folders WHERE employer_id = ?1 AND name = ?2 AND id <> ?3').bind(f.employer_id, name, f.id).first();
    if (dup) return json({ error: 'name_taken' }, 409);
    await db.batch([
      db.prepare('UPDATE employer_cv_folders SET name = ?2, updated_at = ?3 WHERE id = ?1').bind(f.id, name, ts),
      audit('folder.rename', f.id, { from: f.name.length, to: name.length }),
    ]);
    return json({ id: f.id, name });
  }
  if (act[2] === 'delete') {
    await db.batch([
      db.prepare('DELETE FROM employer_cv_folder_items WHERE folder_id = ?1').bind(f.id),
      db.prepare('DELETE FROM employer_cv_folders WHERE id = ?1').bind(f.id),
      audit('folder.delete', f.id, { employer_id: f.employer_id }),
    ]);
    return json({ id: f.id, deleted: true });
  }
  if (act[2] === 'items') {
    const acct = safeParam(body.account_id, ACCT_RE);
    if (!acct.ok) return json({ error: 'invalid_input', fields: ['account_id'] }, 400);
    const note = body.note === undefined || body.note === null ? null : typeof body.note === 'string' && body.note.length <= 2000 ? body.note.trim() : undefined;
    if (note === undefined) return json({ error: 'invalid_input', fields: ['note'] }, 400);
    // Both gates run before any read of the candidate or write, so a refused add creates no rows and leaks nothing:
    // (b) the employer organisation has an active CV-access entitlement (staff bypass as in cvAccessFor), then
    // (a) the candidate is listed by this board's CV search (base rule cvVisible) AND explicitly chose to be visible
    //     (GJ-ADR-R19 cvVisibilityExplicit; no stored answer, blank or unrecognised = not addable).
    // A missing, deleted or hidden candidate gets the same generic 404.
    if (!who.staff && !cvAccessActive(await entitlementRow(db, f.employer_id), now)) return json({ error: 'no_cv_access' }, 403);
    if (!(await candidateFolderAddAllowed(db, site, acct.value))) return err('not_found', 404);
    const have = await db.prepare('SELECT item_key FROM employer_cv_folder_items WHERE folder_id = ?1 AND account_id = ?2').bind(f.id, acct.value).first();
    if (have) return json({ item_key: have.item_key, replayed: true });
    await db.batch([
      db.prepare(`INSERT INTO employer_cv_folder_items (folder_id, item_key, account_id, candidate_source_id, note, origin, added_at)
        VALUES (?1, ?2, ?2, NULL, ?3, 'console', ?4) ON CONFLICT DO NOTHING`).bind(f.id, acct.value, note || null, ts),
      audit('folder.add', f.id, { item: acct.value }),
    ]);
    return json({ item_key: acct.value }, 201);
  }
  const key = typeof body.item_key === 'string' && body.item_key.length <= 80 ? body.item_key : null;
  if (!key) return json({ error: 'invalid_input', fields: ['item_key'] }, 400);
  const del = await db.prepare('DELETE FROM employer_cv_folder_items WHERE folder_id = ?1 AND item_key = ?2').bind(f.id, key).run();
  await audit('folder.remove', f.id, { removed: (del.meta?.changes ?? 0) > 0 }).run();
  return json({ item_key: key, removed: (del.meta?.changes ?? 0) > 0 });
}

const EXTRAS_JS = `(() => {
  const $ = (s) => document.querySelector(s);
  const el = (tag, text) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = String(text); return n; };
  const say = (t) => { const m = $('#msg'); if (m) m.textContent = t; };
  let employer = '';
  const q = () => (employer ? '?employer=' + encodeURIComponent(employer) : '');
  async function get(p) { const r = await fetch(p, { credentials: 'same-origin' }); return { status: r.status, data: await r.json().catch(() => ({})) }; }
  async function send(method, p, body) {
    const r = await fetch(p, { method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() }, body: JSON.stringify(body) });
    return { status: r.status, data: await r.json().catch(() => ({})) };
  }
  async function credits() {
    const r = await get('/api/employer/credit-history' + q());
    const tb = $('#credits'); tb.textContent = '';
    if (r.status !== 200) { say('Choose an employer.'); return; }
    for (const m of r.data.months) { const tr = el('tr'); tr.append(el('td', m.month), el('td', m.job_credits_used), el('td', m.cv_credits_used)); tb.append(tr); }
    say(r.data.months.length ? '' : 'No credits used yet.');
  }
  let current = null;
  async function folders() {
    const r = await get('/api/employer/folders' + q());
    const ul = $('#folders'); ul.textContent = '';
    if (r.status !== 200) { say('Choose an employer.'); return; }
    for (const f of r.data.folders) {
      const li = el('li'); const b = el('button', f.name + ' (' + f.items + ')'); b.type = 'button';
      b.addEventListener('click', () => open(f.id)); li.append(b); ul.append(li);
    }
    say(r.data.folders.length ? '' : 'No folders yet.');
  }
  async function open(id) {
    const r = await get('/api/employer/folders/' + encodeURIComponent(id));
    if (r.status !== 200) { say('Folder not found.'); return; }
    current = r.data.folder; $('#folder').hidden = false; $('#fname').textContent = current.name;
    const tb = $('#items'); tb.textContent = '';
    for (const it of r.data.items) {
      const tr = el('tr'); const rm = el('button', 'Remove'); rm.type = 'button';
      rm.addEventListener('click', async () => { await send('POST', '/api/employer/folders/' + encodeURIComponent(current.id) + '/items/remove', { item_key: it.item_key }); open(current.id); folders(); });
      const td = el('td'); td.append(rm);
      tr.append(el('td', it.name || it.candidate_ref || it.account_id || ''), el('td', it.headline), el('td', it.note), el('td', it.added_at), td); tb.append(tr);
    }
  }
  const pick = $('#pick');
  if (pick) pick.addEventListener('submit', (e) => { e.preventDefault(); employer = pick.elements.employer.value.trim(); if ($('#credits')) credits(); else folders(); });
  if ($('#credits')) credits();
  if ($('#folders')) {
    folders();
    $('#newfolder').addEventListener('submit', async (e) => { e.preventDefault(); const body = { name: e.target.elements.name.value }; if (employer) body.employer_id = employer;
      const r = await send('POST', '/api/employer/folders', body); say(r.status === 201 ? 'Folder created.' : r.status === 409 ? 'A folder with that name exists.' : 'Not created.'); folders(); });
    $('#rename').addEventListener('submit', async (e) => { e.preventDefault(); if (!current) return;
      const r = await send('PUT', '/api/employer/folders/' + encodeURIComponent(current.id), { name: e.target.elements.name.value }); say(r.status === 200 ? 'Renamed.' : 'Not renamed.'); open(current.id); folders(); });
    $('#delfolder').addEventListener('click', async () => { if (!current || !confirm('Delete this folder and its list?')) return;
      await send('POST', '/api/employer/folders/' + encodeURIComponent(current.id) + '/delete', {}); current = null; $('#folder').hidden = true; folders(); });
    $('#additem').addEventListener('submit', async (e) => { e.preventDefault(); if (!current) return;
      const r = await send('POST', '/api/employer/folders/' + encodeURIComponent(current.id) + '/items', { account_id: e.target.elements.account_id.value.trim(), note: e.target.elements.note.value });
      say(r.status === 201 || r.status === 200 ? 'Added.' : 'Not added (check the candidate id).'); open(current.id); folders(); });
  }
})();
`;
