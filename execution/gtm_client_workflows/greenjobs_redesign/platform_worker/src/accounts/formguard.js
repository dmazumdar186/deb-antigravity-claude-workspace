// Bot check for the anonymous account forms that mail a typed address (28 Dec: 929 scripted sign-ups for 746
// addresses, 1.7% confirmed): both registration forms and the emailed sign-in link. No third party, no JS, no migration.
//   form_token  signed (ACCOUNT_SIGNING_KEY, like the links) with the form, the site and the issue time. The pages
//               are rendered per request with no-store, so a token is never in cached HTML. Accepted from MIN_AGE_MS
//               to MAX_AGE_MS after issue, for at most MAX_USES sends.
//   HONEYPOT    a field people never see or reach. Not "website": the company form has a real field of that name.
// The callers check AFTER their own input validation and BEFORE any row or mail:
//   'bot'    honeypot filled or token forged: no person gets here, so answer exactly what a real request gets (no oracle)
//   'again'  too_young (autofill + Enter), missing (page from before this check, or the static copy), expired, reused (the
//            same page sent over and over): a person can get here, so never a false "sent". The form comes back, 400, with
//            what was typed and a token that works at once. A bot that reads that answer is held by the limits that were
//            there before (5 per 10 min and 30 a day per IP, 3 per address, ACCOUNT_MAIL_DAILY_CAP).
//   null     go on
// Nothing is mailed or stored for either; one audit_log row holds site, form and reason only (not for 'expired').
import { accountKey, randomToken } from './core.js';
import { signLink, verifyLink } from '../listmail/core.js';
import { nowIso, sha256Hex } from '../util.js';
import { SQL_AUDIT } from '../routes/admin.js';

export const HONEYPOT = 'extra_details';
export const TOKEN_FIELD = 'form_token';
// sign-in is one field that the browser often fills in, so a quick person gets a little less to wait
export const MIN_AGE_MS = { register: 3000, company: 3000, signin: 2000 };
export const MAX_AGE_MS = 4 * 60 * 60 * 1000;
export const MAX_USES = 5;
export const AGAIN_NOTE = 'Your request has not been sent yet. Your details are still here: please press the button again.';
const SILENT = new Set(['honeypot', 'forged']);

/** ready: the form is shown again ('again'), so the person may press the button at once. */
export async function formToken(c, form, ready = false) {
  const key = accountKey(c.env);
  if (!key) return ''; // the POST answers 503 auth_unavailable before it gets here
  return signLink(key, ['ft', form, c.site, c.now.getTime() - (ready ? MIN_AGE_MS[form] : 0)]);
}

/** The two hidden inputs of a form. */
export async function guardFields(c, form, ready = false) {
  const id = `${form}-${HONEYPOT.replace('_', '-')}`;
  return `<div class="vh" aria-hidden="true"><label for="${id}">Leave this field empty</label><input id="${id}" name="${HONEYPOT}" type="text" tabindex="-1" autocomplete="off"></div>
<input type="hidden" name="${TOKEN_FIELD}" value="${await formToken(c, form, ready)}">`;
}

async function reasonFor(c, b, form) {
  if (b.get(HONEYPOT) !== '') return 'honeypot';
  const token = b.get(TOKEN_FIELD);
  if (token === '') return 'missing';
  if (typeof token !== 'string') return 'forged';
  const p = await verifyLink(accountKey(c.env), token);
  if (!p || p.length !== 4 || p[0] !== 'ft' || p[1] !== form || p[2] !== c.site || !/^\d{1,15}$/.test(p[3])) return 'forged';
  const age = c.now.getTime() - Number(p[3]);
  if (age < MIN_AGE_MS[form]) return 'too_young';
  if (age > MAX_AGE_MS) return 'expired';
  const fresh = await c.rate(c.env, { scope: 'form-token', key: await sha256Hex(token), limit: MAX_USES, windowSec: MAX_AGE_MS / 1000, nowMs: c.now.getTime() });
  return fresh ? null : 'reused';
}

/** null | 'again' | 'bot' (counted here). */
export async function checkForm(c, b, form) {
  const reason = await reasonFor(c, b, form);
  if (!reason) return null;
  if (reason === 'expired') return 'again';
  try {
    await c.env.DB.prepare(SQL_AUDIT).bind(nowIso(c.now), 'account', 'account.bot_blocked', 'form', `${c.site}:${form}`, `bot:${randomToken(9)}`,
      JSON.stringify({ site: c.site, form, reason })).run();
  } catch (e) {
    console.error('accounts: bot_blocked not recorded', e?.name || 'error'); // the block itself stands
  }
  return SILENT.has(reason) ? 'bot' : 'again';
}
