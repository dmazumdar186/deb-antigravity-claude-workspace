// Staff sign-in fallback (P0, 4 Dec 2026): "GreenJobs email code", a minimal OpenID Connect identity provider that
// Cloudflare Access lists as a SECOND login method next to its One-time PIN on the staff console app. Access stays the
// gate in front of /admin and /api/admin; this Worker only proves "the person holds this staff mailbox" by mailing a
// 6-digit code through our own transactional stream (Resend, MAIL_FROM on send.*), which delivers when Cloudflare's
// noreply@notify.cloudflare.com codes do not. Runbook: deliverables/greenjobs_migration_2026-11-06/qa/STAFF_SIGNIN_FALLBACK.md
//
// Flow (authorization code, client = Cloudflare Access):
//   GET  {issuer}/authorize      validate client_id + exact redirect_uri + state (+ nonce, PKCE S256) -> email form
//   POST {issuer}/authorize      email on STAFF_EMAILS -> 6-digit code mailed; any other address gets the SAME page and
//                                a decoy flow, nothing is sent and nothing about the address is stored
//   POST {issuer}/verify         code (single use, 10 min, 5 tries per flow) -> 200 page, meta refresh to redirect_uri?code=&state=
//   POST {issuer}/token          client secret + one-time auth code (2 min) -> id_token (RS256, email claim)
//   GET  {issuer}/.well-known/openid-configuration, {issuer}/jwks
// Off unless STAFF_IDP_ENABLED = "1" (404 otherwise). The issuer is the fixed STAFF_IDP_ISSUER, so a request on any
// other host or path prefix is 404. Codes, flow ids and auth codes are stored only as hashes (migration 0015).
// Mail switch is separate from DRY_RUN (staging pins DRY_RUN = "1" + MAIL_PROVIDER = "none" for member mail): a code
// leaves only when STAFF_IDP_MAIL_PROVIDER = "resend", a sender and the transactional key are set, and the address is
// on STAFF_EMAILS, so this path can only ever mail the staff list. Daily cap STAFF_IDP_MAIL_DAILY_CAP; every send
// reserves its audit_log 'mail.send' row (cost ledger) before the send, so the cap holds under concurrency; every
// failure writes an 'idp.mail_failed' row (fail loud) and releases the reservation.

import { headerSafe, resendTransport, streamKey } from './mail.js';
import { clientIp, csvList, intVar, nowIso, safeEqual, sha256Hex } from './util.js';
import { escapeHtml, isValidEmail } from './validate.js';

export const CODE_TTL_MS = 10 * 60 * 1000;
export const AUTH_CODE_TTL_MS = 2 * 60 * 1000;
export const ID_TOKEN_TTL_S = 300;
export const MAX_CODE_ATTEMPTS = 5;
const STATE_RE = /^[\x21-\x7E]{1,4096}$/; // printable ASCII, no spaces; Cloudflare Access sends ~1.4k chars (4 Dec P0)
const NONCE_RE = /^[\x21-\x7E]{1,512}$/;
const PKCE_RE = /^[A-Za-z0-9_-]{43,128}$/;
const FLOW_RE = /^[A-Za-z0-9_-]{43}$/;
const CODE_RE = /^[0-9]{6}$/;

const enc = new TextEncoder();

