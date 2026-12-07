// Staff-only weekly export of new marketing sign-ups (ops manager, every Monday, one file per board).
//   GET /api/admin/signups.csv?site=ie|uk&from=YYYY-MM-DD&to=YYYY-MM-DD   (dates inclusive, Irish/UK local time)
//   default range = the previous Monday..Sunday; max range 92 days; site defaults to the Host's board.
// Rows = the union of three sources for that board, one row per lowercased address (earliest sign-up kept):
//   1. old-platform registrations migrated into account_profile_fields (accounts_import.profile_values): 'registered'
//      (profile dRegisterDate, else registration registerDate; DD/MM/YYYY [HH:MM[:SS]], the old site's local time) in
//      range, 'site_tag' GRJ2 = ie / GJUK = uk, and the opt-in rule (operator decision 7 Dec 2026: "include people
//      who said yes to the old site's newsletter"): 'consent' yes (an explicit no, or no value, excludes) AND
//      either 'new_marketing' yes (the old site's newsletter opt-in; it overrides a no in 'marketing'/'marketing__reg')
//      or R8a's marketing test (strategies_import.consent_verdict): no explicit no in 'marketing' or 'marketing__reg'
//      (a differing registration value) and yes in either. Every field is read for the same site. An unreadable or
//      impossible 'registered' value is skipped and counted (bad_registered_dates in the log).
//      Read only when the range starts on or before OLD_PLATFORM_LAST_DAY;
//   2. new-platform registrations (account_registrations) with marketing_consent = 1 and consent_at in range (only
//      candidates: register.js stores employers with 0);
//   3. newsletter_subscribers status='active' with consent_at in range.
// Sources 1 and 2 need an active, undeleted accounts row; every name comes from an active, undeleted account. An
// address whose newsletter_subscribers row for the board is 'unsubscribed' (the importer's old-newsletter leavers,
// who have no suppression row) is dropped from all three; then minus addresses suppressed for the newsletter channel
// (listmail/suppression.js). signed_up_at = 'YYYY-MM-DD HH:MM' Irish/UK local time (old-platform rows as recorded);
// rows sorted by it. No `source` column: the same person often appears in several sources, so it is omitted.
// Each source is one bounded query (MAX_ROWS + 1); over MAX_ROWS is a 413. MAX_ROWS keeps the suppression check
// (~2 D1 queries per 80 addresses) at ~500 queries, well under D1's 1,000 per invocation.
// Staff only: not in SERVICE_SCOPES (a service token 403s in authenticateAccess) and re-checked here on auth.kind.
// Logs counts and range only, never an address. Fails closed: a suppression lookup error is a 503, not a file.

import { escapeHtml, toCsvCell } from '../validate.js';
import { err, SECURITY_HEADERS } from '../util.js';
import { suppressedSet } from '../listmail/suppression.js';

export const SIGNUPS_PATH = '/api/admin/signups.csv';
const SITES = ['ie', 'uk'];
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const MAX_DAYS = 92;
const MAX_ROWS = 20000;
// The switch-over day: the last day the old platform took registrations; later ones come from account_registrations.
const OLD_PLATFORM_LAST_DAY = '2026-12-03';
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

const OLD_SITE_TAG = { ie: 'GRJ2', uk: 'GJUK' };
const NAME = "TRIM(COALESCE(a.first_name, '') || ' ' || COALESCE(a.last_name, '')) AS name";
const ACTIVE = "a.status = 'active' AND a.deleted_at IS NULL";
// ?1 = the board ('ie'|'uk'): its old-newsletter leavers are stored 'unsubscribed' with no suppression row
const NOT_LEFT = `NOT EXISTS (SELECT 1 FROM newsletter_subscribers u WHERE u.site = ?1 AND u.email_norm = a.email_norm
    AND u.status = 'unsubscribed')`;
