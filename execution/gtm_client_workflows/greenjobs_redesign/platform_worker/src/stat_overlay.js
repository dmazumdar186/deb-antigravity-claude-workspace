// Home and KPI dashboard figures from live D1 at request time (P0 9 Dec 2026).
//
// Root cause it fixes: /{ed}/ and /{ed}/dashboard/ were plain Pages files whose data-stat figure slots were written
// ONCE, at release, by build_site.py --stats-json (apply_stats_overlay). Every job posted, closed or expired after
// that left the raw HTML behind /api/stats (production 9 Dec: home salary.n_jobs 105 vs stats 109), and the release
// smoke's stats_parity check failed.
//
// Now the Worker answers exactly these two paths (wrangler.toml [env.production] routes): it reads the static page
// from the origin (Pages) and writes the live /api/stats figures into it with the SAME rules as build_site.py
// (fill_stat_markers, retitle_counts, the gj-dash KPI merge; stat_overlay.test.mjs runs both on the built pages and
// compares them). Page shape and wording are unchanged.
//
// Same source as the gate: the figures come from statsRoute run fresh against D1 for this request, exactly what the
// smoke's /api/stats read (Origin header = never edge-cached) gets; the fresh body is then written into the
// Origin-less /api/stats edge-cache entry that the page's own live.js reads, so the HTML, the in-browser refresh and
// the gate show one number.
//
// Fail open: /api/stats not 200, slower than STATS_TIMEOUT_MS, of another site, lacking a key a slot names, or any
// throw = the origin page untouched (same status, headers and body; x-gj-stats: build) and a log line. The origin
// failing is a 503; a request that already carries the origin header (staging: a Pages proxy that does not serve it
// from its files) is a 503, never a loop.
import { statsRoute } from './routes/board.js';

/** The two pages whose figures are overlaid: the edition home and the KPI dashboard. */
export const STAT_PAGE = /^\/(ie|uk)\/(dashboard\/)?$/;
/** Header on the Worker's own subrequest for the static page (deploy/pages_proxy/_worker.js serves it from files). */
export const ORIGIN_HEADER = 'x-gj-origin';
/** Longest wait for the D1 stats read before the page is served with its build figures. */
export const STATS_TIMEOUT_MS = 1500;

