// Advert and job statistics (Keith + Diana, 3 Dec 2026): daily totals in daily_counts (migration 0023), read by the
// staff client report (routes/report.js). One row per day, board, kind and advert / job with a number in it: nothing
// about the visitor is stored (no IP address, no cookie, no User-Agent, no page trail).
//   view         a job page shown to a person: recordJobView (routes/employer.js), the rule job_counters already has
//   apply_click  the Apply button of a job whose applications go to the employer's own website
//   ad_click     a banner or a featured employer logo; tag = the advertiser's normalised name
// Clicks: main.js sends POST /api/count {kind, ref} next to the click (navigator.sendBeacon). The link itself is never
// touched, so a count can not slow down, redirect or break it, and an advert goes exactly where it went before.
// The answer is 204 whatever happens (bot, unknown advert, table missing, database down): counting is advice only.

import { BRAND } from './site_assets.gen.js';
import { isCountableView } from './routes/board.js';
import { pyNameNorm } from './render/brand.js';
import { nowIso, sha256Hex, todayUtc } from './util.js';
import { liveWhere } from './live.js';
import { JOB_ID_RE } from './validate.js';

export const COUNT_PATH = '/api/count';
export const COUNT_MAX_BYTES = 512;
export const COUNT_PER_10MIN = 120; // per visitor and isolate, in memory only: one script can not blow up a number

export const isMissingTable = (e) => /no such table/i.test(String((e && e.message) || e));

/** Add to one day's total. Never throws; false when it could not be counted (e.g. before migration 0023). */
export async function recordDaily(env, { now, site, kind, ref, tag = '', n = 1 }) {
  try {
    await env.DB.prepare(`INSERT INTO daily_counts (day, site, kind, ref, tag, n) VALUES (?1, ?2, ?3, ?4, ?5, ?6)
      ON CONFLICT (day, site, kind, ref) DO UPDATE SET n = daily_counts.n + excluded.n, tag = excluded.tag`)
      .bind(todayUtc(now), site, kind, ref, tag, n).run();
    return true;
  } catch (e) {
    if (!isMissingTable(e)) console.error('clicks: count_failed', kind);
    return false;
  }
}

const unesc = (s) => s.replace(/&quot;/g, '"').replace(/&#(?:x27|39);/gi, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
const AD_TAG = /<a class="ad (ad--[a-z]+)"[^>]*\bdata-ad="([^"]+)"[^>]*><img\b[^>]*\balt="([^"]*)"/g;
const catalogue = {};
/** Every advert of a board by its stored id: Map(id -> {name, tag, type}), from the same markup the pages show. */
export function adverts(site) {
  if (!Object.prototype.hasOwnProperty.call(BRAND, site)) return new Map();
  if (!catalogue[site]) {
    const b = BRAND[site];
    const map = new Map();
    for (const p of [b, ...(b.phases || [])]) {
      for (const [, cls, id, alt] of `${p.banner_top || ''}${p.banner_fea || ''}`.matchAll(AD_TAG)) {
        const name = unesc(alt);
        if (!map.has(id)) map.set(id, { name, tag: pyNameNorm(name).slice(0, 120), type: cls === 'ad--fea' ? 'Featured employer logo' : 'Banner' });
      }
    }
    catalogue[site] = map;
  }
  return catalogue[site];
}

/** What a click stands for, or null: an advert this board shows, or a live job whose Apply button is an outside link. */
async function clickOf(env, site, now, body) {
  if (!body || typeof body !== 'object' || typeof body.ref !== 'string') return null;
  if (body.kind === 'ad_click') {
    const ad = adverts(site).get(body.ref);
    return ad ? { kind: 'ad_click', ref: body.ref, tag: ad.tag } : null;
  }
  if (body.kind !== 'apply_click' || !JOB_ID_RE.test(body.ref)) return null;
  const job = await env.DB.prepare(`SELECT id FROM jobs WHERE id = ?1 AND site = ?2 AND apply_mode = 'link' AND ${liveWhere('', '?3')}`)
    .bind(body.ref, site, nowIso(now)).first();
  return job ? { kind: 'apply_click', ref: job.id } : null;
}

/** POST /api/count. `allow` is the handler's in-memory limiter. Returns 204 always; the write runs after the answer. */
export async function countRoute({ request, env, site, now, cors, allow, clientIp, waitUntil }) {
  const done = new Response(null, { status: 204, headers: { ...(cors || {}), 'Cache-Control': 'no-store' } });
  let text = '';
  try {
    // A browser always names the page's Origin on a POST, and index.js already refused a foreign one.
    if (!request.headers.get('Origin') || !isCountableView(request, 'POST')) return done;
    if (Number(request.headers.get('Content-Length') || 0) > COUNT_MAX_BYTES) return done;
    text = await request.text(); // read before the answer: a body can not be read after it
  } catch {
    return done;
  }
  if (!text || text.length > COUNT_MAX_BYTES) return done;
  const work = (async () => {
    try {
      // the env is left out on purpose: the limiter then uses only this isolate's memory and nothing is stored
      if (!(await allow({}, { scope: 'count', key: await sha256Hex(clientIp), limit: COUNT_PER_10MIN, windowSec: 600, nowMs: now.getTime() }))) return;
      const hit = await clickOf(env, site, now, JSON.parse(text));
      if (hit) await recordDaily(env, { now, site, ...hit });
    } catch {
      // advice only: a bad body or a database fault never reaches the visitor
    }
  })();
  if (waitUntil) waitUntil(work);
  else await work;
  return done;
}
