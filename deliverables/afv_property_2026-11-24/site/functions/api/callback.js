import { json, readJson, clean, isPhone, hmac, tokenSecret, logEvent, telegram, email, ALERT_TO } from '../../lib/common.js';

export async function onRequestPost({ request, env }) {
  let body;
  try { body = await readJson(request); } catch { return json({ ok: false, error: 'Please send the form again.' }, 400); }
  const id = Number(body.id), token = clean(body.token, 100), phone = clean(body.phone, 30), bestTime = clean(body.best_time, 60);
  if (!Number.isInteger(id) || id <= 0) return json({ ok: false, error: 'Please send your enquiry first.' }, 422);
  if (token !== await hmac(tokenSecret(env), String(id))) return json({ ok: false, error: 'This form has expired. Please reload the page.' }, 403);
  if (!isPhone(phone)) return json({ ok: false, error: 'Please enter a UK phone number we can call.' }, 422);
  const db = env.DB;
  const enq = await db.prepare('SELECT id, page, category, name, email, message, status FROM enquiries WHERE id = ?').bind(id).first();
  if (!enq) return json({ ok: false, error: 'Please send your enquiry first.' }, 404);
  const prev = await db.prepare('SELECT phone, best_time FROM callbacks WHERE enquiry_id = ?').bind(id).first();
  if (prev && prev.phone === phone && (prev.best_time || '') === bestTime) return json({ ok: true, duplicate: true }); // idempotent: no second alert
  await db.prepare(`INSERT INTO callbacks (enquiry_id, phone, best_time) VALUES (?, ?, ?)
    ON CONFLICT(enquiry_id) DO UPDATE SET phone = excluded.phone, best_time = excluded.best_time, created_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')`).bind(id, phone, bestTime || null).run();
  if (enq.status !== 'test') await db.prepare("UPDATE enquiries SET status = 'callback_requested' WHERE id = ?").bind(id).run();
  await logEvent(env, 'callback_request', enq.page);

  // immediate alerts: email + Telegram; fail open (row saved), fall back to Telegram if email fails
  const text = `Callback requested: AFV enquiry #${id}\nName: ${enq.name}\nPhone: ${phone}\nBest time: ${bestTime || 'not given'}\nEmail: ${enq.email}\nCategory: ${enq.category}\nPage: ${enq.page}${enq.message ? `\nMessage: ${enq.message.slice(0, 800)}` : ''}`;
  const [mail, tg] = await Promise.all([email(env, `AFV callback request #${id}: ${enq.name} (${enq.category})`, text), telegram(env, text)]);
  if (!mail.ok) {
    console.error('callback email alert failed', mail.error);
    const fb = await telegram(env, `Email alert to ${ALERT_TO} FAILED for enquiry #${id} (${mail.error}). Details are in the message above.`);
    if (!fb.ok) console.error('telegram fallback failed', JSON.stringify(fb));
  }
  if (!tg.ok) console.error('callback telegram alert failed', JSON.stringify(tg));
  await logEvent(env, mail.ok ? 'alert:callback:email:ok' : 'alert:callback:email:fail', enq.page);
  await logEvent(env, tg.ok ? 'alert:callback:telegram:ok' : 'alert:callback:telegram:fail', enq.page);
  return json({ ok: true });
}
export const onRequest = () => json({ ok: false, error: 'Method not allowed' }, 405);
