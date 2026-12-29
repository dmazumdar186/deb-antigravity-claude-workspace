// Edge cache for the public job pages and JSON (Cache API), keyed on the board's job version (ticket B12).
//
// Why a version and not only a purge: cache.delete() clears one data centre, and every search is its own entry
// (?q=, ?sector=, ?page= ...), so a purge alone cannot remove a closed job everywhere. Instead each entry's key
// carries the board's job version. Any job write (close, edit, reopen, create, feed import) or a closing date that
// passes changes the version, so every older entry of that board stops being found, in every data centre.
//
// Cost: the version is itself cached for VERSION_SECONDS, so D1 answers one small indexed query per board, per data
// centre, per 15 s of traffic; a cached hit in between costs D1 nothing. Entries keep their own s-maxage (<= 300 s).
// Staleness: normally at most VERSION_SECONDS at the edge (a write also deletes the version where it was handled, so
// next to nothing there); at worst VERSION_SECONDS + D1_LATE_MS = 25 s, when D1 answers late. Plus the visitor's own
// browser copy (max-age=60). While D1 does not answer at all, the last known version stays in use.
// Not covered (jobs row untouched): a promotion bought without a job edit, a logo, a company name. These take up to
// 630 s: a page may be rendered from shared rows up to 330 s old (jobRows below) and then lives up to 300 s itself.
//
// Shared rows: every list, search, stats, home and board JSON address of a board is made from the same live job
// rows, so those rows are cached once per board, version and data centre, and a new address normally costs no job query.
// A page made from rows older than ROWS_FRESH_SECONDS has them read again after the answer. A page's own 300 s start
// when it is stored, which is after its rows were looked at: ROWS_SECONDS leaves 15 s for that, so the rows outlive
// every page made from them (when that read succeeds).
// Rows are known to be true at the later of two moments: when they were read, and when D1 last confirmed their version.
// They are used for at most CONFIRMED_SECONDS after that. A page made from them while D1 does not confirm the version is
// stored only for what is left of those 5 minutes, so a job closed elsewhere does not get another 300 s from that page.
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
import { TimeLimit, within } from './within.js';

export const VERSION_SECONDS = 15;
const KEEP_SECONDS = 600; // how long the last known version is kept for a D1 outage (longer than any page entry lives)
const ROWS_SECONDS = 330; // how long shared job rows are used, from the start of their read: a page's 300 s + ROWS_FRESH_SECONDS + 15 s to make and store it
const ROWS_FRESH_SECONDS = 15; // older rows are still served at once, and read again after the answer
const ROWS_REFRESH_MS = 20000; // limit for that read: over the two tries of within.js (15 s), under waitUntil's 30 s
const D1_WAIT_MS = 1000; // no version known yet
const D1_WAIT_KNOWN_MS = 400; // a slow D1 must not hold back a page that is in the cache: the last known version is used
const D1_LATE_MS = 10000; // how long the answer that missed the wait is still accepted, after the visitor is served
const CACHE_WAIT_MS = 300; // a cache that does not answer counts as "not in the cache"
// Not the 5 minutes below: under a version D1 has just confirmed an older copy is still the current page, and a page read
// once an hour has no newer one.
export const LAST_GOOD_SECONDS = 86400;
export const REFRESH_SECONDS = 60; // bounds what the version does not cover (a logo, a promotion) in the copy
const COPIED = 'x-gj-copied'; // when a copy was stored (ms); only on the stored copy
export const CONFIRMED_SECONDS = 300;
export const STALE_RENDER = 'stale-copy'; // the x-gj-render of a last good copy (src/uptime.js counts it as a failed check)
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
  const row = await st.bind(site, at).first();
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
  const known = last && last.v !== NO_VERSION;
  const asked = readVersion(env, site, now);
  let v;
  let c = now.getTime();
  let late = false;
  try {
    v = await within(asked, known ? D1_WAIT_KNOWN_MS : D1_WAIT_MS, 'job version');
  } catch (e) {
    // D1 is slow, down or over its limit: keep serving what is cached (entries still end after s-maxage) and ask
    // again in VERSION_SECONDS, not on every request. An answer that is only late is stored when it arrives.
    late = e instanceof TimeLimit;
    console.error('worker: job version not read, last known one kept', e && e.name ? e.name : 'Error', site);
    v = last ? last.v : NO_VERSION;
    c = last ? last.c : undefined;
  }
  // `t` is when the question was asked, so a late answer is never trusted for longer than VERSION_SECONDS after it, and
  // `c` counts it as confirmed from that same moment.
  const save = (x, confirmed) => cache.put(new Request(key), jsonEntry({ v: x, t: now.getTime(), c: confirmed }, KEEP_SECONDS));
  ctx.waitUntil((async () => {
    await quiet(() => save(v, c)); // first, so it cannot overwrite the late answer
    if (late) await quiet(async () => save(await within(asked, D1_LATE_MS, 'late job version'), now.getTime()), 'late job version not stored');
  })());
  return { v, c };
}

