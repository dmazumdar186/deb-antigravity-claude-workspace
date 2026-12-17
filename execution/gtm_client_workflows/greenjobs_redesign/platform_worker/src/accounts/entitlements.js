// Employer entitlements (migration 0007): parity with the live Strategies recruiter account. The Recruiters export's
// FeaturedAllowance, JobCredits, CVAccess, CVExpiry, CVCredits, AdAccess, AdExpiry, featureScore and Pending are
// imported per employer (accounts_import.py); the employer console spends them and staff adjust them.
//
// Employer (authorised by employer.js: Access identity or email-link session mapped in employer_accounts):
//   GET  /employer/tools/ (+ /employer/tools.js)      balances, Featured / Premium per job, CV search
//   GET  /api/employer/entitlements                   balances per employer of this user on this site
//   POST /api/employer/jobs/:id/promote               {featured?: bool, premium?: bool}: within allowance
//   GET  /api/employer/cvs?q=&employer_id=            CV search (CV access on and not expired)
//   GET  /api/employer/cvs/:account_id?employer_id=   the candidate's current CV (one CV credit per candidate)
// Staff (Cloudflare Access, index.js admin()):
//   GET  /admin/entitlements (+ /admin/entitlements.js), GET /api/admin/entitlements?q=
//   PUT  /api/admin/entitlements/:employer_id         set balances {version, ...}; audit + ledger 'adjust'
// Spending rules (the live rules are not in the export: CUTOVER_RUNBOOK "Employer entitlements", open questions):
//   - Featured / Premium: marking a job uses one from featured_allowance / premium_allowance, once per job (a job
//     featured again later is not charged twice; un-featuring does not refund). NULL or 0 = none left.
//   - Job credits: an employer-posted job uses one credit, once per job id. NULL = not metered (as before the switch).
//   - CV access: cv_access = 1 and cv_expiry (if any) not passed. A CV view uses one cv_credit per candidate, once.
//     NULL credits = not metered while access is on.
//   - Candidates in CV search: an active account holder of this site with a current CV whose profile is not
//     'anonymous' (export anon / bAnon) and not inactive (bActive = 0). Anything unknown = not listed (fail closed).
// Every charge is a ledger row UNIQUE (employer, kind, ref): a retry or replay never double-charges.

import { CONSOLE_CSP, SECURITY_HEADERS, err, json, nowIso, todayUtc } from '../util.js';
import { safeParam } from '../validate.js';
import { SQL_AUDIT } from '../routes/admin.js';
import { cvStore } from './core.js';
import { truthy } from './profile.js';
import { liveWhere } from '../live.js';

const HEADERS = { ...SECURITY_HEADERS, 'Content-Security-Policy': CONSOLE_CSP, 'Cache-Control': 'no-store' };
const POOL = { featured: 'featured_allowance', premium: 'premium_allowance', job_credit: 'job_credits', cv_view: 'cv_credits' };
const UNMETERED_WHEN_NULL = new Set(['job_credit', 'cv_view']);
const COLS = ['featured_allowance', 'premium_allowance', 'job_credits', 'cv_access', 'cv_expiry', 'cv_credits', 'ad_access', 'ad_expiry', 'feature_score', 'pending'];
const EMP_RE = /^(ie|uk):[a-z]{1,12}:[A-Za-z0-9-]{1,64}$/;
const ACCT_RE = /^acct:[0-9a-f]{24}$/;

export async function entitlementRow(db, employerId) {
  return db.prepare('SELECT * FROM employer_entitlements WHERE employer_id = ?1').bind(employerId).first();
}

export function cvAccessActive(ent, now) {
  return Boolean(ent && ent.cv_access === 1 && (!ent.cv_expiry || ent.cv_expiry >= todayUtc(now)));
}

/**
 * Spend one unit of `kind` for `ref`. {ok:true, charged:false} = already charged for this ref (replay) or not metered;
 * {ok:true, charged:true} = one unit used; {ok:false, code} = none left. Order: ledger row first (the UNIQUE key makes
 * a concurrent duplicate a no-op), then the conditional decrement; a failed decrement removes its ledger row.
 */
