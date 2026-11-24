// Shared helpers for the AFV Pages Functions. Alerts go to ONE fixed recipient until handover.
import { WorkerMailer } from 'worker-mailer';

export const ALERT_TO = 'debanjan@prodcraft.fyi';
export const CATEGORIES = ['buying', 'selling', 'rentals', 'wholesaling', 'investing', 'repossession', 'contractor'];
const enc = new TextEncoder();

export const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', 'x-content-type-options': 'nosniff' }
});
export async function readJson(request, max = 8000) {
  const ct = request.headers.get('content-type') || '';
  const text = await request.text();
  if (text.length > max) throw new Error('too_large');
  if (!ct.includes('json') && !text.startsWith('{')) throw new Error('bad_type');
  return JSON.parse(text || '{}');
}
const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
export async function sha256(s) { return hex(await crypto.subtle.digest('SHA-256', enc.encode(s))); }
export async function hmac(secret, msg) {
  const key = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return hex(await crypto.subtle.sign('HMAC', key, enc.encode(msg)));
}
export const tokenSecret = (env) => env.TOKEN_SECRET || 'afv-dev-only-secret';
export async function ipHash(request, env) {
  const ip = request.headers.get('cf-connecting-ip') || request.headers.get('x-forwarded-for') || '0.0.0.0';
  const day = new Date().toISOString().slice(0, 10); // daily-rotating salt: the hash cannot follow a person across days
  return (await sha256(`${env.IP_SALT || 'afv'}|${day}|${ip}`)).slice(0, 32);
}
export const clean = (v, n) => String(v ?? '').replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, '').trim().slice(0, n);
export const isEmail = (e) => /^[^\s@<>()",;:]{1,64}@[A-Za-z0-9.-]{1,180}\.[A-Za-z]{2,24}$/.test(e);
export const isPhone = (p) => { const d = p.replace(/[^0-9]/g, ''); return /^[0-9 +()\-]{10,20}$/.test(p) && d.length >= 10 && d.length <= 15; };
export async function logEvent(env, name, page) {
  try { await env.DB.prepare('INSERT INTO events (name, page) VALUES (?, ?)').bind(name, page || null).run(); } catch (e) { console.error('event log failed', name, e && e.message); }
}
const withTimeout = (p, ms, label) => Promise.race([p, new Promise((_, rej) => setTimeout(() => rej(new Error(`${label} timeout ${ms}ms`)), ms))]);

export async function telegram(env, text) {
  if (!env.TELEGRAM_BOT_TOKEN || !env.TELEGRAM_CHAT_ID) return { ok: false, error: 'telegram not configured' };
  try {
    const r = await withTimeout(fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ chat_id: env.TELEGRAM_CHAT_ID, text, disable_web_page_preview: true })
    }), 8000, 'telegram');
    return { ok: r.ok, status: r.status };
  } catch (e) { return { ok: false, error: String(e && e.message) }; }
}
export async function email(env, subject, text) {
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
