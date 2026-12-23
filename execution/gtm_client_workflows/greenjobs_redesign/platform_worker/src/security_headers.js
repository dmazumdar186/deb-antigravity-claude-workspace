// Security headers on EVERY Worker response (QA 2026-11-22 Q-HDR / SEC-HDR-1, SEC-HDR-2; P25).
// Applied once, in the fetch() wrapper (src/index.js), so no route can forget them. A header a route already set is
// kept (the staff consoles carry the stricter CONSOLE_CSP, list-mail pages their own); only missing ones are added.
//
// HTML gets the board CSP, the same policy build_site.pages_headers() writes into the Pages _headers file:
//   * script-src 'self' + the sha256 of every inline executable <script> in THIS response (the theme bootstrap in
//     the page shell; JSON-LD / application/json blocks are data, not code) + the GA4 loader host;
//   * connect-src / img-src: 'self' + Google's documented GA4 collection hosts (analytics.json csp_hosts), nothing wider;
//   * img-src 'self' data: covers the self-hosted banners (/assets/banners/) and employer logos (/assets/logos/);
//   * style-src 'unsafe-inline' (inline style attributes on sector chips / logos), frame-ancestors 'none'.
// GA4 only loads after consent and only on the production hosts (render/pages.js analyticsCtx), but the policy
// allows it everywhere so a consented production page never breaks.
// Every other response (JSON, XML, redirects, CVs) gets a lock-down CSP: default-src 'none'; frame-ancestors 'none'.

import { TEMPLATES } from './site_assets.gen.js';

export const GA4_CSP = {
  'script-src': ['https://www.googletagmanager.com'],
  'connect-src': ['https://www.google-analytics.com', 'https://region1.google-analytics.com', 'https://analytics.google.com', 'https://www.googletagmanager.com'],
  'img-src': ['https://www.google-analytics.com', 'https://www.googletagmanager.com'],
};

export const BASE_HEADERS = {
  'Strict-Transport-Security': 'max-age=31536000; includeSubDomains',
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'DENY',
  'Referrer-Policy': 'strict-origin-when-cross-origin',
  'Permissions-Policy': 'camera=(), microphone=(), geolocation=(), payment=()',
};

export const NON_HTML_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'";

const SCRIPT_RE = /<script\b([^>]*)>([\s\S]*?)<\/script>/gi;

async function sha256B64(text) {
  const d = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)));
  let bin = '';
  for (const b of d) bin += String.fromCharCode(b);
  return btoa(bin);
}

const executable = (attrs) => !/\bsrc\s*=/i.test(attrs) && !/type\s*=\s*["']?application\/(ld\+)?json/i.test(attrs);

// B3 R2-01: only the page TEMPLATES' own inline scripts (the theme bootstrap in _shell) are ever hashed into the CSP.
// A script that reached the response any other way (user content past the sanitiser) is not allowed to run.
let templateBodies = null;
function templateScriptBodies() {
  if (!templateBodies) {
    templateBodies = new Set();
    const walk = (v) => {
      if (typeof v === 'string') {
        for (const m of v.matchAll(SCRIPT_RE)) if (executable(m[1])) templateBodies.add(m[2]);
      } else if (v && typeof v === 'object') Object.values(v).forEach(walk);
    };
    walk(TEMPLATES);
  }
  return templateBodies;
}

/** CSP 'sha256-...' sources for the inline executable <script>s in `html` that are template scripts
 * (build_site.inline_script_hashes in JS). */
export async function inlineScriptHashes(html) {
  const allowed = templateScriptBodies();
  const out = new Set();
  for (const m of String(html).matchAll(SCRIPT_RE)) {
    if (!executable(m[1]) || !allowed.has(m[2])) continue;
    out.add(`'sha256-${await sha256B64(m[2])}'`);
  }
  return [...out].sort();
}

// Cloudflare Web Analytics: the zone injects <script src="https://static.cloudflareinsights.com/beacon.min.js/...">,
// which reports to the page's own origin (/cdn-cgi/rum). Only this exact origin, only in script-src-elem.
export const CF_INSIGHTS_ORIGIN = 'https://static.cloudflareinsights.com';

export async function htmlCsp(html) {
  const ga = (d) => GA4_CSP[d].map((h) => ` ${h}`).join('');
  const hashes = await inlineScriptHashes(html);
  const inline = hashes.length ? ` ${hashes.join(' ')}` : '';
  return [
    "default-src 'self'",
    `script-src 'self'${ga('script-src')}${inline}`,
    // script-src's own sources plus the beacon origin: script-src (the fallback for everything else) is unchanged
    `script-src-elem 'self'${ga('script-src')} ${CF_INSIGHTS_ORIGIN}${inline}`,
    "style-src 'self' 'unsafe-inline'",
    `img-src 'self' data:${ga('img-src')}`,
    "font-src 'self'", "media-src 'self'",
    `connect-src 'self'${ga('connect-src')}`,
    "manifest-src 'self'", "form-action 'self'", "frame-ancestors 'none'", "base-uri 'self'", "object-src 'none'",
    'upgrade-insecure-requests',
  ].join('; ');
}

/** The response with every missing security header added. HTML bodies are read once to hash inline scripts. */
export async function withSecurityHeaders(res) {
  if (!res || res.status === 101 || res.webSocket) return res;
  const out = new Response(res.body, res);
  const h = out.headers;
  // 13 Dec 2026: a 304 (the edge cache answering a browser refresh's If-Modified-Since) has no body and no
  // Content-Type. The browser merges a 304's headers into the stored page, so stamping NON_HTML_CSP on it put
  // default-src 'none' on the cached page and every refresh of a Worker page loaded with no CSS, JS or images (a
  // stamped Referrer-Policy would likewise overwrite a route's no-referrer). A 304 passes through untouched.
  if (res.status === 304) return res;
  for (const [k, v] of Object.entries(BASE_HEADERS)) if (!h.has(k)) h.set(k, v);
  if (!h.has('Content-Security-Policy')) {
    const isHtml = (h.get('Content-Type') || '').toLowerCase().startsWith('text/html');
    if (isHtml && out.body) {
      const text = await out.text();
      const csp = await htmlCsp(text);
      const html = new Response(text, out);
      html.headers.set('Content-Security-Policy', csp);
      return html;
    }
    h.set('Content-Security-Policy', isHtml ? await htmlCsp('') : NON_HTML_CSP);
  }
  return out;
}
