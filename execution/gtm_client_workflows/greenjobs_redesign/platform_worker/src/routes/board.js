// Public board pages rendered from D1 (ARCHITECTURE.md §3.1): job list, job pages, sector views,
// the jobs sitemap and /api/stats. A post, edit or close in the console shows within about 15 s at the edge (the
// cache key carries the board's job version, src/edge_cache.js) plus the browser's own max-age=60 (metric M5: 15 minutes).
//
// Paths follow the static tree so the redesign's relative links keep working:
//   /{site}/jobs/            list (filters ?sector= ?loc= (alias ?region=) ?type= ?q=, ?page=N, 25 rows per page)
//   /{site}/jobs/<slug>/     one job; closed or expired -> 410 with a link to the list; unknown -> 404
//   /{site}/sectors/<slug>/  the list filtered to one taxonomy sector
//   /jobs/..., /sectors/...  301 to the /{host site}/ form
//   /sitemap-jobs.xml        every live job of the host's site
//   /jobboard/xmlfeeds/jobfeed.asp  the old Strategies feed URL (GAP J16, ops/legacy_feeds.json): RSS 2.0 of the same live jobs
// <slug> is the Strategies id for an imported job (/ie/jobs/11488772/, the URL the static demo already
// published) and "<source>-<ref>" otherwise (/ie/jobs/gj-<uuid>/).

import { descriptionHtml, redactContacts, stripTags } from '../render/sanitise.js';
import { TAXONOMY, UNVERIFIED_SOURCE, dashboardKpis, displayLocation, edition, noSalary, placeLocClass, regionTerms, salaryStats, sectorColor, sectorPay, splitRegions, tallies } from '../render/lib.js';
import { boardOnly, datasetFacets, employerPage, employerSlug, employersIndexSection, gonePage, homeEmployersStrip, homeRow, jobPage, landingCounts, listPage, sitemap, slim } from '../render/pages.js';
import { err, json, nowIso, SECURITY_HEADERS, todayUtc } from '../util.js';
import { boardOrigin } from '../formpage.js';
import { renderDescription } from '../validate.js';
import { isLive, liveWhere } from '../live.js';
import { isOldPlatformUrl } from '../oldplatform.js';
import { employerLogo } from '../render/brand.js';
import { r2Logo } from '../render/logo_key.js';
import { jobFileForPage } from '../job_file.js';
import { allSectors } from '../facets.js';

export const PAGE_SIZE = 25;
export const CACHE_SECONDS = 300; // edge TTL; a job write replaces the entry sooner (src/edge_cache.js)
const MAX_LIVE = 5000;
const SLUG_RE = /^(?:\d{1,20}|(gj|gaia|broadbean|idibu|logicmelon)-[A-Za-z0-9-]{1,64})$/; // gaia: feed jobs (ie:gaia:<wp id>)

/** D1 id -> public slug, and back. */
export function slugOf(id) {
  const [, source, ref] = String(id).split(':');
  return source === 'strat' ? ref : `${source}-${ref}`;
}
export function idOfSlug(site, slug) {
  if (!SLUG_RE.test(slug)) return null;
  if (/^\d+$/.test(slug)) return `${site}:strat:${slug}`;
  const i = slug.indexOf('-');
  return `${site}:${slug.slice(0, i)}:${slug.slice(i + 1)}`;
}

/** The origin a site's pages canonicalise to: CANONICAL_ORIGIN_IE/UK when set, else the request's own origin. */
export function canonicalOrigin(env, site, url) {
  const v = String(env[`CANONICAL_ORIGIN_${site.toUpperCase()}`] || '').replace(/\/+$/, '');
  return /^https:\/\/[a-z0-9.-]+$/i.test(v) ? v : url.origin;
}

const parseList = (s) => { try { const v = JSON.parse(s || '[]'); return Array.isArray(v) ? v.filter((x) => typeof x === 'string') : []; } catch { return []; } };

// Two forms of the same row. LIST leaves out the description (about half of the bytes) unless `text` has to be made
// from it: no stored search_text, or one that may not be shown because the contacts are hidden. FULL is for the pages
// that print description_html: a job page and the landing pages' JSON-LD.
const LIST = { description: 'CASE WHEN f.search_text IS NULL OR COALESCE(pr.hide_contact, 0) = 1 THEN j.description END', text: 'substr(f.search_text, 1, 1500)' };
const FULL = { description: 'j.description', text: 'f.search_text' };
const select = (form) => `SELECT j.id, j.site, j.title, j.location, j.sal_min, j.sal_max, j.currency, j.period, j.sal_text, j.summary, ${form.description} AS description,
  j.apply_mode, j.apply_url, j.status, j.posted_at, j.closing_at, j.created_at, j.updated_at, e.name AS employer, e.name_norm AS employer_norm, e.logo_key,
  COALESCE(fl.featured, 0) AS featured, COALESCE(pr.hide_contact, 0) AS hide_contact,
  j.sectors_json, m.job_ref, f.sectors_json AS f_sectors, f.regions_json AS f_regions, f.job_type AS f_type, f.workplace AS f_workplace, f.contract_json AS f_contract,
  f.loc_class AS f_loc, f.level AS f_level, f.is_agency AS f_agency, f.unverified_cur AS f_unverified, ${form.text} AS f_text
  FROM jobs j LEFT JOIN employers e ON e.id = j.employer_id LEFT JOIN job_facets f ON f.job_id = j.id
  LEFT JOIN job_flags fl ON fl.job_id = j.id LEFT JOIN job_promotions pr ON pr.job_id = j.id
  LEFT JOIN job_strategies_meta m ON m.job_id = j.id`;

