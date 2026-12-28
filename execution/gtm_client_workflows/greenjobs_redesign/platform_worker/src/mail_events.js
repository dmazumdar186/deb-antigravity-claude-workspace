// Mail bounces + complaints in, list-mail ramp out (panel 24 Nov 2026, fix 11; migration 0012_mail_events.sql).
//   POST /api/mail/events/transactional   provider webhook for the transactional stream (sign-in, applications)
//   POST /api/mail/events/list            provider webhook for the list stream (job alerts, newsletter)
// Resend signs webhooks the Svix way: headers svix-id, svix-timestamp, svix-signature ("v1,<base64>" ...), HMAC-SHA256
// over `${id}.${timestamp}.${body}` with the base64 secret after "whsec_". The secret is a Worker secret whose NAME is
// config (MAIL_WEBHOOK_SECRET_NAME, default RESEND_WEBHOOK_SECRET; LIST_MAIL_WEBHOOK_SECRET_NAME, default
// RESEND_ALERTS_WEBHOOK_SECRET). No secret = 503 (fail closed: an unsigned call never writes). Timestamp +-5 min.
// Effects (idempotent on svix-id, a replay is a no-op):
//   email.bounced, bounce.type Permanent  -> mail_events 'hard_bounce' + mail_suppression (all, all, hard_bounce):
//                                            nothing is ever sent to that address again (mail.js, listmail/core.js)
//   email.bounced, any other type         -> mail_events 'soft_bounce' (counted for the ramp only)
//   email.complained                      -> mail_events 'complaint' + mail_suppression (all, list, complaint): no
//                                            more list mail; a sign-in link the holder asks for still goes
//   anything else                         -> 200, ignored
// PII: only sha256('gj-list|' + email) is stored (the same hash as every suppression row).
// rampCap: live list sends per UTC day = LIST_MAIL_RAMP_START (day 1), then 2 x yesterday's list sends while
// yesterday was clean. Not clean = the list stream is PAUSED (cap 0, one 'list.ramp_paused' audit row per day) until
// staff raise the limits or the next clean day. Not clean means, with yesterday's live list sends:
//   >= LIST_MAIL_RAMP_MIN_SAMPLE (default 50): hard bounces >= LIST_MAIL_RAMP_MAX_BOUNCE_PCT (default 2) % of them, or
//      complaints >= LIST_MAIL_RAMP_MAX_COMPLAINT_PCT (default 0.1) % of them;
//   fewer: hard bounces >= LIST_MAIL_RAMP_MAX_BOUNCES (default 5) or complaints >= LIST_MAIL_RAMP_MAX_COMPLAINTS (default
//      2), as counts: one dead address among ten sends is not a reputation problem (28 Dec 2026: five days paused so).
// A bounced or complaining address is suppressed at once either way (SUPPRESS). A pause holds bulk list mail only:
// confirmation mails (listmail/core.js REQUESTED) are not under the ramp. LIST_MAIL_RAMP_START = "0" turns the ramp off
// (cap = LIST_MAIL_DAILY_CAP).

import { err, intVar, json, nowIso, todayUtc } from './util.js';
import { listHash, bareAddress } from './listmail/suppression.js';

const PATH = /^\/api\/mail\/events\/(transactional|list)$/;
const BODY_MAX = 64 * 1024;
const TOLERANCE_S = 300;
const enc = new TextEncoder();

export function isMailEventsPath(path) {
  return PATH.test(path);
}

function secretFor(env, stream) {
  const name = stream === 'list'
    ? (env.LIST_MAIL_WEBHOOK_SECRET_NAME || 'RESEND_ALERTS_WEBHOOK_SECRET')
    : (env.MAIL_WEBHOOK_SECRET_NAME || 'RESEND_WEBHOOK_SECRET');
  const v = env[name];
  return typeof v === 'string' && v.length >= 16 ? v : null;
}

function b64ToBytes(s) {
  const bin = atob(s);
  return Uint8Array.from(bin, (c) => c.charCodeAt(0));
}

function bytesToB64(bytes) {
  let bin = '';
  for (const b of new Uint8Array(bytes)) bin += String.fromCharCode(b);
  return btoa(bin);
}