export async function charge(db, { employerId, kind, ref, actor, now }) {
  const ent = await entitlementRow(db, employerId);
  const col = POOL[kind];
  const ts = nowIso(now);
  if (!ent || ent[col] === null || ent[col] === undefined) {
    if (UNMETERED_WHEN_NULL.has(kind)) return { ok: true, charged: false, metered: false };
    return { ok: false, code: kind === 'featured' ? 'no_featured_allowance' : kind === 'premium' ? 'no_premium_allowance' : 'no_credits' };
  }
  const ins = await db.prepare(`INSERT INTO employer_entitlement_ledger (employer_id, kind, ref, delta, actor, created_at) VALUES (?1, ?2, ?3, -1, ?4, ?5)
    ON CONFLICT (employer_id, kind, ref) DO NOTHING`).bind(employerId, kind, ref, actor, ts).run();
  if ((ins.meta?.changes ?? 0) === 0) return { ok: true, charged: false, metered: true, replay: true };
  const dec = await db.prepare(`UPDATE employer_entitlements SET ${col} = ${col} - 1, updated_at = ?2 WHERE employer_id = ?1 AND ${col} > 0`).bind(employerId, ts).run();
  if ((dec.meta?.changes ?? 0) === 0) {
    await db.prepare('DELETE FROM employer_entitlement_ledger WHERE employer_id = ?1 AND kind = ?2 AND ref = ?3').bind(employerId, kind, ref).run();
    return { ok: false, code: kind === 'job_credit' ? 'no_job_credits' : kind === 'cv_view' ? 'no_cv_credits' : `no_${kind}_allowance` };
  }
  return { ok: true, charged: true, metered: true };
}

/** Give back a unit charged for a write that then failed (job insert error). */
export async function refund(db, { employerId, kind, ref, now }) {
  const col = POOL[kind];
  const del = await db.prepare('DELETE FROM employer_entitlement_ledger WHERE employer_id = ?1 AND kind = ?2 AND ref = ?3').bind(employerId, kind, ref).run();
  if ((del.meta?.changes ?? 0) > 0) await db.prepare(`UPDATE employer_entitlements SET ${col} = ${col} + 1, updated_at = ?2 WHERE employer_id = ?1 AND ${col} IS NOT NULL`).bind(employerId, nowIso(now)).run();
}

function view(e, now) {
  if (!e) return null;
  const out = {};
  for (const c of COLS) out[c] = e[c];
  out.cv_access_active = cvAccessActive(e, now);
  out.source = e.source;
  out.version = e.version;
  return out;
}

function pickEmployer(who, raw) {
  if (raw) {
    const p = safeParam(raw, EMP_RE);
    if (!p.ok) return null;
    return who.staff ? { employer_id: p.value } : who.employers.find((e) => e.employer_id === p.value) || null;
  }
  return !who.staff && who.employers.length === 1 ? who.employers[0] : null;
}

async function balances(ctx, who) {
  const { env, now, site } = ctx;
  const emps = who.staff ? [] : who.employers;
  const out = [];
  for (const e of emps) {
    const ent = await entitlementRow(env.DB, e.employer_id);
    // Live means the same thing as on every public reader (live.js liveWhere): status live AND the closing date has not
    // passed at `now`. A status-only count would show an expired featured or premium advert as live.
    const used = await env.DB.prepare(`SELECT
        (SELECT COUNT(*) FROM jobs j JOIN job_flags f ON f.job_id = j.id WHERE j.employer_id = ?1 AND j.site = ?2 AND ${liveWhere('j', '?3')} AND f.featured = 1) AS featured_live,
        (SELECT COUNT(*) FROM jobs j JOIN job_promotions p ON p.job_id = j.id WHERE j.employer_id = ?1 AND j.site = ?2 AND ${liveWhere('j', '?3')} AND p.premium = 1) AS premium_live`)
      .bind(e.employer_id, site, nowIso(now)).first();
    out.push({ employer_id: e.employer_id, name: e.name, entitlements: view(ent, now), featured_live: used?.featured_live || 0, premium_live: used?.premium_live || 0 });
  }
  return json({ site, employers: out, staff: who.staff });
}

