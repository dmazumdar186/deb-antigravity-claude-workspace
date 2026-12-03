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
import { runOpsChecks } from './opscheck.js';
import { createRateLimiter } from './ratelimit.js';
import { withSecurityHeaders } from './security_headers.js';
import { closeJob, createJob, EMPLOYER_ID_RE, editJob, getAdminJob, listAdminJobs, parseJobId, searchEmployers } from './routes/admin.js';
import { listAttachments, mediaGet, removeAttachment, removeLogo, uploadAttachment, uploadLogo } from './routes/media.js';
import { reportHtml, reportJs, reportRoute } from './routes/report.js';
import { companiesHtml, companiesJs } from './routes/companies.js';
import { goRoute } from './clicks.js';
import { safeParam } from './validate.js';
import { apply, deliverApplication } from './routes/apply.js';
import { consoleAsset, consoleHtml } from './routes/console.js';
import { employerRoute } from './routes/employer.js';
import { importBatch } from './routes/import.js';
import { decideReview, listReview, REVIEW_DECIDE_PATH, reviewAsset, reviewHtml } from './routes/review.js';
import { boardJobsRoute, boardRoute, configRoute, statsRoute } from './routes/board.js';
import { exportJobs, getJob, listJobs } from './routes/public.js';
import { corsHeaders, preflight, siteForHost } from './site.js';
import { clientIp, err, intVar, json, nowIso, sha256Hex, todayUtc, UUID_RE } from './util.js';
import { boardOrigin, formResultResponse, isBoardHost, wantsHtml } from './formpage.js';
import { alertsRoute, runAlerts } from './listmail/alerts.js';
import { newRun } from './listmail/core.js';
import { listMeasures, writeMeasures } from './listmail/measures.js';
import { isMailEventsPath, mailEventsRoute } from './mail_events.js';
import { accountRoute, isAccountPath } from './accounts/routes.js';
import { REGISTRATION_DECIDE, REGISTRATIONS_PATH, staffDecideRegistration, staffListRegistrations } from './accounts/register.js';
import { COMPANIES_PATH, createCompany, ADD_COLLEAGUE_PATH, addColleague, accountsConsoleHtml, accountsConsoleJs, CV_MANIFEST_PATH, cvManifest, lookup as accountLookup, recover as accountRecover, SMOKE_LINK_PATH, smokeLink } from './accounts/admin.js';
import { newsletterAdmin, newsletterConsoleHtml, newsletterConsoleJs, newsletterRoute, runNewsletter } from './listmail/newsletter.js';

const JOB_PATH = /^\/api\/jobs\/([^/]+)$/;
const ADMIN_JOB_PATH = /^\/api\/admin\/jobs\/([^/]+)$/;
const ADMIN_CLOSE_PATH = /^\/api\/admin\/jobs\/([^/]+)\/close$/;
const NEWSLETTER_ADMIN = /^\/api\/admin\/newsletters(\/|$)/;
const OLD_JOB_PATH = /^\/jobs\/(\d{1,20})\/[^/]*\.asp$/i;
// Cron retry lease: a row a tick claimed is not picked again for 5 min (> 25 rows x 10 s send timeout).
const RETRY_LEASE_MS = 5 * 60 * 1000;
// B5.5 item A: /{site}/employers/* is Worker-routed too (company pages from D1); the static overview goes back to Pages.
const STATIC_UNDER_ROUTE = /^\/(ie|uk)\/(sectors|employers)\/(index\.html)?$/;
// B5.5 media writes (routes/media.js): raw bytes (application/octet-stream), not JSON
const ADMIN_LOGO_PATH = /^\/api\/admin\/employers\/([^/]+)\/logo$/;
const ADMIN_LOGO_REMOVE = /^\/api\/admin\/employers\/([^/]+)\/logo\/remove$/;
const ADMIN_ATT_PATH = /^\/api\/admin\/jobs\/([^/]+)\/attachments$/;
const ADMIN_ATT_REMOVE = /^\/api\/admin\/jobs\/([^/]+)\/attachments\/([^/]+)\/remove$/;
// Paths an Access SERVICE token may reach (release-pipeline smoke: create, read back, close one job). Everything
// else under /admin and /api/admin is staff only. The import path is handled before admin() (see route()).
const SERVICE_SCOPES = [
  ['POST', /^\/api\/admin\/jobs$/],
  ['GET', ADMIN_JOB_PATH],
  ['POST', ADMIN_CLOSE_PATH],
  // accounts (migration 0006): the staging smoke's sign-in hook (also gated by ACCOUNT_DEBUG_HOOK + dry-run pins) and
  // the reconciliation gate's CV-store manifest
  ['POST', new RegExp(`^${SMOKE_LINK_PATH}$`)],
  ['GET', new RegExp(`^${CV_MANIFEST_PATH}$`)],
];
export const serviceAllowed = (method, path) => SERVICE_SCOPES.some(([m, re]) => m === method && re.test(path));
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
 * Edge cache for public GET pages and /api/stats (Cache API; the responses carry s-maxage <= 300 s, so a
 * console write is public within 5 minutes). Requests with an Origin header are not cached (CORS varies).
 * Absent Cache API (tests, local) = no caching. `produce` may return null (not a board path).
 */
