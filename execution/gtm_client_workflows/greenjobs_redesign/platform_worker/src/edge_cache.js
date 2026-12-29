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
// Not covered (jobs row untouched): a promotion bought without a job edit, a logo, a company name. These take up to
// 360 s: a page may be rendered from shared rows up to 60 s old (jobRows below) and then lives up to 300 s itself.
//
// Shared rows: every list, search, stats, home and board JSON address of a board is made from the same live job
// rows, so those rows are cached once per board, version and data centre, and a new address costs no job query.

import { boardOrigin } from './formpage.js';
import { nowIso } from './util.js';
import { TimeLimit, within } from './within.js';

export const VERSION_SECONDS = 15;
const KEEP_SECONDS = 600; // how long the last known version is kept for a D1 outage (longer than any entry lives)
const ROWS_SECONDS = 60; // how long the shared live job rows are kept
const D1_WAIT_MS = 1000; // no version known yet
const D1_WAIT_KNOWN_MS = 400; // a slow D1 must not hold back a page that is in the cache: the last known version is used
const D1_LATE_MS = 10000; // how long the answer that missed the wait is still accepted, after the visitor is served
const CACHE_WAIT_MS = 300; // a cache that does not answer counts as "not in the cache"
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
const rowsUrl = (origin, site, v) => `${origin}/api/_jobs-rows?site=${site}&gjv=${v}`;

async function readVersion(env, site, now) {
  const at = nowIso(now);
  const st = env.DB.prepareRaw ? env.DB.prepareRaw(VERSION_SQL) : env.DB.prepare(VERSION_SQL);
  const row = await st.bind(site, at).first();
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
  const known = last && last.v !== NO_VERSION;
  const asked = readVersion(env, site, now);
  let v;
  let late = false;
  try {
    v = await within(asked, known ? D1_WAIT_KNOWN_MS : D1_WAIT_MS, 'job version');
  } catch (e) {
    // D1 is slow, down or over its limit: keep serving what is cached (entries still end after s-maxage) and ask
    // again in VERSION_SECONDS, not on every request. An answer that is only late is stored when it arrives.
    late = e instanceof TimeLimit;
    console.error('worker: job version not read, last known one kept', e && e.name ? e.name : 'Error', site);
    v = last ? last.v : NO_VERSION;
  }
  // `t` is when the question was asked, so a late answer is never trusted for longer than VERSION_SECONDS after it.
  const save = (x) => cache.put(new Request(key), jsonEntry({ v: x, t: now.getTime() }, KEEP_SECONDS));
  ctx.waitUntil((async () => {
    await quiet(() => save(v)); // first, so it cannot overwrite the late answer
    if (late) await quiet(async () => save(await within(asked, D1_LATE_MS, 'late job version')), 'late job version not stored');
  })());
  return v;
}

const jsonEntry = (data, seconds) => new Response(JSON.stringify(data), {
  headers: { 'Content-Type': 'application/json', 'Cache-Control': `public, max-age=${seconds}` },
});

/**
 * The live job rows of `site` under version `v`, shared by every address of the board in this data centre. `v` was
 * read before any row is, so the rows are never older than the version they are filed under. read(fromD1) answers
 * the rows; an entry that is absent, unreadable or not this board's rows means D1 is asked as usual. The caller
 * still checks each row's closing date.
 */
function jobRows(cache, ctx, origin, site, v) {
  const key = rowsUrl(origin, site, v);
  return {
    site,
    async read(fromD1) {
      try {
        const rows = await within((async () => {
          const hit = await cache.match(new Request(key));
          return hit && hit.status === 200 ? hit.json() : null;
        })(), CACHE_WAIT_MS, 'edge cache');
        if (Array.isArray(rows) && rows.every((r) => r && typeof r.id === 'string' && r.site === site)) return rows;
      } catch (e) {
        console.error('worker: shared job rows not read, D1 asked', e && e.name ? e.name : 'Error', site);
      }
      const rows = await fromD1();
      ctx.waitUntil(quiet(() => cache.put(new Request(key), jsonEntry(rows, ROWS_SECONDS))));
      return rows;
    },
  };
}

async function quiet(fn, what = 'edge cache write failed') {
  try {
    await fn();
  } catch (e) {
    console.error(`worker: ${what}`, e && e.name ? e.name : 'Error');
  }
}

/**
 * Serve a public GET from the edge cache, or `produce` and store it. Requests with an Origin header are not cached
 * (CORS varies). Absent Cache API (tests, local) = no caching. `produce` may return null (not a board path). It is
 * given the env to render with: the same one plus, when a version is known, `jobRows` (used by board.js liveJobs).
 */
export async function cached(request, ctx, { env, site, now }, produce) {
  const cache = edgeCache();
  if (!cache || request.method !== 'GET' || request.headers.get('Origin')) return produce(env);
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
  const res = await produce({ ...env, jobRows: canStore && v !== NO_VERSION ? jobRows(cache, ctx, url.origin, site, v) : null });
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
