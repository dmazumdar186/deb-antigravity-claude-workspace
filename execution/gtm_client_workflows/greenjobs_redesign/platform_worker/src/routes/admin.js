// Staff posting console API: create, edit (optimistic lock), close (idempotent), list.
// Callers (index.js) have already verified the Access JWT + allow-list, the same-origin Origin,
// the JSON content type and the Idempotency-Key. Every write adds one audit_log row holding
// field NAMES only; a replayed Idempotency-Key returns the original result without a second write.
// SQL statements are the canonical shapes from build/d1/upserts.sql, always with bound params.

import { err, json, lowerSql, nowIso, todayUtc, uuidFromSeed } from '../util.js';
import { safeParam, validateJob } from '../validate.js';
import { SQL_FACETS_UPSERT, allSectors, consoleFacets, facetsParams, facetsStmt, validatePicks } from '../facets.js';
import { regionTerms, splitRegions } from '../render/lib.js';
import { slugOf } from './board.js';
import { JOB_FLAGS_UPSERT } from '../sql_0003.js';
import { boardOrigin } from '../formpage.js';
import { parseReference, referenceEditStmt, referenceStmt } from '../job_ref.js';

const MAX_JSON_BYTES = 64 * 1024;

const SQL_EMPLOYER_UPSERT = `INSERT INTO employers (id, site, source, source_id, name, name_norm, contact_name, contact_email, phone, website, logo_key, last_active_at, created_at, updated_at)
VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?13)
ON CONFLICT (id) DO UPDATE SET
  name = excluded.name, name_norm = excluded.name_norm, contact_name = excluded.contact_name,
  contact_email = excluded.contact_email, phone = excluded.phone, website = excluded.website,
  logo_key = CASE WHEN employers.logo_key LIKE 'employer-logos/%' THEN employers.logo_key ELSE COALESCE(excluded.logo_key, employers.logo_key) END,
  last_active_at = NULLIF(MAX(COALESCE(employers.last_active_at, ''), COALESCE(excluded.last_active_at, '')), ''),
  updated_at = excluded.updated_at
WHERE employers.name IS NOT excluded.name OR employers.contact_email IS NOT excluded.contact_email
   OR employers.last_active_at IS NOT excluded.last_active_at OR employers.website IS NOT excluded.website`;

const SQL_JOB_UPSERT = `INSERT INTO jobs (id, site, source, source_id, employer_id, title, location, region, job_type, sal_min, sal_max, currency, period, sal_text, sectors_json, summary, description, apply_mode, apply_email, apply_url, status, posted_at, closing_at, created_by, created_at, updated_at)
VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16, ?17, ?18, ?19, ?20, ?21, ?22, ?23, ?24, ?25, ?25)
ON CONFLICT (id) DO UPDATE SET
  title = excluded.title, location = excluded.location, region = excluded.region, job_type = excluded.job_type,
  sal_min = excluded.sal_min, sal_max = excluded.sal_max, currency = excluded.currency, period = excluded.period,
  sal_text = excluded.sal_text, sectors_json = excluded.sectors_json, summary = excluded.summary,
  description = excluded.description, closing_at = excluded.closing_at,
  apply_mode = excluded.apply_mode, apply_email = excluded.apply_email, apply_url = excluded.apply_url,
  status = CASE WHEN jobs.status = 'closed' THEN 'closed' ELSE excluded.status END,
  version = jobs.version + 1, updated_at = excluded.updated_at
WHERE jobs.source = 'strategies'`;

// A console edit takes ownership of the row (source = 'console'), so the import upsert's
// `WHERE jobs.source = 'strategies'` guard stops a later re-import overwriting it (#15).
// UNIQUE (site, source, source_id) cannot collide: an imported row's source_id is the Strategies id,
// which is also in its PRIMARY KEY '{site}:strat:{id}', and console-created rows carry source_id NULL.
// Every create field is editable (panel D #4); reopening (status closed -> live/draft) clears closed_at.
const SQL_JOB_EDIT = `UPDATE jobs SET title = ?3, location = ?4, description = ?5, closing_at = ?6, apply_mode = ?7, apply_email = ?8,
  apply_url = ?9, sal_min = ?10, sal_max = ?11, currency = ?12, sal_text = ?13, status = ?14,
  employer_id = ?16, region = ?17, job_type = ?18, summary = ?19, sectors_json = ?20, period = ?21,
  closed_at = CASE WHEN ?14 = 'closed' THEN closed_at ELSE NULL END,
  posted_at = CASE WHEN ?14 = 'live' AND posted_at IS NULL THEN ?15 ELSE posted_at END,
  source = 'console', version = version + 1, updated_at = ?15
WHERE id = ?1 AND version = ?2`;