async function readBody(request) {
  try {
    const text = await request.text();
    if (text.length > 4096) return null;
    const b = JSON.parse(text || '{}');
    return b && typeof b === 'object' && !Array.isArray(b) ? b : null;
  } catch {
    return null;
  }
}

/** POST /api/employer/jobs/:id/promote (scope already checked by employer.js). */
export async function promoteJob(ctx, who, jobId) {
  const { env, now, request } = ctx;
  const db = env.DB;
  const body = await readBody(request);
  if (!body) return err('invalid_json', 400);
  const unknown = Object.keys(body).filter((k) => k !== 'featured' && k !== 'premium');
  if (unknown.length || !Object.keys(body).length || Object.values(body).some((v) => typeof v !== 'boolean')) return json({ error: 'invalid_input', fields: unknown.length ? unknown.slice(0, 5) : ['featured', 'premium'] }, 400);
  const job = await db.prepare(`SELECT j.id, j.employer_id, j.status, COALESCE(f.featured, 0) AS featured, COALESCE(p.premium, 0) AS premium
    FROM jobs j LEFT JOIN job_flags f ON f.job_id = j.id LEFT JOIN job_promotions p ON p.job_id = j.id WHERE j.id = ?1`).bind(jobId).first();
  if (!job) return err('not_found', 404);
  const ts = nowIso(now);
  const stmts = [];
  const charged = {};
  for (const kind of ['featured', 'premium']) {
    if (body[kind] === undefined) continue;
    const want = body[kind] ? 1 : 0;
    if (want === job[kind]) continue;
    if (want === 1 && !who.staff) {
      if (job.status !== 'live') return err('job_not_live', 409);
      const c = await charge(db, { employerId: job.employer_id, kind, ref: job.id, actor: who.email, now });
      if (!c.ok) {
        // all or nothing: give back what this request already charged (e.g. featured ok, premium refused)
        for (const k of Object.keys(charged)) if (charged[k]) await refund(db, { employerId: job.employer_id, kind: k, ref: job.id, now });
        return json({ error: c.code }, 409);
      }
      charged[kind] = c.charged;
    }
    if (kind === 'featured') {
      stmts.push(db.prepare(`INSERT INTO job_flags (job_id, featured, source, updated_at) VALUES (?1, ?2, 'console', ?3)
        ON CONFLICT (job_id) DO UPDATE SET featured = excluded.featured, source = 'console', updated_at = excluded.updated_at`).bind(job.id, want, ts));
    } else {
      stmts.push(db.prepare(`INSERT INTO job_promotions (job_id, premium, source, updated_at) VALUES (?1, ?2, 'console', ?3)
        ON CONFLICT (job_id) DO UPDATE SET premium = excluded.premium, source = 'console', updated_at = excluded.updated_at`).bind(job.id, want, ts));
    }
  }
  if (stmts.length) {
    stmts.push(db.prepare(SQL_AUDIT).bind(ts, who.email, 'job.promote', 'job', job.id, ctx.idemKey,
      JSON.stringify({ featured: body.featured, premium: body.premium, charged, via: who.staff ? 'staff' : 'employer' })));
    await db.batch(stmts);
  }
  const after = await db.prepare(`SELECT COALESCE(f.featured, 0) AS featured, COALESCE(p.premium, 0) AS premium FROM jobs j
    LEFT JOIN job_flags f ON f.job_id = j.id LEFT JOIN job_promotions p ON p.job_id = j.id WHERE j.id = ?1`).bind(job.id).first();
  return json({ id: job.id, featured: after.featured === 1, premium: after.premium === 1, charged, entitlements: view(await entitlementRow(db, job.employer_id), now) });
}

// ---------- CV search ----------