async function cached(request, ctx, produce) {
  const cache = typeof caches !== 'undefined' && caches && caches.default ? caches.default : null;
  if (!cache || request.method !== 'GET' || request.headers.get('Origin')) return produce();
  const hit = await cache.match(request);
  if (hit) return hit;
  const res = await produce();
  if (res && [200, 404, 410].includes(res.status) && ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(cache.put(request, res.clone()));
  return res;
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
  const mailer = createMailer({ transport: deps.mailTransport });
  const clock = deps.now || (() => new Date());
  const originFetch = deps.originFetch || ((req) => fetch(req));

  async function admin(request, env, site, path, now) {
    const allowed = await rate(env, {
      scope: 'admin', key: clientIp(request), limit: intVar(env, 'RATE_ADMIN_PER_MIN', 60), windowSec: 60, nowMs: now.getTime(),
    });
    if (!allowed) return err('rate_limited', 429, { 'Retry-After': '60' });
    const auth = await authenticateAccess(request, env, { getKey, nowMs: now.getTime() }, { allowService: serviceAllowed(request.method, path) });
    if (!auth.ok) return err(auth.code, auth.status);
    const method = request.method;
    const ctx = { env, site, now, request, actor: auth.email };

    if (method === 'GET') {
      if (path === '/admin') return new Response(null, { status: 301, headers: { Location: '/admin/' } });
      if (path === '/admin/') {
        // staff only (never the employer page, which is built from the same console): where self-registered companies wait
        const res = consoleHtml(site, auth.email);
        const html = (await res.text()).replace('</header>', '<p><a href="/admin/accounts#pending-companies">Pending companies (self-registered, awaiting approval)</a></p></header>');
        return new Response(html, { status: res.status, headers: res.headers });
      }
      if (path === '/admin/newsletter') return env.NEWSLETTER_ENABLED === '1' ? newsletterConsoleHtml(site, auth.email) : err('not_found', 404);
      if (path === '/admin/newsletter.js') return env.NEWSLETTER_ENABLED === '1' ? newsletterConsoleJs() : err('not_found', 404);
      if (path === '/api/admin/list-measures') return json({ measures: await listMeasures(env, now) });
      if (NEWSLETTER_ADMIN.test(path)) return newsletterAdmin(ctx, path);
      if (path === '/admin/review') return reviewHtml(site, auth.email);
      if (path === '/admin/review.js') return reviewAsset();
      if (path === '/api/admin/review') return listReview(ctx);
      if (path === '/admin/accounts') return accountsConsoleHtml(site, auth.email);
      if (path === '/admin/accounts.js') return accountsConsoleJs();
      if (path === '/api/admin/accounts') return accountLookup(ctx);
      if (path === REGISTRATIONS_PATH) return auth.kind === 'staff' ? staffListRegistrations(ctx) : err('forbidden', 403);
      if (path === CV_MANIFEST_PATH) return cvManifest(ctx);
      if (path === '/admin/entitlements') return toolsHtml(site, auth.email, true);
      if (path === '/admin/entitlements.js') return staffEntitlementsJs();
      if (path === '/api/admin/entitlements') return staffListEntitlements(ctx);
      // B5.5: client report, companies (create + logos), the employer picker, a job's documents: staff only
      const b55 = ['/admin/report', '/admin/companies', '/api/admin/report', '/api/admin/employers'].includes(path) || ADMIN_ATT_PATH.test(path);
      if (b55 && auth.kind !== 'staff') return err('forbidden', 403);
      if (path === '/admin/report') return reportHtml(site, auth.email);
      if (path === '/admin/report.js') return reportJs();
      if (path === '/admin/companies') return companiesHtml(site, auth.email);
      if (path === '/admin/companies.js') return companiesJs();
      if (path === '/api/admin/report') return reportRoute(ctx);
      if (path === '/api/admin/employers') return searchEmployers(ctx);
      const al = ADMIN_ATT_PATH.exec(path);
      if (al) {
        const pj = parseJobId(al[1], site);
        if (!pj.ok) return pj.res;
        return json({ attachments: await listAttachments(env, pj.id) });
      }
      if (path.startsWith('/admin/')) return consoleAsset(path.slice(7)) || err('not_found', 404);
      if (path === '/api/admin/jobs') return listAdminJobs(ctx);
      const m = ADMIN_JOB_PATH.exec(path);
      if (m) return getAdminJob(ctx, m[1]);
      return err('not_found', 404);
    }
    if (method !== 'POST' && method !== 'PUT') return err('method_not_allowed', 405);

    // CSRF: same-origin Origin header and a JSON body are both required on every write (B5.5: an upload is raw bytes,
    // application/octet-stream, which a cross-site form cannot send either).
    if (request.headers.get('Origin') !== new URL(request.url).origin) return err('csrf', 403);
    const upLogo = method === 'POST' ? ADMIN_LOGO_PATH.exec(path) : null;
    const upAtt = method === 'POST' ? ADMIN_ATT_PATH.exec(path) : null;
    if (!(upLogo || upAtt) && !(request.headers.get('Content-Type') || '').toLowerCase().startsWith('application/json')) return err('unsupported_media_type', 415);
    const idemKey = request.headers.get('Idempotency-Key') || '';
    if (!UUID_RE.test(idemKey)) return err('idempotency_key_required', 400);
    ctx.idemKey = idemKey.toLowerCase();
    const rmLogo = method === 'POST' ? ADMIN_LOGO_REMOVE.exec(path) : null;
    const rmAtt = method === 'POST' ? ADMIN_ATT_REMOVE.exec(path) : null;
    if (upLogo || upAtt || rmLogo || rmAtt || (method === 'POST' && path === COMPANIES_PATH)) {
      if (auth.kind !== 'staff') return err('forbidden', 403); // a person, never a service token
      if (path === COMPANIES_PATH) return createCompany(ctx, mailer);
      if (upLogo || rmLogo) {
        const pe = safeParam((upLogo || rmLogo)[1], EMPLOYER_ID_RE);
        if (!pe.ok || !pe.value.startsWith(`${site}:`)) return err('invalid_id', 400);
        return upLogo ? uploadLogo(ctx, pe.value) : removeLogo(ctx, pe.value);
      }
      const pj = parseJobId((upAtt || rmAtt)[1], site);
      if (!pj.ok) return pj.res;
      return upAtt ? uploadAttachment(ctx, pj.id) : removeAttachment(ctx, pj.id, decodeURIComponent(rmAtt[2]));
    }

    if (method === 'POST' && path === '/api/admin/jobs') return createJob(ctx);
    if (method === 'POST' && path === '/api/admin/accounts/recover') return accountRecover(ctx, mailer);
    if (method === 'POST' && path === ADD_COLLEAGUE_PATH) {
      if (auth.kind !== 'staff') return err('forbidden', 403); // a person adds logins, never a service token
      return addColleague(ctx, mailer);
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
    const close = ADMIN_CLOSE_PATH.exec(path);
    if (method === 'POST' && close) return closeJob(ctx, close[1]);
    const edit = ADMIN_JOB_PATH.exec(path);
    if (method === 'PUT' && edit) return editJob(ctx, edit[1]);
    return err('not_found', 404);
  }

  async function route(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname === '/api/health') return health(request, env, clock());
    const site = siteForHost(env, url.hostname);
    if (!site) return err('unknown_host', 404);
    const path = url.pathname;
    const now = clock();
    const method = request.method;
    const twin = twinRedirect(env, site, url, method);
    if (twin) return twin;

    // Feed import is server to server: an Access JWT (staff or an allow-listed service token) or bearer BUILD_TOKEN.
    if (path === '/api/admin/import') {
      if (request.headers.get('Cf-Access-Jwt-Assertion')) {
        const allowed = await rate(env, { scope: 'admin', key: clientIp(request), limit: intVar(env, 'RATE_ADMIN_PER_MIN', 60), windowSec: 60, nowMs: now.getTime() });
        if (!allowed) return err('rate_limited', 429, { 'Retry-After': '60' });
        const auth = await authenticateAccess(request, env, { getKey, nowMs: now.getTime() }, { allowService: true });
        if (!auth.ok) return err(auth.code, auth.status);
        return importBatch({ request, env, now, actor: auth.actor });
      }
      return importBatch({ request, env, now });
    }
    // Provider webhooks (bounces, complaints) are server to server and signed (mail_events.js): before CORS.
    if (isMailEventsPath(path)) return mailEventsRoute({ request, env, path, now });
    // B5.5: public media (logos, live jobs' documents) and the counted /go/ redirects (apply links, adverts)
    if (path.startsWith('/api/media/')) return mediaGet(request, env, now);
    if (path.startsWith('/go/')) {
      const g = await goRoute(request, env, site, now, ctx);
      if (g) return g;
    }
    if (path === '/employer' || path.startsWith('/employer/') || path.startsWith('/api/employer/')) {
      return employerRoute({ request, env, site, path, now, getKey, rate });
    }
    if (path === '/admin' || path.startsWith('/admin/') || path.startsWith('/api/admin/')) {
      return admin(request, env, site, path, now);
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
    if (isAccountPath(path)) return accountRoute({ request, env, site, url, now, rate, mailer });
    if (method === 'GET' && path === '/api/export/jobs') return exportJobs(request, env, now);
    if (!path.startsWith('/api/')) {
      // The /jobs* route shadows the Pages _redirects rules for old job URLs (/jobs/<n>/<title>.asp), found by the
      // staging board proxy (GAP 1): answer them as build_site.py's rules do: the job page while the job is live,
      // else the edition's job list.
      const old = OLD_JOB_PATH.exec(path);
      if (old && (method === 'GET' || method === 'HEAD')) {
        const live = (await getJob(env, site, `${site}:strat:${old[1]}`, now, null)).status === 200;
        return new Response(null, { status: 301, headers: { Location: `/${site}/jobs/${live ? `${old[1]}/` : ''}`, 'Cache-Control': 'public, max-age=300' } });
      }
      const page = await cached(request, ctx, async () => markWorkerRender(await boardRoute(request, env, site, now)));
      if (page) return page;
      // The /{site}/sectors/* route also covers the static sectors overview: hand it back to the origin (Pages).
      if (STATIC_UNDER_ROUTE.test(path)) return originFetch(request);
    }

    const cors = corsHeaders(request, env);
    if (cors === null) return err('origin_not_allowed', 403);
    if (method === 'GET' && path === '/api/stats') return cached(request, ctx, () => statsRoute(env, site, now, url, cors));
    if (method === 'GET' && path === '/api/config') return configRoute(env, readSite(url, site), cors);
    if (method === 'GET' && path === '/api/jobs' && url.searchParams.get('view') === 'board') {
      return cached(request, ctx, () => boardJobsRoute(env, readSite(url, site), now, url, cors));
    }
    if (method === 'GET' && path === '/api/jobs') return listJobs(env, site, now, cors, url);
    const m = JOB_PATH.exec(path);
    if (method === 'GET' && m) return getJob(env, site, m[1], now, cors);
    // Cross-origin from an ALLOWED_ORIGINS board (staging: one Pages project carries both editions), ?site= names
    // the edition of the job, exactly as for the sign-ups; same-origin, the Host decides.
    // A browser form posted without JS (Accept: text/html) gets the site's HTML result page, never raw JSON (eye r3 R3-2).
    const page = (kind, res) => (method === 'POST' && wantsHtml(request)
      ? formResultResponse({ env, site: signupSite(url, site, cors), url, today: todayUtc(now), kind, res }) : res);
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

  return {
    async fetch(request, env, ctx) {
      try {
        return await withSecurityHeaders(await route(request, env, ctx));
      } catch (e) {
        console.error('worker: unhandled', e && e.name ? e.name : 'Error');
        return withSecurityHeaders(err('internal', 500));
      }
    },

    // Cron: retry deliveries still 'pending'/'failed' from the last 48 h (dry run records 'dry_run').
    // Go-live audit 1 Dec: each stage runs in its own try/catch (a D1 outage must not stop the uptime check, M-sched),
    // uptime runs first, and each retry row is claimed with a compare-and-set on updated_at plus a lease of
    // RETRY_LEASE_MS, so two overlapping ticks (every-minute cron) never send the same application twice (M-overlap).
    // The retry query is bounded (48 h window, LIMIT 25) and served by applications_delivery (migration 0013, M-scan).
    async scheduled(event, env) {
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
      if (env.UPTIME_ENABLED === '1') await stage('uptime', async () => { out.uptime = await runUptime(env, { fetchImpl: deps.uptimeFetch, mailer, now }); });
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
        }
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
}

// The shared rate-limit counter class (wrangler.toml durable_objects binding RATE_COUNTER, QA 2026-11-22 Q-RL).
export { RateCounter } from './rate_counter.js';

const handler = createHandler();
export default { fetch: (req, env, ctx) => handler.fetch(req, env, ctx), scheduled: (ev, env, ctx) => handler.scheduled(ev, env, ctx) };
