// Edge cache for the public job pages and JSON (Cache API), keyed on the board's job version (ticket B12).
//
// Why a version and not only a purge: cache.delete() clears one data centre, and every search is its own entry
// (?q=, ?sector=, ?page= ...), so a purge alone cannot remove a closed job everywhere. Instead each entry's key
// carries the board's job version. Any job write (close, edit, reopen, create, feed import) or a closing date that
// passes changes the version, so every older entry of that board stops being found, in every data centre.
//
// Cost: the version is itself cached for VERSION_SECONDS, so D1 answers one small indexed query per board, per data
// centre, per 15 s of traffic; a cached hit in between costs D1 nothing. Entries keep their own s-maxage (<= 300 s).
// Staleness: at most VERSION_SECONDS at the edge (a write also deletes the version where it was handled, so next to
// nothing there), plus the visitor's own browser copy (max-age=60).
// Not covered (jobs row untouched, so up to 300 s as before): a promotion bought without a job edit, a logo, a
// company name.
//
// Last good copy (H28, `lastGood`): a rendered page is also kept for LAST_GOOD_SECONDS, filed under the same job version,
// and served only when the live read fails. It is the current page as long as no job of the board changed, so it is
// served only under the version D1 itself confirmed at most CONFIRMED_SECONDS ago in this data centre. A job that is
// closed, or whose closing date passes, therefore shows as open for at most those 5 minutes, and not at all where the
// close was handled (purgeAfterWrite forgets the version). Pages are rendered without looking at cookies or sign-in.
// Filed under the query parameters the route reads (`params`, the *_PARAMS lists beside the routes), so an unknown one
// (?utm_source= ...) makes no copy of its own; written again only when missing or older than REFRESH_SECONDS.

import { boardOrigin } from './formpage.js';
import { errorText } from './page_fallback.js';
import { nowIso } from './util.js';
import { within } from './within.js';

export const VERSION_SECONDS = 15;
const KEEP_SECONDS = 600; // how long the last known version is kept for a D1 outage (longer than any entry lives)
const D1_WAIT_MS = 1000; // a slow D1 must not hold back a page that is in the cache
// Not the 5 minutes below: under a version D1 has just confirmed an older copy is still the current page, and a page read
// once an hour has no newer one.
export const LAST_GOOD_SECONDS = 86400;
export const REFRESH_SECONDS = 60; // bounds what the version does not cover (a logo, a promotion) in the copy
const COPIED = 'x-gj-copied'; // when a copy was stored (ms); only on the stored copy
export const CONFIRMED_SECONDS = 300;
export const STALE_RENDER = 'stale-copy'; // the x-gj-render of a last good copy (src/uptime.js counts it as a failed check)
const CACHE_WAIT_MS = 1000; // a cache that does not answer counts as "not in the cache"
const VERSION_RE = /^[0-9A-Za-z.-]{1,120}$/;
const NO_VERSION = 'none'; // D1 did not answer and no version is known

// The newest job write of the board (jobs_site_updated) and the newest closing date that has passed (jobs_live).
// updated_at has 1 s resolution, so the count and versions of the rows written in that second are part of it; LIMIT
// bounds the read after a bulk import.
export const VERSION_SQL = `SELECT m.u AS u, (SELECT MAX(closing_at) FROM jobs WHERE site = ?1 AND status = 'live' AND closing_at <= ?2) AS x,
  (SELECT COUNT(*) || '.' || COALESCE(SUM(version), 0) FROM (SELECT version FROM jobs WHERE site = ?1 AND updated_at = m.u LIMIT 500)) AS n
  FROM (SELECT MAX(updated_at) AS u FROM jobs WHERE site = ?1 AND updated_at <= ?2) m`;

const edgeCache = () => (typeof caches !== 'undefined' && caches && caches.default ? caches.default : null);
// Under /api/ so it is on a Worker route: no other origin can answer or fill it.
const versionUrl = (origin, site) => `${origin}/api/_jobs-version?site=${site}`;
/** `params`: the query parameters the route reads (it reads the first of a repeated one); null = the whole query counts. */
function lastGoodKey(url, v, params) {
  let search = url.search;
  if (params) {
    const q = new URLSearchParams();
    for (const p of [...params].sort()) if (url.searchParams.has(p)) q.set(p, url.searchParams.get(p));
    search = q.toString() ? `?${q}` : '';
  }
  return new Request(`${url.origin}/api/_last-good?gjv=${v}&u=${encodeURIComponent(url.pathname + search)}`);
}