const VISIBLE_SQL = `SELECT a.id, a.first_name, a.last_name, a.headline, a.location, a.sectors_json, c.uploaded_at, c.ext,
    (SELECT value FROM account_profile_fields p WHERE p.account_id = a.id AND p.site = ?1 AND p.field = 'anonymous') AS anon,
    (SELECT value FROM account_profile_fields p WHERE p.account_id = a.id AND p.site = ?1 AND p.field = 'active') AS active,
    (SELECT value FROM account_profile_fields p WHERE p.account_id = a.id AND p.site = ?1 AND p.field = 'desired_job_title') AS desired,
    (SELECT value FROM account_profile_fields p WHERE p.account_id = a.id AND p.site = ?1 AND p.field = 'preferred_industry_sector') AS pref_sector,
    (SELECT value FROM account_profile_fields p WHERE p.account_id = a.id AND p.site = ?1 AND p.field = 'preferred_work_region') AS pref_region
  FROM accounts a JOIN account_cvs c ON c.account_id = a.id AND c.status = 'current'
  WHERE a.status = 'active' AND a.email_norm IS NOT NULL
    AND EXISTS (SELECT 1 FROM account_sources s WHERE s.account_id = a.id AND s.site = ?1 AND s.kind = 'candidate')`;

/**
 * Base visibility predicate (production rule, baseline 78e6043): CV search, CV view and folder read use it unchanged.
 * Hidden only on a stored "anonymous = yes" reading or a stored "active = no" reading; no row, NULL, '' (Not set),
 * blanks and unrecognised values stay listed.
 */
export function cvVisible(r) {
  const anon = r.anon === null || r.anon === undefined ? '' : String(r.anon).trim();
  const active = r.active === null || r.active === undefined ? '' : String(r.active).trim();
  if (anon !== '' && truthy(anon)) return false;
  if (active !== '' && !truthy(active)) return false;
  return true;
}

// Stored 'anonymous' answers that explicitly mean "not anonymous" (profile bool '0' and the export's spellings of no).
const ANON_EXPLICIT_NO = new Set(['0', 'false', 'no', 'n', 'f', 'off']);

/**
 * GJ-ADR-R19 folder-add condition, on top of the base predicate: the candidate explicitly chose to be visible.
 * No row, NULL, '' (Not set), blanks and unrecognised values are not an explicit choice.
 */
export function cvVisibilityExplicit(r) {
  const anon = r.anon === null || r.anon === undefined ? '' : String(r.anon).trim().toLowerCase();
  return ANON_EXPLICIT_NO.has(anon);
}

/** Folder add: the base predicate AND the explicit-visibility condition (one rule, no second visibility algorithm). */
export function cvFolderAddAllowed(r) {
  return cvVisible(r) && cvVisibilityExplicit(r);
}

/** Folder add check for one candidate on this site: listed by this board's CV search AND explicitly visible. */
export async function candidateFolderAddAllowed(db, site, accountId) {
  const r = await db.prepare(`${VISIBLE_SQL} AND a.id = ?2`).bind(site, accountId).first();
  return Boolean(r && cvFolderAddAllowed(r));
}

/** Folder read: the account ids among one folder's items that this board's CV search would list now (base rule). */
export async function folderVisibleIds(db, site, folderId) {
  const { results } = await db.prepare(`${VISIBLE_SQL} AND a.id IN (SELECT account_id FROM employer_cv_folder_items WHERE folder_id = ?2)`)
    .bind(site, folderId).all();
  return new Set(results.filter((r) => cvVisible(r)).map((r) => r.id));
}

async function cvAccessFor(ctx, who, url) {
  const emp = pickEmployer(who, url.searchParams.get('employer_id'));
  if (!emp) return { ok: false, res: json({ error: 'invalid_input', fields: ['employer_id'] }, 400) };
  if (who.staff) return { ok: true, emp, ent: null };
  const ent = await entitlementRow(ctx.env.DB, emp.employer_id);
  if (!cvAccessActive(ent, ctx.now)) return { ok: false, res: json({ error: 'no_cv_access', cv_expiry: ent ? ent.cv_expiry : null }, 403) };
  return { ok: true, emp, ent };
}

