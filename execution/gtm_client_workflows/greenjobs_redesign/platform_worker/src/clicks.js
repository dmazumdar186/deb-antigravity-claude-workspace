// B5.5 click tracking (Keith Molony, 3 Dec 2026): a /go/ redirect for external apply links and for banner / tile adverts,
// each human click counted into daily_counts (migration 0015) next to the per-day job-page views. The GA4 event on the
// link (data-ev="apply_click") stays: this is the server-side count the per-client report (routes/report.js) reads.
//   GET /go/job/<slug>         a LIVE link-apply job of this board: count one apply_click, 302 to its https apply_url.
//                              Anything else (closed, email-apply, unknown) 302s to the job page, which answers truthfully.
//   GET /go/ad/<ad id>?to=...  count one ad_click, 302 to `to`, which must be a path on THIS board's jobs or company
//                              pages (never off-site, never an open redirect); a company page of an employer that has no
//                              row here goes to the job list instead. Anything invalid goes to the job list.
// Counting is advice only (never blocks the redirect): crawlers, previews, prefetches and HEAD are not counted
// (board.js isCountableView). Every SQL parameter is bound.

import { err, nowIso, SECURITY_HEADERS, todayUtc } from './util.js';
import { isLive } from './live.js';
import { isOldPlatformUrl } from './oldplatform.js';
import { idOfSlug, isCountableView } from './routes/board.js';
import { employerSlug } from './render/pages.js';

export const GO_PATH = /^\/go\/(job|ad)\/([^/]{1,120})$/;
const AD_ID_RE = /^[A-Za-z0-9_.-]{1,80}$/;
// on-board targets an advert may send to: the job list (optionally a ?q= search) or a company page
const TO_RE = /^\/(ie|uk)\/(jobs|employers)\/(?:([a-z0-9](?:[a-z0-9-]{0,118}[a-z0-9])?)\/)?(?:index\.html)?(\?q=[^#\s<>"']{0,200})?$/;

const SQL_DAILY = `INSERT INTO daily_counts (day, site, kind, ref, tag, n) VALUES (?1, ?2, ?3, ?4, ?5, 1)
ON CONFLICT (day, site, kind, ref) DO UPDATE SET n = daily_counts.n + 1, tag = excluded.tag`;

/** Add one to today's count for (site, kind, ref). Never throws (a missed count never breaks a page or a redirect). */
export async function recordDaily(env, site, kind, ref, now, tag = '') {
  try {
    await env.DB.prepare(SQL_DAILY).bind(todayUtc(now), site, kind, String(ref).slice(0, 200), String(tag || '').slice(0, 120)).run();
    return true;
  } catch {
    console.error('clicks: daily_count_failed');
    return false;
  }
}

/** Validate an advert's `to`: {path, tag} on this board, or null. */
export function adTarget(raw, site) {
  if (typeof raw !== 'string' || raw.length > 400) return null;
  const m = TO_RE.exec(raw);
  if (!m || m[1] !== site) return null;
  if (m[2] === 'employers' && !m[3]) return null; // the employers overview is the advertising page, not a company
  if (m[2] === 'employers' && m[4]) return null;
  return { path: raw, tag: m[2] === 'employers' ? m[3] : '' };
}

const go = (location) => new Response(null, { status: 302, headers: { Location: location, 'Cache-Control': 'no-store', ...SECURITY_HEADERS, 'Referrer-Policy': 'strict-origin-when-cross-origin' } });

async function countLater(ctx, p) {
  if (ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(p);
  else await p;
}

/** GET|HEAD /go/...: Response, or null when the path is not a /go/ path. */
export async function goRoute(request, env, site, now, ctx = null) {
  const url = new URL(request.url);
  const m = GO_PATH.exec(url.pathname);
  if (!m) return null;
  if (request.method !== 'GET' && request.method !== 'HEAD') return err('method_not_allowed', 405);
  const list = `/${site}/jobs/`;
  const countable = isCountableView(request);
  if (m[1] === 'job') {
    const slug = m[2];
    const id = idOfSlug(site, slug);
    if (!id) return go(list);
    const row = await env.DB.prepare('SELECT id, status, closing_at, apply_mode, apply_url FROM jobs WHERE id = ?1 AND site = ?2').bind(id, site).first();
    const page = `/${site}/jobs/${slug}/`;
    if (!row || !isLive(row, nowIso(now)) || row.apply_mode !== 'link' || typeof row.apply_url !== 'string'
      || !row.apply_url.startsWith('https://') || isOldPlatformUrl(row.apply_url)) return go(row ? page : list);
    if (countable) await countLater(ctx, recordDaily(env, site, 'apply_click', row.id, now));
    return go(row.apply_url);
  }
  const adId = m[2];
  if (!AD_ID_RE.test(adId)) return go(list);
  const t = adTarget(url.searchParams.get('to') || '', site);
  if (!t) return go(list);
  let dest = t.path;
  if (t.tag) {
    const { results } = await env.DB.prepare('SELECT name FROM employers WHERE site = ?1 LIMIT 5000').bind(site).all();
    if (!(results || []).some((r) => employerSlug(r.name) === t.tag)) dest = list;
  }
  if (countable) await countLater(ctx, recordDaily(env, site, 'ad_click', adId, now, t.tag));
  return go(dest);
}
