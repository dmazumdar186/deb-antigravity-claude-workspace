// Staff sign-out (H31, matrix case J1-SIGNIN-007). Cloudflare Access hands the browser a signed session token that stays
// valid until its own expiry, so clearing the cookie alone leaves every copy of it usable. Signing out therefore writes
// one audit_log row (action 'staff.sign_out'); a staff token issued at or before that moment is refused on both boards,
// and a fresh sign-in gets a later token. No migration: the lookup uses the audit_log (action, at) index.
import { nowIso } from './util.js';

export const SIGN_OUT_PATH = '/api/admin/sign-out';
export const ACCESS_LOGOUT_PATH = '/cdn-cgi/access/logout';
const ACTION = 'staff.sign_out';

/** True when this person signed out at or after the token was issued. Throws when D1 cannot answer: the caller refuses. */
export async function signedOutSince(env, email, iat) {
  // A token without a usable issue time counts as issued at 0: any recorded sign-out ends it.
  const issued = Number.isFinite(iat) && iat > 0 ? nowIso(new Date(Math.floor(iat) * 1000)) : '';
  const row = await env.DB.prepare('SELECT 1 AS hit FROM audit_log WHERE action = ?1 AND at >= ?2 AND entity_id = ?3 LIMIT 1')
    .bind(ACTION, issued, email).first();
  return Boolean(row);
}

export async function staffSignOut({ env, now, actor }) {
  await env.DB.prepare('INSERT INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)')
    .bind(nowIso(now), actor, ACTION, 'staff_session', actor, `signout:${crypto.randomUUID()}`, '{}').run();
  // Not a redirect: form-action 'self' also covers every hop a form post starts, and Access's logout may leave this host.
  return new Response(`<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><meta http-equiv="refresh" content="0;url=${ACCESS_LOGOUT_PATH}"><title>Signing you out</title></head>
<body><main><p>Signing you out. <a href="${ACCESS_LOGOUT_PATH}">Continue</a></p></main></body></html>`, {
    status: 200,
    headers: {
      'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff',
      'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    },
  });
}

/** A page opened with a signed-out session goes through Access's logout, which drops the dead cookie on this host. */
export function signedOutPage() {
  return new Response(null, { status: 303, headers: { Location: ACCESS_LOGOUT_PATH, 'Cache-Control': 'no-store' } });
}

/** Adds the Sign out button to the header of a staff console page; anything else passes through untouched. */
export async function withSignOut(res) {
  if (res.status !== 200 || !(res.headers.get('Content-Type') || '').startsWith('text/html')) return res;
  const html = (await res.text()).replace('</header>', `<form method="post" action="${SIGN_OUT_PATH}"><button type="submit">Sign out</button></form></header>`);
  return new Response(html, { status: res.status, headers: res.headers });
}