function b64url(bytes) {
  let bin = '';
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
const b64urlJson = (o) => b64url(enc.encode(JSON.stringify(o)));

function randomToken(n = 32) {
  return b64url(crypto.getRandomValues(new Uint8Array(n)));
}

/** Uniform 6-digit code (rejection sampling, no modulo bias). */
export function randomCode() {
  const buf = new Uint32Array(1);
  for (;;) {
    crypto.getRandomValues(buf);
    if (buf[0] < 4294000000) return String(buf[0] % 1000000).padStart(6, '0');
  }
}

async function hmacHex(secret, msg) {
  const key = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const sig = new Uint8Array(await crypto.subtle.sign('HMAC', key, enc.encode(msg)));
  return [...sig].map((b) => b.toString(16).padStart(2, '0')).join('');
}

/** Config, or null when the IdP is off or incomplete (fail closed: 404). */
export function idpConfig(env) {
  if (env.STAFF_IDP_ENABLED !== '1') return null;
  let issuer;
  try {
    issuer = new URL(String(env.STAFF_IDP_ISSUER || ''));
  } catch {
    return null;
  }
  if (issuer.protocol !== 'https:' || issuer.search || issuer.hash) return null;
  const clientId = String(env.STAFF_IDP_CLIENT_ID || '').trim();
  const clientSecret = String(env.STAFF_IDP_CLIENT_SECRET || '');
  const hmacKey = String(env.STAFF_IDP_HMAC_KEY || '');
  const redirectUris = csvList(env.STAFF_IDP_REDIRECT_URIS).filter((u) => /^https:\/\/[^\s]+$/.test(u));
  if (!clientId || clientSecret.length < 32 || hmacKey.length < 32 || !redirectUris.length) return null;
  // A malformed signing key disables the IdP (404), never a 500 mid-sign-in.
  let jwk;
  try {
    jwk = JSON.parse(String(env.STAFF_IDP_SIGNING_KEY || ''));
  } catch {
    return null;
  }
  if (!jwk || jwk.kty !== 'RSA' || typeof jwk.n !== 'string' || typeof jwk.e !== 'string' || typeof jwk.d !== 'string') return null;
  return {
    issuer: issuer.origin + issuer.pathname.replace(/\/+$/, ''),
    host: issuer.host,
    prefix: issuer.pathname.replace(/\/+$/, ''),
    clientId,
    clientSecret,
    hmacKey,
    redirectUris,
    staff: csvList(env.STAFF_EMAILS).map((e) => e.toLowerCase()),
  };
}

/** True when the request is for the IdP (the caller routes it here before CORS / host redirects). */
export function isStaffIdpPath(env, url) {
  const c = idpConfig(env);
  if (!c) return false;
  return url.host === c.host && (url.pathname === c.prefix || url.pathname.startsWith(c.prefix + '/'));
}

let keyCache = null;
async function signingKey(env) {
  const raw = String(env.STAFF_IDP_SIGNING_KEY || '');
  if (keyCache && keyCache.raw === raw) return keyCache;
  const jwk = JSON.parse(raw);
  if (jwk.kty !== 'RSA' || !jwk.d || !jwk.n || !jwk.e) throw new Error('signing_key');
  const priv = await crypto.subtle.importKey('jwk', { ...jwk, alg: 'RS256', ext: true, key_ops: ['sign'] }, { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' }, false, ['sign']);
  const kid = (await sha256Hex(`${jwk.n}.${jwk.e}`)).slice(0, 16);
  keyCache = { raw, priv, kid, pub: { kty: 'RSA', n: jwk.n, e: jwk.e, alg: 'RS256', use: 'sig', kid } };
  return keyCache;
}

export async function signIdToken(env, claims) {
  const k = await signingKey(env);
  const head = b64urlJson({ alg: 'RS256', typ: 'JWT', kid: k.kid });
  const body = b64urlJson(claims);
  const sig = new Uint8Array(await crypto.subtle.sign('RSASSA-PKCS1-v1_5', k.priv, enc.encode(`${head}.${body}`)));
  return `${head}.${body}.${b64url(sig)}`;
}

// ---------- responses ----------

function cspFor(c) {
  const origins = [...new Set(c.redirectUris.map((u) => new URL(u).origin))].join(' ');
  return `default-src 'none'; style-src 'unsafe-inline'; form-action 'self' ${origins}; frame-ancestors 'none'; base-uri 'none'`;
}

function html(c, status, title, body) {
  const doc = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>${escapeHtml(title)}</title>
<style>body{font:16px/1.5 system-ui,sans-serif;max-width:26rem;margin:3rem auto;padding:0 1rem;color:#1d2b22}h1{font-size:1.35rem}
label{display:block;font-weight:600;margin:.8rem 0 .3rem}input{width:100%;box-sizing:border-box;font-size:1.1rem;padding:.6rem;border:1px solid #6b7c70;border-radius:6px}
button{margin-top:1rem;font-size:1rem;padding:.65rem 1.2rem;border:0;border-radius:6px;background:#1f6f43;color:#fff;cursor:pointer}p.note{color:#4a5a50;font-size:.9rem}</style>
</head><body><h1>${escapeHtml(title)}</h1>${body}</body></html>`;
  return new Response(doc, {
    status,
    headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store', 'Content-Security-Policy': cspFor(c), 'Referrer-Policy': 'no-referrer' },
  });
}

function jsonRes(body, status = 200, extra = {}) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store', Pragma: 'no-cache', ...extra } });
}
const oauthErr = (error, status = 400, extra = {}) => jsonRes({ error }, status, extra);

const hidden = (name, v) => (v ? `<input type="hidden" name="${name}" value="${escapeHtml(v)}">` : '');

function emailForm(c, p, note = '') {
  return html(c, 200, 'GreenJobs staff sign-in', `<p>Enter your GreenJobs staff email address. We will email you a 6-digit sign-in code.</p>${note}
<form method="post" action="${escapeHtml(c.prefix)}/authorize">${hidden('client_id', p.client_id)}${hidden('redirect_uri', p.redirect_uri)}${hidden('response_type', 'code')}${hidden('scope', p.scope)}${hidden('state', p.state)}${hidden('nonce', p.nonce)}${hidden('code_challenge', p.code_challenge)}${hidden('code_challenge_method', p.code_challenge ? 'S256' : '')}
<label for="email">Email address</label><input id="email" name="email" type="email" autocomplete="email" required maxlength="254">
<button type="submit">Email me a code</button></form>`);
}

function codeForm(c, flow, note = '') {
  return html(c, 200, 'Check your email', `<p>If this address is on the GreenJobs staff list, a 6-digit code is on its way from GreenJobs. It works once, for 10 minutes.</p>${note}
<form method="post" action="${escapeHtml(c.prefix)}/verify">${hidden('flow', flow)}
<label for="code">6-digit code</label><input id="code" name="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required>
<button type="submit">Sign in</button></form>
<p class="note">No email after 5 minutes? Check spam, then start again from the staff console link.</p>`);
}

function failPage(c, status, msg) {
  return html(c, status, 'Sign-in did not work', `<p>${escapeHtml(msg)}</p><p>Start again from the staff console link.</p>`);
}

// ---------- request parsing ----------

/** Authorization request params, validated; {ok:false, fatal:true} means never redirect (unknown client / redirect_uri). */
export function checkAuthParams(c, p) {
  if (p.client_id !== c.clientId) return { ok: false, fatal: true, why: 'client_id' };
  if (!c.redirectUris.includes(p.redirect_uri)) return { ok: false, fatal: true, why: 'redirect_uri' };
  if (p.response_type !== 'code') return { ok: false, why: 'unsupported_response_type' };
  if (!String(p.scope || '').split(/\s+/).includes('openid')) return { ok: false, why: 'invalid_scope' };
  if (!STATE_RE.test(p.state || '')) return { ok: false, why: 'invalid_request' };
  if (p.nonce && !NONCE_RE.test(p.nonce)) return { ok: false, why: 'invalid_request' };
  if (p.code_challenge || p.code_challenge_method) {
    if (p.code_challenge_method !== 'S256' || !PKCE_RE.test(p.code_challenge || '')) return { ok: false, why: 'invalid_request' };
  }
  return { ok: true };
}

const FIELDS = ['client_id', 'redirect_uri', 'response_type', 'scope', 'state', 'nonce', 'code_challenge', 'code_challenge_method'];
function pick(get) {
  const p = {};
  for (const f of FIELDS) {
    const v = get(f);
    p[f] = typeof v === 'string' && v.length <= 2048 ? v : '';
  }
  return p;
}

async function readForm(request) {
  const ct = (request.headers.get('Content-Type') || '').toLowerCase();
  if (!ct.startsWith('application/x-www-form-urlencoded')) return null;
  const text = await request.text();
  if (text.length > 8192) return null;
  return new URLSearchParams(text);
}

// ---------- mail ----------

export function idpMailLive(env) {
  return env.STAFF_IDP_MAIL_PROVIDER === 'resend' && !!String(env.STAFF_IDP_MAIL_FROM || env.MAIL_FROM || '').trim() && !!streamKey(env);
}

const SQL_AUDIT = 'INSERT OR IGNORE INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)';

const idpAudit = (db, now, flowHash, action, detail) =>
  db.prepare(SQL_AUDIT).bind(nowIso(now), 'system', action, 'staff_idp', flowHash.slice(0, 32), `idp:${flowHash}`, JSON.stringify(detail)).run();

/** Reserve one send under STAFF_IDP_MAIL_DAILY_CAP in the request path: one conditional INSERT of the ledger row, so
 *  concurrent starts can never exceed the cap. Returns true when this flow holds a reservation. */
async function reserveSend(env, now, flowHash) {
  const day = `${nowIso(now).slice(0, 10)}T00:00:00.000Z`;
  const r = await env.DB.prepare(
    `INSERT OR IGNORE INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json)
     SELECT ?1, 'system', 'mail.send', 'staff_idp', ?2, ?3, ?4
     WHERE (SELECT COUNT(*) FROM audit_log WHERE action = 'mail.send' AND entity = 'staff_idp' AND at >= ?5) < ?6`,
  )
    .bind(nowIso(now), flowHash.slice(0, 32), `idp:${flowHash}`, JSON.stringify({ provider: 'resend', units: 1 }), day, intVar(env, 'STAFF_IDP_MAIL_DAILY_CAP', 50))
    .run();
  return !!(r && r.meta && r.meta.changes > 0);
}

/** Send a code whose ledger row reserveSend() already wrote; a failed send releases the reservation. Never throws. */
async function sendCode(env, deps, now, email, code, flowHash) {
  const db = env.DB;
  const audit = (action, detail) => idpAudit(db, now, flowHash, action, detail);
  const release = () => db.prepare("DELETE FROM audit_log WHERE action = 'mail.send' AND entity = 'staff_idp' AND request_id = ?1").bind(`idp:${flowHash}`).run();
  try {
    const payload = {
      from: headerSafe(env.STAFF_IDP_MAIL_FROM || env.MAIL_FROM),
      to: [headerSafe(email, 254)],
      subject: `${code} is your GreenJobs staff sign-in code`,
      text: [
        `Your GreenJobs staff sign-in code is ${code}`,
        '',
        'It works once and expires in 10 minutes. Type it on the sign-in page you just opened.',
        'If you did not ask for this, ignore this email: nobody can sign in without the code.',
      ].join('\n'),
    };
    const transport = deps.mailTransport || resendTransport();
    const r = await transport(payload, env, `staff-idp-${flowHash.slice(0, 40)}`);
    if (r && r.ok) return 'sent';
    await release();
    await audit('idp.mail_failed', { reason: 'provider', status: r ? r.status : 0 });
    console.error('staff_idp: provider refused', r ? r.status : 0);
    return 'failed';
  } catch (e) {
    try {
      await release();
      await audit('idp.mail_failed', { reason: e && e.name === 'TimeoutError' ? 'timeout' : 'transport' });
    } catch {
      /* the console line below still records it */
    }
    console.error('staff_idp: send failed', e && e.name ? e.name : 'Error');
    return 'failed';
  }
}

// ---------- handlers ----------

async function startFlow(c, env, deps, request, now, ctx) {
  const form = await readForm(request);
  if (!form) return failPage(c, 400, 'That request was not understood.');
  const p = pick((k) => form.get(k));
  const chk = checkAuthParams(c, p);
  if (!chk.ok) return failPage(c, 400, 'That sign-in link is not valid.');
  const ipKey = (await sha256Hex(`ip:${clientIp(request)}`)).slice(0, 32);
  if (!(await deps.rate(env, { scope: 'idp-start-ip', key: ipKey, limit: intVar(env, 'STAFF_IDP_START_PER_IP_10MIN', 10), windowSec: 600, nowMs: now.getTime() }))) {
    return failPage(c, 429, 'Too many sign-in attempts from this network. Wait 10 minutes and try again.');
  }
  const raw = form.get('email');
  const email = typeof raw === 'string' && isValidEmail(raw) ? raw.trim().toLowerCase() : '';
  if (!email) return emailForm(c, p, '<p class="note">Enter a valid email address.</p>');
  const emailKey = (await sha256Hex(`email:${email}`)).slice(0, 32);
  const underEmailLimit = await deps.rate(env, { scope: 'idp-start-email', key: emailKey, limit: intVar(env, 'STAFF_IDP_START_PER_EMAIL_10MIN', 3), windowSec: 600, nowMs: now.getTime() });
  const listed = c.staff.includes(email);

  const flow = randomToken(32);
  const flowHash = await sha256Hex(`flow:${flow}`);
  const expires = nowIso(new Date(now.getTime() + CODE_TTL_MS));
  const db = env.DB;
  // Housekeeping: rows a day past expiry go (bounded).
  await db.prepare('DELETE FROM staff_idp_flows WHERE id_hash IN (SELECT id_hash FROM staff_idp_flows WHERE expires_at < ?1 LIMIT 200)').bind(nowIso(new Date(now.getTime() - 86400000))).run();
  if (listed && underEmailLimit) {
    const code = randomCode();
    const codeHash = await hmacHex(c.hmacKey, `${flowHash}:${code}`);
    await db
      .prepare(
        `INSERT INTO staff_idp_flows (id_hash, email, code_hash, client_id, redirect_uri, state, nonce, code_challenge, created_at, expires_at)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10)`,
      )
      .bind(flowHash, email, codeHash, p.client_id, p.redirect_uri, p.state, p.nonce || null, p.code_challenge || null, nowIso(now), expires)
      .run();
    if (!idpMailLive(env)) {
      await idpAudit(db, now, flowHash, 'idp.mail_dry_run', { reason: 'mail_off' });
    } else if (!(await reserveSend(env, now, flowHash))) {
      await idpAudit(db, now, flowHash, 'idp.mail_failed', { reason: 'daily_cap' });
      console.error('staff_idp: daily cap reached');
    } else {
      // The send runs after the response where the runtime allows, so a listed and an unlisted address answer alike.
      const job = sendCode(env, deps, now, email, code, flowHash);
      if (ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(job);
      else await job;
    }
  } else {
    // Decoy: same page, a flow id that can never verify; the typed address is not stored.
    await db
      .prepare(
        `INSERT INTO staff_idp_flows (id_hash, email, code_hash, client_id, redirect_uri, state, nonce, code_challenge, created_at, expires_at)
         VALUES (?1, NULL, NULL, ?2, ?3, ?4, ?5, ?6, ?7, ?8)`,
      )
      .bind(flowHash, p.client_id, p.redirect_uri, p.state, p.nonce || null, p.code_challenge || null, nowIso(now), expires)
      .run();
  }
  return codeForm(c, flow);
}

async function verify(c, env, deps, request, now) {
  const form = await readForm(request);
  if (!form) return failPage(c, 400, 'That request was not understood.');
  const ipKey = (await sha256Hex(`ip:${clientIp(request)}`)).slice(0, 32);
  if (!(await deps.rate(env, { scope: 'idp-verify-ip', key: ipKey, limit: intVar(env, 'STAFF_IDP_VERIFY_PER_IP_10MIN', 30), windowSec: 600, nowMs: now.getTime() }))) {
    return failPage(c, 429, 'Too many attempts from this network. Wait 10 minutes and try again.');
  }
  const flow = form.get('flow') || '';
  const code = (form.get('code') || '').trim();
  if (!FLOW_RE.test(flow)) return failPage(c, 400, 'This sign-in has expired.');
  const flowHash = await sha256Hex(`flow:${flow}`);
  const db = env.DB;
  const row = await db.prepare('SELECT * FROM staff_idp_flows WHERE id_hash = ?1').bind(flowHash).first();
  if (!row || row.status !== 'pending' || row.expires_at <= nowIso(now) || row.attempts >= MAX_CODE_ATTEMPTS) {
    return failPage(c, 400, 'This code has expired or was already used.');
  }
  // Count the attempt first (compare-and-set), so parallel guesses cannot exceed MAX_CODE_ATTEMPTS.
  const bump = await db
    .prepare("UPDATE staff_idp_flows SET attempts = attempts + 1 WHERE id_hash = ?1 AND status = 'pending' AND attempts = ?2 AND attempts < ?3")
    .bind(flowHash, row.attempts, MAX_CODE_ATTEMPTS)
    .run();
  if (!(bump && bump.meta && bump.meta.changes > 0)) return failPage(c, 409, 'This code has expired or was already used.');
  const good = !!row.code_hash && CODE_RE.test(code) && (await safeEqual(await hmacHex(c.hmacKey, `${flowHash}:${code}`), row.code_hash));
  if (!good) {
    const left = MAX_CODE_ATTEMPTS - row.attempts - 1;
    if (left <= 0) {
      await db.prepare("UPDATE staff_idp_flows SET status = 'burned' WHERE id_hash = ?1").bind(flowHash).run();
      return failPage(c, 400, 'Too many wrong codes. This code no longer works.');
    }
    return codeForm(c, flow, `<p class="note">That code is not right. ${left} ${left === 1 ? 'try' : 'tries'} left.</p>`);
  }
  const authCode = randomToken(32);
  const authHash = await sha256Hex(`auth:${authCode}`);
  const claim = await db
    .prepare("UPDATE staff_idp_flows SET status = 'verified', auth_code_hash = ?2, auth_expires_at = ?3 WHERE id_hash = ?1 AND status = 'pending'")
    .bind(flowHash, authHash, nowIso(new Date(now.getTime() + AUTH_CODE_TTL_MS)))
    .run();
  if (!(claim && claim.meta && claim.meta.changes > 0)) return failPage(c, 409, 'This code has expired or was already used.');
  // redirect_uri was matched exactly against STAFF_IDP_REDIRECT_URIS when the flow started.
  const to = new URL(row.redirect_uri);
  to.searchParams.set('code', authCode);
  to.searchParams.set('state', row.state);
  // Not a 302 (staging proof 4 Dec): the code form's CSP form-action covers every redirect the POST starts, and
  // Access's callback then redirects on to the app's own host (not in form-action), so Chrome aborted the sign-in at
  // the last hop (ERR_ABORTED) after Access had already redeemed the code. A page that moves on by meta refresh (plus
  // a link) is a fresh navigation, outside form-action.
  const href = escapeHtml(to.toString());
  const doc = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="robots" content="noindex">
<meta http-equiv="refresh" content="0;url=${href}"><title>Signing you in</title></head>
<body style="font:16px/1.5 system-ui,sans-serif;max-width:26rem;margin:3rem auto;padding:0 1rem"><h1>Signing you in</h1>
<p><a href="${href}" data-continue>Continue to the staff console</a></p></body></html>`;
  return new Response(doc, { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store',
    'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'", 'Referrer-Policy': 'no-referrer' } });
}

function clientCreds(request, form) {
  const h = request.headers.get('Authorization') || '';
  if (/^Basic\s+/i.test(h)) {
    try {
      const dec = atob(h.replace(/^Basic\s+/i, '').trim());
      const i = dec.indexOf(':');
      if (i < 0) return null;
      return { id: decodeURIComponent(dec.slice(0, i)), secret: decodeURIComponent(dec.slice(i + 1)) };
    } catch {
      return null;
    }
  }
  const id = form.get('client_id');
  const secret = form.get('client_secret');
  return id && secret ? { id, secret } : null;
}

async function token(c, env, deps, request, now) {
  const ipKey = (await sha256Hex(`ip:${clientIp(request)}`)).slice(0, 32);
  if (!(await deps.rate(env, { scope: 'idp-token-ip', key: ipKey, limit: intVar(env, 'STAFF_IDP_TOKEN_PER_IP_MIN', 60), windowSec: 60, nowMs: now.getTime() }))) {
    return oauthErr('slow_down', 429, { 'Retry-After': '60' });
  }
  const form = await readForm(request);
  if (!form) return oauthErr('invalid_request');
  const cred = clientCreds(request, form);
  if (!cred || cred.id !== c.clientId || !(await safeEqual(cred.secret, c.clientSecret))) {
    return oauthErr('invalid_client', 401, { 'WWW-Authenticate': 'Basic realm="staff-idp"' });
  }
  if (form.get('grant_type') !== 'authorization_code') return oauthErr('unsupported_grant_type');
  const code = form.get('code') || '';
  if (!FLOW_RE.test(code)) return oauthErr('invalid_grant');
  const authHash = await sha256Hex(`auth:${code}`);
  const db = env.DB;
  const row = await db.prepare("SELECT * FROM staff_idp_flows WHERE auth_code_hash = ?1").bind(authHash).first();
  if (!row || row.status !== 'verified' || !row.auth_expires_at || row.auth_expires_at <= nowIso(now) || !row.email) return oauthErr('invalid_grant');
  // RFC 6749 4.1.2 / 10.5: a redemption with the wrong redirect_uri or PKCE verifier burns the auth code.
  const burn = async () => {
    await db.prepare("UPDATE staff_idp_flows SET status = 'burned' WHERE id_hash = ?1 AND status = 'verified'").bind(row.id_hash).run();
    return oauthErr('invalid_grant');
  };
  if (row.client_id !== cred.id || form.get('redirect_uri') !== row.redirect_uri) return burn();
  if (row.code_challenge) {
    const v = form.get('code_verifier') || '';
    if (!PKCE_RE.test(v)) return burn();
    const d = b64url(new Uint8Array(await crypto.subtle.digest('SHA-256', enc.encode(v))));
    if (!(await safeEqual(d, row.code_challenge))) return burn();
  }
  // Single use: only the request whose compare-and-set lands gets a token.
  const used = await db.prepare("UPDATE staff_idp_flows SET status = 'redeemed' WHERE id_hash = ?1 AND status = 'verified'").bind(row.id_hash).run();
  if (!(used && used.meta && used.meta.changes > 0)) return oauthErr('invalid_grant');
  // Belt and braces: the address must still be on the staff list at token time.
  if (!c.staff.includes(String(row.email).toLowerCase())) return oauthErr('invalid_grant');
  const iat = Math.floor(now.getTime() / 1000);
  const claims = { iss: c.issuer, sub: row.email, aud: c.clientId, email: row.email, email_verified: true, iat, exp: iat + ID_TOKEN_TTL_S, auth_time: iat, amr: ['otp'] };
  if (row.nonce) claims.nonce = row.nonce;
  let idToken;
  try {
    idToken = await signIdToken(env, claims);
  } catch {
    console.error('staff_idp: signing key unusable');
    return oauthErr('server_error', 500);
  }
  await db.prepare(SQL_AUDIT).bind(nowIso(now), row.email, 'idp.signin', 'staff_idp', row.id_hash.slice(0, 32), `idp-signin:${row.id_hash}`, '{}').run();
  return jsonRes({ access_token: randomToken(32), token_type: 'Bearer', expires_in: ID_TOKEN_TTL_S, id_token: idToken, scope: 'openid email' });
}

function discovery(c) {
  return jsonRes({
    issuer: c.issuer,
    authorization_endpoint: `${c.issuer}/authorize`,
    token_endpoint: `${c.issuer}/token`,
    jwks_uri: `${c.issuer}/jwks`,
    response_types_supported: ['code'],
    grant_types_supported: ['authorization_code'],
    subject_types_supported: ['public'],
    id_token_signing_alg_values_supported: ['RS256'],
    scopes_supported: ['openid', 'email'],
    claims_supported: ['iss', 'sub', 'aud', 'exp', 'iat', 'email', 'email_verified', 'nonce'],
    token_endpoint_auth_methods_supported: ['client_secret_basic', 'client_secret_post'],
    code_challenge_methods_supported: ['S256'],
  });
}

/** Route one IdP request. deps: {rate, mailTransport}. ctx: the Worker ctx (waitUntil). */
export async function staffIdpRoute({ request, env, now, deps, ctx }) {
  const c = idpConfig(env);
  if (!c) return jsonRes({ error: 'not_found' }, 404);
  const url = new URL(request.url);
  const sub = url.pathname.slice(c.prefix.length);
  const m = request.method;
  try {
    if (sub === '/.well-known/openid-configuration' && (m === 'GET' || m === 'HEAD')) return discovery(c);
    if (sub === '/jwks' && (m === 'GET' || m === 'HEAD')) return jsonRes({ keys: [(await signingKey(env)).pub] }, 200, { 'Cache-Control': 'public, max-age=300' });
    if (sub === '/authorize' && m === 'GET') {
      const p = pick((k) => url.searchParams.get(k));
      const chk = checkAuthParams(c, p);
      if (!chk.ok && chk.fatal) return failPage(c, 400, 'That sign-in link is not valid.');
      if (!chk.ok) {
        // RFC 6749 4.1.2.1: a bad request from a known client and registered redirect_uri goes back with an error.
        const to = new URL(p.redirect_uri);
        to.searchParams.set('error', chk.why);
        if (STATE_RE.test(p.state || '')) to.searchParams.set('state', p.state);
        return new Response(null, { status: 302, headers: { Location: to.toString(), 'Cache-Control': 'no-store' } });
      }
      return emailForm(c, p);
    }
    if (sub === '/authorize' && m === 'POST') return await startFlow(c, env, deps, request, now, ctx);
    if (sub === '/verify' && m === 'POST') return await verify(c, env, deps, request, now);
    if (sub === '/token' && m === 'POST') return await token(c, env, deps, request, now);
  } catch (e) {
    console.error('staff_idp: error', e && e.name ? e.name : 'Error');
    return jsonRes({ error: 'server_error' }, 500);
  }
  return jsonRes({ error: 'not_found' }, 404);
}