async function cvSearch(ctx, who, url) {
  const a = await cvAccessFor(ctx, who, url);
  if (!a.ok) return a.res;
  const q = String(url.searchParams.get('q') || '').toLowerCase().replace(/\s+/g, ' ').trim().slice(0, 100);
  const words = q ? q.split(' ').filter(Boolean).slice(0, 8) : [];
  const { results } = await ctx.env.DB.prepare(`${VISIBLE_SQL} ORDER BY c.uploaded_at DESC, a.id LIMIT 2000`).bind(ctx.site).all();
  const hits = [];
  for (const r of results) {
    if (!cvVisible(r)) continue;
    const hay = [r.headline, r.location, r.desired, r.pref_sector, r.pref_region, r.sectors_json].join(' ').toLowerCase();
    if (words.some((w) => !hay.includes(w))) continue;
    hits.push({
      candidate: r.id, name: [r.first_name, r.last_name ? `${r.last_name.slice(0, 1)}.` : ''].filter(Boolean).join(' '), headline: r.headline || r.desired || '',
      location: r.location || r.pref_region || '', sectors: r.pref_sector || '', cv_updated: (r.uploaded_at || '').slice(0, 10), cv_ext: r.ext,
    });
    if (hits.length >= 50) break;
  }
  return json({ employer_id: a.emp.employer_id, results: hits, cv_credits: a.ent ? a.ent.cv_credits : null });
}

async function cvView(ctx, who, url, accountId) {
  // a CV view spends a credit: only from this site's own pages (a cross-site link or embed is refused)
  const sfs = ctx.request.headers.get('Sec-Fetch-Site');
  if (sfs && sfs !== 'same-origin' && sfs !== 'none') return err('cross_site', 403);
  const a = await cvAccessFor(ctx, who, url);
  if (!a.ok) return a.res;
  const { env, now, site } = ctx;
  const r = await env.DB.prepare(`${VISIBLE_SQL} AND a.id = ?2`).bind(site, accountId).first();
  if (!r || !cvVisible(r)) return err('not_found', 404);
  const row = await env.DB.prepare("SELECT store_key, ext, content_type FROM account_cvs WHERE account_id = ?1 AND status = 'current'").bind(accountId).first();
  const store = cvStore(env);
  if (!row || !store) return err('cv_storage_unavailable', 503);
  const bytes = await store.get(row.store_key);
  if (!bytes) return err('cv_storage_unavailable', 503);
  if (!who.staff) {
    const c = await charge(env.DB, { employerId: a.emp.employer_id, kind: 'cv_view', ref: accountId, actor: who.email, now });
    if (!c.ok) return json({ error: c.code }, 409);
  }
  await env.DB.prepare(SQL_AUDIT).bind(nowIso(now), who.email, 'cv.view', 'account', accountId, `cvview:${a.emp.employer_id}:${accountId}`,
    JSON.stringify({ employer_id: a.emp.employer_id, via: who.staff ? 'staff' : 'employer' })).run();
  return new Response(bytes, { status: 200, headers: { 'Content-Type': row.content_type, 'Content-Disposition': `attachment; filename="cv.${row.ext}"`, ...HEADERS } });
}

const CVS_PATH = /^\/api\/employer\/cvs\/(acct:[0-9a-f]{24})$/;

/** The employer-side entitlement routes; null = not one of them. Writes arrive with CSRF + Idempotency-Key checked. */
export async function employerEntitlementRoute(ctx, who, path, method, url) {
  if (method === 'GET') {
    if (path === '/employer/tools' ) return new Response(null, { status: 301, headers: { Location: '/employer/tools/' } });
    if (path === '/employer/tools/') return toolsHtml(ctx.site, who.email, false);
    if (path === '/employer/tools.js') return toolsJs();
    if (path === '/api/employer/entitlements') return balances(ctx, who);
    if (path === '/api/employer/cvs') return cvSearch(ctx, who, url);
    let cvPath = path; // the page builds the link with encodeURIComponent, so the colon arrives as %3A
    try { cvPath = decodeURIComponent(path); } catch { /* malformed: no match below */ }
    const m = CVS_PATH.exec(cvPath);
    if (m && ACCT_RE.test(m[1])) return cvView(ctx, who, url, m[1]);
  }
  return null;
}

// ---------- staff ----------

function intOrNull(v, field, bad) {
  if (v === null) return null;
  if (Number.isInteger(v) && v >= 0 && v <= 100000) return v;
  bad.push(field);
  return null;
}