// Per-isolate memo of sanitised descriptions, keyed on id + updated_at (an edit changes the key). Bounded.
const MEMO = new Map();
const MEMO_MAX = 4000;
function derived(r, origin) {
  const hide = r.hide_contact === 1 || r.hide_contact === true;
  const key = `${r.id}|${r.updated_at}|${origin}|${hide ? 1 : 0}`;
  let html = null;
  let text = null;
  const get = () => {
    if (html === null) {
      const hit = MEMO.get(key);
      if (hit) html = hit; // a blank (a LIST row has no description) is never a hit, so it cannot blank a job page
      else {
        html = descriptionHtml(r.description, `${origin}/`, renderDescription);
        if (hide) html = redactContacts(html); // E06: the employer chose HideContactDetails
        if (MEMO.size >= MEMO_MAX) MEMO.delete(MEMO.keys().next().value);
        MEMO.set(key, html);
      }
    }
    return html;
  };
  return { html: get, text: () => (text === null ? (text = stripTags(get())) : text) };
}

/** A D1 row -> the normalised job dict build_site.py renders (facets as stored; nothing re-classified).
 * `text` comes from job_facets.search_text (set at write time); a row without it falls back to sanitising. */
export function toJob(r, site, origin) {
  const slug = slugOf(r.id);
  const d = derived(r, origin);
  const hide = r.hide_contact === 1 || r.hide_contact === true;
  const text = hide ? d.text() : r.f_text != null ? r.f_text : d.text(); // search_text is unredacted: never shown when hidden
  const sectors = allSectors(parseList(r.f_sectors), parseList(r.sectors_json));
  const lg = employerLogo(site, slug, r.employer_norm, r.employer, r.logo_key);
  // Render-time guard: a link into the retired Strategies platform is never rendered (email mode instead).
  const link = r.apply_mode === 'link' && typeof r.apply_url === 'string' && r.apply_url.startsWith('https://') && !isOldPlatformUrl(r.apply_url);
  return {
    id: r.id, slug, title: r.title, employer: r.employer || 'Confidential employer', location: displayLocation(splitRegions(site, [r.location ?? ''], r.f_workplace, r.f_loc)[0]),
    regions: splitRegions(site, parseList(r.f_regions), r.f_workplace, r.f_loc), type: r.f_type || '', sal_min: noSalary(r.sal_min, r.sal_max) ? null : r.sal_min, sal_max: noSalary(r.sal_min, r.sal_max) ? null : r.sal_max, cur: r.currency || null,
    reference: (r.job_ref || '').trim(),
    period: r.period || null, sal_text: (r.sal_text || '').trim(), sectors, color: sectors[0] ? sectorColor(sectors[0]) : '',
    // The source's own posted date (Strategies LiveDate/CreateDate, Gaia date_gmt); never the import time.
    posted: (r.posted_at || '').slice(0, 10), closing: r.closing_at ? r.closing_at.slice(0, 10) : '',
    summary: (hide ? redactContacts((r.summary || '').trim()) : (r.summary || '').trim()) || text.slice(0, 180), text: text.slice(0, 1500),
    // Sanitised on demand: a page renders one description, not the whole board's (Workers CPU budget).
    get description_html() { return d.html(); },
    // GAP 4: the live boards' logo (Pages assets/logos/, captured by capture_live_brand.py) by Strategies job id,
    // then employer name; a monogram only when the live boards showed none. logo_key (R2) still counts as a logo
    // for the dashboard's listing-quality score.
    ...lg, has_logo: Boolean(lg.logo || r.logo_key), featured: r.featured === 1 || r.featured === true, href: `/${site}/jobs/${slug}/`, url: `${origin}/${site}/jobs/${slug}/`,
    loc_class: placeLocClass(r.f_loc || 'unspecified', r.location), workplace: r.f_workplace || 'unspecified', level: r.f_level || '', contract: parseList(r.f_contract),
    agency: Boolean(r.f_agency), currency_source: r.f_unverified ? UNVERIFIED_SOURCE : '',
    apply_mode: link ? 'link' : 'email', apply_url: link ? r.apply_url : '', status: r.status, updated_at: r.updated_at,
  };
}

/** Every live, unexpired job of a site: featured first, then newest (normalise()'s sort: posted desc, then title desc).
 * description_html is only there with { full: true }. Without it the rows come from the edge when they are there. */
