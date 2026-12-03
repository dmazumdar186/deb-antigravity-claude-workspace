// Staff posting console API: create, edit (optimistic lock), close (idempotent), list.
// Callers (index.js) have already verified the Access JWT + allow-list, the same-origin Origin,
// the JSON content type and the Idempotency-Key. Every write adds one audit_log row holding
// field NAMES only; a replayed Idempotency-Key returns the original result without a second write.
// SQL statements are the canonical shapes from build/d1/upserts.sql, always with bound params.

import { err, json, nowIso, todayUtc, uuidFromSeed } from '../util.js';
import { cleanText, safeParam, validateJob } from '../validate.js';
import { SQL_FACETS_UPSERT, consoleFacets, facetsParams, facetsStmt, splitRegions, validatePicks } from '../facets.js';
import { mediaUrl } from './media.js';
import { slugOf } from './board.js';
import { JOB_FLAGS_UPSERT } from '../sql_0003.js';
import { boardOrigin } from '../formpage.js';

const MAX_JSON_BYTES = 64 * 1024;

const SQL_EMPLOYER_UPSERT = `INSERT INTO employers (id, site, source, source_id, name, name_norm, contact_name, contact_email, phone, website, logo_key, last_active_at, created_at, updated_at)
VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?13)
ON CONFLICT (id) DO UPDATE SET
  name = excluded.name, name_norm = excluded.name_norm, contact_name = excluded.contact_name,
  contact_email = excluded.contact_email, phone = excluded.phone, website = excluded.website,
  logo_key = COALESCE(excluded.logo_key, employers.logo_key),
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

const PICKS = ['sectors', 'region', 'job_type', 'workplace'];
// B5.5: employer_id (the employer picker), confirm_new_employer (the near-match warning was seen), reference, keywords.
const B55_FIELDS = ['employer_id', 'confirm_new_employer', 'reference', 'keywords'];
const EDITABLE = new Set([...B55_FIELDS, 'featured', 'title', 'employer', 'location', 'region', 'job_type', 'workplace', 'description', 'summary', 'sal_min', 'sal_max', 'currency', 'period', 'sal_text', 'sectors',
  'closing', 'apply_mode', 'apply_email', 'apply_url', 'status', 'version']);
const CREATABLE = new Set([...B55_FIELDS, 'featured', 'title', 'employer', 'location', 'region', 'region_by_site', 'sites', 'workplace', 'job_type', 'description', 'summary', 'sal_min', 'sal_max', 'currency', 'period', 'sal_text', 'sectors',
  'apply_mode', 'apply_email', 'apply_url', 'closing', 'status']);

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
export const publicPath = (id) => `/${id.split(':')[0]}/jobs/${slugOf(id)}/`;
/** B3 D4: the link is absolute to the job's OWN board (CANONICAL_ORIGIN_<SITE>), so a UK copy's link works from the
 * IE console (production routes only /ie/jobs* on the IE host). Unset origin (tests, dev) = relative, as before. */
export const publicUrl = (env, id) => `${boardOrigin(env || {}, id.split(':')[0]) || ''}${publicPath(id)}`;

// B3 D3: a staff cross-post ([ie, uk]) creates 'ie:gj:<u>' and 'uk:gj:<u>' (one uuid), so each copy finds its twin by
// swapping the site prefix. Only console uuids ('gj') are twinned: imported ids ('strat') are per-site numbers.
const OTHER_SITE = { ie: 'uk', uk: 'ie' };
const SHARED = ['title', 'employer', 'description', 'summary', 'sectors', 'job_type', 'workplace', 'sal_min', 'sal_max', 'currency',
  'period', 'sal_text', 'closing', 'apply_mode', 'apply_email', 'apply_url', 'status'];
export function twinIdOf(id) {
  const [s, src, ref] = String(id).split(':');
  return src === 'gj' && OTHER_SITE[s] && ref ? `${OTHER_SITE[s]}:gj:${ref}` : null;
}

function jobView(r, env) {
  const facets = r.f_job_id ? { sectors: parseArr(r.f_sectors), region: parseArr(r.f_regions)[0] || '', job_type: r.f_type, workplace: r.f_workplace } : null;
  return {
    id: r.id, title: r.title, employer: r.employer || '', location: r.location, // raw on purpose (B5.1): it prefills the Edit form, and a Save must not rewrite a stored "||" list the user never touched
    region: facets ? facets.region : r.region, job_type: facets ? facets.job_type : r.job_type, workplace: facets ? facets.workplace : 'unspecified',
    sal_min: r.sal_min, sal_max: r.sal_max, currency: r.currency, period: r.period, sal_text: r.sal_text,
    sectors: facets ? [...facets.sectors, ...parseArr(r.x_more)] : parseArr(r.sectors_json),
    summary: r.summary, description: r.description, apply_mode: r.apply_mode, apply_email: r.apply_email,
    apply_url: r.apply_url, status: r.status, posted: r.posted_at ? r.posted_at.slice(0, 10) : '',
    closing: r.closing_at ? r.closing_at.slice(0, 10) : '', source: r.source, version: r.version, updated_at: r.updated_at,
    facets_set: Boolean(facets), url: publicUrl(env, r.id), featured: r.fl_featured === 1,
    // B4: the boards this post is on (its own, plus the cross-posted twin's), so the console's Copy re-ticks them
    sites: r.twin_id ? [r.site, String(r.twin_id).split(':')[0]].sort() : [r.site],
    // B5.5: every region the job is listed under (the first is `region`), the employer row, reference and keywords
    regions: facets ? parseArr(r.f_regions) : (r.region ? [r.region] : []), employer_id: r.employer_id || null,
    reference: r.x_reference || '', keywords: r.x_keywords || '',
  };
}

const SELECT_JOB = `SELECT j.*, e.name AS employer, f.job_id AS f_job_id, f.sectors_json AS f_sectors, f.regions_json AS f_regions,
  f.job_type AS f_type, f.workplace AS f_workplace, fl.featured AS fl_featured, t.id AS twin_id,
  x.reference AS x_reference, x.keywords AS x_keywords, x.more_sectors_json AS x_more
  FROM jobs j LEFT JOIN employers e ON e.id = j.employer_id LEFT JOIN job_facets f ON f.job_id = j.id
  LEFT JOIN job_flags fl ON fl.job_id = j.id LEFT JOIN job_extras x ON x.job_id = j.id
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
 * substring (instr on lower(): no LIKE wildcards to escape), bound, 1..100 chars; blank = no filter (null);
 * false = refused (too long or control characters). */
