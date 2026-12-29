// P0 9 Dec: the SEO landing pages (/{site}/<landing slug>/, build_site.py LANDINGS) rendered from live D1 rows, so
// their counts match the board within the edge TTL instead of the last static build (live 9 Dec: /uk/ecology-jobs-uk/
// showed 16 of 19). Same rules as build_site.landing_pages (render/pages.js landingPage), same headers as the board
// pages (board.js htmlResponse). No live role for the landing = 404 (build_site builds no page for it either).

import { gonePage, landingPage, landingSpec } from '../render/pages.js';
import { nowIso, todayUtc } from '../util.js';
import { canonicalOrigin, edOrigins, htmlResponse, liveJobs } from './board.js';

const LANDING = /^\/(ie|uk)\/([a-z0-9-]+)\/(index\.html)?$/;
const EMPLOYER = /^\/(ie|uk)\/employers\/[^/]+\/(index\.html)?$/;
/** A no-trailing-slash employer or landing URL (`/uk/employers/chm-recruit`): 301 to the slash form. */
const NO_SLASH = /^\/(ie|uk)\/(?:employers\/([a-z0-9-]+)|([a-z0-9-]+))$/;

/** True for the Worker-rendered pages that keep a static copy as their D1-failure fallback (employer, landing). */
export function isLivePagePath(path) {
  if (EMPLOYER.test(path)) return true;
  const m = LANDING.exec(path);
  return Boolean(m && landingSpec(m[1], m[2]));
}

/** The slash form of a no-slash employer / landing path, or null. */
export function slashRedirectPath(path) {
  const m = NO_SLASH.exec(path);
  if (!m) return null;
  if (m[2]) return `${path}/`;
  return landingSpec(m[1], m[3]) ? `${path}/` : null;
}

const redirect = (location) => new Response(null, { status: 301, headers: { Location: location, 'Cache-Control': 'public, max-age=3600' } });

/** Returns a Response for a landing path, or null when the path is not a landing page. */
export async function landingRoute(request, env, hostSite, now) {
  if (request.method !== 'GET' && request.method !== 'HEAD') return null;
  const url = new URL(request.url);
  const m = LANDING.exec(url.pathname);
  if (!m) return null;
  const [, site, slug] = m;
  const spec = landingSpec(site, slug);
  if (!spec) return null;
  if (site !== hostSite) {
    const other = String(env[`CANONICAL_ORIGIN_${site.toUpperCase()}`] || '');
    return /^https:\/\//.test(other) ? redirect(`${other.replace(/\/+$/, '')}${url.pathname}${url.search}`) : null;
  }
  const today = todayUtc(now);
  const origin = canonicalOrigin(env, site, url);
  const indexable = env.ROBOTS_INDEX === '1';
  const all = await liveJobs(env, site, nowIso(now), origin, { full: true }); // JSON-LD carries the descriptions
  const eo = edOrigins(env);
  const html = landingPage({ site, today, spec, all, canonical: `${origin}/${site}/${slug}/`, indexable, reqHost: url.hostname, edOrigins: eo });
  if (!html) return htmlResponse(gonePage({ site, today, status: 404, title: '', nJobs: all.length, indexable, reqHost: url.hostname, edOrigins: eo, jobs: all }), 404);
  return htmlResponse(html, 200);
}
