// GreenJobs platform Worker: public job reads, application intake, staff posting console.
// Dry by default (DRY_RUN="1"): no application email leaves unless DRY_RUN="0" AND
// LIVE_CONFIRM="send-applications". See README.md for config and deploy.
//
// createHandler(deps) lets tests inject: jwksFetcher (host -> async () => JWKS), mailTransport
// (async (payload, env, key) => {ok}), now (() => Date). The default export uses the real ones.

import { staffEntitlementsJs, staffListEntitlements, staffPutEntitlements, toolsHtml } from './accounts/entitlements.js';
import { authenticateAccess, createJwksCache, defaultJwksFetcher } from './auth.js';
import { createMailer } from './mail.js';
import { runUptime } from './uptime.js';
import { SIGN_OUT_PATH, signedOutPage, staffSignOut, withSignOut } from './staff_signout.js';
import { runOpsChecks } from './opscheck.js';
import { guardReads } from './within.js';
import { cached, purgeAfterWrite } from './edge_cache.js';
import { errorText, isReadFailure, retryRead, unavailable, unavailableJson } from './page_fallback.js';
import { createRateLimiter } from './ratelimit.js';
import { COUNT_PATH, countRoute } from './clicks.js';
import { REPORT_API, REPORT_COMPANIES_API, SMOKE_COMPANY, reportCompanies, reportHtml, reportJs, reportRoute } from './routes/report.js';
import { withSecurityHeaders } from './security_headers.js';
import { isStaffIdpPath, staffIdpRoute } from './staff_idp.js';
import { closeJob, createJob, editJob, getAdminJob, listAdminEmployers, listAdminJobs } from './routes/admin.js';
import { apply, deliverApplication } from './routes/apply.js';
import { confirmApplication } from './candidate_mail.js';
import { consoleAsset, consoleHtml } from './routes/console.js';
import { employerRoute } from './routes/employer.js';
import { importBatch } from './routes/import.js';
import { isLogoServePath, listEmployerLogos, LOGO_UPLOAD_PATH, serveLogo, uploadLogo } from './routes/logos.js';
import { decideReview, listReview, REVIEW_DECIDE_PATH, reviewAsset, reviewHtml } from './routes/review.js';
import { BOARD_JOBS_PARAMS, boardJobsRoute, boardRoute, configRoute, countPageView, employersIndexHtml, homeRoute, htmlResponse, pageParams, SITE_PARAMS, statsRoute } from './routes/board.js';
import { isLivePagePath, landingRoute, slashRedirectPath } from './routes/landing.js';
import { exportJobs, getJob, JOBS_PARAMS, listJobs } from './routes/public.js';
import { JOB_FILE_PATH, jobFileRoute, PUBLIC_JOB_FILE_PATH, publicJobFile, writeContentType } from './routes/jobfile.js';
import { corsHeaders, preflight, siteForHost } from './site.js';
import { liveValues, stampPage } from './live_stamp.js';
import { clientIp, err, intVar, json, nowIso, sha256Hex, todayUtc, UUID_RE } from './util.js';
import { boardOrigin, formResultResponse, isBoardHost, wantsHtml } from './formpage.js';
import { alertsRoute, runAlerts } from './listmail/alerts.js';
import { newRun } from './listmail/core.js';
import { listMeasures, writeMeasures } from './listmail/measures.js';
import { isMailEventsPath, mailEventsRoute } from './mail_events.js';
import { accountRoute, isAccountPath } from './accounts/routes.js';
import { CREATE_COMPANY_PATH, REGISTRATION_DECIDE, REGISTRATIONS_PATH, staffCreateCompany, staffDecideRegistration, staffListRegistrations } from './accounts/register.js';
import { COMPANIES_API, COMPANY_PATH, companiesConsoleHtml, companiesConsoleJs, disableCompany, editCompany, enableCompany, listCompanies } from './accounts/companies.js';
import { ADD_COLLEAGUE_PATH, addColleague, accountsConsoleHtml, accountsConsoleJs, CV_MANIFEST_PATH, cvManifest, debugHookOn, lookup as accountLookup, recover as accountRecover, SMOKE_LINK_PATH, smokeLink } from './accounts/admin.js';
import { ERASE_PATH, eraseCandidate } from './accounts/erase.js';
import { SIGNUPS_PATH, signupsCardHtml, signupsExport } from './routes/signups.js';
import { newsletterAdmin, newsletterConsoleHtml, newsletterConsoleJs, newsletterRoute, runNewsletter } from './listmail/newsletter.js';