export async function liveJobs(env, site, at, origin, { full = false } = {}) {
  const fromD1 = async () => (await env.DB.prepare(`${select(full ? FULL : LIST)} WHERE j.site = ?1 AND ${liveWhere('j', '?2')} LIMIT ?3`)
    .bind(site, at, MAX_LIVE).all()).results;
  const shared = !full && env.jobRows && env.jobRows.site === site ? env.jobRows : null;
  const rows = shared ? await shared.read(fromD1) : await fromD1();
  const jobs = rows.filter((r) => isLive(r, at)).map((r) => toJob(r, site, origin));
  // featured first (GAP 7: the live search results list featured adverts first), then normalise()'s order
  jobs.sort((a, b) => (Number(b.featured) - Number(a.featured)) || (a.posted < b.posted ? 1 : a.posted > b.posted ? -1 : a.title < b.title ? 1 : a.title > b.title ? -1 : 0));
  return jobs;
}

const norm = (s) => String(s || '').toLowerCase().replace(/\s+/g, ' ').trim();
/** Server-side filters, mirroring lib.js filterJobs for q / loc / sector / type / only. */
export function applyFilters(jobs, f, site) {
  const words = norm(f.q).split(' ').filter(Boolean);
  const secs = norm(f.sector).split('|').map((x) => x.trim()).filter(Boolean);
  const loc = norm(f.loc);
  const regs = regionTerms(f.loc); // GRE-1: an old combined label means both new regions
  const typ = norm(f.type);
  return jobs.filter((j) => {
    if (words.length) {
      const hay = norm([j.title, j.employer, j.location, j.summary, j.sectors.join(' '), j.type, j.text].join(' '));
      if (!words.every((w) => hay.includes(w))) return false;
    }
    if (loc && !(norm(j.location).includes(loc) || j.regions.some((r) => regs.includes(norm(r))))) return false;
    if (f.only && !boardOnly(site, j)) return false;
    if (secs.length && !j.sectors.some((s) => secs.includes(norm(s)))) return false;
    if (typ && norm(j.type) !== typ && !j.contract.includes(typ.replace(/ /g, '-'))) return false;
    return true;
  });
}

/** Each edition's board origin (CANONICAL_ORIGIN_<SITE>) for the edition switch (UX audit M2); null entries = relative. */
export const edOrigins = (env) => ({ ie: boardOrigin(env, 'ie'), uk: boardOrigin(env, 'uk') });

export const PAGE_REFERRER_POLICY = 'strict-origin-when-cross-origin';

export function htmlResponse(body, status, extra = {}) {
  return new Response(body, {
    status,
    headers: {
      // A page's own forms must send their Origin: under no-referrer Chrome sends "Origin: null" on a form POST and
      // the apply API refuses it (403 origin_not_allowed, eye review r2 N1). Same policy as the Pages boards.
      'Content-Type': 'text/html; charset=utf-8', ...SECURITY_HEADERS, 'Referrer-Policy': PAGE_REFERRER_POLICY, 'X-Frame-Options': 'SAMEORIGIN',
      'Cache-Control': status === 200 ? `public, max-age=60, s-maxage=${CACHE_SECONDS}` : 'public, max-age=60, s-maxage=60', ...extra,
    },
  });
}
const redirect = (location) => new Response(null, { status: 301, headers: { Location: location, 'Cache-Control': 'public, max-age=3600' } });

const BOARD = /^\/(ie|uk)\/(jobs|sectors|employers)\/(?:([^/]+)\/(?:index\.html)?)?(index\.html)?$/;
const SHORT = /^\/(jobs|sectors)(\/.*)?$/;

// The query parameters each public read uses. The last good copy (edge_cache.js) is filed under these only, so one that
// changes the answer must be listed here: json_last_good_h28.test.mjs fails when a route reads another.
export const SITE_PARAMS = ['site']; // statsRoute, homeRoute
export const BOARD_JOBS_PARAMS = ['after', 'limit', 'site', 'text', 'view']; // boardJobsRoute (view picks the route)
const SECTOR_PAGE_PARAMS = ['loc', 'only', 'page', 'q', 'region', 'type']; // region = loc in older links
/** The same for a page: the job list, a sector page; every other page (job, employer, landing, sitemap, feed) reads none. */
export function pageParams(path) {
  const [, , kind, slug] = BOARD.exec(path) || [];
  if (kind === 'jobs' && !slug) return [...SECTOR_PAGE_PARAMS, 'sector'];
  return kind === 'sectors' ? SECTOR_PAGE_PARAMS : [];
}