async function readVersion(env, site, now) {
  const at = nowIso(now);
  const st = env.DB.prepareRaw ? env.DB.prepareRaw(VERSION_SQL) : env.DB.prepare(VERSION_SQL);
  const row = await within(st.bind(site, at).first(), D1_WAIT_MS, 'job version');
  // The day is included because a date-only closing date ends at midnight UTC.
  return [at.slice(0, 10), row.u || '', row.n, row.x || ''].join('.').replace(/[^0-9A-Za-z.-]/g, '');
}

/** {v: the job version, c: when D1 last confirmed it (ms; absent = never)}. */
async function jobsVersion(cache, env, site, now, origin, ctx) {
  const key = versionUrl(origin, site);
  let last = null;
  try {
    const hit = await within(cache.match(new Request(key)), CACHE_WAIT_MS, 'edge cache');
    const d = hit && hit.status === 200 ? await hit.json() : null;
    if (d && VERSION_RE.test(d.v) && Number.isFinite(d.t)) last = d;
  } catch { /* unreadable: read it from D1 */ }
  const age = last ? now.getTime() - last.t : -1;
  if (age >= 0 && age < VERSION_SECONDS * 1000) return last;
  let v;
  let c = now.getTime();
  try {
    v = await readVersion(env, site, now);
  } catch (e) {
    // D1 is down or over its limit: keep serving what is cached (entries still end after s-maxage) and ask again
    // in VERSION_SECONDS, not on every request.
    console.error('worker: job version not read, last known one kept', e && e.name ? e.name : 'Error', site);
    v = last ? last.v : NO_VERSION;
    c = last ? last.c : undefined;
  }
  ctx.waitUntil(quiet(() => cache.put(new Request(key), new Response(JSON.stringify({ v, t: now.getTime(), c }), {
    headers: { 'Content-Type': 'application/json', 'Cache-Control': `public, max-age=${KEEP_SECONDS}` },
  }))));
  return { v, c };
}

async function quiet(fn) {
  try {
    await fn();
  } catch (e) {
    console.error('worker: edge cache write failed', e && e.name ? e.name : 'Error');
  }
}

/**
 * Serve a public GET from the edge cache, or `produce` and store it. Requests with an Origin header are not cached
 * (CORS varies). Absent Cache API (tests, local) = no caching. `produce` may return null (not a board path).
 * `lastGood`: also keep the page as the copy to serve when a later `produce` throws; without a usable copy it throws on.
 * A function there says for which errors the copy may be served. The public JSON reads also pass `cors`, the CORS
 * headers of this request: the copy is stored without any and gets these, so a request with an Origin header can use it
 * too. `entry: false` = no edge-cache entry, only the last good copy (an answer that is not edge-cached otherwise).
 * `params`: see lastGoodKey.
 */
