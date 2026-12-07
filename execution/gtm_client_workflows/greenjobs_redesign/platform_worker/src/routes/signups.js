// Staff-only weekly export of new newsletter sign-ups (ops manager, every Monday, one file per board).
//   GET /api/admin/signups.csv?site=ie|uk&from=YYYY-MM-DD&to=YYYY-MM-DD   (dates inclusive, Irish/UK local time)
//   default range = the previous Monday..Sunday; max range 92 days; site defaults to the Host's board.
// Rows: newsletter_subscribers status='active' AND consent_at IS NOT NULL AND consent_at in range, that board only,
// minus addresses suppressed for the newsletter channel (listmail/suppression.js). Name joined from an active
// accounts row with the same address. No `source` column: registration vs newsletter form is not derivable from the
// stored row (imports and form-then-register upgrades blur it), so it is omitted rather than guessed.
// Staff only: not in SERVICE_SCOPES (a service token 403s in authenticateAccess) and re-checked here on auth.kind.
// Logs counts and range only, never an address. Fails closed: a suppression lookup error is a 503, not a file.

import { escapeHtml, toCsvCell } from '../validate.js';
import { err, SECURITY_HEADERS } from '../util.js';
import { suppressedSet } from '../listmail/suppression.js';

export const SIGNUPS_PATH = '/api/admin/signups.csv';
const SITES = ['ie', 'uk'];
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const MAX_DAYS = 92;
const PAGE = 500;
const MAX_ROWS = 50000;
const DAY = 86400000;
const COLUMNS = ['email', 'name', 'site', 'signed_up_at'];

const ymd = (d) => d.toISOString().slice(0, 10);
const TZ = 'Europe/Dublin'; // same offsets as Europe/London (GMT/IST = GMT/BST), so one zone serves both boards

/** Offset (ms) of TZ from UTC at instant t. */
function tzOffset(t) {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-GB', { timeZone: TZ, hourCycle: 'h23', year: 'numeric',
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' })
    .formatToParts(new Date(t)).map((x) => [x.type, x.value]));
  return Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second) - Math.floor(t / 1000) * 1000;
}

/** UTC 'YYYY-MM-DD HH:MM:SS' of local midnight starting day `t` (t = that day's 00:00Z); clocks change at 01:00 UTC. */
export function localMidnightUtc(t) {
  return new Date(t - tzOffset(t)).toISOString().slice(0, 19).replace('T', ' ');
}

/** The previous full Monday..Sunday week (Irish/UK local time) relative to `now`. */
export function lastWeek(now) {
  const local = new Date(now.getTime() + tzOffset(now.getTime()));
  const today = Date.UTC(local.getUTCFullYear(), local.getUTCMonth(), local.getUTCDate());
  const dow = (new Date(today).getUTCDay() + 6) % 7; // Monday = 0
  const monday = today - dow * DAY;
  return { from: ymd(new Date(monday - 7 * DAY)), to: ymd(new Date(monday - DAY)) };
}

function parseDay(s) {
  if (!DATE_RE.test(s)) return null;
  const t = Date.parse(`${s}T00:00:00Z`);
  if (Number.isNaN(t) || ymd(new Date(t)) !== s) return null; // rejects 2026-02-30
  return t;
}

/** {ok, site, from, to} or {ok:false, code}. */
export function parseSignupParams(url, hostSite, now) {
  const q = url.searchParams;
  const site = q.has('site') ? q.get('site') : hostSite;
  if (!SITES.includes(site)) return { ok: false, code: 'invalid_site' };
  const def = lastWeek(now);
  const from = q.get('from') || def.from;
  const to = q.get('to') || def.to;
  const f = parseDay(from);
  const t = parseDay(to);
  if (f === null) return { ok: false, code: 'invalid_from' };
  if (t === null) return { ok: false, code: 'invalid_to' };
  if (t < f) return { ok: false, code: 'invalid_range' };
  if ((t - f) / DAY + 1 > MAX_DAYS) return { ok: false, code: 'range_too_long' };
  return { ok: true, site, from, to, lo: localMidnightUtc(f), hi: localMidnightUtc(t + DAY) };
}