// U-S2: per-job views since the switch (job_counters, migration 0010). Counted for a human GET of a live job page only:
// never HEAD, never a crawler / monitor / link-preview fetch (User-Agent below, or none at all). Non-blocking through
// ctx.waitUntil when the caller passes the Worker's ctx; otherwise awaited, and recordJobView never throws, so a failed
// count never breaks the page. An edge-cached page is not re-rendered, so index.js switches the count off in here
// (ctx.countView = false) and counts the answer itself (countPageView): a cached page is a view too (2 Jan 2027).
export const BOT_UA = /bot|crawl|spider|slurp|preview|monitor|uptime|pingdom|headless|lighthouse|curl|wget|python|httpclient|go-http|axios|node-fetch|facebookexternalhit|embedly|whatsapp|telegram|discord|skype|bingpreview|semrush|ahrefs|mj12|yandex|baidu|duckduck|petal/i;
export function isCountableView(request, method = 'GET') {
  if (request.method !== method) return false;
  const ua = request.headers.get('User-Agent') || '';
  if (!ua || BOT_UA.test(ua)) return false;
  const purpose = `${request.headers.get('Purpose') || ''} ${request.headers.get('Sec-Purpose') || ''} ${request.headers.get('X-Moz') || ''}`;
  return !/prefetch|prerender/i.test(purpose);
}
async function countView(request, env, site, jobId, now, ctx) {
  if (!isCountableView(request) || (ctx && ctx.countView === false)) return;
  // employer.js imports admin.js, which imports this module: a lazy import breaks the cycle (bundled by wrangler)
  const { recordJobView } = await import('./employer.js');
  const p = recordJobView(env, site, jobId, now);
  if (ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(p);
  else await p;
}

/** The same count for an answer that may come from the edge cache: a 200 job page of this board, once per request. */
export async function countPageView(request, env, site, now, ctx, status) {
  const m = BOARD.exec(new URL(request.url).pathname);
  if (status !== 200 || !m || m[1] !== site || m[2] !== 'jobs' || !m[3]) return;
  const id = idOfSlug(site, m[3]);
  if (id) await countView(request, env, site, id, now, ctx);
}

// GRE-6 / H30: a link may name a sector by its old name ("Conservation, nature recovery & biodiversity"), a short one
// ("conservation", "waste jobs") or a slug. jobs.js and the server both match the exact taxonomy name only, so such a
// link listed 0 roles. Every value is resolved here, before anything renders, and 301s to the exact name(s); a value
// that names no sector is dropped, so an unknown name shows the whole board, never an empty one.
const MAX_SECTOR_PARAM = 1000; // all 15 names joined are about 450 characters
const ECOLOGY = 'Ecology, nature recovery & biodiversity';
const SECTOR_NOISE = new Set(['and', 'job', 'jobs', 'role', 'roles', 'sector', 'sectors']);
const squash = (v) => norm(v).replace(/[^a-z0-9]+/g, '');
const nameWords = (v) => norm(v).split(/[^a-z0-9]+/).filter(Boolean);
/** The taxonomy sector names one value stands for: [] when it names none. */
export function resolveSector(value) {
  const names = TAXONOMY.sectors.map((s) => s.name);
  const exact = names.find((n) => norm(n) === norm(value));
  if (exact) return [exact];
  const words = nameWords(value).map((w) => w.replace(/^(.{3,})jobs?$/, '$1')).filter((w) => w.length > 2 && !SECTOR_NOISE.has(w));
  if (!words.length) return [];
  if (words.some((w) => w.startsWith('conservation'))) return [ECOLOGY]; // the ConservationJobs board's sector
  if (words.length === 1 && words[0] === 'hse') return ['Health, safety & environment'];
  const hit = (n, w) => nameWords(n).some((x) => x.startsWith(w) || (w.length > 3 && w.endsWith('s') && x.startsWith(w.slice(0, -1))));
  const byWord = names.filter((n) => words.every((w) => hit(n, w)));
  const joined = words.join('');
  return byWord.length || joined.length < 6 ? byWord : names.filter((n) => squash(n).startsWith(joined)); // "renewableenergy"
}
/** The query string with every sector value resolved ("a|b" lists too), or '' when it is already exact. */
export function sectorQuery(site, params) {
  const raw = params.get('sector') || '';
  const parts = raw.slice(0, MAX_SECTOR_PARAM).split('|').filter((x) => norm(x));
  if (!parts.length) return '';
  const to = [...new Set(parts.flatMap(resolveSector))].join('|');
  if (to === raw) return '';
  const out = new URLSearchParams(params);
  if (to) out.set('sector', to);
  else out.delete('sector');
  // keeps that board's logo
  if (site === 'uk' && parts.length === 1 && to === ECOLOGY && /conservation/i.test(parts[0]) && !out.has('board')) out.set('board', 'conservationjobs');
  const qs = out.toString();
  return qs ? `?${qs}` : '?';
}

/** Returns a Response for a board path, or null when the path is not a board page. `ctx` (optional): the Worker's
 * ExecutionContext, so the job-view count runs after the response (waitUntil). */
export async function boardRoute(request, env, hostSite, now, ctx = null) {
  if (request.method !== 'GET' && request.method !== 'HEAD') return null;
  const url = new URL(request.url);
  const path = url.pathname;
  if (path === '/sitemap-jobs.xml') return sitemapResponse(env, hostSite, now, url);
  if (LEGACY_FEED.test(path)) return rssResponse(env, hostSite, now, url);
  const short = SHORT.exec(path);
  if (short && (short[1] === 'jobs' || short[2])) return redirect(`/${hostSite}${path}${url.search}`);
  const m = BOARD.exec(path);
  if (!m) return null;
  const [, site, kind, slug] = m;
  if ((kind === 'sectors' || kind === 'employers') && !slug) return null; // the static sectors / employers pages
  if (site !== hostSite) {
    const other = String(env[`CANONICAL_ORIGIN_${site.toUpperCase()}`] || '');
    return /^https:\/\//.test(other) ? redirect(`${other.replace(/\/+$/, '')}${path}${url.search}`) : null;
  }
  const renamed = kind === 'jobs' && !slug ? sectorQuery(site, url.searchParams) : '';
  if (renamed) return redirect(renamed === '?' ? path : `${path}${renamed}`);
  const today = todayUtc(now);
  const origin = canonicalOrigin(env, site, url);
  const indexable = env.ROBOTS_INDEX === '1';
  const jobs = await liveJobs(env, site, nowIso(now), origin, { full: kind === 'jobs' && Boolean(slug) });

  if (kind === 'jobs' && slug) {
    const id = idOfSlug(site, slug);
    const hit = id && jobs.find((j) => j.id === id);
    if (hit) {
      const res = htmlResponse(jobPage(hit, jobs, { site, today, canonical: hit.url, indexable, reqHost: url.hostname, edOrigins: edOrigins(env), file: await jobFileForPage(env, hit.id) }), 200);
      await countView(request, env, site, hit.id, now, ctx);
      return res;
    }
    let gone = null;
    if (id) gone = await env.DB.prepare(`SELECT title, status FROM jobs WHERE id = ?1 AND site = ?2`).bind(id, site).first();
    const status = gone && gone.status !== 'draft' ? 410 : 404;
    return htmlResponse(gonePage({ site, today, status, title: status === 410 ? gone.title : '', nJobs: jobs.length, indexable, reqHost: url.hostname, edOrigins: edOrigins(env), jobs }), status);
  }

  if (kind === 'employers') return employerRoute(env, site, slug, jobs, { today, origin, indexable, reqHost: url.hostname, edOrigins: edOrigins(env) });

  const q = url.searchParams;
  const filters = { q: (q.get('q') || '').slice(0, 200), sector: (q.get('sector') || '').slice(0, MAX_SECTOR_PARAM), loc: (q.get('loc') || q.get('region') || '').slice(0, 120), type: (q.get('type') || '').slice(0, 60), only: q.get('only') === '1' ? '1' : '' };
  let heading = '';
  let samePath = 'jobs/index.html';
  if (kind === 'sectors') {
    const sec = TAXONOMY.sectors.find((s) => s.slug === slug);
    if (!sec) return htmlResponse(gonePage({ site, today, status: 404, title: '', nJobs: jobs.length, indexable, reqHost: url.hostname, edOrigins: edOrigins(env), jobs }), 404);
    filters.sector = sec.name;
    heading = `${sec.name} jobs`;
    samePath = `sectors/${slug}/index.html`;
  }
  const matched = applyFilters(jobs, filters, site);
  const pages = Math.max(1, Math.ceil(matched.length / PAGE_SIZE));
  const pageNo = Math.min(pages, Math.max(1, Number.parseInt(q.get('page') || '1', 10) || 1));
  const shown = matched.slice((pageNo - 1) * PAGE_SIZE, pageNo * PAGE_SIZE);
  const canonical = kind === 'sectors' ? `${origin}/${site}/sectors/${slug}/` : `${origin}/${site}/jobs/`;
  const tally = tallies(jobs, site);
  const html = listPage({
    site, today, all: jobs, shown, page: pageNo, pages, filters: { ...filters, total: matched.length, ...(kind === 'sectors' ? { sector: '' } : {}) },
    tally, canonical, indexable, heading, samePath, reqHost: url.hostname, edOrigins: edOrigins(env),
    baseSector: kind === 'sectors' ? filters.sector : '',
  });
  return htmlResponse(html, 200);
}

// E15 / D-15: the public profile page per employer (live: /browse-jobs/<employer>/ = the name and its live jobs; the
// company profile text from employer_profiles, migration 0011, when Strategies held one). <slug> = employerSlug(name).
// An employer with >= 1 live job is always a 200 (its jobs come from the live set, so a console employer created after
// the last build has a page: P0 9 Dec, uk/chm-recruit was a 404). With no live job: 200 only when it has profile text,
// else 404 (nothing to show, as on the live board; unchanged).
export const EMPLOYER_SLUG_RE = /^[a-z0-9](?:[a-z0-9-]{0,118}[a-z0-9])?$/;
// D1 caps a LIKE pattern at 50 bytes (SQLITE_LIMIT_LIKE_PATTERN_LENGTH): a longer one throws "LIKE or GLOB pattern too
// complex" and the page fell back to a 522 (A2 staging-gj 10 Dec: the 9-word DHLGH name built a 61-char pattern).
// Prefilter on the first 3 slug words, capped at 50 chars; the exact employerSlug filter below decides the match.
export const EMPLOYER_LIKE_MAX = 50;
export function employerLikePattern(slug) {
  const core = slug.split('-').filter(Boolean).slice(0, 3).join('%').slice(0, EMPLOYER_LIKE_MAX - 2).replace(/%+$/, '');
  return `%${core}%`;
}
// An employer staff created in the console (create-company), or a self-registration staff approved: pending = 0. A
// pending or rejected registration (pending stays 1) is never public.
const APPROVED_CONSOLE = `(e.source = 'console' AND EXISTS (SELECT 1 FROM employer_entitlements t WHERE t.employer_id = e.id AND t.pending = 0))`;
export const EMPLOYER_INDEX_MAX = 500;
export const HOME_LATEST_N = 8;
export const HOME_EMPLOYERS_MAX = 24;

// Release E: the test-company rule lives in render/lib.js (one definition, test_employers.json).
import { TEST_EMPLOYER_RE, isTestEmployer } from '../render/lib.js';
export { TEST_EMPLOYER_RE, isTestEmployer };

/**
 * F25 A/F/G: the site's employers from the live job set (same liveJobs, same employerSlug as employerRoute, so a count
 * here equals the employer page's), plus approved console companies with no live job yet (site-scoped, LIMIT 500).
 * -> { hiring: [{ name, slug, n, logo, lw, lh }] by name, waiting: [{ name, slug, n: 0, logo, lw, lh }] by name }
 */
export async function liveEmployers(env, site, jobs) {
  const by = new Map();
  for (const j of jobs) {
    if (isTestEmployer(j.employer)) continue;
    const slug = employerSlug(j.employer);
    if (!EMPLOYER_SLUG_RE.test(slug)) continue; // its page would be a 404: never link to it
    let e = by.get(slug);
    if (!e) by.set(slug, (e = { name: j.employer, slug, n: 0, logo: '', lw: 0, lh: 0 }));
    e.n += 1;
    if (!e.logo && j.logo) Object.assign(e, { logo: j.logo, lw: j.lw, lh: j.lh });
  }
  const byName = (a, b) => a.name.localeCompare(b.name, 'en', { sensitivity: 'base' }) || (a.slug < b.slug ? -1 : 1);
  const hiring = [...by.values()].sort(byName).slice(0, EMPLOYER_INDEX_MAX);
  const { results } = await env.DB.prepare(
    `SELECT e.name, e.name_norm, e.logo_key FROM employers e WHERE e.site = ?1 AND ${APPROVED_CONSOLE} ORDER BY e.name, e.id LIMIT ?2`,
  ).bind(site, EMPLOYER_INDEX_MAX).all();
  const waiting = [];
  const seen = new Set(by.keys());
  for (const r of results || []) {
    const slug = employerSlug(r.name);
    if (!EMPLOYER_SLUG_RE.test(slug) || seen.has(slug) || isTestEmployer(r.name)) continue;
    seen.add(slug);
    // an uploaded logo (employers.logo_key) wins over the BRAND capture, same as the employer page
    waiting.push({ name: r.name, slug, n: 0, ...employerLogo(site, '', r.name_norm, r.name, r.logo_key) });
  }
  return { hiring, waiting: waiting.sort(byName).slice(0, Math.max(0, EMPLOYER_INDEX_MAX - hiring.length)) };
}

/** F25 A: the live section for the static /{site}/employers/ page (index.js injects it). Throws when D1 does. */
export async function employersIndexHtml(env, site, now, url) {
  const jobs = await liveJobs(env, site, nowIso(now), canonicalOrigin(env, site, url));
  const { hiring, waiting } = await liveEmployers(env, site, jobs);
  return employersIndexSection(site, hiring, waiting);
}

/**
 * F25 B/G: GET /api/home?site=ie|uk: the home page's live blocks, rendered here with build_site.py's markup so a job
 * or a company staff add after the last build shows without a rebuild (live.js inserts them; the build-time HTML
 * stays as the no-JS / offline fallback). latest: the newest HOME_LATEST_N live jobs (posted desc, as the build's
 * LATEST_JOBS); employers: up to HOME_EMPLOYERS_MAX employers with >= 1 live job. Edge-cached <= 300 s.
 */
export async function homeRoute(env, site, now, url, cors) {
  if (site !== 'ie' && site !== 'uk') return err('invalid_site', 400, cors);
  const today = todayUtc(now);
  const jobs = await liveJobs(env, site, nowIso(now), canonicalOrigin(env, site, url));
  const ed = edition(site);
  const latest = [...jobs].sort((a, b) => (a.posted < b.posted ? 1 : a.posted > b.posted ? -1 : a.id < b.id ? -1 : a.id > b.id ? 1 : 0)).slice(0, HOME_LATEST_N);
  const { hiring } = await liveEmployers(env, site, jobs);
  const strip = hiring.slice(0, HOME_EMPLOYERS_MAX);
  return json({
    site, today,
    latest: { ids: latest.map((j) => j.slug), html: latest.map((j) => homeRow(j, site, today, ed.currency)).join('') },
    employers: { n: hiring.length, html: homeEmployersStrip(site, strip) },
  }, 200, { ...cors, 'Cache-Control': `public, max-age=60, s-maxage=${CACHE_SECONDS}` });
}

async function employerRoute(env, site, slug, jobs, { today, origin, indexable, reqHost, edOrigins: eo }) {
  const notFound = () => htmlResponse(gonePage({ site, today, status: 404, title: '', nJobs: jobs.length, indexable, reqHost, edOrigins: eo, jobs }), 404);
  if (!EMPLOYER_SLUG_RE.test(slug)) return notFound();
  const own = jobs.filter((j) => employerSlug(j.employer) === slug);
  // Narrowed by the slug's tokens (in order; LIKE is ASCII case-insensitive, tokens are [a-z0-9] so no wildcards),
  // not a capped full-site scan that could miss an employer created after the first 5,000 rows.
  const { results } = await env.DB.prepare(
    `SELECT e.id, e.name, e.name_norm, e.logo_key, p.profile_text, ${APPROVED_CONSOLE} AS listed,
       EXISTS (SELECT 1 FROM employer_status s WHERE s.employer_id = e.id AND s.disabled = 1) AS off
     FROM employers e LEFT JOIN employer_profiles p ON p.employer_id = e.id
     WHERE e.site = ?1 AND e.name LIKE ?2 ORDER BY e.source = 'strategies' DESC, e.id LIMIT 2000`,
  ).bind(site, employerLikePattern(slug)).all();
  const rows = (results || []).filter((r) => employerSlug(r.name) === slug);
  // Release E: a test company has no public page (a 404, like any other employer that is not public)
  if (own.some((j) => isTestEmployer(j.employer)) || rows.some((r) => isTestEmployer(r.name))) return notFound();
  const profile = (rows.find((r) => r.profile_text) || {}).profile_text || '';
  // F25 E: an approved console company (staff-created, or a registration staff approved) with no live job is a 200
  // (noindex) page, not a 404; any other employer with no live job and no profile text stays a 404.
  const consoleRow = rows.find((r) => r.listed === 1);
  const emptyConsole = !own.length && !profile && Boolean(consoleRow);
  if (!own.length && !profile && !emptyConsole) return notFound();
  const name = emptyConsole ? consoleRow.name : rows.length ? rows[0].name : own[0].employer;
  const head = emptyConsole ? consoleRow : rows[0];
  // The page's logo: the uploaded logo every job on the page carries, else the page's own company's upload, else the
  // BRAND capture by name (render/brand.js). Never an upload of another company that only has the same name, and never
  // one of a disabled company: employers upload their own logo since 30 Dec.
  const [first] = own;
  const shared = first && String(first.logo || '').startsWith('r2/') && own.every((j) => j.logo === first.logo);
  const logo = shared ? { logo: first.logo, lw: first.lw, lh: first.lh }
    : employerLogo(site, '', head ? head.name_norm : '', name, head && !head.off && r2Logo(site, head.logo_key) ? head.logo_key : null);
  const canonical = `${origin}/${site}/employers/${slug}/`;
  return htmlResponse(employerPage({ site, today, name, logo, profile, jobs: own, all: jobs, canonical, indexable, reqHost, edOrigins: eo, emptyConsole }), 200);
}

// GAP J16: the live boards' footer "RSS Feed" link, /jobboard/xmlfeeds/jobfeed.asp?type=RSS, same path on both boards
// (ops/legacy_feeds.json). Any ?type= gets RSS 2.0: the partner formats (Indeed, Jooble, Trovit, JobG8) are not rebuilt,
// and JobG8's exposed recruiter emails are deliberately never replicated. ASP paths are case-insensitive, so is this.
export const LEGACY_FEED = /^\/jobboard\/xmlfeeds\/jobfeed\.asp$/i;
export const RSS_MAX_ITEMS = 500;

/** XML text escaping (element content and attribute values); drops characters XML 1.0 forbids. */
export function xmlEsc(v) {
  return String(v ?? '')
    .replace(/[^\u0009\u000A\u000D\u0020-\uD7FF\uE000-\uFFFD\u{10000}-\u{10FFFF}]/gu, '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&apos;');
}

/** 'YYYY-MM-DD' -> RFC 822 date at 00:00 GMT ('' when the date is missing or invalid). */
export function rfc822(day) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(day || ''));
  if (!m) return '';
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
  return Number.isNaN(d.getTime()) ? '' : d.toUTCString();
}