export async function staffListEntitlements(ctx) {
  const { env, site, request, now } = ctx;
  const q = String(new URL(request.url).searchParams.get('q') || '').toLowerCase().trim().slice(0, 100);
  const { results } = await env.DB.prepare(`SELECT e.id AS employer_id, e.name, t.* FROM employers e LEFT JOIN employer_entitlements t ON t.employer_id = e.id
    WHERE e.site = ?1 AND (?2 = '' OR lower(e.name) LIKE '%' || ?2 || '%' OR e.id = ?2) ORDER BY e.name, e.id LIMIT 200`).bind(site, q).all();
  return json({ site, employers: results.map((r) => ({ employer_id: r.employer_id, name: r.name, entitlements: r.version ? view(r, now) : null })) });
}

/** PUT /api/admin/entitlements/:employer_id {version (0 = no row yet), featured_allowance, ...}: staff set balances. */
export async function staffPutEntitlements(ctx, employerId) {
  const { env, site, now, request, actor, idemKey } = ctx;
  const db = env.DB;
  const p = safeParam(employerId, EMP_RE);
  if (!p.ok) return json({ error: 'invalid_input', fields: ['employer_id'] }, 400);
  const emp = await db.prepare('SELECT id FROM employers WHERE id = ?1 AND site = ?2').bind(p.value, site).first();
  if (!emp) return err('not_found', 404);
  const body = await readBody(request);
  if (!body) return err('invalid_json', 400);
  const unknown = Object.keys(body).filter((k) => k !== 'version' && !COLS.includes(k));
  if (unknown.length) return json({ error: 'unknown_field', fields: unknown.slice(0, 10) }, 400);
  if (!Number.isInteger(body.version) || body.version < 0) return json({ error: 'invalid_input', fields: ['version'] }, 400);
  const cur = await entitlementRow(db, p.value);
  if ((cur ? cur.version : 0) !== body.version) return json({ error: 'version_conflict', version: cur ? cur.version : 0 }, 409);
  const next = {};
  const bad = [];
  for (const c of COLS) {
    const v = Object.hasOwn(body, c) ? body[c] : cur ? cur[c] : null;
    if (['cv_access', 'ad_access', 'pending'].includes(c)) {
      if (v === null || v === 0 || v === 1) next[c] = v;
      else if (typeof v === 'boolean') next[c] = v ? 1 : 0;
      else bad.push(c);
    } else if (c === 'cv_expiry' || c === 'ad_expiry') {
      if (v === null || (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v))) next[c] = v;
      else bad.push(c);
    } else if (c === 'feature_score') {
      next[c] = v === null || (Number.isInteger(v) && Math.abs(v) <= 1000000) ? v : (bad.push(c), null);
    } else next[c] = intOrNull(v, c, bad);
  }
  if (bad.length) return json({ error: 'invalid_input', fields: bad }, 400);
  // B5 fix pass (gate MINOR 9): a self-registered company still waiting in Pending companies is approved there (one
  // path: registration status, approval mail and credits move together), never by clearing `pending` here.
  if (next.pending === 0 && (cur ? cur.pending : null) !== 0
    && (await db.prepare("SELECT 1 AS x FROM employer_registrations WHERE employer_id = ?1 AND status = 'pending'").bind(p.value).first())) {
    return json({ error: 'registration_pending', message: 'This company is waiting in Pending companies: approve it there.' }, 409);
  }
  const ts = nowIso(now);
  const changed = COLS.filter((c) => (cur ? cur[c] : null) !== next[c]);
  const res = await db.batch([
    db.prepare(`INSERT INTO employer_entitlement_ledger (employer_id, kind, ref, delta, actor, created_at) VALUES (?1, 'adjust', ?2, ?3, ?4, ?5)
      ON CONFLICT (employer_id, kind, ref) DO NOTHING`).bind(p.value, idemKey, (next.job_credits ?? 0) - (cur?.job_credits ?? 0), actor, ts),
    db.prepare(`INSERT INTO employer_entitlements (employer_id, site, ${COLS.join(', ')}, source, version, created_at, updated_at)
      SELECT ?1, ?2, ${COLS.map((_, i) => `?${i + 3}`).join(', ')}, 'console', 1, ?13, ?13 WHERE changes() > 0
      ON CONFLICT (employer_id) DO UPDATE SET ${COLS.map((c) => `${c} = excluded.${c}`).join(', ')}, source = 'console', version = employer_entitlements.version + 1,
        updated_at = excluded.updated_at WHERE employer_entitlements.version = ?14`)
      .bind(p.value, site, ...COLS.map((c) => next[c]), ts, body.version),
    db.prepare(SQL_AUDIT).bind(ts, actor, 'employer.entitlements', 'employer', p.value, idemKey, JSON.stringify({ fields: changed })),
  ]);
  const replay = (res[0].meta?.changes ?? 0) === 0;
  return json({ employer_id: p.value, replayed: replay, changed, entitlements: view(await entitlementRow(db, p.value), now) });
}