const JOB_PATH = /^\/api\/jobs\/([^/]+)$/;
const ADMIN_JOB_PATH = /^\/api\/admin\/jobs\/([^/]+)$/;
const ADMIN_CLOSE_PATH = /^\/api\/admin\/jobs\/([^/]+)\/close$/;
const STAFF_FILES = { employer: false, scope: async () => ({ ok: true }) }; // F5: staff may handle the file of any job
const NEWSLETTER_ADMIN = /^\/api\/admin\/newsletters(\/|$)/;
const OLD_JOB_PATH = /^\/jobs\/(\d{1,20})\/[^/]*\.asp$/i;
// Cron retry lease: a row a tick claimed is not picked again for 5 min (> 25 rows x 10 s send timeout).
const RETRY_LEASE_MS = 5 * 60 * 1000;
const STATIC_UNDER_ROUTE = /^\/(ie|uk)\/(sectors|employers)\/(index\.html)?$/;
// P0 9 Dec: the header on the Worker's own static-fallback subrequest (see staticFallback).
export const FALLBACK_HEADER = 'x-gj-fallback';
const liveUnavailable = () => new Response('Service temporarily unavailable. Please try again in a minute.', {
  status: 503, headers: { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store', 'Retry-After': '60' },
});
/**
 * The static copy of an employer / landing page (Pages, the origin behind the route) when the live render failed.
 * Marked `x-gj-render: static-fallback` and never cached, so the live page returns as soon as D1 answers. The origin
 * failing too = 503 (fail loud: no stale page and no 500).
 */
async function staticFallback(request, originFetch) {
  const headers = new Headers(request.headers);
  headers.set(FALLBACK_HEADER, '1');
  let res;
  try {
    res = await originFetch(new Request(request.url, { method: request.method, headers, redirect: 'manual' }));
  } catch (e) {
    console.error('worker: static fallback failed', e && e.name ? e.name : 'Error', new URL(request.url).pathname);
    return liveUnavailable();
  }
  const out = new Response(res.body, res);
  out.headers.set('x-gj-render', 'static-fallback');
  out.headers.set('Cache-Control', 'no-store');
  return out;
}
// F25 A (10 Dec): /{site}/employers/ is the static page (Pages) with the live employer list (every employer with a live
// job, then approved console companies with none yet) injected from D1 on the request, so a company staff create shows
// without a rebuild. Injected before the client wall's section, else before </main>; an origin page that is not HTML
// or not a 200 is passed through untouched. D1 failing = the static copy (staticFallback), the origin failing = 503.
export const EMPLOYERS_INDEX = /^\/(ie|uk)\/employers\/(index\.html)?$/;
export const LIVE_EMPLOYERS_ANCHORS = ['<section class="wrap band--tight" aria-labelledby="h-orgs">', '</main>'];
export function injectLiveEmployers(html, section) {
  if (!section || html.includes('data-live-employers=')) return html;
  for (const at of LIVE_EMPLOYERS_ANCHORS) {
    const i = html.indexOf(at);
    if (i >= 0) return html.slice(0, i) + section + html.slice(i);
  }
  return html;
}
async function employersIndex(request, env, site, now, url, originFetch, ctx) {
  let section;
  try {
    section = await employersIndexHtml(env, site, now, url);
  } catch (e) {
    const msg = e && typeof e.message === 'string' && e.message.startsWith('D1_') ? e.message.slice(0, 200) : '';
    console.error('worker: live employers index failed, static fallback', e && e.name ? e.name : 'Error', msg, url.pathname);
    return staticFallback(request, originFetch);
  }
  const headers = new Headers(request.headers);
  for (const h of ['If-None-Match', 'If-Modified-Since', 'Range']) headers.delete(h); // the body is rewritten: never a 304 / 206
  headers.set(FALLBACK_HEADER, '1');
  let res;
  try {
    res = await originFetch(new Request(request.url, { method: 'GET', headers, redirect: 'manual' }));
  } catch (e) {
    console.error('worker: employers index origin failed', e && e.name ? e.name : 'Error', url.pathname);
    return liveUnavailable();
  }
  if (res.status !== 200 || !/text\/html/i.test(res.headers.get('Content-Type') || '')) return res;
  const body = stampPage(injectLiveEmployers(await res.text(), section), await stampStats(env, site, now, url, ctx), site);
  return markWorkerRender(htmlResponse(request.method === 'HEAD' ? null : body, 200));
}
/** The live figures for stampPage: the /api/stats answer (edge-cached like it); null = do not stamp. */
async function stampStats(env, site, now, url, ctx) {
  let why;
  try {
    const res = await cached(new Request(`${url.origin}/api/stats?site=${site}&stamp=1`), ctx, { env, site, now }, (env) => statsRoute(env, site, now, new URL(`${url.origin}/api/stats?site=${site}`), {}));
    const stats = res.status === 200 ? await res.clone().json() : null;
    if (liveValues(stats)) return stats;
    why = `stats ${res.status}`;
  } catch (e) {
    why = errorText(e);
  }
  console.error('worker: live figures for the static page failed, page served as built', why, url.pathname);
  return null;
}
/**
 * H44: a page the Worker builds itself (account pages, the result page of a form sent without scripts) with the live
 * job figures in its footer; it is built with 0. Status and headers (cookies, no-store) are kept. Anything that is not
 * an HTML page with a figure to fill in goes out untouched, and so does the page when the figures cannot be read.
 */
async function stampOwnPage(res, env, site, now, url, ctx) {
  if (!res.body || !/text\/html/i.test(res.headers.get('Content-Type') || '')) return res;
  const html = await res.text();
  const stats = html.includes('data-live=') ? await stampStats(env, site, now, url, ctx) : null;
  const out = new Response(stats ? stampPage(html, stats, site) : html, res);
  for (const h of ['ETag', 'Content-Length']) out.headers.delete(h);
  return out;
}
/**
 * A static page (Pages, the origin behind the /{site}/* route) with the live job figures written in as it is served.
 * Fail open: the origin page goes out untouched when it is not a 200 HTML page or the figures cannot be read; the
 * origin failing = 503. Origin headers (_headers rules) are kept; only the body and its validators change.
 */
export const STAMP_RENDER = 'static-stamped';
export const UNSTAMPED_RENDER = 'static-unstamped'; // H28: a 200 whose live figures could not be read; uptime.js counts it as failed
async function stampedStatic(request, env, site, now, url, originFetch, ctx) {
  const headers = new Headers(request.headers);
  for (const h of ['If-None-Match', 'If-Modified-Since', 'Range']) headers.delete(h); // the body is rewritten: never a 304 / 206
  headers.set(FALLBACK_HEADER, '1');
  let res;
  try {
    res = await originFetch(new Request(request.url, { method: 'GET', headers, redirect: 'manual' }));
  } catch (e) {
    console.error('worker: static page origin failed', e && e.name ? e.name : 'Error', url.pathname);
    return liveUnavailable();
  }
  if (res.status !== 200 || !/text\/html/i.test(res.headers.get('Content-Type') || '')) return res;
  const stats = await stampStats(env, site, now, url, ctx);
  if (!stats) {
    const built = new Response(request.method === 'HEAD' ? null : res.body, res);
    built.headers.set('x-gj-render', UNSTAMPED_RENDER);
    return built;
  }
  const body = stampPage(await res.text(), stats, site);
  const out = new Response(request.method === 'HEAD' ? null : body, res);
  for (const h of ['ETag', 'Last-Modified', 'Content-Length', 'Content-Encoding']) out.headers.delete(h);
  out.headers.set('Cache-Control', 'public, max-age=60');
  out.headers.set('x-gj-render', STAMP_RENDER);
  return out;
}

// Paths an Access SERVICE token may reach (release-pipeline smoke: create, read back, close one job). Everything
// else under /admin and /api/admin is staff only. The import path is handled before admin() (see route()).
const SERVICE_SCOPES = [
  ['POST', /^\/api\/admin\/jobs$/],
  // 6 Dec P0 follow-up: the staging smoke's console-list load check (IE + UK concurrently x5, deploy/smoke.py
  // admin_list_concurrency) reads the list exactly as the console does. Read-only; production lists no service token.
  ['GET', /^\/api\/admin\/jobs$/],
  ['GET', ADMIN_JOB_PATH],
  ['POST', ADMIN_CLOSE_PATH],
  // accounts (migration 0006): the staging smoke's sign-in hook (also gated by ACCOUNT_DEBUG_HOOK + dry-run pins) and
  // the reconciliation gate's CV-store manifest
  ['POST', new RegExp(`^${SMOKE_LINK_PATH}$`)],
  ['GET', new RegExp(`^${CV_MANIFEST_PATH}$`)],
  // the staging smoke reads back the click it just made: its own synthetic company only, staging only (smokeReport below)
  ['GET', new RegExp(`^${REPORT_API}$`)],
];
export const serviceAllowed = (method, path) => SERVICE_SCOPES.some(([m, re]) => m === method && re.test(path));
/** A service token may read one report: the staging smoke's made-up company, and only where the smoke hook is on (never production). */
const smokeReport = (env, url) => debugHookOn(env) && url.searchParams.getAll('company').join('|') === SMOKE_COMPANY;
export const RELEASE = { name: 'greenjobs-platform', schema: '0004' };
const PUBLIC_PREFLIGHT = /^\/api\/(jobs(\/[^/]+)?|apply|alerts|newsletter|stats|config)$/;

/** ?site=ie|uk on a public read (public data; the static boards on another host name their edition), else the Host's site. */
export function readSite(url, hostSite) {
  const s = url.searchParams.get('site');
  return s === 'ie' || s === 'uk' ? s : hostSite;
}

/**
 * The board a sign-up belongs to. Same-origin (production: the Worker answers /api/* on the board host): the Host
 * decides and ?site= is ignored. Cross-origin from an ALLOWED_ORIGINS board (staging Pages -> workers.dev, where
 * one Worker host serves both editions): ?site= names the edition. Double opt-in still gates every address.
 */
export function signupSite(url, hostSite, cors) {
  return cors && cors['Access-Control-Allow-Origin'] ? readSite(url, hostSite) : hostSite;
}

/**
 * GET /api/health: no auth, no secrets. Release + Worker version and whether D1 answers (SELECT 1 and the newest
 * migration's tables). 200 {ok:true} when D1 is reachable, 503 {ok:false} when not. Never cached.
 */
async function health(request, env, now) {
  if (request.method !== 'GET' && request.method !== 'HEAD') return err('method_not_allowed', 405);
  const t0 = Date.now();
  let d1 = false;
  let migrated = null;
  try {
    const r = await env.DB.prepare(`SELECT 1 AS one, (SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name IN ('job_facets','job_review','alert_meta')) AS mig`).first();
    d1 = Boolean(r && r.one === 1);
    migrated = Boolean(r && r.mig === 3);
  } catch {
    d1 = false; // reported as {ok:false, d1.reachable:false}; the error text is never echoed
  }
  const meta = env.CF_VERSION_METADATA && typeof env.CF_VERSION_METADATA === 'object' ? env.CF_VERSION_METADATA : {};
  const release = /^[0-9a-f]{7,40}$/.test(String(env.RELEASE_SHA || '')) ? env.RELEASE_SHA : null;
  const body = {
    ok: d1, service: RELEASE.name, version: { release, worker_version: typeof meta.id === 'string' ? meta.id : null },
    d1: { reachable: d1, migrated, ms: Date.now() - t0 }, time: nowIso(now),
  };
  return json(body, d1 ? 200 : 503);
}

/**
 * GAP 2 (USER_IMPACT_DIFF 2026-11-21 X1): production routes both www. and the apex to this Worker. The canonical
 * host is CANONICAL_ORIGIN_<SITE> (live today: www; the apex 301s to www, checked 2026-11-21). Its twin
 * (apex <-> www.) answers 301 (GET/HEAD) or 308 (other methods: keeps method and body) to the same path on the
 * canonical host. Any other host (staging workers.dev, pages.dev) is not a twin and is untouched.
 */
export function twinRedirect(env, site, url, method) {
  const board = boardOrigin(env, site);
  if (!board) return null;
  const canon = new URL(board);
  const host = String(url.hostname || '').toLowerCase();
  const ch = canon.hostname.toLowerCase();
  const bare = (h) => h.replace(/^www\./, '');
  if (host === ch || bare(host) !== bare(ch)) return null;
  const status = method === 'GET' || method === 'HEAD' ? 301 : 308;
  return new Response(null, { status, headers: { Location: `${canon.origin}${url.pathname}${url.search}`, 'Cache-Control': 'public, max-age=3600' } });
}

/**
 * P0 14 Dec 2026 (sign-in 405): a path of the OTHER edition on this host (www.greenjobs.ie/uk/..., www.greenjobs.co.uk/ie/...)
 * belongs on that edition's own board origin (CANONICAL_ORIGIN_<SEG>). Before this, no Worker route covered it, so
 * Pages served a stale static copy whose sign-in form POST answered an empty 405. GET/HEAD: 301 to the same path
 * there. Any other method: 303 to that edition's account page (account forms) or home, as a GET, so a stale form
 * never re-posts cross-origin (the CSRF check would refuse it) and nothing is sent. Null when the edition has no
 * board origin, that origin is this host (no loop on staging hosts that serve both paths), or this host is not a
 * board host (staging workers.dev keeps its R3-2 301).
 */
export function wrongEditionRedirect(env, site, url, method) {
  const seg = String(url.pathname || '').split('/')[1] || '';
  if ((seg !== 'ie' && seg !== 'uk') || seg === site) return null;
  // Only on a board host (www.greenjobs.ie / .co.uk, the staging Pages hosts): a non-board host such as staging
  // workers.dev keeps its own 301 to this edition's board (eye r3 R3-2), unchanged.
  if (!isBoardHost(env, url.hostname)) return null;
  const target = boardOrigin(env, seg);
  if (!target) return null;
  if (new URL(target).hostname.toLowerCase() === String(url.hostname || '').toLowerCase()) return null;
  if (method === 'GET' || method === 'HEAD') {
    return new Response(null, { status: 301, headers: { Location: `${target}${url.pathname}${url.search}`, 'Cache-Control': 'public, max-age=3600' } });
  }
  const account = url.pathname === `/${seg}/account` || url.pathname.startsWith(`/${seg}/account/`);
  return new Response(null, { status: 303, headers: { Location: `${target}/${seg}/${account ? 'account/' : ''}`, 'Cache-Control': 'no-store' } });
}

/** GAP 1: every board page this Worker renders says so (`x-gj-render: worker`), so a smoke can tell it from Pages. */
export function markWorkerRender(res) {
  if (!res) return res;
  const out = new Response(res.body, res);
  out.headers.set('x-gj-render', 'worker');
  return out;
}

const ADMIN_ENT_PATH = /^\/api\/admin\/entitlements\/([^/]+)$/;

export function createHandler(deps = {}) {
  const getKey = createJwksCache(deps.jwksFetcher || defaultJwksFetcher);
  const rate = createRateLimiter();
  const countAllow = createRateLimiter(); // clicks.js: in memory only, never the shared counter
  const mailer = createMailer({ transport: deps.mailTransport });
  const clock = deps.now || (() => new Date());
  const originFetch = deps.originFetch || ((req) => fetch(req));

  async function admin(request, env, site, path, now) {
    const allowed = await rate(env, {
      scope: 'admin', key: clientIp(request), limit: intVar(env, 'RATE_ADMIN_PER_MIN', 60), windowSec: 60, nowMs: now.getTime(),
    });
    if (!allowed) return err('rate_limited', 429, { 'Retry-After': '60' });
    const auth = await authenticateAccess(request, env, { getKey, nowMs: now.getTime() }, { allowService: serviceAllowed(request.method, path) });
    const method = request.method;
    if (auth.code === 'signed_out' && method === 'GET' && path.startsWith('/admin')) return signedOutPage();
    if (!auth.ok) return err(auth.code, auth.status);
    const ctx = { env, site, now, request, actor: auth.email };

    if (method === 'GET') {
      if (path === '/admin') return new Response(null, { status: 301, headers: { Location: '/admin/' } });
      if (path === '/admin/') {
        // staff only (never the employer page, which is built from the same console): where self-registered companies wait
        const res = consoleHtml(site, auth.email);
        const html = (await res.text()).replace('</header>', '<p><a href="/admin/accounts#pending-companies">Pending companies (self-registered, awaiting approval)</a> &middot; <a href="/admin/report">Company report (views and clicks)</a></p></header>')
          .replace('</main>', `${signupsCardHtml(site, now)}\n</main>`);
        return new Response(html, { status: res.status, headers: res.headers });
      }
      if (path === '/admin/newsletter') return env.NEWSLETTER_ENABLED === '1' ? newsletterConsoleHtml(site, auth.email) : err('not_found', 404);
      if (path === '/admin/newsletter.js') return env.NEWSLETTER_ENABLED === '1' ? newsletterConsoleJs() : err('not_found', 404);
      if (path === SIGNUPS_PATH) return signupsExport(ctx, auth.kind);
      if (path === '/api/admin/list-measures') return json({ measures: await listMeasures(env, now) });
      if (NEWSLETTER_ADMIN.test(path)) return newsletterAdmin(ctx, path);
      if (path === '/admin/review') return reviewHtml(site, auth.email);
      if (path === '/admin/review.js') return reviewAsset();
      if (path === '/api/admin/review') return listReview(ctx);
      if (path === '/admin/accounts') return accountsConsoleHtml(site, auth.email);
      if (path === '/admin/accounts.js') return accountsConsoleJs();
      if (path === '/api/admin/accounts') return accountLookup(ctx);
      if (path === '/admin/companies') return auth.kind === 'staff' ? companiesConsoleHtml(site, auth.email) : err('forbidden', 403);
      if (path === '/admin/companies.js') return companiesConsoleJs();
      if (path === COMPANIES_API) return auth.kind === 'staff' ? listCompanies(ctx) : err('forbidden', 403);
      if (path === REGISTRATIONS_PATH) return auth.kind === 'staff' ? staffListRegistrations(ctx) : err('forbidden', 403);
      if (path === CV_MANIFEST_PATH) return cvManifest(ctx);
      if (path === '/admin/entitlements') return toolsHtml(site, auth.email, true);
      if (path === '/admin/entitlements.js') return staffEntitlementsJs();
      if (path === '/api/admin/entitlements') return staffListEntitlements(ctx);
      if (path === '/admin/report') return auth.kind === 'staff' ? reportHtml(site, auth.email, now) : err('forbidden', 403);
      if (path === '/admin/report.js') return reportJs();
      if (path === REPORT_API) return auth.kind === 'staff' || smokeReport(env, new URL(request.url)) ? reportRoute(ctx) : err('forbidden', 403);
      if (path === REPORT_COMPANIES_API) return auth.kind === 'staff' ? reportCompanies(ctx) : err('forbidden', 403);
      if (path.startsWith('/admin/')) return consoleAsset(path.slice(7)) || err('not_found', 404);
      if (path === '/api/admin/jobs') return listAdminJobs(ctx);
      if (path === '/api/admin/employers') return listAdminEmployers(ctx);
      if (path === '/api/admin/employer-logos') return auth.kind === 'staff' ? listEmployerLogos(ctx) : err('forbidden', 403);
      const m = ADMIN_JOB_PATH.exec(path);
      if (m) return getAdminJob(ctx, m[1]);
      if (JOB_FILE_PATH.test(path)) return auth.kind === 'staff' ? jobFileRoute(ctx, path, STAFF_FILES) : err('forbidden', 403);
      return err('not_found', 404);
    }
    if (method !== 'POST' && method !== 'PUT') return err('method_not_allowed', 405);

    // The Sign out button is a plain form, so it works without scripts. The console sends no referrer, which makes the
    // browser post forms with `Origin: null`; Sec-Fetch-Site is set by the browser itself and a page cannot forge it.
    if (method === 'POST' && path === SIGN_OUT_PATH) {
      if (auth.kind !== 'staff') return err('forbidden', 403);
      if (request.headers.get('Origin') !== new URL(request.url).origin && request.headers.get('Sec-Fetch-Site') !== 'same-origin') return err('csrf', 403);
      return staffSignOut(ctx);
    }

    // CSRF: same-origin Origin header and a JSON body are both required on every write.
    if (request.headers.get('Origin') !== new URL(request.url).origin) return err('csrf', 403);
    if (!(request.headers.get('Content-Type') || '').toLowerCase().startsWith(writeContentType(method, path))) return err('unsupported_media_type', 415);
    const idemKey = request.headers.get('Idempotency-Key') || '';
    if (!UUID_RE.test(idemKey)) return err('idempotency_key_required', 400);
    ctx.idemKey = idemKey.toLowerCase();

    if (method === 'POST' && path === '/api/admin/jobs') return createJob(ctx);
    if (method === 'POST' && path === '/api/admin/accounts/recover') return accountRecover(ctx, mailer);
    if (method === 'POST' && path === ADD_COLLEAGUE_PATH) {
      if (auth.kind !== 'staff') return err('forbidden', 403); // a person adds logins, never a service token
      return addColleague(ctx, mailer);
    }
    if (method === 'POST' && path === ERASE_PATH) {
      if (auth.kind !== 'staff') return err('forbidden', 403); // a person erases a candidate, never a service token
      return eraseCandidate(ctx);
    }
    if (method === 'POST' && path === CREATE_COMPANY_PATH) {
      if (auth.kind !== 'staff') return err('forbidden', 403); // a person creates a company, never a service token
      return staffCreateCompany(ctx, mailer);
    }
    const logo = LOGO_UPLOAD_PATH.exec(path);
    if (method === 'POST' && logo) {
      if (auth.kind !== 'staff') return err('forbidden', 403); // staff set a company's logo, never a service token
      return uploadLogo(ctx, logo[1]);
    }
    // the browser sends the id percent-encoded (ie%3Agj%3A...); match the decoded path so Edit / Disable / Enable find it
    let coPath = path;
    try { coPath = decodeURIComponent(path); } catch { /* malformed: no match below */ }
    const co = COMPANY_PATH.exec(coPath);
    if (co && ((method === 'PUT' && !co[2]) || (method === 'POST' && co[2]))) {
      if (auth.kind !== 'staff') return err('forbidden', 403); // a person edits / disables a company, never a service token
      if (!co[1].startsWith(`${site}:`)) return err('not_found', 404);
      if (co[2] === 'disable') return disableCompany(ctx, co[1]);
      if (co[2] === 'enable') return enableCompany(ctx, co[1]);
      return editCompany(ctx, co[1]);
    }
    const decide = REGISTRATION_DECIDE.exec(path);
    if (method === 'POST' && decide) {
      if (auth.kind !== 'staff') return err('forbidden', 403); // a person approves a company, never a service token
      return staffDecideRegistration(ctx, decodeURIComponent(decide[1]), decide[2], mailer);
    }
    const ent = ADMIN_ENT_PATH.exec(path);
    if (method === 'PUT' && ent) {
      if (auth.kind !== 'staff') return err('forbidden', 403); // a person adjusts balances, never a service token
      return staffPutEntitlements(ctx, decodeURIComponent(ent[1]));
    }
    if (method === 'POST' && path === SMOKE_LINK_PATH) return smokeLink(ctx);
    if (NEWSLETTER_ADMIN.test(path)) return newsletterAdmin({ ...ctx, transport: deps.mailTransport }, path);
    const review = REVIEW_DECIDE_PATH.exec(path);
    if (method === 'POST' && review) return decideReview(ctx, review[1]);
    if (JOB_FILE_PATH.test(path)) return auth.kind === 'staff' ? jobFileRoute(ctx, path, STAFF_FILES) : err('forbidden', 403); // a person, never a service token
    const close = ADMIN_CLOSE_PATH.exec(path);
    if (method === 'POST' && close) return closeJob(ctx, close[1]);
    const edit = ADMIN_JOB_PATH.exec(path);
    if (method === 'PUT' && edit) return editJob(ctx, edit[1]);
    return err('not_found', 404);
  }

  async function route(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname === '/api/health') return health(request, env, clock());
    // Staff sign-in fallback IdP (src/staff_idp.js): off unless STAFF_IDP_ENABLED = "1"; only on STAFF_IDP_ISSUER's host + path.
    if (isStaffIdpPath(env, url)) return staffIdpRoute({ request, env, now: clock(), deps: { rate, mailTransport: deps.mailTransport }, ctx });
    const site = siteForHost(env, url.hostname);
    if (!site) return err('unknown_host', 404);
    const path = url.pathname;
    const now = clock();
    const method = request.method;
    const twin = twinRedirect(env, site, url, method);
    if (twin) return twin;
    // After the twin (the apex keeps its 301/308 to www first, GAP 2), then the other edition's own host.
    const wrongEd = wrongEditionRedirect(env, site, url, method);
    if (wrongEd) return wrongEd;
    // Uploaded employer logos (routes/logos.js): read from R2 by the employer's current D1 key, on any host.
    if (isLogoServePath(path)) return serveLogo(request, env, site, path);
    const jobFile = PUBLIC_JOB_FILE_PATH.exec(path); // F5: only while the job is live (routes/jobfile.js)
    if (jobFile && (method === 'GET' || method === 'HEAD')) return publicJobFile({ env, site, now, request }, jobFile[1]);

    // Feed import is server to server: an Access JWT (staff or an allow-listed service token) or bearer BUILD_TOKEN.
    if (path === '/api/admin/import') {
      if (request.headers.get('Cf-Access-Jwt-Assertion')) {
        const allowed = await rate(env, { scope: 'admin', key: clientIp(request), limit: intVar(env, 'RATE_ADMIN_PER_MIN', 60), windowSec: 60, nowMs: now.getTime() });
        if (!allowed) return err('rate_limited', 429, { 'Retry-After': '60' });
        const auth = await authenticateAccess(request, env, { getKey, nowMs: now.getTime() }, { allowService: true });
        if (!auth.ok) return err(auth.code, auth.status);
        return purgeAfterWrite(request, env, ctx, await importBatch({ request, env, now, actor: auth.actor }));
      }
      return purgeAfterWrite(request, env, ctx, await importBatch({ request, env, now }));
    }
    // Provider webhooks (bounces, complaints) are server to server and signed (mail_events.js): before CORS.
    if (isMailEventsPath(path)) return mailEventsRoute({ request, env, path, now });
    if (path === '/employer' || path.startsWith('/employer/') || path.startsWith('/api/employer/')) {
      return purgeAfterWrite(request, env, ctx, await employerRoute({ request, env, site, path, now, getKey, rate }));
    }
    if (path === '/admin' || path.startsWith('/admin/') || path.startsWith('/api/admin/')) {
      const res = await admin(request, env, site, path, now);
      return purgeAfterWrite(request, env, ctx, request.method === 'GET' ? await withSignOut(res) : res);
    }
    if (method === 'OPTIONS' && PUBLIC_PREFLIGHT.test(path)) return preflight(request, env);
    // Eye r3 R3-2: an HTML page on a host that is not the edition's board host (staging: *.workers.dev, where the
    // board's CSS/JS do not exist) answers 301 to the same path on the board (CANONICAL_ORIGIN_<SITE>). The API stays.
    if ((method === 'GET' || method === 'HEAD') && !path.startsWith('/api/')) {
      const board = boardOrigin(env, site);
      if (board && !isBoardHost(env, url.hostname)) {
        return new Response(null, { status: 301, headers: { Location: `${board}${path}${url.search}`, 'Cache-Control': 'public, max-age=300' } });
      }
    }
    if (isAccountPath(path)) return stampOwnPage(await accountRoute({ request, env, site, url, now, rate, mailer, waitUntil: ctx && typeof ctx.waitUntil === 'function' ? (p) => ctx.waitUntil(p) : null }), env, site, now, url, ctx);
    if (method === 'GET' && path === '/api/export/jobs') return exportJobs(request, env, now);
    if (!path.startsWith('/api/')) {
      // The /jobs* route shadows the Pages _redirects rules for old job URLs (/jobs/<n>/<title>.asp), found by the
      // staging board proxy (GAP 1): answer them as build_site.py's rules do: the job page while the job is live,
      // else the edition's job list.
      const old = OLD_JOB_PATH.exec(path);
      if (old && (method === 'GET' || method === 'HEAD')) {
        let live;
        try {
          live = (await retryRead(() => getJob(env, site, `${site}:strat:${old[1]}`, now, null), path)).status === 200;
        } catch (e) {
          console.error('worker: old job link failed, 503', errorText(e), path);
          return unavailable(request, url, now);
        }
        return new Response(null, { status: 301, headers: { Location: `/${site}/jobs/${live ? `${old[1]}/` : ''}`, 'Cache-Control': 'public, max-age=300' } });
      }
      // P0 9 Dec: employer and landing pages are rendered here from D1 (their wrangler.toml routes); their static copy
      // is only the fallback when the render fails (D1 down). A request that already is that fallback (staging: the
      // Pages proxy hands it back to this Worker) answers 503 instead of looping.
      const livePage = isLivePagePath(path);
      if (livePage && request.headers.get(FALLBACK_HEADER)) return liveUnavailable();
      const slash = method === 'GET' || method === 'HEAD' ? slashRedirectPath(path) : null;
      if (slash) return new Response(null, { status: 301, headers: { Location: `${slash}${url.search}`, 'Cache-Control': 'public, max-age=3600' } });
      let page;
      try {
        page = await cached(request, ctx, { env, site, now, lastGood: true, params: pageParams(path) }, (env) => retryRead(async () => markWorkerRender((await boardRoute(request, env, site, now, { countView: false })) || (await landingRoute(request, env, site, now))), path));
      } catch (e) {
        // H28: a job page, job list, sitemap or feed has no static copy: 503 "try again", never the JSON 500.
        if (!livePage) {
          console.error('worker: live page failed, no good copy, 503', errorText(e), path);
          return unavailable(request, url, now);
        }
        console.error('worker: live page failed, static fallback', errorText(e), path);
        return staticFallback(request, originFetch);
      }
      if (page) {
        await countPageView(request, env, site, now, ctx, page.status); // after the cache, so a cached job page counts too; waitUntil
        return page;
      }
      // The /{site}/sectors/* and /{site}/employers/* routes also cover the static overviews: hand them back to the
      // origin (Pages).
      const empIndex = EMPLOYERS_INDEX.exec(path);
      if (empIndex && empIndex[1] === site && (method === 'GET' || method === 'HEAD')) {
        if (request.headers.get(FALLBACK_HEADER)) return liveUnavailable(); // a proxy handed our own subrequest back: no loop
        return cached(request, ctx, { env, site, now }, (env) => employersIndex(request, env, site, now, url, originFetch, ctx));
      }
      // Every other page under /{site}/ is a static page (home, insights, guides, sector overview ...): served from
      // the origin with the live job figures stamped in. A request that already is our own origin subrequest handed
      // back by a proxy answers 503 instead of looping.
      if (path.startsWith(`/${site}/`) && (method === 'GET' || method === 'HEAD')) {
        if (request.headers.get(FALLBACK_HEADER)) return liveUnavailable();
        return stampedStatic(request, env, site, now, url, originFetch, ctx);
      }
      if (STATIC_UNDER_ROUTE.test(path)) return originFetch(request);
    }

    const cors = corsHeaders(request, env);
    if (cors === null) return err('origin_not_allowed', 403);
    if (path === COUNT_PATH) {
      if (method !== 'POST') return err('method_not_allowed', 405, cors);
      const waitUntil = ctx && typeof ctx.waitUntil === 'function' ? (p) => ctx.waitUntil(p) : null;
      return countRoute({ request, env, site: signupSite(url, site, cors), now, cors, allow: countAllow, clientIp: clientIp(request), waitUntil });
    }
    // The public JSON reads: when the database does not answer or fails, the last good copy (edge_cache.js, same rules as
    // the pages), else 503. Any other error is a bug and stays the 500 below.
    const publicRead = async (o, produce) => {
      try {
        return await cached(request, ctx, { env, now, cors, lastGood: isReadFailure, ...o }, produce);
      } catch (e) {
        if (!isReadFailure(e)) throw e;
        console.error('worker: public JSON read failed, no good copy, 503', errorText(e), path);
        return unavailableJson(cors);
      }
    };
    if (method === 'GET' && path === '/api/stats') return publicRead({ site: readSite(url, site), params: SITE_PARAMS }, (env) => statsRoute(env, site, now, url, cors));
    if (method === 'GET' && path === '/api/config') return configRoute(env, readSite(url, site), cors);
    if (method === 'GET' && path === '/api/home') return publicRead({ site: readSite(url, site), params: SITE_PARAMS }, (env) => homeRoute(env, readSite(url, site), now, url, cors));
    if (method === 'GET' && path === '/api/jobs' && url.searchParams.get('view') === 'board') {
      return publicRead({ site: readSite(url, site), params: BOARD_JOBS_PARAMS }, (env) => boardJobsRoute(env, readSite(url, site), now, url, cors));
    }
    if (method === 'GET' && path === '/api/jobs') return publicRead({ site, entry: false, params: JOBS_PARAMS }, () => listJobs(env, site, now, cors, url));
    const m = JOB_PATH.exec(path);
    if (method === 'GET' && m) return publicRead({ site, entry: false, params: [] }, () => getJob(env, site, m[1], now, cors));
    // Cross-origin from an ALLOWED_ORIGINS board (staging: one Pages project carries both editions), ?site= names
    // the edition of the job, exactly as for the sign-ups; same-origin, the Host decides.
    // A browser form posted without JS (Accept: text/html) gets the site's HTML result page, never raw JSON (eye r3 R3-2).
    const page = async (kind, res) => (method === 'POST' && wantsHtml(request)
      ? stampOwnPage(await formResultResponse({ env, site: signupSite(url, site, cors), url, today: todayUtc(now), kind, res }), env, signupSite(url, site, cors), now, url, ctx) : res);
    if (method === 'POST' && path === '/api/apply') {
      // waitUntil: the delivery (mail + status update) runs after the 201 (QA 2026-11-22 Q-PERF-APPLY); src/routes/apply.js
      const waitUntil = ctx && typeof ctx.waitUntil === 'function' ? (p) => ctx.waitUntil(p) : null;
      return page('apply', await apply({ env, site: signupSite(url, site, cors), now, request, cors, rate, mailer, waitUntil }));
    }
    if (path === '/api/alerts' || path.startsWith('/api/alerts/')) {
      if (env.ALERTS_ENABLED !== '1') return page('alerts', err('not_found', 404, cors));
      const clientKey = await sha256Hex(clientIp(request));
      return page('alerts', await alertsRoute({ env, site: signupSite(url, site, cors), now, request, cors, rate, transport: deps.mailTransport, path, url, clientKey }));
    }
    if (path === '/api/newsletter' || path.startsWith('/api/newsletter/')) {
      if (env.NEWSLETTER_ENABLED !== '1') return page('newsletter', err('not_found', 404, cors));
      const clientKey = await sha256Hex(clientIp(request));
      return page('newsletter', await newsletterRoute({ env, site: signupSite(url, site, cors), now, request, cors, rate, transport: deps.mailTransport, path, url, clientKey }));
    }
    return err('not_found', 404, cors);
  }

  // H32: a Worker's fetch() of its own zone goes straight to the origin (the static site), never through this Worker, so
  // the uptime check asks this handler itself for the board hosts: a fault in the live boards then counts as down. The
  // static pages still reach the origin through originFetch, so that layer stays checked too. Other hosts: plain fetch.
  // H42: a fetch() of the own zone made by the cron comes back in through the front door to this Worker, not to Pages, and
  // our loop guard refuses a request that carries FALLBACK_HEADER (503 on both home pages while visitors got 200). So the
  // check's own origin request goes out without that header, as a visitor's would.
  const asVisitor = (req) => {
    const plain = new Request(req);
    plain.headers.delete(FALLBACK_HEADER);
    return originFetch(plain);
  };
  let selfCheck = null;
  const uptimeFetch = (env, ctx) => async (target, init) => {
    if (!siteForHost(env, new URL(target).hostname)) return fetch(target, init);
    selfCheck = selfCheck || createHandler({ ...deps, originFetch: asVisitor });
    const { signal, ...rest } = init;
    const late = new Promise((_, reject) => signal.addEventListener('abort', () => reject(signal.reason), { once: true }));
    // An Origin header keeps the request out of the edge cache (edge_cache.js), so a stored copy cannot hide a fault.
    const headers = { ...rest.headers, Origin: new URL(target).origin };
    const res = await Promise.race([selfCheck.fetch(new Request(target, { ...rest, headers }), env, ctx), late]);
    if (res.body) await res.body.cancel();
    return res;
  };

  const worker = {
    async fetch(request, env, ctx) {
      try {
        return await withSecurityHeaders(await route(request, guardReads(env), ctx));
      } catch (e) {
        // P0 6 Dec: the name alone ("Error") hid a D1 failure; D1's own message carries no bound values, so it is logged.
        const msg = e && typeof e.message === 'string' && e.message.startsWith('D1_') ? e.message.slice(0, 200) : '';
        console.error('worker: unhandled', e && e.name ? e.name : 'Error', msg, new URL(request.url).pathname);
        return withSecurityHeaders(err('internal', 500));
      }
    },

    // Cron: retry deliveries still 'pending'/'failed' from the last 48 h (dry run records 'dry_run').
    // Go-live audit 1 Dec: each stage runs in its own try/catch (a D1 outage must not stop the uptime check, M-sched),
    // uptime runs first, and each retry row is claimed with a compare-and-set on updated_at plus a lease of
    // RETRY_LEASE_MS, so two overlapping ticks (every-minute cron) never send the same application twice (M-overlap).
    // The retry query is bounded (48 h window, LIMIT 25) and served by applications_delivery (migration 0013, M-scan).
    async scheduled(event, rawEnv, ctx) {
      const env = guardReads(rawEnv);
      const now = clock();
      const out = {};
      const errors = [];
      const stage = async (name, fn) => {
        try {
          await fn();
        } catch (e) {
          errors.push(name);
          console.error('cron: stage failed', name, e && e.name ? e.name : 'Error');
        }
      };
      // Uptime (uptime.js): off (and absent from the result) unless UPTIME_ENABLED = "1".
      if (env.UPTIME_ENABLED === '1') await stage('uptime', async () => { out.uptime = await runUptime(env, { fetchImpl: deps.uptimeFetch || uptimeFetch(rawEnv, ctx), mailer, now }); });
      await stage('retries', async () => {
        const since = nowIso(new Date(now.getTime() - 48 * 3600 * 1000));
        const settled = nowIso(new Date(now.getTime() - 2 * 60 * 1000));
        const leased = nowIso(new Date(now.getTime() - RETRY_LEASE_MS));
        const { results } = await env.DB.prepare(
          `SELECT a.id, a.cv_key, a.updated_at, j.id AS job_id, j.title FROM applications a JOIN jobs j ON j.id = a.job_id
           WHERE a.delivery_status IN ('pending','failed') AND a.created_at >= ?1 AND a.created_at <= ?2
             AND a.source = 'apply' AND a.updated_at <= ?3
           ORDER BY a.created_at LIMIT 25`,
        )
          .bind(since, settled, leased)
          .all();
        let retried = 0;
        let failed = 0;
        const delivered = [];
        for (const r of results) {
          // Claim: only the tick whose compare-and-set lands sends; a concurrent tick sees changes 0 and skips.
          const claim = await env.DB.prepare(
            "UPDATE applications SET updated_at = ?2 WHERE id = ?1 AND delivery_status IN ('pending','failed') AND updated_at = ?3",
          )
            .bind(r.id, nowIso(now), r.updated_at)
            .run();
          if (!(claim && claim.meta && claim.meta.changes > 0)) continue;
          retried++;
          let cv = null;
          if (r.cv_key && env.CVS) {
            const obj = await env.CVS.get(r.cv_key);
            if (obj) cv = { ext: r.cv_key.split('.').pop(), bytes: new Uint8Array(await obj.arrayBuffer()) };
          }
          const status = await deliverApplication(env, mailer, r.id, { id: r.job_id, title: r.title }, cv, now);
          if (status === 'failed') failed++;
          delivered.push([r.id, status]);
        }
        // after every application: a slow confirmation never holds up the next application
        await Promise.all(delivered.map(([id, status]) => confirmApplication(env, mailer, id, status, now)));
        if (failed) console.error('cron: deliveries still failing', failed);
        out.retried = retried;
        out.failed = failed;
      });
      // Job alerts + newsletter (listmail/): one shared per-run cap; off (and absent from the result) unless flagged on.
      if (env.ALERTS_ENABLED === '1' || env.NEWSLETTER_ENABLED === '1') {
        await stage('listmail', async () => {
          const lctx = { env, db: env.DB, now, run: newRun(env), transport: deps.mailTransport };
          out.alerts = await runAlerts(lctx);
          out.newsletter = await runNewsletter(lctx);
          await writeMeasures(env, now);
        });
      }
      // Second scheduler (opscheck.js, audit H2): off (and absent from the result) unless OPS_CHECKS_ENABLED = "1".
      if (env.OPS_CHECKS_ENABLED === '1') await stage('opscheck', async () => { out.ops = await runOpsChecks(env, { mailer, now }); });
      if (errors.length) out.errors = errors;
      return out;
    },
  };
  return worker;
}

// The shared rate-limit counter class (wrangler.toml durable_objects binding RATE_COUNTER, QA 2026-11-22 Q-RL).
export { RateCounter } from './rate_counter.js';

const handler = createHandler();
export default { fetch: (req, env, ctx) => handler.fetch(req, env, ctx), scheduled: (ev, env, ctx) => handler.scheduled(ev, env, ctx) };
