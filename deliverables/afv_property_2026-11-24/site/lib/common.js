// Shared helpers for the AFV Pages Functions. Alerts go to ONE fixed recipient until handover.
// No secret has a fallback value: a missing TOKEN_SECRET / IP_SALT / TURNSTILE_SECRET makes the API answer 503
// (the repo is public, so a default secret would be a known secret). Local dev passes them with --binding.
import { WorkerMailer } from 'worker-mailer';

export const ALERT_TO = 'debanjan@prodcraft.fyi';
export const CATEGORIES = ['buying', 'selling', 'rentals', 'wholesaling', 'investing', 'repossession', 'contractor', 'estate-agent', 'professional'];
export const FOLLOWUP_CONSENT_VERSION = '2026-11-24'; // must equal content/site.json followup_consent_version (build asserts)
const enc = new TextEncoder();

export class ConfigError extends Error {}

const API_HEADERS = {
  'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', 'x-content-type-options': 'nosniff',
  'content-security-policy': "default-src 'none'; frame-ancestors 'none'", 'x-robots-tag': 'noindex, nofollow',
  'strict-transport-security': 'max-age=31536000; includeSubDomains'
};
export const json = (data, status = 200) => new Response(JSON.stringify(data), { status, headers: API_HEADERS });

// Body parser: JSON (the site script) or a plain HTML form post (no JavaScript).
export async function readBody(request, max = 8000) {
  const ct = (request.headers.get('content-type') || '').toLowerCase();
  const text = await request.text();
  if (text.length > max) throw new Error('too_large');
  if (ct.includes('application/x-www-form-urlencoded')) return { data: Object.fromEntries(new URLSearchParams(text)), form: true };
  if (!ct.includes('json') && !text.startsWith('{')) throw new Error('bad_type');
  return { data: JSON.parse(text || '{}'), form: false };
}

const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
export async function sha256(s) { return hex(await crypto.subtle.digest('SHA-256', enc.encode(s))); }
export async function hmac(secret, msg) {
  const key = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return hex(await crypto.subtle.sign('HMAC', key, enc.encode(msg)));
}
export function tokenSecret(env) {
  if (!env.TOKEN_SECRET) throw new ConfigError('config:TOKEN_SECRET missing');
  return env.TOKEN_SECRET;
}
export async function ipHash(request, env) {
  if (!env.IP_SALT) throw new ConfigError('config:IP_SALT missing');
  const ip = request.headers.get('cf-connecting-ip') || request.headers.get('x-forwarded-for') || '0.0.0.0';
  const day = new Date().toISOString().slice(0, 10); // daily-rotating: the hash cannot follow a person across days
  return (await sha256(`${env.IP_SALT}|${day}|${ip}`)).slice(0, 32);
}
// Local dev only: AFV_DEV=1 AND the request is to localhost. Production never sets AFV_DEV.
export function isDev(request, env) {
  if (env.AFV_DEV !== '1') return false;
  try { return ['localhost', '127.0.0.1'].includes(new URL(request.url).hostname); } catch { return false; }
}

let configAlerted = false; // one Telegram alert per isolate, so a missing secret cannot flood the chat
export function configFail(env, err, waitUntil) {
  console.error('AFV config error (503):', err.message);
  if (!configAlerted && waitUntil) { configAlerted = true; waitUntil(telegram(env, `AFV website config error: ${err.message}. Forms answer 503 until it is fixed.`)); }
  return { status: 503, error: 'Our form is temporarily unavailable. Please try again later.' };
}

