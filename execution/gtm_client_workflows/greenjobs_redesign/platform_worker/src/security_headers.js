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

/** CSP 'sha256-...' sources for every inline executable <script> in `html` (build_site.inline_script_hashes in JS). */
export async function inlineScriptHashes(html) {
  const out = new Set();
  for (const m of String(html).matchAll(SCRIPT_RE)) {
    const attrs = m[1];
    if (/\bsrc\s*=/i.test(attrs) || /type\s*=\s*["']?application\/(ld\+)?json/i.test(attrs)) continue;
    out.add(`'sha256-${await sha256B64(m[2])}'`);
  }
  return [...out].sort();
}

export async function htmlCsp(html) {
  const ga = (d) => GA4_CSP[d].map((h) => ` ${h}`).join('');
  const hashes = await inlineScriptHashes(html);
  return [
    "default-src 'self'",
    `script-src 'self'${ga('script-src')}${hashes.length ? ` ${hashes.join(' ')}` : ''}`,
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