export function titleQuery(params) {
  const raw = (params.get('q') || '').trim();
  if (!raw) return null;
  if (raw.length > 100 || /[\u0000-\u001f\u007f]/.test(raw)) return false;
  return raw.toLowerCase();
}
// B5.5 (item F): the same box also finds a job by its reference (job_extras, migration 0015).
export const TITLE_MATCH = (a, p) => `(${p} IS NULL OR instr(lower(${a}.title), ${p}) > 0
  OR instr(lower(COALESCE((SELECT xr.reference FROM job_extras xr WHERE xr.job_id = ${a}.id), '')), ${p}) > 0)`;

export async function listAdminJobs(ctx) {
  const { env, site, request } = ctx;
  const q = new URL(request.url).searchParams;
  const limit = Math.min(200, Math.max(1, Number.parseInt(q.get('limit') || '100', 10) || 100));
  const offset = Math.min(1_000_000, Math.max(0, Number.parseInt(q.get('offset') || '0', 10) || 0));
  const status = q.get('status');
  if (status && !['draft', 'live', 'closed'].includes(status)) return err('invalid_status', 400);
  const title = titleQuery(q);
  if (title === false) return err('invalid_q', 400);
  const { results } = await env.DB.prepare(
    `${SELECT_JOB} WHERE j.site = ?1 AND (?2 IS NULL OR j.status = ?2) AND ${TITLE_MATCH('j', '?5')} ORDER BY j.updated_at DESC, j.id LIMIT ?3 OFFSET ?4`,
  )
    .bind(site, status || null, limit + 1, offset, title)
    .all();
  const more = results.length > limit;
  return json({ jobs: results.slice(0, limit).map((r) => jobView(r, env)), next_offset: more ? offset + limit : null });
}