export async function cached(request, ctx, { env, site, now, lastGood = false, cors = null, entry = true, params = null }, produce) {
  const cache = edgeCache();
  const crossOrigin = Boolean(request.headers.get('Origin'));
  if (!cache || request.method !== 'GET' || (crossOrigin && !cors)) return produce();
  const useEntry = entry && !crossOrigin;
  const canStore = Boolean(ctx && typeof ctx.waitUntil === 'function');
  const url = new URL(request.url);
  // The version is read before the page is rendered, so an entry is never older than the version it is filed under.
  const { v, c } = await jobsVersion(cache, env, site, now, url.origin, canStore ? ctx : { waitUntil() {} });
  // The visitor's headers stay on the lookup: the cache answers If-None-Match with a 304 (B4).
  const key = new Request(`${url.origin}${url.pathname}${url.search}${url.search ? '&' : '?'}gjv=${v}`, { headers: request.headers });
  let hit = null;
  try {
    if (useEntry) hit = await within(cache.match(key), CACHE_WAIT_MS, 'edge cache');
  } catch (e) {
    console.error('worker: edge cache not read, page rendered', e && e.name ? e.name : 'Error');
  }
  if (hit) return hit;
  let res;
  try {
    res = await produce();
  } catch (e) {
    const usable = typeof lastGood === 'function' ? lastGood(e) : lastGood;
    const age = usable && v !== NO_VERSION && Number.isFinite(c) ? now.getTime() - c : -1;
    const copy = age >= 0 && age <= CONFIRMED_SECONDS * 1000 ? await readLastGood(cache, lastGoodKey(url, v, params), cors) : null;
    if (!copy) throw e;
    console.error('worker: live page failed, last good copy served', errorText(e), url.pathname);
    return copy;
  }
  if (res && [200, 404, 410].includes(res.status) && canStore) {
    if (useEntry) ctx.waitUntil(quiet(() => cache.put(key, res.clone())));
    if (lastGood && v !== NO_VERSION && isShared(res)) {
      const copy = new Response(res.clone().body, res);
      if (cors) for (const h of CORS_HEADERS) copy.headers.delete(h);
      copy.headers.set('Cache-Control', `public, max-age=${LAST_GOOD_SECONDS}`);
      copy.headers.set(COPIED, String(now.getTime()));
      ctx.waitUntil(quiet(() => keepLastGood(cache, lastGoodKey(url, v, params), copy, now)));
    }
  }
  return res;
}

const CORS_HEADERS = ['Access-Control-Allow-Origin', 'Vary']; // what site.js corsHeaders sets: per request, never stored

/** Only a job page, list or "role closed" page that is the same for everyone is kept as the last good copy. */
const isShared = (res) => [200, 410].includes(res.status) && !res.headers.has('Set-Cookie')
  && /\bpublic\b/i.test(res.headers.get('Cache-Control') || '') && !/no-store|private/i.test(res.headers.get('Cache-Control'));

/** Store the copy unless this address has one under this job version that is younger than REFRESH_SECONDS. */
async function keepLastGood(cache, key, copy, now) {
  let hit = null;
  try {
    hit = await within(cache.match(key), CACHE_WAIT_MS, 'last good copy');
  } catch { /* not readable: store it */ }
  const age = hit ? now.getTime() - Number(hit.headers.get(COPIED) || NaN) : -1;
  if (hit && hit.body) await hit.body.cancel();
  if (age >= 0 && age < REFRESH_SECONDS * 1000) {
    if (copy.body) await copy.body.cancel(); // the unread half of the visitor's answer
    return;
  }
  await cache.put(key, copy);
}

async function readLastGood(cache, key, cors) {
  try {
    const hit = await within(cache.match(key), CACHE_WAIT_MS, 'last good copy');
    if (!hit) return null;
    const out = new Response(hit.body, hit);
    for (const h of ['Age', 'CF-Cache-Status', 'Expires', COPIED]) out.headers.delete(h);
    out.headers.set('Cache-Control', 'public, max-age=30');
    out.headers.set('x-gj-render', STALE_RENDER);
    for (const [h, value] of Object.entries(cors || {})) out.headers.set(h, value);
    return out;
  } catch {
    return null; // the cache is down too: the caller answers without a copy
  }
}

/**
 * After a successful staff, employer or feed write: forget the job version of both boards (a job can be posted on
 * both) in this data centre, so the next visitor here gets the new state at once; the others follow within
 * VERSION_SECONDS. Best effort and after the answer: it can never fail or delay the write.
 */
export function purgeAfterWrite(request, env, ctx, res) {
  try {
    const cache = edgeCache();
    if (!cache || !res || !res.ok || request.method === 'GET' || request.method === 'HEAD') return res;
    const here = new URL(request.url).origin;
    const keys = new Set(['ie', 'uk'].flatMap((s) => [versionUrl(here, s), versionUrl(boardOrigin(env, s) || here, s)]));
    const done = Promise.all([...keys].map((k) => quiet(() => cache.delete(new Request(k)))));
    if (ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(done);
  } catch (e) {
    console.error('worker: edge cache purge failed', e && e.name ? e.name : 'Error');
  }
  return res;
}