/** RSS 2.0 for a site's live jobs (the list liveJobs returns: featured first, then newest). */
export function rssFeed(jobs, site, origin, today) {
  const ed = edition(site);
  const name = `GreenJobs ${site.toUpperCase()}`;
  const home = `${origin}/${site}/jobs/`;
  const items = jobs.slice(0, RSS_MAX_ITEMS).map((j) => {
    const pub = rfc822(j.posted);
    return '<item>'
      + `<title>${xmlEsc(j.title)}</title>`
      + `<link>${xmlEsc(j.url)}</link>`
      + `<guid isPermaLink="true">${xmlEsc(j.url)}</guid>`
      + `<dc:creator>${xmlEsc(j.employer)}</dc:creator>`
      + `<description>${xmlEsc(j.summary)}</description>`
      + (pub ? `<pubDate>${pub}</pubDate>` : '')
      + '</item>';
  }).join('');
  const built = rfc822(today);
  return '<?xml version="1.0" encoding="UTF-8"?>\n'
    + '<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:atom="http://www.w3.org/2005/Atom"><channel>'
    + `<title>${xmlEsc(name)} jobs</title><link>${xmlEsc(home)}</link>`
    + `<description>${xmlEsc(`Live green jobs on ${ed.domain}`)}</description><language>${site === 'ie' ? 'en-ie' : 'en-gb'}</language>`
    + `<atom:link href="${xmlEsc(`${origin}/jobboard/xmlfeeds/jobfeed.asp?type=RSS`)}" rel="self" type="application/rss+xml"/>`
    + (built ? `<lastBuildDate>${built}</lastBuildDate>` : '')
    + items + '</channel></rss>\n';
}