export async function getAdminJob(ctx, rawId) {
  const p = parseJobId(rawId, ctx.site);
  if (!p.ok) return p.res;
  const r = await loadJob(ctx.env.DB, ctx.site, p.id);
  return r ? json(jobView(r, ctx.env)) : err('not_found', 404);
}

// ---- B5.5 item 1: duplicate employers. The console picks an existing employer (typeahead, GET /api/admin/employers)
// and a NEW name that is close to an existing one ("Rail Safety and Standards Board" vs "... (RSSB)") is refused once
// with the near matches (409 employer_near_match) until staff pick one or confirm the new employer.
const NEAR_STOP = new Set(['the', 'and', 'of', 'co', 'company', 'group', 'for', 'in', 'a', 'an', 'ireland', 'uk']);
const nearTokens = (norm) => String(norm || '').split(' ').filter((t) => t && !NEAR_STOP.has(t));
function lev(a, b, cap) {
  if (Math.abs(a.length - b.length) > cap) return cap + 1;
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    let best = i;
    for (let j = 1; j <= b.length; j++) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (cur[j] < best) best = cur[j];
    }
    if (best > cap) return cap + 1;
    prev = cur;
  }
  return prev[b.length];
}
/** Two employer names (raw) are close but not the same normalised name. Pure; tested in b55_release.test.mjs. */
export function isNearMatch(rawA, rawB) {
  const a = nameNorm(rawA);
  const b = nameNorm(rawB);
  if (!a || !b || a === b) return false;
  const ta = nearTokens(a);
  const tb = nearTokens(b);
  if (!ta.length || !tb.length) return false;
  const sa = new Set(ta);
  const sb = new Set(tb);
  const inter = [...sa].filter((t) => sb.has(t)).length;
  const small = Math.min(sa.size, sb.size);
  const smallLen = (sa.size <= sb.size ? ta : tb).join('').length;
  if (inter === small && (small >= 2 || smallLen >= 4)) return true; // every word of one name is in the other
  const initials = (t) => t.map((x) => x[0]).join('');
  const all = (n) => n.split(' ').filter(Boolean);
  if (sa.size === 1 && ta[0].length >= 3 && (ta[0] === initials(tb) || ta[0] === initials(all(b)))) return true; // RSSB
  if (sb.size === 1 && tb[0].length >= 3 && (tb[0] === initials(ta) || tb[0] === initials(all(a)))) return true;
  if (inter / new Set([...ta, ...tb]).size >= 0.6) return true;
  const ca = ta.join('');
  const cb = tb.join('');
  return Math.min(ca.length, cb.length) >= 6 && lev(ca, cb, 2) <= 2; // a typo
}

/** Employers of a site whose name is near `name` (not the same normalised name), at most 8. */
export async function nearEmployers(db, site, name) {
  const { results } = await db.prepare('SELECT id, name FROM employers WHERE site = ?1 ORDER BY id LIMIT 5000').bind(site).all();
  return (results || []).filter((r) => isNearMatch(name, r.name)).slice(0, 8).map((r) => ({ id: r.id, name: r.name }));
}

export const EMPLOYER_ID_RE = /^(ie|uk):[a-z]{1,12}:[A-Za-z0-9-]{1,64}$/;

/** GET /api/admin/employers?q=: the employer picker (typeahead). Name contains q, this board only, at most 20; with
 * near=1 also the near matches of q. Each with its live job count and logo. Bound params; q 0..100 chars. */
