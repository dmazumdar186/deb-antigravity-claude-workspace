import { json, readJson, clean, isEmail, CATEGORIES, ipHash, hmac, tokenSecret, logEvent, telegram } from '../../lib/common.js';

const WINDOW_MIN = 10, MAX_PER_IP = 6;

export async function onRequestPost({ request, env, waitUntil }) {
  let body;
  try { body = await readJson(request); } catch { return json({ ok: false, error: 'Please send the form again.' }, 400); }
  // honeypot: bots fill the hidden field; answer as if saved, store nothing
  if (clean(body.website, 200)) { console.log('honeypot hit'); return json({ ok: true, id: 0, token: 'x' }); }
  const name = clean(body.name, 120), emailAddr = clean(body.email, 200).toLowerCase(), message = clean(body.message, 2000);
  const page = clean(body.page, 120) || '/', category = clean(body.category, 30);
  if (name.length < 2) return json({ ok: false, error: 'Please enter your name.' }, 422);
  if (!isEmail(emailAddr)) return json({ ok: false, error: 'Please enter a valid email address.' }, 422);
  if (!CATEGORIES.includes(category)) return json({ ok: false, error: 'Please choose what your enquiry is about.' }, 422);

  if (env.TURNSTILE_SECRET) {
    const fd = new FormData(); fd.append('secret', env.TURNSTILE_SECRET); fd.append('response', clean(body.turnstile, 4000));
    const ip = request.headers.get('cf-connecting-ip'); if (ip) fd.append('remoteip', ip);
    let pass = false;
    try { const r = await fetch('https://challenges.cloudflare.com/turnstile/v0/siteverify', { method: 'POST', body: fd }); pass = !!(await r.json()).success; } catch (e) { console.error('turnstile verify error', e && e.message); }
    if (!pass) return json({ ok: false, error: 'Please complete the security check and try again.' }, 403);
  } else console.log('turnstile skipped: TURNSTILE_SECRET not set');

  const db = env.DB;
  const ipH = await ipHash(request, env);
  const since = new Date(Date.now() - WINDOW_MIN * 60000).toISOString();
  // idempotent: same email + page within 10 minutes returns the same enquiry
  const dup = await db.prepare('SELECT id FROM enquiries WHERE email = ? AND page = ? AND created_at >= ? ORDER BY id DESC LIMIT 1').bind(emailAddr, page, since).first();
  if (dup) return json({ ok: true, id: dup.id, token: await hmac(tokenSecret(env), String(dup.id)), duplicate: true });
  const recent = await db.prepare('SELECT COUNT(*) AS n FROM enquiries WHERE ip_hash = ? AND created_at >= ?').bind(ipH, since).first();
  if (recent && recent.n >= (Number(env.ENQUIRY_RATE_MAX) || MAX_PER_IP)) return json({ ok: false, error: 'Too many enquiries from this connection. Please try again later.' }, 429);

  const res = await db.prepare(`INSERT INTO enquiries (page, category, name, email, message, utm_source, utm_medium, utm_campaign, referrer, ip_hash, status)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new')`).bind(page, category, name, emailAddr, message || null,
    clean(body.utm_source, 100) || null, clean(body.utm_medium, 100) || null, clean(body.utm_campaign, 100) || null, clean(body.referrer, 300) || null, ipH).run();
  const id = res.meta.last_row_id;
  const token = await hmac(tokenSecret(env), String(id));
  await logEvent(env, 'form_complete', page);
  // alert (Telegram only on step 1); fails open, the enquiry is already saved
  const alert = (async () => {
    const t = await telegram(env, `New AFV enquiry #${id}\nPage: ${page}\nCategory: ${category}\nName: ${name}\nEmail: ${emailAddr}${message ? `\nMessage: ${message.slice(0, 500)}` : ''}`);
    if (!t.ok) console.error('enquiry telegram alert failed', JSON.stringify(t));
    await logEvent(env, t.ok ? 'alert:enquiry:telegram:ok' : 'alert:enquiry:telegram:fail', page);
  })();
  waitUntil(alert);
  return json({ ok: true, id, token });
}
export const onRequest = () => json({ ok: false, error: 'Method not allowed' }, 405);
