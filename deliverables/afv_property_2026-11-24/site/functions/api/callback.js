import {
  json, readBody, clean, isPhone, hmac, tokenSecret, ipHash, logEvent, telegram, email, ALERT_TO, recordFailedAlert,
  rateLimited, ConfigError, configFail, htmlPage, escH
} from '../../lib/common.js';

const MAX_CHANGES = 3;        // a callback request can be created and then changed, 3 writes in all per enquiry
const MAX_EMAILS = 1;         // alert emails per enquiry (later changes alert on Telegram only)
const IP_WINDOW_MIN = 60, IP_MAX = 5;

export async function onRequestPost({ request, env, waitUntil }) {
  let body, form = false;
  try { ({ data: body, form } = await readBody(request)); } catch { return json({ ok: false, error: 'Please send the form again.' }, 400); }
  const fail = (error, status) => form ? htmlPage('Please try again', `<h1>Please try again</h1><p>${escH(error)}</p>`, status) : json({ ok: false, error }, status);
  const done = (extra = {}) => form
    ? htmlPage('Callback requested', '<h1>Callback requested</h1><p>Thank you. We have your number and the time that suits you. A member of the AFV team will call you. We do not send automatic emails, so please look out for our call.</p><p><a href="/blog">Read our guides</a> while you wait.</p>')
    : json({ ok: true, ...extra });
  try {
    const id = Number(body.id), token = clean(body.token, 100), phone = clean(body.phone, 30), bestTime = clean(body.best_time, 60);
    if (!Number.isInteger(id) || id <= 0) return fail('Please send your enquiry first.', 422);
    if (token !== await hmac(tokenSecret(env), String(id))) return fail('This form has expired. Please reload the page.', 403);
    if (!isPhone(phone)) return fail('Please enter a UK phone number we can call.', 422);
    const db = env.DB;
    const enq = await db.prepare('SELECT id, page, category, name, email, message, status, priority FROM enquiries WHERE id = ?').bind(id).first();
    if (!enq) return fail('Please send your enquiry first.', 404);
    const prev = await db.prepare('SELECT phone, best_time, changes, alert_emails FROM callbacks WHERE enquiry_id = ?').bind(id).first();
    if (prev && prev.phone === phone && (prev.best_time || '') === bestTime) return done({ duplicate: true }); // idempotent: no second alert
    if (prev && prev.changes >= MAX_CHANGES) return fail('Your callback request has already been updated. We will call you on the number you gave.', 429);
    const ipH = await ipHash(request, env);
    if (await rateLimited(env, `cb:${ipH}`, IP_WINDOW_MIN, IP_MAX)) return fail('Too many requests from this connection. Please try again later.', 429);

    await db.prepare(`INSERT INTO callbacks (enquiry_id, phone, best_time, changes, alert_emails) VALUES (?, ?, ?, 1, 0)
      ON CONFLICT(enquiry_id) DO UPDATE SET phone = excluded.phone, best_time = excluded.best_time, changes = callbacks.changes + 1,
      updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')`).bind(id, phone, bestTime || null).run();
    if (enq.status !== 'test') await db.prepare("UPDATE enquiries SET status = 'callback_requested' WHERE id = ?").bind(id).run();
    await logEvent(env, 'callback_request', enq.page);

    // immediate alerts. Telegram always; email once per enquiry (cap). Email failure -> Telegram notice. Any failure -> failed_alerts row.
    const tag = enq.priority ? 'PRIORITY: ' : '';
    const verb = prev ? 'Callback request CHANGED' : 'Callback requested';
    const text = `${tag}${verb}: AFV enquiry #${id}\nName: ${enq.name}\nPhone: ${phone}\nBest time: ${bestTime || 'not given'}\nEmail: ${enq.email}\nCategory: ${enq.category}\nPage: ${enq.page}${enq.message ? `\nMessage: ${enq.message.slice(0, 800)}` : ''}`;
    // atomic email cap: only the request whose UPDATE claims the slot sends the email (two concurrent changes cannot both email)
    const claim = await db.prepare('UPDATE callbacks SET alert_emails = alert_emails + 1 WHERE enquiry_id = ? AND alert_emails < ?').bind(id, MAX_EMAILS).run();
    const sendEmail = claim.meta.changes === 1;
    const [mail, tg] = await Promise.all([
      sendEmail ? email(env, `${tag}AFV callback request #${id}: ${enq.name} (${enq.category})`, text) : Promise.resolve(null),
      telegram(env, text)
    ]);
    if (mail) {
      await logEvent(env, mail.ok ? 'alert:callback:email:ok' : 'alert:callback:email:fail', enq.page);
      if (!mail.ok) {
        console.error('callback email alert failed', mail.error);
        await recordFailedAlert(env, id, 'callback', 'email', mail.error);
        const fb = await telegram(env, `${tag}Email alert to ${ALERT_TO} FAILED for enquiry #${id} (${mail.error}). Details are in the message above.`);
        if (!fb.ok) console.error('telegram fallback failed', fb.error);
      }
    }
    await logEvent(env, tg.ok ? 'alert:callback:telegram:ok' : 'alert:callback:telegram:fail', enq.page);
    if (!tg.ok) { console.error('callback telegram alert failed', tg.error); await recordFailedAlert(env, id, 'callback', 'telegram', tg.error); }
    return done();
  } catch (e) {
    if (e instanceof ConfigError) { const c = configFail(env, e, waitUntil); return fail(c.error, c.status); }
    console.error('callback error', e && e.message);
    return fail('Sorry, we could not save your callback request just now. Please try again in a few minutes.', 503);
  }
}
export const onRequest = () => json({ ok: false, error: 'Method not allowed' }, 405);