async function rssResponse(env, site, now, url) {
  const origin = canonicalOrigin(env, site, url);
  const today = todayUtc(now);
  const jobs = await liveJobs(env, site, nowIso(now), origin);
  return new Response(rssFeed(jobs, site, origin, today), { status: 200, headers: { 'Content-Type': 'application/rss+xml; charset=utf-8', 'Cache-Control': `public, max-age=60, s-maxage=${CACHE_SECONDS}`, ...SECURITY_HEADERS } });
}

async function sitemapResponse(env, site, now, url) {
  const origin = canonicalOrigin(env, site, url);
  const jobs = await liveJobs(env, site, nowIso(now), origin);
  const urls = [{ loc: `${origin}/${site}/jobs/` }, ...jobs.map((j) => ({ loc: j.url, lastmod: (j.updated_at || '').slice(0, 10) }))];
  return new Response(sitemap(urls), { status: 200, headers: { 'Content-Type': 'application/xml; charset=utf-8', 'Cache-Control': `public, max-age=60, s-maxage=${CACHE_SECONDS}`, ...SECURITY_HEADERS } });
}

/**
 * GET /api/stats?site=ie|uk: every job-derived figure the static pages print, computed from D1 with the
 * same rules as build_site.py (salary_stats, sector_stat, dashboard_kpis; unverified-currency and
 * non-comparable salaries excluded alike). `measures` is the slot for the applications / alerts /
 * advertiser-enquiry feed: each value null until that feed exists, and the dashboard shows null as "coming".
 */