const jsonEntry = (data, seconds) => new Response(JSON.stringify(data), {
  headers: { 'Content-Type': 'application/json', 'Cache-Control': `public, max-age=${seconds}` },
});

const refreshing = new Set(); // the rows this isolate is reading again, so a burst costs D1 one read

/**
 * The live job rows of `site` under version `v`, shared by every address of the board in this data centre. `v` was
 * read before any row is, so the rows are never older than the version they are filed under. read(fromD1) answers
 * the rows; an entry that is absent, unreadable, too old or not this board's rows means D1 is asked as usual. The
 * caller still checks each row's closing date.
 */
function jobRows(cache, ctx, origin, site, v, now, confirmed) {
  const key = rowsUrl(origin, site, v);
  const t = now.getTime(); // before the rows are read, so they are never older than their entry says
  const save = (rows) => cache.put(new Request(key), jsonEntry({ t, rows }, ROWS_SECONDS));
  const refresh = async (fromD1) => {
    if (refreshing.has(key)) return;
    refreshing.add(key);
    try {
      await within((async () => save(await fromD1()))(), ROWS_REFRESH_MS, 'shared job rows');
    } finally {
      refreshing.delete(key);
    }
  };
  return {
    site,
    trueAt: null, // when the stored rows an answer was made from were last known to be true (ms); null = none used
    async read(fromD1) {
      try {
        const d = await within((async () => {
          const hit = await cache.match(new Request(key));
          return hit && hit.status === 200 ? hit.json() : null;
        })(), CACHE_WAIT_MS, 'edge cache');
        const age = d && Number.isFinite(d.t) ? t - d.t : -1;
        const trueAt = age >= 0 ? Math.max(d.t, Number.isFinite(confirmed) ? confirmed : 0) : 0;
        if (age >= 0 && age < ROWS_SECONDS * 1000 && t - trueAt <= CONFIRMED_SECONDS * 1000 && Array.isArray(d.rows) && d.rows.every((r) => r && typeof r.id === 'string' && r.site === site)) {
          if (age >= ROWS_FRESH_SECONDS * 1000) ctx.waitUntil(quiet(() => refresh(fromD1), 'shared job rows not read again, old ones kept'));
          this.trueAt = trueAt;
          return d.rows;
        }
      } catch (e) {
        console.error('worker: shared job rows not read, D1 asked', e && e.name ? e.name : 'Error', site);
      }
      const rows = await fromD1();
      ctx.waitUntil(quiet(() => save(rows)));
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
 * given the env to render with: the same one plus, when a version is known and the page is stored, `jobRows` (used by board.js liveJobs).
 * `lastGood`: also keep the page as the copy to serve when a later `produce` throws; without a usable copy it throws on.
 * A function there says for which errors the copy may be served. The public JSON reads also pass `cors`, the CORS
 * headers of this request: the copy is stored without any and gets these, so a request with an Origin header can use it
 * too. `entry: false` = no edge-cache entry, only the last good copy (an answer that is not edge-cached otherwise).
 * `params`: see lastGoodKey.
 */
export async function cached(request, ctx, { env, site, now, lastGood = false, cors = null, entry = true, params = null }, produce) {
  const cache = edgeCache();
  const crossOrigin = Boolean(request.headers.get('Origin'));
  if (!cache || request.method !== 'GET' || (crossOrigin && !cors)) return produce(env);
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
  // A request with an Origin header gets no shared rows: the uptime check sends one to see the database itself.
  const rows = useEntry && canStore && v !== NO_VERSION ? jobRows(cache, ctx, url.origin, site, v, now, c) : null;
  const renderEnv = { ...env, jobRows: rows };
  let res;
  try {
    res = await produce(renderEnv);
  } catch (e) {
    const usable = typeof lastGood === 'function' ? lastGood(e) : lastGood;
    const age = usable && v !== NO_VERSION && Number.isFinite(c) ? now.getTime() - c : -1;
    const copy = age >= 0 && age <= CONFIRMED_SECONDS * 1000 ? await readLastGood(cache, lastGoodKey(url, v, params), cors) : null;
    if (!copy) throw e;
    console.error('worker: live page failed, last good copy served', errorText(e), url.pathname);
    return copy;
  }
  if (res && [200, 404, 410].includes(res.status) && canStore) {
    const old = rows && rows.trueAt !== null ? now.getTime() - rows.trueAt : 0;
    const left = old < VERSION_SECONDS * 1000 ? null : Math.floor(CONFIRMED_SECONDS - old / 1000); // null = the page's own time
    if (useEntry && left !== 0) ctx.waitUntil(quiet(() => cache.put(key, left === null ? res.clone() : atMost(res, left))));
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

/** A copy of `res` that no cache keeps for longer than `seconds`. */
function atMost(res, seconds) {
  const copy = new Response(res.clone().body, res);
  copy.headers.set('Cache-Control', (res.headers.get('Cache-Control') || '').replace(/(max-?age)=(\d+)/gi, (m, k, n) => `${k}=${Math.min(Number(n), seconds)}`));
  return copy;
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
