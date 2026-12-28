// Public job reads (site from Host) and the bearer-authenticated export for the static rebuild.

import { displayLocations, err, json, nowIso, safeEqual, todayUtc } from '../util.js';
import { renderDescription, safeParam } from '../validate.js';
import { liveWhere } from '../live.js';
import { isOldPlatformUrl } from '../oldplatform.js';
import { descriptionHtml, redactContacts } from '../render/sanitise.js';
import { feedHtml, noSalary, splitRegions } from '../render/lib.js';
import { boardOrigin } from '../formpage.js';

const LIVE_SQL = `SELECT j.id, j.title, e.name AS employer, j.location, j.region, j.job_type, j.sal_min, j.sal_max,
  j.currency, j.period, j.sal_text, j.sectors_json, j.posted_at, j.closing_at, j.created_at, j.summary,
  j.description, j.apply_mode, j.apply_url, COALESCE(pr.hide_contact, 0) AS hide_contact, f.regions_json AS regions_json,
  f.workplace AS f_workplace, f.loc_class AS f_loc
  FROM jobs j LEFT JOIN employers e ON e.id = j.employer_id LEFT JOIN job_promotions pr ON pr.job_id = j.id
  LEFT JOIN job_facets f ON f.job_id = j.id
  WHERE j.site = ?1 AND ${liveWhere('j', '?2')}`;
// Keyset pagination (#22): ?limit= (default 500, floor 1, ceiling 1000) and ?after=<job id> cursor.
// Every page returns `next` (the last id on the page) or null at the end; callers follow it until null.
export const PAGE_DEFAULT = 500;
export const PAGE_MAX = 1000;

/** The query parameters listJobs reads (the last good copy is filed under these only, edge_cache.js); getJob reads none. */
export const JOBS_PARAMS = ['after', 'limit'];

/** Parse ?limit= and ?after=. Returns {ok, limit, after} or {ok:false, res}. */
export function parsePage(q, cors) {
  const n = Number.parseInt(q.get('limit') || '', 10);
  const limit = Number.isFinite(n) ? Math.min(PAGE_MAX, Math.max(1, n)) : PAGE_DEFAULT;
  const raw = q.get('after');
  if (raw === null || raw === '') return { ok: true, limit, after: null };
  const a = safeParam(raw);
  if (!a.ok) return { ok: false, res: err('invalid_cursor', 400, cors) };
  return { ok: true, limit, after: a.value };
}

/**
 * Request 4 (multi-region): every region the job was posted to, in the order chosen. Legacy `region` stays the
 * first one; a job without a facets row (or an empty list) falls back to its single legacy region.
 */
export function jobRegions(r) {
  let v = [];
  try {
    v = JSON.parse(r.regions_json || '[]');
  } catch {
    v = [];
  }
  const out = [...new Set((Array.isArray(v) ? v : []).filter((x) => typeof x === 'string' && x.trim()))];
  if (out.length) return out;
  return r.region ? [r.region] : [];
}

function parseSectors(s) {
  try {
    const v = JSON.parse(s || '[]');
    return Array.isArray(v) ? v.filter((x) => typeof x === 'string') : [];
  } catch {
    return [];
  }
}

/**
 * Public apply fields. apply_url only for link mode; apply_email is never selected (LIVE_SQL) nor returned:
 * an email-mode job applies through the on-site form and the Worker routes it server-side.
 */
export function publicApply(r) {
  const link = (r.apply_mode === 'link' || r.apply_mode === 'url') && typeof r.apply_url === 'string' && r.apply_url.startsWith('https://') && !isOldPlatformUrl(r.apply_url);
  return { apply_mode: link ? 'link' : 'email', apply_url: link ? r.apply_url : null };
}

// E06 (QA 2026-11-23): the JSON readers honour HideContactDetails like the job page (board.js), so a hidden
// employer's e-mail / phone never leaves through /api/jobs, /api/jobs/<id> or the export.
const hidden = (r) => r.hide_contact === 1 || r.hide_contact === true;
const shown = (r, s) => (hidden(r) ? redactContacts(s) : s);

/** Shape of one entry in the static site's data/jobs.json. */
export function toJobsJson(r) {
  // GRE-1: a stored combined nationwide/remote label is emitted as the region it now is
  const split = (list) => splitRegions(String(r.id).split(':')[0], list, r.f_workplace, r.f_loc);
  return {
    id: r.id,
    title: r.title,
    employer: r.employer || '',
    location: displayLocations(split([r.location || ''])[0]), // B5.1: old-platform "||" lists read "A, B"; D1 keeps the raw value
    region: split([r.region || ''])[0], // legacy single region (the first one chosen)
    regions: split(jobRegions(r)), // request 4: all regions; additive, readers of `region` are unchanged
    type: r.job_type || '',
    sal_text: r.sal_text || '',
    sectors: parseSectors(r.sectors_json),
    posted: (r.posted_at || '').slice(0, 10), // the source's posted date, never the import time
    closing: r.closing_at ? r.closing_at.slice(0, 10) : '',
    summary: shown(r, r.summary || ''),
  };
}