export async function statsRoute(env, hostSite, now, url, cors) {
  const site = url.searchParams.get('site') || hostSite;
  if (site !== 'ie' && site !== 'uk') return err('invalid_site', 400, cors);
  const today = todayUtc(now);
  const jobs = await liveJobs(env, site, nowIso(now), canonicalOrigin(env, site, url));
  const ed = edition(site);
  const t = tallies(jobs, site);
  const salary = salaryStats(jobs, ed);
  const sectors = t.sectors.map((s) => ({ ...s, ...sectorPay(jobs.filter((j) => j.sectors.includes(s.name)), ed) }));
  return json({
    // live_jobs: the count the paginated /api/jobs list returns (same live filter); the release smoke compares them
    site, asof: today, taxonomy_version: TAXONOMY.version, live_jobs: jobs.length, salary, sectors, regions: t.regions,
    landings: landingCounts(site, jobs), // roles per landing page, for the Guides index (live_stamp.js)
    kpis: dashboardKpis(jobs, t.sectors, t.regions, site, today),
    // live_ids: every live job's public slug, so the static home "Latest roles" block can drop a row staff closed
    // after the last build (live.js dropNotLive; P0 9 Dec)
    live_ids: jobs.map((j) => j.slug),
    measures: { applications_30d: null, alert_signups_30d: null, advertiser_enquiries_30d: null },
  }, 200, { ...cors, 'Cache-Control': `public, max-age=60, s-maxage=${CACHE_SECONDS}` });
}