export async function signupsExport(ctx, kind) {
  const { env, site: hostSite, now, request } = ctx;
  if (kind !== 'staff') return err('forbidden', 403); // a person exports personal data, never a service token
  if (!env.DB) return err('not_configured', 503);
  const p = parseSignupParams(new URL(request.url), hostSite, now);
  if (!p.ok) return err(p.code, 400);
  const db = env.DB;
  const rows = [];
  let cursor = ['', ''];
  for (;;) {
    // keyset pagination on (consent_at, id); datetime() normalises 'YYYY-MM-DD', 'YYYY-MM-DD hh:mm' and ISO
    // 'YYYY-MM-DDThh:mm:ssZ' stamps (worker writes vs imports) to UTC, compared with local-midnight bounds
    const { results } = await db.prepare(`SELECT s.id, s.email_norm, s.consent_at,
        TRIM(COALESCE(a.first_name, '') || ' ' || COALESCE(a.last_name, '')) AS name
      FROM newsletter_subscribers s LEFT JOIN accounts a ON a.email_norm = s.email_norm AND a.status = 'active'
      WHERE s.site = ?1 AND s.status = 'active' AND s.consent_at IS NOT NULL AND datetime(s.consent_at) >= ?2 AND datetime(s.consent_at) < ?3
        AND (s.consent_at > ?4 OR (s.consent_at = ?4 AND s.id > ?5))
      ORDER BY s.consent_at, s.id LIMIT ${PAGE}`).bind(p.site, p.lo, p.hi, cursor[0], cursor[1]).all();
    rows.push(...results);
    if (rows.length > MAX_ROWS) return err('too_many_rows', 413);
    if (results.length < PAGE) break;
    const last = results[results.length - 1];
    cursor = [last.consent_at, last.id];
  }
  let blocked;
  try {
    blocked = await suppressedSet(db, p.site, rows.map((r) => r.email_norm), 'newsletter');
  } catch {
    console.error(JSON.stringify({ event: 'admin.signups_export', ok: false, reason: 'suppression_lookup_failed', site: p.site }));
    return err('suppression_unavailable', 503);
  }
  const kept = rows.filter((r) => !blocked.has(String(r.email_norm).trim().toLowerCase()));
  const lines = [COLUMNS.join(',')];
  for (const r of kept) lines.push([r.email_norm, r.name || '', p.site, r.consent_at].map(toCsvCell).join(','));
  console.log(JSON.stringify({ event: 'admin.signups_export', ok: true, site: p.site, from: p.from, to: p.to, rows: kept.length, suppressed: rows.length - kept.length }));
  const filename = `greenjobs-${p.site}-signups-${p.from}_${p.to}.csv`;
  return new Response('\uFEFF' + lines.join('\r\n') + '\r\n', { // BOM: Excel reads accents (Ní, Ó) right
    status: 200,
    headers: {
      ...SECURITY_HEADERS,
      'Content-Type': 'text/csv; charset=utf-8',
      'Content-Disposition': `attachment; filename="${filename}"`,
      'Cache-Control': 'no-store',
    },
  });
}

/** The staff console card (injected into the staff /admin/ page only; the employer page never gets it). */
export function signupsCardHtml(site, now) {
  const { from, to } = lastWeek(now);
  const o = (s, label) => `<option value="${s}"${s === site ? ' selected' : ''}>${escapeHtml(label)}</option>`;
  return `<section id="signups-export"><h2>Download new sign-ups</h2>
<p class="hint">Newsletter sign-ups with recorded consent, unsubscribed and suppressed addresses removed. Dates are inclusive (Irish/UK time); the default is last week, Monday to Sunday.</p>
<form method="get" action="${SIGNUPS_PATH}">
<label>Site <select name="site">${o('ie', 'greenjobs.ie')}${o('uk', 'greenjobs.co.uk')}</select></label>
<label>From <input type="date" name="from" value="${from}" required></label>
<label>To <input type="date" name="to" value="${to}" required></label>
<button type="submit">Download CSV</button>
</form></section>`;
}