// B3 D3: the cross-posted twin of an edited job takes the same shared fields (its own region, location, employer row)
// in the SAME batch, only when the edited row's UPDATE above landed (guarded on its new version + updated_at).
const SQL_TWIN_EDIT = SQL_JOB_EDIT.replace('WHERE id = ?1 AND version = ?2',
  'WHERE id = ?1 AND version = ?2 AND (SELECT version FROM jobs WHERE id = ?22) = ?23 AND (SELECT updated_at FROM jobs WHERE id = ?22) = ?15');

const SQL_JOB_CLOSE = `UPDATE jobs SET status = 'closed', closed_at = ?2, version = version + 1, updated_at = ?2
WHERE id = ?1 AND status <> 'closed'`;

export const SQL_AUDIT = `INSERT OR IGNORE INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json)
VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)`;

const PICKS = ['sectors', 'region', 'regions', 'job_type', 'workplace'];
const EDITABLE = new Set(['featured', 'title', 'employer', 'location', 'region', 'regions', 'job_type', 'workplace', 'description', 'summary', 'sal_min', 'sal_max', 'currency', 'period', 'sal_text', 'sectors',
  'closing', 'apply_mode', 'apply_email', 'apply_url', 'status', 'version', 'reference']);
const CREATABLE = new Set(['featured', 'title', 'employer', 'location', 'region', 'regions', 'region_by_site', 'regions_by_site', 'sites', 'workplace', 'job_type', 'description', 'summary', 'sal_min', 'sal_max', 'currency', 'period', 'sal_text', 'sectors',
  'apply_mode', 'apply_email', 'apply_url', 'closing', 'status', 'reference']);