export const BOARD_PAGE_DEFAULT = 200;
export const BOARD_PAGE_MAX = 500;

/**
 * GET /api/jobs?view=board&site=ie|uk[&limit=N][&after=<slug>][&text=0]: the live job set in the static board's
 * #gj-data shape (slim() rows, newest first, the same live filter and sort as the board pages), so the static
 * insights charts and board search can read live data instead of the build-time snapshot. Keyset pagination on
 * the board sort: `next` is the last slug of the page, null at the end; an unknown cursor is 400 (the client
 * falls back to the build-time data). The first page (no cursor) also carries `facets` (sectors, regions, types,
 * contracts as build_site.py's dataset_script) and `total`; every page carries `total` so a client can tell the
 * set changed between pages. Cached at the edge <= 300 s like /api/stats.
 */
export async function boardJobsRoute(env, site, now, url, cors) {
  if (site !== 'ie' && site !== 'uk') return err('invalid_site', 400, cors);
  const q = url.searchParams;
  const n = Number.parseInt(q.get('limit') || '', 10);
  const limit = Number.isFinite(n) ? Math.min(BOARD_PAGE_MAX, Math.max(1, n)) : BOARD_PAGE_DEFAULT;
  const after = q.get('after');
  if (after !== null && !SLUG_RE.test(after)) return err('invalid_cursor', 400, cors);
  const text = q.get('text') !== '0';
  const today = todayUtc(now);
  const all = await liveJobs(env, site, nowIso(now), canonicalOrigin(env, site, url));
  let start = 0;
  if (after !== null) {
    const i = all.findIndex((j) => j.slug === after);
    if (i < 0) return err('invalid_cursor', 400, cors);
    start = i + 1;
  }
  const page = all.slice(start, start + limit);
  const next = start + limit < all.length ? page[page.length - 1].slug : null;
  const body = { site, today, total: all.length, jobs: page.map((j) => slim(j, { publicId: true, text })), next };
  if (after === null) body.facets = datasetFacets(site, all, tallies(all, site));
  return json(body, 200, { ...cors, 'Cache-Control': `public, max-age=60, s-maxage=${CACHE_SECONDS}` });
}

/** GET /api/config?site=: the public feature flags the static boards need before they post anything. */
export function configRoute(env, site, cors) {
  return json({ site, alerts: env.ALERTS_ENABLED === '1', newsletter: env.NEWSLETTER_ENABLED === '1' }, 200,
    { ...cors, 'Cache-Control': 'public, max-age=60, s-maxage=300' });
}