export async function searchEmployers(ctx) {
  const { env, site, now } = ctx;
  const q = new URL(ctx.request.url).searchParams;
  const raw = (q.get('q') || '').trim();
  if (raw.length > 100 || /[\u0000-\u001f\u007f]/.test(raw)) return err('invalid_q', 400);
  const norm = nameNorm(raw);
  const { results } = await env.DB.prepare(
    `SELECT e.id, e.name, e.source, e.logo_key, (SELECT COUNT(*) FROM jobs j WHERE j.employer_id = e.id AND j.status = 'live'
       AND (j.closing_at IS NULL OR j.closing_at > ?3)) AS live_jobs
     FROM employers e WHERE e.site = ?1 AND (?2 = '' OR instr(e.name_norm, ?2) > 0 OR instr(lower(e.name), ?4) > 0)
     ORDER BY live_jobs DESC, e.name LIMIT 20`,
  ).bind(site, norm, nowIso(now), raw.toLowerCase()).all();
  const view = (r) => ({ id: r.id, name: r.name, source: r.source, live_jobs: Number(r.live_jobs || 0), logo_url: mediaUrl(r.logo_key) });
  const out = { employers: (results || []).map(view) };
  if (q.get('near') === '1' && raw) out.near = await nearEmployers(env.DB, site, raw);
  return json(out);
}

/** The employer of a create / edit on site `s`: the picked employer_id (this site's row), else the exact normalised
 * name, else a new row, refused with the near matches unless confirmNew. {id, name, stmt|null} | {near, site} | {bad}. */
async function resolveEmployer(db, s, name, employerId, confirmNew, ts) {
  if (employerId && employerId.startsWith(`${s}:`)) {
    const row = await db.prepare('SELECT id, name FROM employers WHERE id = ?1 AND site = ?2').bind(employerId, s).first();
    if (row) return { id: row.id, name: row.name, stmt: null };
    return { bad: true };
  }
  const emp = await employerFor(db, s, name, ts);
  if (emp.stmt && !confirmNew) {
    const near = await nearEmployers(db, s, name);
    if (near.length) return { near, site: s };
  }
  return { ...emp, name };
}

/** B5.5 items 9 + B: reference and keywords (job_extras). {ok, value:{reference, keywords}, errors}. */
export function validateExtras(body) {
  const errors = [];
  const ref = cleanText(body.reference, { max: 60, required: false });
  if (!ref.ok) errors.push('reference');
  const kw = cleanText(body.keywords, { max: 300, required: false });
  if (!kw.ok) errors.push('keywords');
  return { ok: !errors.length, errors, value: { reference: ref.ok ? ref.value : null, keywords: kw.ok ? kw.value : null } };
}
// ?5 = the job's 4th/5th sector (JSON list); job_facets keeps the first 3 (its CHECK, migration 0002)
export const SQL_EXTRAS_UPSERT = `INSERT INTO job_extras (job_id, site, reference, keywords, more_sectors_json, updated_at) VALUES (?1, ?2, ?3, ?4, ?5, ?6)
ON CONFLICT (job_id) DO UPDATE SET reference = excluded.reference, keywords = excluded.keywords, more_sectors_json = excluded.more_sectors_json,
  updated_at = excluded.updated_at`;
// guarded on the version a console edit's UPDATE produced (a stale edit writes no extras either)
const SQL_EXTRAS_GUARDED = `INSERT INTO job_extras (job_id, site, reference, keywords, more_sectors_json, updated_at) SELECT ?1, ?2, ?3, ?4, ?5, ?6
WHERE (SELECT version FROM jobs WHERE id = ?1) = ?7
ON CONFLICT (job_id) DO UPDATE SET reference = excluded.reference, keywords = excluded.keywords, more_sectors_json = excluded.more_sectors_json,
  updated_at = excluded.updated_at`;