export async function listJobs(env, site, now, cors, url) {
  const today = todayUtc(now);
  const pg = parsePage(url ? url.searchParams : new URLSearchParams(), cors);
  if (!pg.ok) return pg.res;
  const SORT = "COALESCE(j.posted_at, '')";
  let stmt;
  if (pg.after) {
    // The cursor's sort key is read from jobs without the live filter, so a job closed between pages still anchors.
    const cur = await env.DB.prepare("SELECT COALESCE(posted_at, '') AS k FROM jobs WHERE id = ?1 AND site = ?2").bind(pg.after, site).first();
    if (!cur) return err('invalid_cursor', 400, cors);
    stmt = env.DB.prepare(`${LIVE_SQL} AND (${SORT} < ?4 OR (${SORT} = ?4 AND j.id > ?5)) ORDER BY ${SORT} DESC, j.id LIMIT ?3`)
      .bind(site, nowIso(now), pg.limit + 1, cur.k, pg.after);
  } else {
    stmt = env.DB.prepare(`${LIVE_SQL} ORDER BY ${SORT} DESC, j.id LIMIT ?3`).bind(site, nowIso(now), pg.limit + 1);
  }
  const { results } = await stmt.all();
  const page = results.slice(0, pg.limit);
  const next = results.length > pg.limit ? page[page.length - 1].id : null;
  return json({ today, jobs: page.map(toJobsJson), next }, 200, { ...cors, 'Cache-Control': 'public, max-age=60' });
}

export async function getJob(env, site, rawId, now, cors) {
  const id = safeParam(rawId);
  if (!id.ok) return err('invalid_id', 400, cors);
  if (!id.value.startsWith(`${site}:`)) return err('not_found', 404, cors);
  const r = await env.DB.prepare(`${LIVE_SQL} AND j.id = ?3`).bind(site, nowIso(now), id.value).first();
  if (!r) {
    // A job that was public and is now closed or past its closing date is 410 Gone (the board page says the same);
    // a draft or an unknown id stays 404, so a held job's existence is never revealed.
    const g = await env.DB.prepare(`SELECT status FROM jobs WHERE id = ?1 AND site = ?2`).bind(id.value, site).first();
    if (g && g.status !== 'draft') return err('gone', 410, cors);
    return err('not_found', 404, cors);
  }
  return json(
    {
      ...toJobsJson(r),
      description: shown(r, r.description),
      // GRE-5: editor-saved descriptions are HTML; sanitise them like the board page does, never escape the tags
      description_html: shown(r, feedHtml(descriptionHtml(r.description, `${boardOrigin(env, site) || ''}/`, renderDescription))),
      ...publicApply(r),
    },
    200,
    { ...cors, 'Cache-Control': 'public, max-age=60' },
  );
}

export async function exportJobs(request, env, now) {
  const auth = request.headers.get('Authorization') || '';
  const token = auth.startsWith('Bearer ') ? auth.slice(7) : '';
  if (!env.BUILD_TOKEN) return err('export_not_configured', 503);
  if (!(await safeEqual(token, env.BUILD_TOKEN))) return err('unauthenticated', 401);
  const q = new URL(request.url).searchParams;
  const site = q.get('site');
  if (site !== 'ie' && site !== 'uk') return err('invalid_site', 400);
  const pg = parsePage(q);
  if (!pg.ok) return pg.res;
  const today = todayUtc(now);
  const { results } = await env.DB.prepare(`${LIVE_SQL} AND (?4 IS NULL OR j.id > ?4) ORDER BY j.id LIMIT ?3`)
    .bind(site, nowIso(now), pg.limit + 1, pg.after)
    .all();
  const page = results.slice(0, pg.limit);
  const next = results.length > pg.limit ? page[page.length - 1].id : null;
  return json({
    site,
    today,
    next,
    jobs: page.map((r) => ({
      ...toJobsJson(r),
      sal_min: noSalary(r.sal_min, r.sal_max) ? null : r.sal_min,
      sal_max: noSalary(r.sal_min, r.sal_max) ? null : r.sal_max,
      cur: r.currency || '',
      period: r.period || '',
      description: shown(r, r.description),
      hide_contact: hidden(r) ? 1 : 0,
      ...publicApply(r),
    })),
  });
}