export function nameNorm(name) {
  return String(name)
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s]/gu, ' ')
    .replace(/\b(ltd|limited|plc|llc|inc|dac|uc)\b/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

export async function readJson(request) {
  const len = Number(request.headers.get('Content-Length') || 0);
  if (len > MAX_JSON_BYTES) return { ok: false, res: err('payload_too_large', 413) };
  const text = await request.text();
  if (text.length > MAX_JSON_BYTES) return { ok: false, res: err('payload_too_large', 413) };
  try {
    const body = JSON.parse(text || '{}');
    if (!body || typeof body !== 'object' || Array.isArray(body)) return { ok: false, res: err('invalid_json', 400) };
    return { ok: true, body };
  } catch {
    return { ok: false, res: err('invalid_json', 400) };
  }
}

function auditStmt(db, { now, actor, action, entityId, requestId, detail }) {
  return db.prepare(SQL_AUDIT).bind(nowIso(now), actor, action, 'job', entityId, requestId, JSON.stringify(detail));
}

async function priorAudit(db, requestId, action, entityId) {
  return entityId
    ? db.prepare('SELECT entity_id FROM audit_log WHERE request_id = ?1 AND action = ?2 AND entity_id = ?3').bind(requestId, action, entityId).first()
    : db.prepare('SELECT entity_id FROM audit_log WHERE request_id = ?1 AND action = ?2').bind(requestId, action).first();
}

const closingAt = (d) => (d ? `${d}T23:59:59Z` : null);
const parseArr = (s) => {
  try {
    const v = JSON.parse(s || '[]');
    return Array.isArray(v) ? v : [];
  } catch {
    return [];
  }
};

/** Public page of a job (for the console's "View live" link). */
/** 0020: a disabled company has no live job; only Enable on /admin/companies changes that. */
export const companyDisabled = async (db, id) => Boolean(id && (await db.prepare('SELECT 1 AS x FROM employer_status WHERE employer_id = ?1 AND disabled = 1').bind(id).first()));
export const companyDisabledRes = (id) => json({ error: 'company_disabled', employer_id: id }, 409);

export const publicPath = (id) => `/${id.split(':')[0]}/jobs/${slugOf(id)}/`;
/** B3 D4: the link is absolute to the job's OWN board (CANONICAL_ORIGIN_<SITE>), so a UK copy's link works from the
 * IE console (production routes only /ie/jobs* on the IE host). Unset origin (tests, dev) = relative, as before. */
export const publicUrl = (env, id) => `${boardOrigin(env || {}, id.split(':')[0]) || ''}${publicPath(id)}`;

// B3 D3: a staff cross-post ([ie, uk]) creates 'ie:gj:<u>' and 'uk:gj:<u>' (one uuid), so each copy finds its twin by
// swapping the site prefix. Only console uuids ('gj') are twinned: imported ids ('strat') are per-site numbers.
const OTHER_SITE = { ie: 'uk', uk: 'ie' };
const SHARED = ['title', 'employer', 'description', 'summary', 'sectors', 'job_type', 'workplace', 'sal_min', 'sal_max', 'currency',
  'period', 'sal_text', 'closing', 'apply_mode', 'apply_email', 'apply_url', 'status', 'reference'];
export function twinIdOf(id) {
  const [s, src, ref] = String(id).split(':');
  return src === 'gj' && OTHER_SITE[s] && ref ? `${OTHER_SITE[s]}:gj:${ref}` : null;
}

function jobView(r, env) {
  const list = splitRegions(r.site, r.f_job_id ? parseArr(r.f_regions) : (r.region ? [r.region] : []), r.f_workplace, r.f_loc);
  const facets = r.f_job_id ? { sectors: allSectors(parseArr(r.f_sectors), parseArr(r.sectors_json)), region: list[0] || '', regions: list, job_type: r.f_type, workplace: r.f_workplace } : null;
  return {
    id: r.id, title: r.title, employer: r.employer || '', location: r.location, // raw on purpose (B5.1): it prefills the Edit form, and a Save must not rewrite a stored "||" list the user never touched
    region: facets ? facets.region : r.region ? list[0] : r.region,
    // every region of the job (H21); `region` stays the first one for older clients
    regions: list,
    job_type: facets ? facets.job_type : r.job_type, workplace: facets ? facets.workplace : 'unspecified',
    sal_min: r.sal_min, sal_max: r.sal_max, currency: r.currency, period: r.period, sal_text: r.sal_text,
    sectors: facets ? facets.sectors : parseArr(r.sectors_json),
    summary: r.summary, description: r.description, apply_mode: r.apply_mode, apply_email: r.apply_email,
    apply_url: r.apply_url, reference: r.job_ref || '', status: r.status, posted: r.posted_at ? r.posted_at.slice(0, 10) : '',
    closing: r.closing_at ? r.closing_at.slice(0, 10) : '', source: r.source, version: r.version, updated_at: r.updated_at,
    facets_set: Boolean(facets), url: publicUrl(env, r.id), featured: r.fl_featured === 1,
    // B4: the boards this post is on (its own, plus the cross-posted twin's), so the console's Copy re-ticks them
    sites: r.twin_id ? [r.site, String(r.twin_id).split(':')[0]].sort() : [r.site],
  };
}

const SELECT_JOB = `SELECT j.*, e.name AS employer, f.job_id AS f_job_id, f.sectors_json AS f_sectors, f.regions_json AS f_regions,
  f.job_type AS f_type, f.workplace AS f_workplace, f.loc_class AS f_loc, fl.featured AS fl_featured, m.job_ref, t.id AS twin_id
  FROM jobs j LEFT JOIN employers e ON e.id = j.employer_id LEFT JOIN job_facets f ON f.job_id = j.id
  LEFT JOIN job_flags fl ON fl.job_id = j.id LEFT JOIN job_strategies_meta m ON m.job_id = j.id
  LEFT JOIN jobs t ON t.id = (CASE WHEN substr(j.id, 1, 6) = 'ie:gj:' THEN 'uk:' || substr(j.id, 4)
    WHEN substr(j.id, 1, 6) = 'uk:gj:' THEN 'ie:' || substr(j.id, 4) END)`;

async function loadJob(db, site, id) {
  return db.prepare(`${SELECT_JOB} WHERE j.id = ?1 AND j.site = ?2`).bind(id, site).first();
}

export function parseJobId(raw, site) {
  const r = safeParam(raw);
  if (!r.ok) return { ok: false, res: err('invalid_id', 400) };
  if (!r.value.startsWith(`${site}:`)) return { ok: false, res: err('not_found', 404) };
  return { ok: true, id: r.value };
}

/** B5.3 (Diana Lupu, 3 Dec): ?q= job-title search for the admin and employer job lists. Case-insensitive
 * substring (instr on lowerSql(): no LIKE wildcards to escape), bound, 1..100 chars; blank = no filter (null);
 * false = refused (too long or control characters). */
export function titleQuery(params) {
  const raw = (params.get('q') || '').trim();
  if (!raw) return null;
  if (raw.length > 100 || /[\u0000-\u001f\u007f]/.test(raw)) return false;
  return raw.toLowerCase();
}
export const TITLE_MATCH = (a, p, q) => `(${p} IS NULL OR instr(${lowerSql(`${a}.title`, q)}, ${p}) > 0)`;

/** B5.4.1 (Diana, admin staff with no company account): ?employer= narrows the admin list to one company: a
 * case-insensitive substring of the employer name, same bounds as ?q= (1..100 chars, bound, blank = no filter). */
export function employerQuery(params) {
  return titleQuery(new URLSearchParams({ q: params.get('employer') || '' }));
}
export const EMPLOYER_MATCH = (a, p, q) => `(${p} IS NULL OR instr(${lowerSql(`COALESCE(${a}.name, '')`, q)}, ${p}) > 0)`;

/** B5.4.1 S2: one page per request (default 50, max 200) with the match total, so the console never walks every
 * page (19,498 ie jobs used ~50 requests of RATE_ADMIN_PER_MIN=60 and the next search was rate_limited). */
export async function listAdminJobs(ctx) {
  const { env, site, request } = ctx;
  const q = new URL(request.url).searchParams;
  const limit = Math.min(200, Math.max(1, Number.parseInt(q.get('limit') || '50', 10) || 50));
  const offset = Math.min(1_000_000, Math.max(0, Number.parseInt(q.get('offset') || '0', 10) || 0));
  const status = q.get('status');
  if (status && !['draft', 'live', 'closed'].includes(status)) return err('invalid_status', 400);
  const title = titleQuery(q);
  if (title === false) return err('invalid_q', 400);
  const employer = employerQuery(q);
  if (employer === false) return err('invalid_employer', 400);
  // P0 6 Dec: only the active filters go into the SQL, so the page walks index jobs_site_updated (migration 0016) in
  // order and stops after limit + 1 rows, and the unfiltered COUNT is a covering index count with no employers join.
  // The old always-on "(?n IS NULL OR ...)" form scanned every job of the site with 4 joins per row plus a temp sort
  // (~150k D1 rows per load on 19.5k ie jobs); two consoles at once overloaded D1 and the list answered 500.
  const binds = [site];
  const conds = ['j.site = ?1'];
  const add = (sql, v) => { binds.push(v); conds.push(sql(`?${binds.length}`)); };
  if (status) add((p) => `j.status = ${p}`, status);
  if (title !== null) add((p) => `instr(${lowerSql('j.title', title)}, ${p}) > 0`, title);
  if (employer !== null) add((p) => `instr(${lowerSql("COALESCE(e.name, '')", employer)}, ${p}) > 0`, employer);
  const where = conds.join(' AND ');
  const n = binds.length;
  const [{ results }, count] = await Promise.all([
    env.DB.prepare(`${SELECT_JOB} WHERE ${where} ORDER BY j.updated_at DESC, j.id LIMIT ?${n + 1} OFFSET ?${n + 2}`)
      .bind(...binds, limit + 1, offset).all(),
    env.DB.prepare(`SELECT COUNT(*) AS n FROM jobs j${employer !== null ? ' LEFT JOIN employers e ON e.id = j.employer_id' : ''} WHERE ${where}`)
      .bind(...binds).first(),
  ]);
  const more = results.length > limit;
  return json({ jobs: results.slice(0, limit).map((r) => jobView(r, env)), next_offset: more ? offset + limit : null, offset, limit, total: count ? count.n : null });
}

/** B5.4.1: the Company box's typeahead: up to 20 distinct employer names on this site that contain ?q= (case-insensitive,
 * bound, 1..100 chars) and either have at least one job or were created by staff (Create company, source 'console', so
 * a new company with 0 jobs can be picked). Disabled companies (0020) are left out: they cannot post. Blank q = none. */
export async function listAdminEmployers(ctx) {
  const { env, site, request } = ctx;
  const q = titleQuery(new URL(request.url).searchParams);
  if (q === false) return err('invalid_q', 400);
  if (q === null) return json({ employers: [] });
  const name = lowerSql('e.name', q);
  const { results } = await env.DB.prepare(
    `SELECT e.name AS name, COUNT(j.id) AS jobs FROM employers e LEFT JOIN jobs j ON j.employer_id = e.id AND j.site = ?1
      WHERE e.site = ?1 AND instr(${name}, ?2) > 0 AND (j.id IS NOT NULL OR e.source = 'console')
        AND NOT EXISTS (SELECT 1 FROM employer_status s WHERE s.employer_id = e.id AND s.disabled = 1)
      GROUP BY e.name ORDER BY (instr(${name}, ?2) = 1) DESC, COUNT(j.id) DESC, e.name LIMIT 20`,
  ).bind(site, q).all();
  return json({ employers: results.map((r) => ({ name: r.name, jobs: r.jobs })) });
}

export async function getAdminJob(ctx, rawId) {
  const p = parseJobId(rawId, ctx.site);
  if (!p.ok) return p.res;
  const r = await loadJob(ctx.env.DB, ctx.site, p.id);
  return r ? json(jobView(r, ctx.env)) : err('not_found', 404);
}

/** Find the employer row by normalised name on a site, or a statement creating it. Returns {id, stmt|null}. */
async function employerFor(db, site, name, ts) {
  const norm = nameNorm(name) || name.toLowerCase();
  const existing = await db.prepare('SELECT id FROM employers WHERE site = ?1 AND name_norm = ?2 ORDER BY id LIMIT 1').bind(site, norm).first();
  if (existing) return { id: existing.id, stmt: null };
  const empUuid = await uuidFromSeed(`employer|${site}|${norm}`);
  const id = `${site}:gj:${empUuid}`;
  return { id, stmt: db.prepare(SQL_EMPLOYER_UPSERT).bind(id, site, 'console', empUuid, name, norm, null, null, null, null, null, ts, ts) };
}

/**
 * Create one job per chosen site (panel D: one form posts to IE, UK or both). Body: the job fields plus
 * `sites` (["ie"], ["uk"] or ["ie","uk"]; default the console's own site) and the taxonomy picks
 * `sectors` (1-5 names), `job_type`, `workplace`, and `region` or `region_by_site` ({ie, uk}).
 * Each site's row and its job_facets row commit in one batch; a replayed Idempotency-Key returns the same ids.
 */
export async function createJob(ctx) {
  const { env, site, now, actor, idemKey } = ctx;
  const db = env.DB;
  const { results: prior } = await db.prepare('SELECT entity_id FROM audit_log WHERE request_id = ?1 AND action = ?2 ORDER BY id').bind(idemKey, 'job.create').all();
  if (prior.length) {
    const ids = prior.map((r) => r.entity_id);
    return json({ id: ids[0], ids, urls: ids.map((i) => publicUrl(env, i)), version: 1, replayed: true }, 200);
  }
  const rb = await readJson(ctx.request);
  if (!rb.ok) return rb.res;
  const body = rb.body;
  const unknown = Object.keys(body).filter((k) => !CREATABLE.has(k));
  if (unknown.length) return json({ error: 'unknown_field', fields: unknown.slice(0, 20).map((k) => String(k).slice(0, 40)) }, 400);
  const sites = body.sites === undefined ? [site] : body.sites;
  if (!Array.isArray(sites) || !sites.length || sites.length > 2 || new Set(sites).size !== sites.length || !sites.every((s) => s === 'ie' || s === 'uk')) {
    return json({ error: 'invalid_input', fields: ['sites'] }, 400);
  }
  const rbs = body.region_by_site;
  if (rbs !== undefined && (rbs === null || typeof rbs !== 'object' || Array.isArray(rbs) || Object.keys(rbs).some((k) => k !== 'ie' && k !== 'uk'))) {
    return json({ error: 'invalid_input', fields: ['region_by_site'] }, 400);
  }
  const rgs = body.regions_by_site;
  if (rgs !== undefined && (rgs === null || typeof rgs !== 'object' || Array.isArray(rgs) || Object.keys(rgs).some((k) => !sites.includes(k)))) {
    return json({ error: 'invalid_input', fields: ['regions_by_site'] }, 400);
  }
  const today = todayUtc(now);
  const plans = [];
  const errors = new Set();
  for (const s of sites) {
    const input = { ...body, region: rbs && rbs[s] !== undefined ? rbs[s] : body.region, regions: rgs && rgs[s] !== undefined ? rgs[s] : body.regions };
    delete input.sites;
    delete input.region_by_site;
    delete input.regions_by_site;
    const v = validateJob(input, { site: s, today });
    const pk = validatePicks(input, s);
    for (const e of v.ok ? [] : v.errors) errors.add(e);
    for (const e of pk.errors) errors.add(e === 'region' && rbs ? 'region_by_site' : e === 'regions' && rgs && rgs[s] !== undefined ? 'regions_by_site' : e);
    if (v.ok && pk.ok) plans.push({ s, job: { ...v.value, region: pk.value.region, job_type: pk.value.job_type, sectors: pk.value.sectors }, picks: pk.value, flags: v.flags });
  }
  if (body.featured !== undefined && typeof body.featured !== 'boolean') errors.add('featured');
  const ref = parseReference(body.reference);
  if (!ref.ok) errors.add('reference');
  if (errors.size) return json({ error: 'invalid_input', fields: [...errors] }, 400);

  const ts = nowIso(now);
  const stmts = [];
  const ids = [];
  // B3 D3: one uuid for every site of the post (seeded on the first site, so a one-site post keeps its old id).
  const uuid = await uuidFromSeed(`job.create|${plans[0].s}|${idemKey}`);
  for (const { s, job, picks, flags } of plans) {
    const id = `${s}:gj:${uuid}`;
    ids.push(id);
    const emp = await employerFor(db, s, job.employer, ts);
    // 0020: a disabled company cannot post (Enable on /admin/companies first); nothing has been written yet
    if (!emp.stmt && (await companyDisabled(db, emp.id))) return companyDisabledRes(emp.id);
    if (emp.stmt) stmts.push(emp.stmt);
    stmts.push(
      db.prepare(SQL_JOB_UPSERT).bind(
        id, s, 'console', null, emp.id, job.title, job.location, job.region, job.job_type, job.sal_min, job.sal_max,
        job.currency, job.period, job.sal_text, JSON.stringify(job.sectors), job.summary, job.description, job.apply_mode,
        job.apply_email, job.apply_url, job.status, job.status === 'live' ? ts : null, closingAt(job.closing), actor, ts,
      ),
    );
    stmts.push(facetsStmt(db, id, consoleFacets(s, job, picks), 'console', ts));
    if (body.featured !== undefined) stmts.push(db.prepare(JOB_FLAGS_UPSERT).bind(id, body.featured ? 1 : 0, 'console', ts));
    if (ref.value) stmts.push(referenceStmt(db, { id, site: s, value: ref.value, ts }));
    stmts.push(auditStmt(db, { now, actor, action: 'job.create', entityId: id, requestId: idemKey, detail: { fields: Object.keys(body).sort(), flags, sites } }));
  }
  await db.batch(stmts);
  return json({ id: ids[0], ids, urls: ids.map((i) => publicUrl(env, i)), version: 1 }, 201);
}

/** opts.employer (B3 D2): an employer's edit never changes the featured flag (paid promote path only) nor the
 * employer row (pinned to the job's own), and never touches a twin; both keys are dropped, so the console body works. */
export async function editJob(ctx, rawId, opts = {}) {
  const { env, site, now, actor, idemKey } = ctx;
  const db = env.DB;
  const p = parseJobId(rawId, site);
  if (!p.ok) return p.res;
  const prior = await priorAudit(db, idemKey, 'job.update', p.id);
  const current = await loadJob(db, site, p.id);
  if (!current) return err('not_found', 404);
  if (prior) return json({ id: p.id, version: current.version, replayed: true }, 200);

  const rb = await readJson(ctx.request);
  if (!rb.ok) return rb.res;
  const body = rb.body;
  if (opts.employer) {
    delete body.featured;
    delete body.employer;
  }
  const bad = Object.keys(body).filter((k) => !EDITABLE.has(k));
  if (bad.length) return json({ error: 'field_not_editable', fields: bad.slice(0, 20).map((k) => String(k).slice(0, 40)) }, 400);
  if (!Number.isInteger(body.version) || body.version < 1) return json({ error: 'invalid_input', fields: ['version'] }, 400);
  if (body.version !== current.version) return json({ error: 'stale_version', version: current.version }, 409);

  const base = jobView(current, env);
  const merged = { ...base, ...body };
  delete merged.version;
  const provided = new Set(Object.keys(body));
  // H21: `regions` sent -> it is the list. An older client that sends only `region`: unchanged first region keeps
  // the stored list, a changed one replaces the list with that single region. No facets yet -> the raw label path.
  // GRE-1: the old combined label from an older tab still names the stored nationwide or remote region.
  const sameRegion = body.region === base.region || (regionTerms(body.region).length > 1 && regionTerms(body.region).includes(String(base.region).toLowerCase()));
  if (!provided.has('regions') && (!base.facets_set || !base.regions.length || (provided.has('region') && !sameRegion))) delete merged.regions;
  const allowStatus = current.status === 'closed' && !provided.has('status') ? ['closed'] : ['draft', 'live'];
  const today = todayUtc(now);
  // a wordless description is refused, but one already stored never blocks an edit (the console sends it back every time)
  const flat = (s) => String(s ?? '').replace(/\r\n?/g, '\n').trim();
  const storedDescription = flat(merged.description) === flat(base.description);
  const v = validateJob(merged, { site, today, provided, allowStatus, storedDescription });
  // Taxonomy picks: validated whenever the job has facets or the edit touches one; an imported job with no
  // facets yet keeps its raw labels until staff pick (or the import classifier writes them).
  const touchPicks = base.facets_set || PICKS.some((k) => provided.has(k));
  const pk = touchPicks ? validatePicks(merged, site) : { ok: true, errors: [], value: null };
  const errors = [...(v.ok ? [] : v.errors), ...pk.errors];
  const j = v.value;
  // Reopening a role whose closing date has passed would leave it invisible: ask for a new date.
  if (v.ok && current.status === 'closed' && j.status === 'live' && j.closing && j.closing < today && !provided.has('closing')) errors.push('closing');
  if (provided.has('featured') && typeof body.featured !== 'boolean') errors.push('featured');
  // checked only when it changes: a longer imported reference sent back untouched never blocks an edit
  const ref = provided.has('reference') && body.reference !== base.reference ? parseReference(body.reference) : null;
  if (ref && !ref.ok) errors.push('reference');
  // B3 D3: the twin copy (staff cross-post) takes the shared fields the edit sends; region and location stay its own.
  const twinRow = opts.employer ? null : await (async () => {
    const tid = twinIdOf(p.id);
    return tid ? loadJob(db, tid.split(':')[0], tid) : null;
  })();
  let tw = null;
  if (twinRow && !errors.length) {
    const tSite = twinRow.site;
    const tBase = jobView(twinRow, env);
    const tProvided = new Set(SHARED.filter((k) => provided.has(k)));
    const tMerged = { ...tBase };
    for (const k of tProvided) tMerged[k] = body[k];
    delete tMerged.version;
    if (!tBase.facets_set || !tBase.regions.length) delete tMerged.regions;
    const tAllow = twinRow.status === 'closed' && !tProvided.has('status') ? ['closed'] : ['draft', 'live'];
    const tv = validateJob(tMerged, { site: tSite, today, provided: tProvided, allowStatus: tAllow, storedDescription: storedDescription || !tProvided.has('description') });
    const tpk = touchPicks || tBase.facets_set ? validatePicks(tMerged, tSite) : { ok: true, errors: [], value: null };
    for (const e of [...(tv.ok ? [] : tv.errors), ...tpk.errors]) errors.push(`twin.${e}`);
    if (!errors.length) tw = { row: twinRow, site: tSite, base: tBase, provided: tProvided, j: tv.value, picks: tpk.value };
  }
  if (errors.length) return json({ error: 'invalid_input', fields: [...new Set(errors)] }, 400);
  const ts = nowIso(now);
  const stmts = [];
  let employerId = current.employer_id;
  if (provided.has('employer') && nameNorm(j.employer) !== nameNorm(current.employer || '')) {
    const emp = await employerFor(db, site, j.employer, ts);
    if (emp.stmt) stmts.push(emp.stmt);
    employerId = emp.id;
  }
  // H5: the same refusal as a new job when the edit would leave a disabled company's job live; closing and drafting pass
  if (j.status === 'live' && (await companyDisabled(db, employerId))) return companyDisabledRes(employerId);
  const picks = pk.value;
  const region = picks ? picks.region : j.region;
  const jobType = picks ? picks.job_type : j.job_type;
  const sectors = picks ? picks.sectors : j.sectors;
  const newVersion = body.version + 1;
  const updAt = stmts.length;
  stmts.push(db.prepare(SQL_JOB_EDIT).bind(p.id, body.version, j.title, j.location, j.description, closingAt(j.closing), j.apply_mode, j.apply_email, j.apply_url,
    j.sal_min, j.sal_max, j.currency, j.sal_text, j.status, ts, employerId, region, jobType, j.summary, JSON.stringify(sectors), j.period));
  if (picks) {
    // Guarded on the version the UPDATE above produced, so a stale edit (0 rows) writes no facets either.
    const params = facetsParams(p.id, consoleFacets(site, { ...j, job_type: jobType }, picks), 'console', ts);
    const VALUES = 'VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16, ?17, ?18)';
    if (!SQL_FACETS_UPSERT.includes(VALUES)) throw new Error('facets upsert shape changed');
    stmts.push(db.prepare(SQL_FACETS_UPSERT.replace(VALUES,
      'SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16, ?17, ?18 WHERE (SELECT version FROM jobs WHERE id = ?1) = ?19 AND (SELECT updated_at FROM jobs WHERE id = ?1) = ?14'))
      .bind(...params, newVersion));
  }
  if (provided.has('featured') && body.featured !== base.featured) {
    // GAP 7: the featured flag; guarded on the version the UPDATE produced, like the facets (a stale edit writes nothing)
    stmts.push(db.prepare(JOB_FLAGS_UPSERT.replace('VALUES (?1, ?2, ?3, ?4)', 'SELECT ?1, ?2, ?3, ?4 WHERE (SELECT version FROM jobs WHERE id = ?1) = ?5'))
      .bind(p.id, body.featured ? 1 : 0, 'console', ts, newVersion));
  }
  if (ref) stmts.push(referenceEditStmt(db, { id: p.id, site, value: ref.value, ts, version: newVersion }));
  let twinAt = -1;
  if (tw) {
    const tj = tw.j;
    let tEmp = tw.row.employer_id;
    if (tw.provided.has('employer') && nameNorm(tj.employer) !== nameNorm(tw.row.employer || '')) {
      const emp = await employerFor(db, tw.site, tj.employer, ts);
      if (emp.stmt) stmts.push(emp.stmt);
      tEmp = emp.id;
    }
    // H5: the twin's own company is disabled: a twin that is off the board stays off, and does not block this edit
    if (tj.status === 'live' && (await companyDisabled(db, tEmp))) {
      if (tw.row.status === 'live') return companyDisabledRes(tEmp);
      tj.status = tw.row.status;
      tw.held = true;
    }
    const tp = tw.picks;
    const tSectors = tp ? tp.sectors : tj.sectors;
    twinAt = stmts.length;
    stmts.push(db.prepare(SQL_TWIN_EDIT).bind(tw.row.id, tw.row.version, tj.title, tj.location, tj.description, closingAt(tj.closing), tj.apply_mode,
      tj.apply_email, tj.apply_url, tj.sal_min, tj.sal_max, tj.currency, tj.sal_text, tj.status, ts, tEmp, tp ? tp.region : tj.region,
      tp ? tp.job_type : tj.job_type, tj.summary, JSON.stringify(tSectors), tj.period, p.id, newVersion));
    if (tp) {
      const params = facetsParams(tw.row.id, consoleFacets(tw.site, { ...tj, job_type: tp.job_type }, tp), 'console', ts);
      const VALUES = 'VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16, ?17, ?18)';
      stmts.push(db.prepare(SQL_FACETS_UPSERT.replace(VALUES,
        'SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16, ?17, ?18 WHERE (SELECT version FROM jobs WHERE id = ?1) = ?19 AND (SELECT updated_at FROM jobs WHERE id = ?1) = ?14'))
        .bind(...params, tw.row.version + 1));
    }
    if (ref) stmts.push(referenceEditStmt(db, { id: tw.row.id, site: tw.site, value: ref.value, ts, version: tw.row.version + 1 }));
  }
  const res = await db.batch(stmts);
  const upd = res[updAt];
  if (!upd.meta || upd.meta.changes === 0) {
    const again = await priorAudit(db, idemKey, 'job.update', p.id);
    const now2 = await loadJob(db, site, p.id);
    if (again) return json({ id: p.id, version: now2?.version, replayed: true }, 200);
    return json({ error: 'stale_version', version: now2?.version ?? null }, 409);
  }
  const changed = [...provided].filter((k) => k !== 'version').sort();
  const reopened = current.status === 'closed' && j.status !== 'closed';
  await auditStmt(db, { now, actor, action: 'job.update', entityId: p.id, requestId: idemKey, detail: { fields: changed, flags: v.flags, ...(reopened ? { reopened: true } : {}) } }).run();
  const urls = [publicUrl(env, p.id)];
  if (tw) {
    if ((res[twinAt].meta?.changes ?? 0) > 0) {
      await auditStmt(db, { now, actor, action: 'job.update', entityId: tw.row.id, requestId: idemKey, detail: { fields: [...tw.provided].sort(), twin_of: p.id } }).run();
      if (!tw.held) urls.push(publicUrl(env, tw.row.id));
    } else console.error('admin: twin_edit_skipped (twin changed concurrently)');
  }
  return json({ id: p.id, version: newVersion, url: urls[0], urls }, 200);
}

/** Close a job (idempotent). B3 D3: a staff cross-post's twin closes in the same batch (opts.employer: never). */
export async function closeJob(ctx, rawId, opts = {}) {
  const { env, site, now, actor, idemKey } = ctx;
  const db = env.DB;
  const p = parseJobId(rawId, site);
  if (!p.ok) return p.res;
  const ts = nowIso(now);
  const tid = opts.employer ? null : twinIdOf(p.id);
  const twin = tid ? await db.prepare('SELECT id FROM jobs WHERE id = ?1').bind(tid).first() : null;
  const batch = await db.batch([db.prepare(SQL_JOB_CLOSE).bind(p.id, ts), ...(twin ? [db.prepare(SQL_JOB_CLOSE).bind(twin.id, ts)] : [])]);
  const res = batch[0];
  if (twin && (batch[1].meta?.changes ?? 0) > 0) {
    await auditStmt(db, { now, actor, action: 'job.close', entityId: twin.id, requestId: idemKey, detail: { fields: ['status', 'closed_at'], twin_of: p.id } }).run();
  }
  if (res.meta && res.meta.changes > 0) {
    await auditStmt(db, { now, actor, action: 'job.close', entityId: p.id, requestId: idemKey, detail: { fields: ['status', 'closed_at'] } }).run();
    const r = await loadJob(db, site, p.id);
    return json({ id: p.id, status: 'closed', version: r.version, already_closed: false }, 200);
  }
  const r = await loadJob(db, site, p.id);
  if (!r) return err('not_found', 404);
  return json({ id: p.id, status: 'closed', version: r.version, already_closed: true }, 200);
}