export const clean = (v, n) => String(v ?? '').replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, '').trim().slice(0, n);
export const isEmail = (e) => /^[^\s@<>()",;:]{1,64}@[A-Za-z0-9.-]{1,180}\.[A-Za-z]{2,24}$/.test(e);
export const isPhone = (p) => { const d = p.replace(/[^0-9]/g, ''); return /^[0-9 +()\-]{10,20}$/.test(p) && d.length >= 10 && d.length <= 15; };
export const truthy = (v) => v === true || v === 1 || ['1', 'on', 'true', 'yes'].includes(String(v ?? '').toLowerCase());
// source = utm_source if given, else the referrer host (never the full referrer URL)
export function sourceOf(utm, referrer) {
  const u = clean(utm, 80); if (u) return u;
  try { return referrer ? new URL(referrer).hostname.slice(0, 80) : ''; } catch { return ''; }
}

export async function logEvent(env, name, page, source = null) {
  try { await env.DB.prepare('INSERT INTO events (name, page, source) VALUES (?, ?, ?)').bind(name, page || null, source || null).run(); }
  catch (e) { console.error('event log failed', name, e && e.message); }
}
export async function recordFailedAlert(env, enquiryId, kind, channel, error) {
  try { await env.DB.prepare('INSERT INTO failed_alerts (enquiry_id, kind, channel, error) VALUES (?, ?, ?, ?)').bind(enquiryId ?? null, kind, channel, String(error || '').slice(0, 300)).run(); }
  catch (e) { console.error('failed_alerts insert failed', kind, channel, e && e.message); }
}
// Sliding-window limiter in D1 (rate_log rows are purged after 2 days by the afv-ops worker). true = over the limit.
export async function rateLimited(env, key, windowMin, max) {
  const since = new Date(Date.now() - windowMin * 60000).toISOString();
  const r = await env.DB.prepare('SELECT COUNT(*) AS n FROM rate_log WHERE key = ? AND ts >= ?').bind(key, since).first();
  if (r && r.n >= max) return true;
  await env.DB.prepare('INSERT INTO rate_log (key) VALUES (?)').bind(key).run();
  return false;
}

const withTimeout = (p, ms, label) => Promise.race([p, new Promise((_, rej) => setTimeout(() => rej(new Error(`${label} timeout ${ms}ms`)), ms))]);

export async function telegram(env, text) {
  if (!env.TELEGRAM_BOT_TOKEN || !env.TELEGRAM_CHAT_ID) return { ok: false, error: 'telegram not configured' };
  // TELEGRAM_API_BASE lets local tests point at a mock on 127.0.0.1; any other value is ignored
  const base = /^http:\/\/127\.0\.0\.1:\d+$/.test(env.TELEGRAM_API_BASE || '') ? env.TELEGRAM_API_BASE : 'https://api.telegram.org';
  try {
    const r = await withTimeout(fetch(`${base}/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ chat_id: env.TELEGRAM_CHAT_ID, text: text.slice(0, 4000), disable_web_page_preview: true })
    }), 8000, 'telegram');
    return r.ok ? { ok: true, status: r.status } : { ok: false, error: `telegram http ${r.status}` };
  } catch (e) { return { ok: false, error: String(e && e.message) }; }
}
// one line only: a line break in a visitor's name must never reach the mail headers
export const subjectLine = (s) => String(s).replace(/[\u0000-\u001F\u007F\u2028\u2029]+/g, ' ').trim().slice(0, 200);
export async function email(env, subject, text) {
  subject = subjectLine(subject);
  if (env.AFV_DEV === '1' && env.MOCK_EMAIL) { // local tests only
    console.log('MOCK_EMAIL', env.MOCK_EMAIL, subject);
    return env.MOCK_EMAIL === 'ok' ? { ok: true } : { ok: false, error: 'mock email failure' };
  }
  if (!env.GMAIL_SMTP_USER || !env.GMAIL_SMTP_APP_PASSWORD) return { ok: false, error: 'smtp not configured' };
  let mailer;
  try {
    mailer = await withTimeout(WorkerMailer.connect({
      host: 'smtp.gmail.com', port: 465, secure: true, authType: 'plain',
      credentials: { username: env.GMAIL_SMTP_USER, password: env.GMAIL_SMTP_APP_PASSWORD }
    }), 10000, 'smtp connect');
    await withTimeout(mailer.send({ from: { name: 'AFV website', email: env.GMAIL_SMTP_USER }, to: { email: ALERT_TO }, subject, text }), 12000, 'smtp send');
    return { ok: true };
  } catch (e) { return { ok: false, error: String(e && e.message).slice(0, 200) }; }
  finally { try { mailer && (await mailer.close()); } catch {} }
}

// ---- plain HTML answers for form posts made without JavaScript
const escH = (s = '') => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
export function htmlPage(title, inner, status = 200) {
  const body = `<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex, nofollow"><title>${escH(title)} | AFV Property Services</title><link rel="stylesheet" href="/assets/css/site.css"></head><body><main id="main" class="page-main"><section class="sec"><div class="wrap"><div class="formcard nojs">${inner}<p><a href="/">Back to the home page</a></p></div></div></section></main></body></html>`;
  return new Response(body, { status, headers: {
    'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store', 'x-content-type-options': 'nosniff', 'x-robots-tag': 'noindex, nofollow',
    'content-security-policy': "default-src 'none'; style-src 'self'; font-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
    'referrer-policy': 'same-origin'
  } });
}
export { escH };
