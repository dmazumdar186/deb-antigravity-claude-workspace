import {
  json, readBody, clean, isEmail, CATEGORIES, ipHash, hmac, tokenSecret, logEvent, telegram, email, sha256, truthy, sourceOf,
  recordFailedAlert, isDev, ConfigError, configFail, htmlPage, escH, FOLLOWUP_CONSENT_VERSION
} from '../../lib/common.js';

import { rateMax, NORMAL_EMAILS_PER_DAY } from '../../lib/limits.js'; // ENQUIRY_RATE_MAX, clamped 1..20 (default 6)

const WINDOW_MIN = 10;

async function normalEmailsUsedUp(env) {
  try {
    const since = new Date(Date.now() - 86400000).toISOString();
    const r = await env.DB.prepare("SELECT COUNT(*) AS n FROM events WHERE name = 'alert:enquiry:email:ok' AND ts >= ?").bind(since).first();
    return !!r && r.n >= NORMAL_EMAILS_PER_DAY;
  } catch (e) { console.error('email budget check failed', e && e.message); return false; }
}

// Turnstile: secret set -> the token must verify. Secret missing -> refuse (503), except local dev on localhost.
async function turnstile(request, env, token) {
  if (!env.TURNSTILE_SECRET) {
    if (isDev(request, env)) { console.log('turnstile skipped: local dev without TURNSTILE_SECRET'); return true; }
    throw new ConfigError('config:TURNSTILE_SECRET missing');
  }
  if (!token) return false;
  const fd = new FormData(); fd.append('secret', env.TURNSTILE_SECRET); fd.append('response', token);
  const ip = request.headers.get('cf-connecting-ip'); if (ip) fd.append('remoteip', ip);
  try {
    const r = await fetch('https://challenges.cloudflare.com/turnstile/v0/siteverify', { method: 'POST', body: fd });
    return !!(await r.json()).success;
  } catch (e) { console.error('turnstile verify error', e && e.message); return false; }
}

// Bounded lazy retention (backs up the scheduled afv-ops daily job): on each new enquiry, delete at most RETENTION_BATCH of the
// oldest enquiries older than RETENTION_DAYS (default 365, floor 30), with their callbacks first, and clear at most RETENTION_BATCH
// ip_hash values / rate_log rows older than 2 days (privacy notice). Runs after the response (waitUntil) and fails silently.
const RETENTION_BATCH = 50;
async function lazyRetention(env) {
  try {
    const days = Math.max(30, Number(env.RETENTION_DAYS) || 365);
    const cut = new Date(Date.now() - days * 86400000).toISOString(), cut2 = new Date(Date.now() - 2 * 86400000).toISOString();
    const old = `SELECT id FROM enquiries WHERE created_at < ? ORDER BY id LIMIT ${RETENTION_BATCH}`;
    const [c, e] = await env.DB.batch([
      env.DB.prepare(`DELETE FROM callbacks WHERE enquiry_id IN (${old})`).bind(cut),
      env.DB.prepare(`DELETE FROM enquiries WHERE id IN (${old})`).bind(cut),
      env.DB.prepare(`UPDATE enquiries SET ip_hash = NULL WHERE id IN (SELECT id FROM enquiries WHERE ip_hash IS NOT NULL AND created_at < ? ORDER BY id LIMIT ${RETENTION_BATCH})`).bind(cut2),
      env.DB.prepare(`DELETE FROM rate_log WHERE rowid IN (SELECT rowid FROM rate_log WHERE ts < ? LIMIT ${RETENTION_BATCH * 4})`).bind(cut2)
    ]);
    if (e.meta.changes) console.log(`retention: deleted ${e.meta.changes} enquiries, ${c.meta.changes} callbacks older than ${days} days`);
  } catch (err) { console.error('lazy retention failed', err && err.message); }
}

function stepTwoHtml(id, token) {
  return htmlPage('Enquiry saved', `<p class="saved">Thank you. Your enquiry is saved.</p>
<h1>Would you like a call back?</h1>
<p>We will reply to the email address you gave. If you would also like a call, leave a number and the best time to reach you.</p>
<form method="post" action="/api/callback"><input type="hidden" name="id" value="${escH(id)}"><input type="hidden" name="token" value="${escH(token)}">
<div class="field"><label for="nj-phone">Phone number</label><input id="nj-phone" name="phone" type="tel" autocomplete="tel" required></div>
<div class="field"><label for="nj-time">Best time to call</label><select id="nj-time" name="best_time"><option>Morning (9am to 12pm)</option><option>Afternoon (12pm to 5pm)</option><option>Early evening (5pm to 7pm)</option><option>Any time</option></select></div>
<button class="btn btn--gold" type="submit">Request my callback</button></form>`);
}