// ---------- pages (no inline script: same-origin JS under the strict console CSP) ----------

const e = (s) => String(s).replace(/[&<>"']/g, (ch) => `&#${ch.charCodeAt(0)};`);

export function toolsHtml(site, email, staff) {
  const api = staff ? '/api/admin/entitlements' : '/api/employer/entitlements';
  const js = staff ? '/admin/entitlements.js' : '/employer/tools.js';
  const css = staff ? '/admin/console.css' : '/employer/console.css';
  const body = staff
    ? `<section><h2>Employer allowances and credits</h2><form id="find"><label>Employer name or id <input name="q" maxlength="100"></label><button type="submit">Find</button></form>
<div id="list" aria-live="polite"></div><p>Blank = not set. Featured / Premium / CV credits not set = none; job credits not set = not metered. Every change is audit-logged.</p></section>`
    : `<section><h2>Your allowances and credits</h2><div id="balances" aria-live="polite">Loading...</div></section>
<section><h2>Featured and Premium jobs</h2><p>Marking a live job Featured or Premium uses one from your allowance (once per job).</p><div id="jobs" aria-live="polite"></div></section>
<section><h2>Search CVs</h2><form id="cvs"><label>Keywords (job title, sector, area) <input name="q" maxlength="100"></label><button type="submit">Search</button></form>
<p>Only candidates who allow it are listed. Opening a CV uses one CV credit per candidate.</p><div id="cvresults" aria-live="polite"></div></section>`;
  return new Response(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GreenJobs ${staff ? 'employer allowances' : 'employer tools'} (${e(site)})</title><link rel="stylesheet" href="${css}"></head>
<body data-site="${e(site)}" data-api="${api}"><header><h1>${staff ? 'Employer allowances' : 'Featured jobs, credits and CV search'}</h1><p>Site <strong>${e(site)}</strong> &middot; signed in as ${e(email)} &middot; <a href="${staff ? '/admin/' : '/employer/'}">Posting console</a></p></header>
<main>${body}</main><script src="${js}" defer></script></body></html>`, { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8', ...HEADERS } });
}

const TOOLS_JS = `(() => {
  const $ = (s) => document.querySelector(s);
  const el = (tag, text) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = String(text); return n; };
  const uuid = () => crypto.randomUUID();
  const show = (v) => (v === null || v === undefined ? 'not set' : String(v));
  let emps = [];
  async function load() {
    const b = await (await fetch('/api/employer/entitlements', { credentials: 'same-origin' })).json();
    emps = b.employers || [];
    const box = $('#balances'); box.textContent = '';
    for (const x of emps) {
      const t = x.entitlements || {};
      const p = el('p', x.name + ': featured allowance ' + show(t.featured_allowance) + ' (live featured ' + x.featured_live + '), premium allowance ' + show(t.premium_allowance)
        + ', job credits ' + (t.job_credits === null || t.job_credits === undefined ? 'not metered' : t.job_credits) + ', CV access ' + (t.cv_access_active ? 'on' + (t.cv_expiry ? ' until ' + t.cv_expiry : '') : 'off')
        + ', CV credits ' + (t.cv_credits === null || t.cv_credits === undefined ? (t.cv_access_active ? 'not metered' : 'none') : t.cv_credits));
      box.append(p);
    }
    const j = await (await fetch('/api/employer/jobs', { credentials: 'same-origin' })).json();
    const jl = $('#jobs'); jl.textContent = '';
    const ul = el('ul');
    for (const job of (j.jobs || []).filter((x) => x.status === 'live')) {
      const li = el('li', job.title + ' (' + job.employer + ') ');
      for (const kind of ['featured', 'premium']) {
        const btn = el('button', (job[kind] ? 'Remove ' : 'Make ') + kind);
        btn.type = 'button';
        btn.addEventListener('click', async () => {
          const r = await fetch('/api/employer/jobs/' + encodeURIComponent(job.id) + '/promote', { method: 'POST', credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json', 'Idempotency-Key': uuid() }, body: JSON.stringify({ [kind]: !job[kind] }) });
          const out = await r.json();
          if (!r.ok) alert('Not done: ' + (out.error || r.status));
          load();
        });
        li.append(btn);
      }
      ul.append(li);
    }
    jl.append(ul);
  }
  $('#cvs').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const q = new FormData(ev.target).get('q') || '';
    const emp = emps.length === 1 ? '' : '&employer_id=' + encodeURIComponent((emps[0] || {}).employer_id || '');
    const r = await fetch('/api/employer/cvs?q=' + encodeURIComponent(q) + emp, { credentials: 'same-origin' });
    const b = await r.json();
    const box = $('#cvresults'); box.textContent = '';
    if (!r.ok) { box.append(el('p', b.error === 'no_cv_access' ? 'CV search is not part of your account.' : 'Not done: ' + (b.error || r.status))); return; }
    if (!b.results.length) box.append(el('p', 'No matching CVs.'));
    const ul = el('ul');
    for (const c of b.results) {
      const li = el('li', c.name + ' - ' + c.headline + ' - ' + c.location + ' (CV ' + c.cv_updated + ') ');
      const a = el('a', 'Open CV'); a.href = '/api/employer/cvs/' + encodeURIComponent(c.candidate) + '?employer_id=' + encodeURIComponent(b.employer_id);
      li.append(a); ul.append(li);
    }
    box.append(ul);
  });
  load();
})();`;

const STAFF_JS = `(() => {
  const $ = (s) => document.querySelector(s);
  const el = (tag, text) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = String(text); return n; };
  const COLS = ${JSON.stringify(COLS)};
  async function find(q) {
    const b = await (await fetch('/api/admin/entitlements?q=' + encodeURIComponent(q || ''), { credentials: 'same-origin' })).json();
    const box = $('#list'); box.textContent = '';
    for (const x of b.employers || []) {
      const f = el('form'); const t = x.entitlements || {};
      f.append(el('h3', x.name + ' (' + x.employer_id + ')'));
      for (const c of COLS) {
        const l = el('label', c + ' '); const i = el('input'); i.name = c; i.value = t[c] === null || t[c] === undefined ? '' : String(t[c]);
        l.append(i); f.append(l);
      }
      const s = el('button', 'Save'); s.type = 'submit'; f.append(s);
      const msg = el('span'); f.append(msg);
      f.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const body = { version: t.version || 0 };
        for (const c of COLS) {
          const v = f.elements[c].value.trim();
          body[c] = v === '' ? null : (c.endsWith('_expiry') ? v : Number(v));
        }
        const r = await fetch('/api/admin/entitlements/' + encodeURIComponent(x.employer_id), { method: 'PUT', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() }, body: JSON.stringify(body) });
        const out = await r.json();
        msg.textContent = r.ok ? ' Saved.' : ' Not done: ' + (out.error || r.status) + (out.fields ? ' ' + out.fields.join(', ') : '');
        if (r.ok) find(q);
      });
      box.append(f);
    }
  }
  $('#find').addEventListener('submit', (ev) => { ev.preventDefault(); find(new FormData(ev.target).get('q')); });
  find('');
})();`;

export function toolsJs() {
  return new Response(TOOLS_JS, { status: 200, headers: { 'Content-Type': 'text/javascript; charset=utf-8', ...HEADERS } });
}

export function staffEntitlementsJs() {
  return new Response(STAFF_JS, { status: 200, headers: { 'Content-Type': 'text/javascript; charset=utf-8', ...HEADERS } });
}
