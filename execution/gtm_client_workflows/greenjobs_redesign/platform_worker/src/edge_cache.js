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

import { boardOrigin } from './formpage.js';
import { nowIso } from './util.js';
import { within } from './within.js';

export const VERSION_SECONDS = 15;
const KEEP_SECONDS = 600; // how long the last known version is kept for a D1 outage (longer than any entry lives)
const D1_WAIT_MS = 1000; // a slow D1 must not hold back a page that is in the cache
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

async function readVersion(env, site, now) {
  const at = nowIso(now);
  const st = env.DB.prepareRaw ? env.DB.prepareRaw(VERSION_SQL) : env.DB.prepare(VERSION_SQL);
  const row = await within(st.bind(site, at).first(), D1_WAIT_MS, 'job version');
  // The day is included because a date-only closing date ends at midnight UTC.
  return [at.slice(0, 10), row.u || '', row.n, row.x || ''].join('.').replace(/[^0-9A-Za-z.-]/g, '');
}

async function jobsVersion(cache, env, site, now, origin, ctx) {
  const key = versionUrl(origin, site);
  let last = null;
  try {
    const hit = await within(cache.match(new Request(key)), CACHE_WAIT_MS, 'edge cache');
    const d = hit && hit.status === 200 ? await hit.json() : null;
    if (d && VERSION_RE.test(d.v) && Number.isFinite(d.t)) last = d;
  } catch { /* unreadable: read it from D1 */ }
  const age = last ? now.getTime() - last.t : -1;
  if (age >= 0 && age < VERSION_SECONDS * 1000) return last.v;
  let v;
  try {
    v = await readVersion(env, site, now);
  } catch (e) {
    // D1 is down or over its limit: keep serving what is cached (entries still end after s-maxage) and ask again
    // in VERSION_SECONDS, not on every request.
    console.error('worker: job version not read, last known one kept', e && e.name ? e.name : 'Error', site);
    v = last ? last.v : NO_VERSION;
  }
  ctx.waitUntil(quiet(() => cache.put(new Request(key), new Response(JSON.stringify({ v, t: now.getTime() }), {
    headers: { 'Content-Type': 'application/json', 'Cache-Control': `public, max-age=${KEEP_SECONDS}` },
  }))));
  return v;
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
 */
export async function cached(request, ctx, { env, site, now }, produce) {
  const cache = edgeCache();
  if (!cache || request.method !== 'GET' || request.headers.get('Origin')) return produce();
  const canStore = Boolean(ctx && typeof ctx.waitUntil === 'function');
  const url = new URL(request.url);
  // The version is read before the page is rendered, so an entry is never older than the version it is filed under.
  const v = await jobsVersion(cache, env, site, now, url.origin, canStore ? ctx : { waitUntil() {} });
  // The visitor's headers stay on the lookup: the cache answers If-None-Match with a 304 (B4).
  const key = new Request(`${url.origin}${url.pathname}${url.search}${url.search ? '&' : '?'}gjv=${v}`, { headers: request.headers });
  let hit = null;
  try {
    hit = await within(cache.match(key), CACHE_WAIT_MS, 'edge cache');
  } catch (e) {
    console.error('worker: edge cache not read, page rendered', e && e.name ? e.name : 'Error');
  }
  if (hit) return hit;
  const res = await produce();
  if (res && [200, 404, 410].includes(res.status) && canStore) ctx.waitUntil(quiet(() => cache.put(key, res.clone())));
  return res;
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