const PF = (f) => `(SELECT v.value FROM account_profile_fields v WHERE v.account_id = r.account_id AND v.site = r.site AND v.field = '${f}')`;
// SQL only narrows by the DD/MM/YYYY prefix; parseRegistered() validates. A value whose prefix is not a plausible
// date is always returned so it can be counted (never exported).
const OLD_DAY = "substr(r.value, 7, 4) || '-' || substr(r.value, 4, 2) || '-' || substr(r.value, 1, 2)";
const OLD_SQL = `SELECT a.email_norm, ${NAME}, r.value AS registered, ${PF('marketing')} AS marketing,
    ${PF('marketing__reg')} AS marketing_reg, ${PF('new_marketing')} AS new_marketing, ${PF('consent')} AS consent
  FROM account_profile_fields r
  JOIN account_profile_fields t ON t.account_id = r.account_id AND t.site = r.site AND t.field = 'site_tag' AND t.value = ?2
  JOIN accounts a ON a.id = r.account_id AND ${ACTIVE}
  WHERE r.field = 'registered' AND ${NOT_LEFT}
    AND (${OLD_DAY} BETWEEN ?3 AND ?4 OR NOT (r.value GLOB '[0-3][0-9]/[01][0-9]/[0-9][0-9][0-9][0-9]*'
      AND substr(r.value, 1, 2) BETWEEN '01' AND '31' AND substr(r.value, 4, 2) BETWEEN '01' AND '12'))`;
// datetime() normalises 'YYYY-MM-DD', 'YYYY-MM-DD hh:mm' and ISO 'YYYY-MM-DDThh:mm:ssZ' stamps to UTC
const REG_SQL = `SELECT a.email_norm, ${NAME}, datetime(r.consent_at) AS utc
  FROM account_registrations r JOIN accounts a ON a.id = r.account_id AND ${ACTIVE}
  WHERE r.site = ?1 AND r.marketing_consent = 1 AND datetime(r.consent_at) >= ?2 AND datetime(r.consent_at) < ?3
    AND ${NOT_LEFT}`;
const NL_SQL = `SELECT s.email_norm, ${NAME}, datetime(s.consent_at) AS utc
  FROM newsletter_subscribers s LEFT JOIN accounts a ON a.email_norm = s.email_norm AND ${ACTIVE}
  WHERE s.site = ?1 AND s.status = 'active' AND s.consent_at IS NOT NULL AND datetime(s.consent_at) >= ?2 AND datetime(s.consent_at) < ?3`;

// Mirrors TRUE_WORDS / FALSE_WORDS in ../../../accounts_import.py (the importer that stored these values); keep in sync.
const TRUE_WORDS = new Set(['1', '-1', 'true', 'yes', 'y', 't', 'on']);
const FALSE_WORDS = new Set(['0', 'false', 'no', 'n', 'f', 'off']);

/** A stored yes/no (the importer's word sets, any case, trimmed) -> true / false; anything else -> null. */
export function yesNo(v) {
  const s = String(v ?? '').trim().toLowerCase();
  return TRUE_WORDS.has(s) ? true : FALSE_WORDS.has(s) ? false : null;
}

/** Old-platform opt-in (operator 7 Dec 2026): consent yes AND (newsletter opt-in yes OR R8a marketing: no no, a yes). */
function oldConsented(r) {
  if (yesNo(r.consent) !== true) return false;
  if (yesNo(r.new_marketing) === true) return true;
  const m = [yesNo(r.marketing), yesNo(r.marketing_reg)];
  return !m.includes(false) && m.includes(true);
}

const REGISTERED_RE = /^(\d{2})\/(\d{2})\/(\d{4})(?: (\d{2}):(\d{2})(?::(\d{2}))?)?$/;
/** 'DD/MM/YYYY[ HH:MM[:SS]]' -> {day:'YYYY-MM-DD', at:'YYYY-MM-DD HH:MM'} (as recorded), or null if not a real date. */
export function parseRegistered(v) {
  const g = REGISTERED_RE.exec(String(v ?? '').trim());
  if (!g) return null;
  const [, dd, mm, yyyy, hh = '00', mi = '00', ss = '00'] = g;
  if (+mm < 1 || +mm > 12 || +dd < 1 || +dd > new Date(Date.UTC(+yyyy, +mm, 0)).getUTCDate()) return null;
  if (+hh > 23 || +mi > 59 || +ss > 59) return null;
  const day = `${yyyy}-${mm}-${dd}`;
  return { day, at: `${day} ${hh}:${mi}` };
}