/** The Svix v1 signature of a body (exported for tests and for a provider that signs the same way). */
export async function svixSign(secret, id, ts, body) {
  const raw = secret.startsWith('whsec_') ? b64ToBytes(secret.slice(6)) : enc.encode(secret);
  const key = await crypto.subtle.importKey('raw', raw, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return bytesToB64(await crypto.subtle.sign('HMAC', key, enc.encode(`${id}.${ts}.${body}`)));
}

function timingSafeEq(a, b) {
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

async function verified(secret, headers, body, now) {
  const id = headers.get('svix-id') || '';
  const ts = headers.get('svix-timestamp') || '';
  const sigs = headers.get('svix-signature') || '';
  if (!id || id.length > 200 || !/^\d{1,12}$/.test(ts)) return null;
  if (Math.abs(now.getTime() / 1000 - Number(ts)) > TOLERANCE_S) return null;
  let want;
  try {
    want = await svixSign(secret, id, ts, body);
  } catch {
    return null;
  }
  const ok = sigs.split(' ').some((p) => {
    const [v, s] = p.split(',');
    return v === 'v1' && typeof s === 'string' && timingSafeEq(s, want);
  });
  return ok ? id : null;
}

function classify(evt) {
  const type = evt && evt.type;
  if (type === 'email.complained') return 'complaint';
  if (type === 'email.bounced') {
    const bt = String((evt.data && evt.data.bounce && evt.data.bounce.type) || '').toLowerCase();
    return bt === 'permanent' ? 'hard_bounce' : 'soft_bounce';
  }
  return null;
}

const SUPPRESS = {
  hard_bounce: { scope: 'all', reason: 'hard_bounce' },
  complaint: { scope: 'list', reason: 'complaint' },
};

export async function mailEventsRoute({ request, env, path, now }) {
  const m = PATH.exec(path);
  if (!m) return err('not_found', 404);
  if (request.method !== 'POST') return err('method_not_allowed', 405);
  const stream = m[1];
  const secret = secretFor(env, stream);
  if (!secret || !env.DB) return err('webhook_not_configured', 503);
  const len = Number(request.headers.get('Content-Length') || 0);
  if (len > BODY_MAX) return err('too_large', 413);
  const body = await request.text();
  if (body.length > BODY_MAX) return err('too_large', 413);
  const id = await verified(secret, request.headers, body, now);
  if (!id) return err('bad_signature', 401);
  let evt;
  try {
    evt = JSON.parse(body);
  } catch {
    return err('invalid_json', 400);
  }
  const kind = classify(evt);
  if (!kind) return json({ ok: true, ignored: true });
  const to = (evt.data && evt.data.to) || [];
  const addrs = (Array.isArray(to) ? to : [to]).map(bareAddress).filter((a) => a && a.includes('@')).slice(0, 50);
  const t = nowIso(now);
  const day = todayUtc(now);
  let recorded = 0;
  for (const [i, addr] of addrs.entries()) {
    const h = await listHash(addr);
    const r = await env.DB.prepare(`INSERT INTO mail_events (event_id, stream, kind, email_hash, day, created_at)
      VALUES (?1, ?2, ?3, ?4, ?5, ?6) ON CONFLICT (event_id) DO NOTHING`)
      .bind(`${id}#${i}`, stream, kind, h, day, t).run();
    if (!(r && r.meta && r.meta.changes > 0)) continue;
    recorded++;
    const sup = SUPPRESS[kind];
    if (sup) {
      await env.DB.prepare(`INSERT INTO mail_suppression (site, email_hash, scope, reason, origin, source_at, created_at)
        VALUES ('all', ?1, ?2, ?3, 'webhook', ?4, ?4) ON CONFLICT (site, email_hash, scope) DO NOTHING`)
        .bind(h, sup.scope, sup.reason, t).run();
    }
  }
  return json({ ok: true, kind, recorded });
}

function dayBefore(now) {
  return todayUtc(new Date(now.getTime() - 86400000));
}

function numVar(env, name, def) {
  const n = Number(env[name]);
  return Number.isFinite(n) && n >= 0 ? n : def;
}

/** {cap, paused?} for today's LIVE bulk list sends (see the header). Never throws: a failed lookup = paused (fail closed). */
export async function rampCap(env, db, now) {
  const start = intVar(env, 'LIST_MAIL_RAMP_START', 0);
  if (!(start > 0)) return { cap: Infinity };
  try {
    const y = dayBefore(now);
    const sent = (await db.prepare("SELECT COUNT(*) AS n FROM list_mail_ledger WHERE day = ?1 AND status = 'sent'").bind(y).first())?.n || 0;
    const ev = (await db.prepare("SELECT kind, COUNT(*) AS n FROM mail_events WHERE stream = 'list' AND day = ?1 GROUP BY kind").bind(y).all()).results || [];
    const by = Object.fromEntries(ev.map((r) => [r.kind, r.n]));
    const bounces = by.hard_bounce || 0;
    const complaints = by.complaint || 0;
    const byPercent = sent >= intVar(env, 'LIST_MAIL_RAMP_MIN_SAMPLE', 50); // always > 0
    const pct = (n) => (sent > 0 ? (100 * n) / sent : 0);
    const over = byPercent
      ? pct(bounces) >= numVar(env, 'LIST_MAIL_RAMP_MAX_BOUNCE_PCT', 2) || pct(complaints) >= numVar(env, 'LIST_MAIL_RAMP_MAX_COMPLAINT_PCT', 0.1)
      : bounces >= intVar(env, 'LIST_MAIL_RAMP_MAX_BOUNCES', 5) || complaints >= intVar(env, 'LIST_MAIL_RAMP_MAX_COMPLAINTS', 2);
    if (over) {
      const detail = { sent, hard_bounces: bounces, complaints, bounce_pct: +pct(bounces).toFixed(2), complaint_pct: +pct(complaints).toFixed(3), rule: byPercent ? 'percent' : 'count' };
      await db.prepare('INSERT OR IGNORE INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)')
        .bind(nowIso(now), 'system', 'list.ramp_paused', 'list', y, `list.ramp_paused:${todayUtc(now)}`, JSON.stringify(detail))
        .run();
      console.error('listmail: ramp_paused', y);
      return { cap: 0, paused: true };
    }
    return { cap: Math.max(start, 2 * sent) };
  } catch {
    console.error('listmail: ramp_lookup_failed');
    return { cap: 0, paused: true };
  }
}
