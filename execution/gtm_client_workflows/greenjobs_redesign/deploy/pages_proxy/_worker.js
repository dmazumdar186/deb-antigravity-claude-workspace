// GreenJobs STAGING board proxy (GAP 1, USER_IMPACT_DIFF 2026-11-21 X2). Pages advanced mode on greenjobs-stg-{ie,uk}.
// release.py copies this file and a generated _routes.json into the upload; _routes.json includes exactly the paths
// [env.production] routes to the Worker (job lists, job pages, sectors, sitemap-jobs.xml, /api, /admin, /employer),
// so every other path is served by Pages as static files, with _headers and _redirects, exactly as in production.
// The request goes to the staging Worker through the GJ_WORKER service binding unchanged: method, body, headers and
// the board host stay as they are, so the Worker renders for the board host as it will on the production zone.
// The Worker adds the security headers itself (src/security_headers.js, QA 2026-11-22 Q-HDR); the proxy's own error
// answer carries the same set, so no response on the board host leaves without them.
// No binding = a loud 502, never a silent fall back to the static page (the smoke would then pass on Pages).
const PROXY_HEADERS = {
  'Content-Type': 'text/plain; charset=utf-8',
  'Cache-Control': 'no-store',
  'x-gj-render': 'proxy-unbound',
  'Strict-Transport-Security': 'max-age=31536000; includeSubDomains',
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'DENY',
  'Referrer-Policy': 'strict-origin-when-cross-origin',
  'Permissions-Policy': 'camera=(), microphone=(), geolocation=(), payment=()',
  'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
};

export default {
  async fetch(request, env) {
    if (!env || !env.GJ_WORKER || typeof env.GJ_WORKER.fetch !== 'function') {
      return new Response('board proxy: the GJ_WORKER service binding is missing on this Pages project\n', {
        status: 502,
        headers: PROXY_HEADERS,
      });
    }
    // The Worker's own subrequest for the static copy of a page (x-gj-fallback, index.js staticFallback /
    // stampedStatic): answer it from this project's static files, as the Pages origin does in production, instead of
    // handing it back to the Worker.
    if (request.headers.get('x-gj-fallback') && env.ASSETS && typeof env.ASSETS.fetch === 'function') {
      return env.ASSETS.fetch(request);
    }
    return env.GJ_WORKER.fetch(request);
  },
};