// build_site.py STAT_MARKER_RE / STAT_TEXT_RE / _HEAD_COUNT_ATTR and the gj-dash block, verbatim.
const STAT_MARKER_RE = /<([a-z0-9]+)\b([^>]*\bdata-stat="([a-z0-9_.]+)"[^>]*)>([^<]*)<\/\1>/g;
const STAT_TEXT_RE = /data-stat="([a-z0-9_.]+)"[^>]*>([^<]*)</g;
const HEAD_COUNT_ATTR = /(<meta (?:name|property)="(?:description|og:title|og:description|twitter:title|twitter:description)" content=")([^"]*)(")/g;
const GJ_DASH = /(<script type="application\/json" id="gj-dash">)([\s\S]*?)(<\/script>)/;
const DROP_FROM_ORIGIN = ['If-None-Match', 'If-Modified-Since', 'If-Range', 'Range'];
const DROP_FROM_PAGE = ['ETag', 'Last-Modified', 'Content-Length', 'Content-Encoding'];

const isDict = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
/** str(value) as Python prints a JSON value (the build-time overlay is Python): true -> True. */
const pyStr = (v) => (v === true ? 'True' : v === false ? 'False' : String(v));

/** build_site.esc: html.escape(value, quote=True). */
export function esc(value) {
  return String(value ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#x27;');
}

/** build_site.json_embed: JSON inside a <script type=application/json>, `<` neutralised. */
export const jsonEmbed = (payload) => JSON.stringify(payload).replace(/</g, '\\u003c');

/** build_site.stat_lookup: [found, value] for a dotted /api/stats path. */
export function statLookup(stats, path) {
  let cur = stats;
  for (const part of path.split('.')) {
    if (!isDict(cur) || !Object.prototype.hasOwnProperty.call(cur, part)) return [false, null];
    cur = cur[part];
  }
  return [true, cur];
}

/** build_site.stat_text: n/a for null, the plain value otherwise, '%' kept when the slot has one. */
export function statText(value, pct = false) {
  if (value === null || value === undefined) return 'n/a';
  return pct ? `${pyStr(value)}%` : pyStr(value);
}

/** build_site.fill_stat_markers: each data-stat slot (and its data-count) gets its /api/stats value. */
export function fillStatMarkers(html, stats) {
  let filled = 0;
  const unknown = [];
  const out = html.replace(STAT_MARKER_RE, (whole, tag, attrs, key, text) => {
    const [ok, v] = statLookup(stats, key);
    if (!ok || (v !== null && typeof v === 'object')) {
      unknown.push(key);
      return whole;
    }
    const shown = statText(v, text.trim().endsWith('%'));
    const a = v === null ? attrs : attrs.replace(/\bdata-count="[^"]*"/g, () => `data-count="${esc(pyStr(v))}"`);
    filled += 1;
    return `<${tag}${a}>${esc(shown)}</${tag}>`;
  });
  return { html: out, filled, unknown };
}

/** build_site.retitle_counts: "<built count> live" in <title> and the description / social meta -> salary.n_jobs. */
export function retitleCounts(html, builtN, stats) {
  const [ok, v] = statLookup(stats, 'salary.n_jobs');
  const n = builtN === null || builtN === undefined ? '' : String(builtN).trim();
  if (!builtN || !ok || v === null || !/^\d+$/.test(n)) return html;
  const pat = new RegExp(`(?<![\\d.,])${n}(?= live\\b)`, 'g');
  const swap = (s) => s.replace(pat, () => pyStr(v));
  const titled = html.replace(/(<title>)([^<]*)(<\/title>)/, (m, a, b, c) => a + swap(b) + c);
  return titled.replace(HEAD_COUNT_ATTR, (m, a, b, c) => a + swap(b) + c);
}

/** build_site.apply_stats_overlay for one page: slots, then title/meta, then (dashboard) the gj-dash KPI merge. */
export function overlayStats(html, stats, { dashboard = false } = {}) {
  if (!html.includes('data-stat=')) return { html, filled: 0, unknown: [] };
  let builtN = null;
  for (const m of html.matchAll(STAT_TEXT_RE)) {
    if (m[1] === 'salary.n_jobs') {
      builtN = m[2];
      break;
    }
  }
  const { html: slots, filled, unknown } = fillStatMarkers(html, stats);
  let out = retitleCounts(slots, builtN, stats);
  if (dashboard && isDict(stats.kpis)) {
    const m = GJ_DASH.exec(out);
    if (m) {
      const start = m.index + m[1].length;
      out = out.slice(0, start) + jsonEmbed({ ...JSON.parse(m[2]), ...stats.kpis }) + out.slice(start + m[2].length);
    }
  }
  return { html: out, filled, unknown };
}

const unavailable = (why) => new Response(`Service temporarily unavailable (${why}). Please try again in a minute.\n`, {
  status: 503, headers: { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store', 'Retry-After': '60' },
});

/** Fresh /api/stats body for `site` (the smoke's read), copied into the edge-cache entry live.js reads. */
async function freshStats(env, site, now, statsUrl, ctx, timeoutMs, statsFn) {
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(Object.assign(new Error('stats timeout'), { name: 'TimeoutError' })), timeoutMs);
  });
  try {
    const res = await Promise.race([statsFn(env, site, now, statsUrl, {}), timeout]);
    if (!res || res.status !== 200) return { stats: null, why: `stats HTTP ${res ? res.status : 'none'}` };
    const cache = typeof caches !== 'undefined' && caches && caches.default ? caches.default : null;
    if (cache && ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(cache.put(new Request(statsUrl.toString()), res.clone()));
    return { stats: await Promise.race([res.json(), timeout]), why: '' };
  } finally {
    clearTimeout(timer);
  }
}

/**
 * GET|HEAD /{ed}/ and /{ed}/dashboard/: the static page from the origin with the live /api/stats figures written in.
 * `originFetch` reaches Pages behind the route; `statsFn` (tests only) stands in for statsRoute.
 */
export async function statPage(request, { env, now, ctx, originFetch, statsTimeoutMs = STATS_TIMEOUT_MS, statsFn = statsRoute }) {
  const url = new URL(request.url);
  const m = STAT_PAGE.exec(url.pathname);
  if (!m) return null;
  if (request.headers.get(ORIGIN_HEADER)) return unavailable('origin loop');
  const headers = new Headers(request.headers);
  for (const h of DROP_FROM_ORIGIN) headers.delete(h); // a 304 or a byte range cannot be rewritten
  headers.set(ORIGIN_HEADER, 'static');
  let origin;
  try {
    origin = await originFetch(new Request(url.toString(), { method: request.method, headers, redirect: 'manual' }));
  } catch (e) {
    console.error('worker: stat page origin failed', e && e.name ? e.name : 'Error', url.pathname);
    return unavailable('origin');
  }
  if (request.method !== 'GET' || origin.status !== 200 || !/^text\/html\b/i.test(origin.headers.get('Content-Type') || '')) return origin;

  const site = m[1];
  const raw = await origin.text();
  const asBuilt = (why) => {
    console.error('worker: stat page served with build figures:', why, url.pathname);
    const out = new Response(raw, { status: origin.status, statusText: origin.statusText, headers: origin.headers });
    out.headers.set('x-gj-stats', 'build');
    return out;
  };
  let body;
  try {
    const statsUrl = new URL(`/api/stats?site=${site}`, url.origin); // the URL live.js reads: one edge-cache entry
    const { stats, why } = await freshStats(env, site, now, statsUrl, ctx, statsTimeoutMs, statsFn);
    if (!stats) return asBuilt(why);
    if (stats.site !== site) return asBuilt(`stats site ${String(stats.site)}`);
    const o = overlayStats(raw, stats, { dashboard: Boolean(m[2]) });
    if (o.unknown.length) return asBuilt(`keys /api/stats lacks: ${[...new Set(o.unknown)].join(',')}`);
    body = o.html;
  } catch (e) {
    return asBuilt(e && e.name ? e.name : 'Error');
  }
  const out = new Response(body, { status: 200, headers: origin.headers });
  for (const h of DROP_FROM_PAGE) out.headers.delete(h);
  out.headers.set('x-gj-render', 'worker');
  out.headers.set('x-gj-stats', 'live');
  return out;
}