/** The 4th and 5th sector of a pick list, as stored in job_extras. */
export const moreSectors = (sectors) => JSON.stringify((sectors || []).slice(3, 5));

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
 * `sectors` (1-3 names), `job_type`, `workplace`, and `region` or `region_by_site` ({ie, uk}).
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
  const today = todayUtc(now);
  const plans = [];
  const errors = new Set();
  const ex = validateExtras(body);
  for (const e of ex.errors) errors.add(e);
  let pickedId = null;
  if (body.employer_id !== undefined && body.employer_id !== null && body.employer_id !== '') {
    const pe = safeParam(body.employer_id, EMPLOYER_ID_RE);
    if (!pe.ok || !sites.includes(pe.value.split(':')[0])) errors.add('employer_id');
    else pickedId = pe.value;
  }
  if (body.confirm_new_employer !== undefined && typeof body.confirm_new_employer !== 'boolean') errors.add('confirm_new_employer');
  for (const s of sites) {
    const input = splitRegions({ ...body, region: rbs && rbs[s] !== undefined ? rbs[s] : body.region });
    delete input.sites;
    delete input.region_by_site;
    const v = validateJob(input, { site: s, today });
    const pk = validatePicks(input, s);
    for (const e of v.ok ? [] : v.errors) errors.add(e);
    for (const e of pk.errors) errors.add(e === 'region' && rbs ? 'region_by_site' : e);
    if (v.ok && pk.ok) plans.push({ s, job: { ...v.value, region: pk.value.region, job_type: pk.value.job_type, sectors: pk.value.sectors }, picks: pk.value, flags: v.flags });
  }
  if (body.featured !== undefined && typeof body.featured !== 'boolean') errors.add('featured');
  if (errors.size) return json({ error: 'invalid_input', fields: [...errors] }, 400);
  const emps = {};
  for (const { s, job } of plans) {
    const r = await resolveEmployer(db, s, job.employer, pickedId, body.confirm_new_employer === true, nowIso(now));
    if (r.bad) return json({ error: 'invalid_input', fields: ['employer_id'] }, 400);
    if (r.near) return json({ error: 'employer_near_match', site: r.site, matches: r.near }, 409);
    emps[s] = r;
  }

  const ts = nowIso(now);
  const stmts = [];
  const ids = [];
  // B3 D3: one uuid for every site of the post (seeded on the first site, so a one-site post keeps its old id).
  const uuid = await uuidFromSeed(`job.create|${plans[0].s}|${idemKey}`);
  for (const { s, job, picks, flags } of plans) {
    const id = `${s}:gj:${uuid}`;
    ids.push(id);
    const emp = emps[s];
    if (emp.stmt) stmts.push(emp.stmt);
    stmts.push(
      db.prepare(SQL_JOB_UPSERT).bind(
        id, s, 'console', null, emp.id, job.title, job.location, job.region, job.job_type, job.sal_min, job.sal_max,
        job.currency, job.period, job.sal_text, JSON.stringify(job.sectors), job.summary, job.description, job.apply_mode,
        job.apply_email, job.apply_url, job.status, job.status === 'live' ? ts : null, closingAt(job.closing), actor, ts,
      ),
    );
    stmts.push(facetsStmt(db, id, consoleFacets(s, job, picks), 'console', ts));
    if (ex.value.reference || ex.value.keywords || job.sectors.length > 3) stmts.push(db.prepare(SQL_EXTRAS_UPSERT).bind(id, s, ex.value.reference, ex.value.keywords, moreSectors(job.sectors), ts));
    if (body.featured !== undefined) stmts.push(db.prepare(JOB_FLAGS_UPSERT).bind(id, body.featured ? 1 : 0, 'console', ts));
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
    delete body.employer_id;
    delete body.confirm_new_employer;
  }
  const bad = Object.keys(body).filter((k) => !EDITABLE.has(k));
  if (bad.length) return json({ error: 'field_not_editable', fields: bad.slice(0, 20).map((k) => String(k).slice(0, 40)) }, 400);
  if (!Number.isInteger(body.version) || body.version < 1) return json({ error: 'invalid_input', fields: ['version'] }, 400);
  if (body.version !== current.version) return json({ error: 'stale_version', version: current.version }, 409);

  const base = jobView(current, env);
  const sentList = Array.isArray(body.region);
  splitRegions(body);
  const merged = { ...base, ...body };
  delete merged.version;
  if (Object.prototype.hasOwnProperty.call(body, 'region') && !sentList) delete merged.regions; // one region sent: just that one
  const provided = new Set(Object.keys(body));
  const allowStatus = current.status === 'closed' && !provided.has('status') ? ['closed'] : ['draft', 'live'];
  const today = todayUtc(now);
  const v = validateJob(merged, { site, today, provided, allowStatus });
  // Taxonomy picks: validated whenever the job has facets or the edit touches one; an imported job with no
  // facets yet keeps its raw labels until staff pick (or the import classifier writes them).
  const touchPicks = base.facets_set || PICKS.some((k) => provided.has(k));
  const pk = touchPicks ? validatePicks(merged, site) : { ok: true, errors: [], value: null };
  const errors = [...(v.ok ? [] : v.errors), ...pk.errors];
  const j = v.value;
  // Reopening a role whose closing date has passed would leave it invisible: ask for a new date.
  if (v.ok && current.status === 'closed' && j.status === 'live' && j.closing && j.closing < today && !provided.has('closing')) errors.push('closing');
  if (provided.has('featured') && typeof body.featured !== 'boolean') errors.push('featured');
  const ex = validateExtras(merged);
  errors.push(...ex.errors);
  const touchExtras = provided.has('reference') || provided.has('keywords');
  let pickedId = null;
  if (provided.has('employer_id') && body.employer_id !== null && body.employer_id !== '') {
    const pe = safeParam(body.employer_id, EMPLOYER_ID_RE);
    if (!pe.ok || !pe.value.startsWith(`${site}:`)) errors.push('employer_id');
    else pickedId = pe.value;
  }
  if (provided.has('confirm_new_employer') && typeof body.confirm_new_employer !== 'boolean') errors.push('confirm_new_employer');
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
    const tAllow = twinRow.status === 'closed' && !tProvided.has('status') ? ['closed'] : ['draft', 'live'];
    const tv = validateJob(tMerged, { site: tSite, today, provided: tProvided, allowStatus: tAllow });
    const tpk = touchPicks || tBase.facets_set ? validatePicks(tMerged, tSite) : { ok: true, errors: [], value: null };
    for (const e of [...(tv.ok ? [] : tv.errors), ...tpk.errors]) errors.push(`twin.${e}`);
    if (!errors.length) tw = { row: twinRow, site: tSite, base: tBase, provided: tProvided, j: tv.value, picks: tpk.value };
  }
  if (errors.length) return json({ error: 'invalid_input', fields: [...new Set(errors)] }, 400);
  const ts = nowIso(now);
  const stmts = [];
  let employerId = current.employer_id;
  if ((pickedId && pickedId !== current.employer_id) || (!pickedId && provided.has('employer') && nameNorm(j.employer) !== nameNorm(current.employer || ''))) {
    const emp = await resolveEmployer(db, site, j.employer, pickedId, body.confirm_new_employer === true, ts);
    if (emp.bad) return json({ error: 'invalid_input', fields: ['employer_id'] }, 400);
    if (emp.near) return json({ error: 'employer_near_match', site: emp.site, matches: emp.near }, 409);
    if (emp.stmt) stmts.push(emp.stmt);
    employerId = emp.id;
  }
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
  if (touchExtras || picks || current.x_more) stmts.push(db.prepare(SQL_EXTRAS_GUARDED).bind(p.id, site, ex.value.reference, ex.value.keywords, moreSectors(sectors), ts, newVersion));
  let twinAt = -1;
  if (tw) {
    const tj = tw.j;
    let tEmp = tw.row.employer_id;
    if (tw.provided.has('employer') && nameNorm(tj.employer) !== nameNorm(tw.row.employer || '')) {
      const emp = await employerFor(db, tw.site, tj.employer, ts);
      if (emp.stmt) stmts.push(emp.stmt);
      tEmp = emp.id;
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
    if (touchExtras || tp || tw.row.x_more) stmts.push(db.prepare(SQL_EXTRAS_GUARDED).bind(tw.row.id, tw.site, ex.value.reference, ex.value.keywords, moreSectors(tSectors), ts, tw.row.version + 1));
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
      urls.push(publicUrl(env, tw.row.id));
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