/** UTC 'YYYY-MM-DD HH:MM:SS' -> Irish/UK local 'YYYY-MM-DD HH:MM'. */
function localStamp(utc) {
  const t = Date.parse(`${String(utc).replace(' ', 'T')}Z`);
  return new Date(t + tzOffset(t)).toISOString().slice(0, 16).replace('T', ' ');
}

/** All rows of one source in one bounded query; null when past MAX_ROWS. */
async function readAll(db, sql, params) {
  const { results } = await db.prepare(`${sql} LIMIT ${MAX_ROWS + 1}`).bind(...params).all();
  return results.length > MAX_ROWS ? null : results;
}

export async function signupsExport(ctx, kind) {
  const { env, site: hostSite, now, request } = ctx;
  if (kind !== 'staff') return err('forbidden', 403); // a person exports personal data, never a service token
  if (!env.DB) return err('not_configured', 503);
  const p = parseSignupParams(new URL(request.url), hostSite, now);
  if (!p.ok) return err(p.code, 400);
  const db = env.DB;
  const old = p.from <= OLD_PLATFORM_LAST_DAY ? await readAll(db, OLD_SQL, [p.site, OLD_SITE_TAG[p.site], p.from, p.to]) : [];
  const sources = [old, await readAll(db, REG_SQL, [p.site, p.lo, p.hi]), await readAll(db, NL_SQL, [p.site, p.lo, p.hi])];
  if (sources.includes(null)) return err('too_many_rows', 413);
  let badDates = 0;
  const oldRows = [];
  for (const r of old) {
    const d = parseRegistered(r.registered);
    if (!d) badDates++;
    else if (d.day >= p.from && d.day <= p.to && oldConsented(r)) oldRows.push({ ...r, at: d.at });
  }
  const byEmail = new Map(); // lowercased address -> earliest row; a name from any source fills a blank one
  for (const r of [...oldRows, ...sources[1], ...sources[2]]) {
    const email = String(r.email_norm || '').trim().toLowerCase();
    if (!email) continue;
    const row = { email, name: r.name || '', at: r.at || localStamp(r.utc) };
    const prev = byEmail.get(email);
    if (!prev) byEmail.set(email, row);
    else {
      if (row.at < prev.at) prev.at = row.at;
      if (!prev.name) prev.name = row.name;
    }
  }
  const rows = [...byEmail.values()];
  if (rows.length > MAX_ROWS) return err('too_many_rows', 413);
  let blocked;
  try {
    blocked = await suppressedSet(db, p.site, rows.map((r) => r.email), 'newsletter');
  } catch {
    console.error(JSON.stringify({ event: 'admin.signups_export', ok: false, reason: 'suppression_lookup_failed', site: p.site }));
    return err('suppression_unavailable', 503);
  }
  const kept = rows.filter((r) => !blocked.has(r.email))
    .sort((a, b) => (a.at < b.at ? -1 : a.at > b.at ? 1 : a.email < b.email ? -1 : a.email > b.email ? 1 : 0));
  const lines = [COLUMNS.join(',')];
  for (const r of kept) lines.push([r.email, r.name, p.site, r.at].map(toCsvCell).join(','));
  console.log(JSON.stringify({ event: 'admin.signups_export', ok: true, site: p.site, from: p.from, to: p.to, rows: kept.length, suppressed: rows.length - kept.length, bad_registered_dates: badDates }));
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
<p class="hint">Everyone who opted in to marketing: old-site and new registrations and newsletter sign-ups, one row per address, unsubscribed and suppressed addresses removed. Dates are inclusive (Irish/UK time); the default is last week, Monday to Sunday.</p>
<form method="get" action="${SIGNUPS_PATH}">
<label>Site <select name="site">${o('ie', 'greenjobs.ie')}${o('uk', 'greenjobs.co.uk')}</select></label>
<label>From <input type="date" name="from" value="${from}" required></label>
<label>To <input type="date" name="to" value="${to}" required></label>
<button type="submit">Download CSV</button>
</form></section>`;
}