export async function onRequestPost({ request, env, waitUntil }) {
  let body, form = false;
  try { ({ data: body, form } = await readBody(request)); } catch { return json({ ok: false, error: 'Please send the form again.' }, 400); }
  let back = '/contact';
  try { const r = new URL(request.headers.get('referer') || ''); if (r.origin === new URL(request.url).origin) back = r.pathname; } catch {}
  const fail = (error, status) => form ? htmlPage('Please try again', `<h1>Please try again</h1><p>${escH(error)}</p><p><a href="${escH(back)}">Go back to the form</a></p>`, status) : json({ ok: false, error }, status);
  try {
    // honeypot: bots fill the hidden field; answer as if saved, store nothing
    if (clean(body.website, 200)) { console.log('honeypot hit'); return form ? htmlPage('Enquiry saved', '<h1>Thank you</h1><p>Your enquiry is saved.</p>') : json({ ok: true, id: 0, token: 'x' }); }
    const name = clean(body.name, 120), emailAddr = clean(body.email, 200).toLowerCase(), message = clean(body.message, 2000);
    let page = clean(body.page, 120);
    if (!page) { try { page = new URL(request.headers.get('referer') || '').pathname.slice(0, 120); } catch { page = ''; } }
    if (!page.startsWith('/')) page = '/';
    const category = clean(body.category, 30);
    if (name.length < 2) return fail('Please enter your name.', 422);
    if (!isEmail(emailAddr)) return fail('Please enter a valid email address.', 422);
    if (!CATEGORIES.includes(category)) return fail('Please choose what your enquiry is about.', 422);

    const tsToken = clean(body.turnstile || body['cf-turnstile-response'], 4000);
    if (!(await turnstile(request, env, tsToken))) {
      return fail(form && !tsToken ? 'Our spam check needs JavaScript. Please turn JavaScript on and send the form again.' : 'Please complete the security check and try again.', 403);
    }

    const db = env.DB;
    const secret = tokenSecret(env);
    const ipH = await ipHash(request, env);
    // dedupe: the same browser session sending the same content gets the same id; a different message is a new row
    const bucket = new Date().toISOString().slice(0, 15); // 10-minute bucket, used only when no session key was sent (no-JS)
    const sessionKey = clean(body.session_key || body.idem, 64) || `nojs:${ipH}:${bucket}`;
    const dedupeKey = await sha256([sessionKey, emailAddr, category, name, message].join('|'));
    const dup = await db.prepare('SELECT id FROM enquiries WHERE dedupe_key = ?').bind(dedupeKey).first();
    if (dup) {
      const t = await hmac(secret, String(dup.id));
      return form ? stepTwoHtml(dup.id, t) : json({ ok: true, id: dup.id, token: t, duplicate: true });
    }
    const since = new Date(Date.now() - WINDOW_MIN * 60000).toISOString();
    const recent = await db.prepare('SELECT COUNT(*) AS n FROM enquiries WHERE ip_hash = ? AND created_at >= ?').bind(ipH, since).first();
    if (recent && recent.n >= rateMax(env)) return fail('Too many enquiries from this connection. Please try again later.', 429);

    const consent = truthy(body.followup_consent) ? 1 : 0;
    const priority = category === 'repossession' ? 1 : 0;
    const utmSource = clean(body.utm_source, 100), referrer = clean(body.referrer, 300);
    const res = await db.prepare(`INSERT OR IGNORE INTO enquiries (page, category, name, email, message, utm_source, utm_medium, utm_campaign, referrer, ip_hash, status,
      session_key, dedupe_key, followup_consent, followup_consent_version, followup_consent_at, priority)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?, ?, ?, ?, ?)`).bind(page, category, name, emailAddr, message || null,
      utmSource || null, clean(body.utm_medium, 100) || null, clean(body.utm_campaign, 100) || null, referrer || null, ipH,
      sessionKey, dedupeKey, consent, consent ? FOLLOWUP_CONSENT_VERSION : null, consent ? new Date().toISOString() : null, priority).run();
    let id = res.meta.last_row_id;
    if (!res.meta.changes) id = (await db.prepare('SELECT id FROM enquiries WHERE dedupe_key = ?').bind(dedupeKey).first()).id; // lost a race to a twin request
    const token = await hmac(secret, String(id));
    const source = sourceOf(utmSource, referrer);
    await logEvent(env, 'form_complete', page, source);

    // step-1 alert: every new enquiry goes to both channels, side by side; repossession is tagged PRIORITY.
    // Normal enquiries stop emailing above NORMAL_EMAILS_PER_DAY unless Telegram fails.
    // Every channel failure leaves a failed_alerts row (the afv-ops daily check reports them).
    if (res.meta.changes) waitUntil((async () => {
      const tag = priority ? 'PRIORITY: ' : '';
      const text = `${tag}New AFV enquiry #${id}\nPage: ${page}\nCategory: ${category}\nName: ${name}\nEmail: ${emailAddr}${message ? `\nMessage: ${message.slice(0, 500)}` : ''}`;
      const mail = () => email(env, `${tag}AFV enquiry #${id}: ${name} (${category})`, text);
      const capped = !priority && await normalEmailsUsedUp(env);
      let [t, m] = await Promise.all([telegram(env, text), capped ? null : mail()]);
      if (!m && !t.ok) m = await mail();
      await logEvent(env, t.ok ? 'alert:enquiry:telegram:ok' : 'alert:enquiry:telegram:fail', page);
      if (!t.ok) { console.error('enquiry telegram alert failed', t.error); await recordFailedAlert(env, id, 'enquiry', 'telegram', t.error); }
      await logEvent(env, !m ? 'alert:enquiry:email:capped' : m.ok ? 'alert:enquiry:email:ok' : 'alert:enquiry:email:fail', page);
      if (m && !m.ok) { console.error('enquiry email alert failed', m.error); await recordFailedAlert(env, id, 'enquiry', 'email', m.error); }
    })());
    if (res.meta.changes) waitUntil(lazyRetention(env));
    return form ? stepTwoHtml(id, token) : json({ ok: true, id, token });
  } catch (e) {
    if (e instanceof ConfigError) { const c = configFail(env, e, waitUntil); return fail(c.error, c.status); }
    console.error('enquiry error', e && e.message);
    waitUntil(telegram(env, `AFV website error on /api/enquiry: ${String(e && e.message).slice(0, 200)}`));
    return fail('Sorry, we could not save your enquiry just now. Please try again in a few minutes.', 503);
  }
}
export const onRequest = () => json({ ok: false, error: 'Method not allowed' }, 405);
