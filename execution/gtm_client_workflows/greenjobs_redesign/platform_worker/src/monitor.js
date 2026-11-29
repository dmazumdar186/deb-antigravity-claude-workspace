// Go-live monitor, run by this Worker's cron inside GreenJobs' own Cloudflare account (2026-11-29): the Worker-side
// port of ops/go_live_monitor.py, so the monitor needs no GitHub runner (out of free minutes, no repo secrets) and no
// machine of the Processor's. OFF unless MONITOR_ENABLED = "1" ([env.production.vars] only); runs on every 10th
// minute of the per-minute production cron. Every check query is a SELECT (asserted); counts only, never row contents.
//
// Checks (same thresholds as the Python): failed_deliveries (applications 'failed', updated in the last 2 h),
// dry_run_after_switch (applications 'dry_run' created since SWITCH_AT), mail_caps (audit_log 'delivery.failed'
// reason daily_cap in the last 2 h, or mail_suppression grown by >= 5 since the previous run), no_applications (after
// the switch, zero 'apply' applications over the last 6 Dublin daytime hours, checked 07:00-22:00 Europe/Dublin
// only), signin_links (after the switch, >= 10 sign_in links issued and < 20% used in the last 6 h), cert_expiry
// (crt.sh Certificate Transparency log per production hostname, once an hour; alert under 21 days, unknown when
// crt.sh fails; a Worker cannot read a served TLS certificate, so the CT log is the only source here), a heartbeat
// ("monitor alive" once every MONITOR_HEARTBEAT_HOURS, default 24) and "monitor blind" when a check could not run
// twice in a row. KNOWN_FAILURES (mirror of ops/monitor_known_failures.json) downgrades a check's alert to a note
// until its date. SKIPPED: cf_token_expiry (it needs a Cloudflare API token inside the Worker; the Worker has none,
// by design). The Python script stays the manual / local tool.
//
// State lives in audit_log rows (no migration), looked up by request_id so the UNIQUE (request_id, action, entity_id)
// index serves every read: 'monitor.run' (request_id 'monitor.state': unknown streaks, suppression baseline, one row
// per tick, idempotent per minute), 'monitor.alert' (request_id 'monitor.alert:<check>@<UTC hour>': one alert per
// check per hour, written through mailer.opsAlert, which also mails OPS_ALERT_EMAIL when ops mail is live) and
// 'monitor.heartbeat'. Telegram is primary: one message per run listing the new alerts, sent only when the Worker
// secrets TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are both set (release.py promote uploads them). The token is never
// logged nor written to a row. With no channel configured the audit rows are the record.

const OK = 'ok', ALERT = 'alert', UNKNOWN = 'unknown', NOTE = 'note';
export const CHECKS = ['failed_deliveries', 'dry_run_after_switch', 'mail_caps', 'cert_expiry', 'no_applications', 'signin_links'];
const DB_CHECKS = new Set(['failed_deliveries', 'dry_run_after_switch', 'mail_caps', 'no_applications', 'signin_links']);
const EVERY_MIN = 10;
const WINDOW_H = 2;
const SUPPRESSION_JUMP = 5;
const QUIET_H = 6;
const ACTIVE_FROM = 7, ACTIVE_TO = 22; // Dublin local hours [07:00, 22:00) in which no_applications is checked
const SIGNIN_WINDOW_H = 6, SIGNIN_MIN_ISSUED = 10, SIGNIN_MIN_USED_SHARE = 0.2;
const CERT_MIN_DAYS = 21;
const BLIND_AFTER = 2;
const CT_TIMEOUT_MS = 30000;
const TG_TIMEOUT_MS = 10000;
export const CERT_HOSTS = ['greenjobs.ie', 'www.greenjobs.ie', 'greenjobs.co.uk', 'www.greenjobs.co.uk', 'mail.greenjobs.ie'];
// Mirror of ops/monitor_known_failures.json (a test keeps the two equal).
export const KNOWN_FAILURES = [{ check: 'cert_expiry', until: '2026-12-03T15:00:00Z' }];
const TG_TOKEN_RE = /^\d{1,20}:[A-Za-z0-9_-]{20,100}$/;
const TG_CHAT_RE = /^(-?\d{1,20}|@[A-Za-z0-9_]{5,64})$/;

class CheckError extends Error {}
class MissingTable extends CheckError {}

export const iso = (d) => d.toISOString().replace(/\.\d{3}Z$/, 'Z');
const hoursAgo = (now, h) => new Date(now.getTime() - h * 3600 * 1000);

export function assertSelect(sql) {
  const s = String(sql).trim().replace(/;\s*$/, '').trim();
  if (!/^SELECT\b/i.test(s) || s.includes(';')) throw new Error('monitor sends SELECT statements only');
  return s;
}

function reader(db) {
  return async (sql, params = []) => {
    const stmt = db.prepare(assertSelect(sql));
    try {
      const { results } = await (params.length ? stmt.bind(...params) : stmt).all();
      return results || [];
    } catch (e) {
      const msg = String((e && e.message) || '');
      if (/no such table/i.test(msg)) throw new MissingTable('missing table');
      throw new CheckError('query failed');
    }
  };
}

async function count(q, sql, params) {
  const rows = await q(sql, params);
  if (!rows.length || !('n' in rows[0])) throw new CheckError('count query returned no row');
  return Number(rows[0].n || 0);
}

export function parseSwitchAt(env) {
  const v = String(env.SWITCH_AT || '').trim();
  if (!v) return null;
  const t = Date.parse(v);
  return Number.isFinite(t) ? new Date(t) : null;
}

const before = (switchAt) => ({ status: OK, count: 0, message: switchAt ? `before the live switch (${iso(switchAt)}): not checked` : 'SWITCH_AT not set: not checked' });

async function failedDeliveries(q, now) {
  const n = await count(q, "SELECT COUNT(*) AS n FROM applications WHERE delivery_status = 'failed' AND julianday(updated_at) >= julianday(?1)", [iso(hoursAgo(now, WINDOW_H))]);
  return { status: n > 0 ? ALERT : OK, count: n, message: `${n} failed application deliveries in the last ${WINDOW_H} h` };
}

async function dryRunAfterSwitch(q, now, switchAt) {
  if (!switchAt || now < switchAt) return before(switchAt);
  const n = await count(q, "SELECT COUNT(*) AS n FROM applications WHERE delivery_status = 'dry_run' AND julianday(created_at) >= julianday(?1)", [iso(switchAt)]);
  return { status: n > 0 ? ALERT : OK, count: n, message: `${n} applications stored as dry_run since the live switch` };
}

async function mailCaps(q, now, prevSupp) {
  const caps = await count(q, "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'delivery.failed' AND json_extract(detail_json, '$.reason') = 'daily_cap' AND julianday(at) >= julianday(?1)", [iso(hoursAgo(now, WINDOW_H))]);
  const supp = await count(q, 'SELECT COUNT(*) AS n FROM mail_suppression', []);
  const growth = Number.isInteger(prevSupp) ? supp - prevSupp : null;
  const bad = caps > 0 || (growth !== null && growth >= SUPPRESSION_JUMP);
  const g = growth === null ? 'first run, baseline taken' : `${growth >= 0 ? '+' : ''}${growth} since last run`;
  return { status: bad ? ALERT : OK, count: caps, suppression_total: supp, message: `${caps} daily_cap delivery failures in the last ${WINDOW_H} h; mail_suppression ${supp} rows (${g}; alert at +${SUPPRESSION_JUMP})` };
}

const DUBLIN_FMT = new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Dublin', hour: 'numeric', hourCycle: 'h23' });
export function dublinHour(d) {
  const p = DUBLIN_FMT.formatToParts(d).find((x) => x.type === 'hour');
  return Number(p && p.value);
}
const active = (d) => { const h = dublinHour(d); return h >= ACTIVE_FROM && h < ACTIVE_TO; };

/** Start of the span ending at now that holds activeH hours of Dublin daytime (night hours do not count). */
export function activeWindowStart(now, activeH, stepMin = 5) {
  const need = activeH * 60;
  const limit = now.getTime() - (activeH * 3 + 48) * 3600 * 1000;
  let t = now.getTime(), got = 0;
  while (got < need && t > limit) {
    t -= stepMin * 60 * 1000;
    if (active(new Date(t))) got += stepMin;
  }
  return new Date(t);
}

async function noApplications(q, now, switchAt) {
  if (!switchAt || now < switchAt) return before(switchAt);
  if (!active(now)) return { status: OK, count: 0, message: 'quiet hours (22:00-07:00 Europe/Dublin): not checked' };
  const start = activeWindowStart(now, QUIET_H);
  if (start < switchAt) return { status: OK, count: 0, message: `fewer than ${QUIET_H} daytime h since the live switch: not checked` };
  const n = await count(q, "SELECT COUNT(*) AS n FROM applications WHERE source = 'apply' AND julianday(created_at) >= julianday(?1) AND julianday(created_at) <= julianday(?2)", [iso(start), iso(now)]);
  return { status: n === 0 ? ALERT : OK, count: n, message: `${n} applications made on the new site in the last ${QUIET_H} daytime h` };
}

async function signinLinks(q, now, switchAt) {
  if (!switchAt || now < switchAt) return before(switchAt);
  const start = new Date(Math.max(switchAt.getTime(), hoursAgo(now, SIGNIN_WINDOW_H).getTime()));
  const rows = await q("SELECT COUNT(*) AS issued, COALESCE(SUM(used_at IS NOT NULL), 0) AS used FROM account_login_tokens WHERE purpose = 'sign_in' AND julianday(created_at) >= julianday(?1) AND julianday(created_at) <= julianday(?2)", [iso(start), iso(now)]);
  if (!rows.length || !('issued' in rows[0]) || !('used' in rows[0])) throw new CheckError('count query returned no row');
  const issued = Number(rows[0].issued || 0), used = Number(rows[0].used || 0);
  const bad = issued >= SIGNIN_MIN_ISSUED && used < SIGNIN_MIN_USED_SHARE * issued;
  return { status: bad ? ALERT : OK, count: issued, message: `${issued} sign-in links issued, ${used} used in the last ${SIGNIN_WINDOW_H} h (alert at >= ${SIGNIN_MIN_ISSUED} issued and < 20% used)` };
}

function parseCtDate(s) {
  const v = String(s || '');
  const t = Date.parse(/[zZ]|[+-]\d\d:?\d\d$/.test(v) ? v : v + 'Z');
  return Number.isFinite(t) ? t : null;
}

/** Latest not_after (ms) in the crt.sh CT log for a certificate naming host exactly or as *.<parent>. */
async function ctNotAfter(host, fetchImpl) {
  const url = `https://crt.sh/?q=${encodeURIComponent(host)}&output=json&exclude=expired`;
  let rows;
  try {
    const r = await fetchImpl(url, { headers: { 'User-Agent': 'greenjobs-ops/1.0', Accept: 'application/json' }, signal: AbortSignal.timeout(CT_TIMEOUT_MS) });
    if (!r.ok) throw new CheckError(`crt.sh HTTP ${r.status}`);
    rows = await r.json();
  } catch (e) {
    if (e instanceof CheckError) throw e;
    throw new CheckError(`crt.sh failed: ${e && e.name === 'TimeoutError' ? 'timeout' : 'network'}`);
  }
  if (!Array.isArray(rows)) throw new CheckError('crt.sh answer was not a list');
  const names = new Set([host]);
  if (host.includes('.')) names.add('*.' + host.split('.').slice(1).join('.'));
  let best = null;
  for (const row of rows) {
    if (!row || typeof row !== 'object') continue;
    const listed = String(row.name_value || '').split('\n').map((n) => n.trim().toLowerCase());
    if (!listed.some((n) => names.has(n))) continue;
    const na = parseCtDate(row.not_after);
    if (na !== null && (best === null || na > best)) best = na;
  }
  if (best === null) throw new CheckError('no matching certificate in the CT log');
  return best;
}

async function certExpiry(now, fetchImpl) {
  const low = [], unreachable = [], left = [];
  const res = await Promise.all(CERT_HOSTS.map(async (h) => {
    try { return { h, na: await ctNotAfter(h, fetchImpl) }; } catch (e) { return { h, err: e instanceof CheckError ? e.message : 'error' }; }
  }));
  for (const r of res) {
    if (r.err) { unreachable.push(`${r.h} (${r.err})`); continue; }
    const d = (r.na - now.getTime()) / 86400000;
    left.push(d);
    if (d < CERT_MIN_DAYS) low.push(`${r.h} ${Math.trunc(d)} d`);
  }
  const parts = [`${CERT_HOSTS.length} hosts (CT log)`, left.length ? `min ${Math.trunc(Math.min(...left))} d left` : 'no certificate read'];
  if (low.length) parts.push(`under ${CERT_MIN_DAYS} d: ${low.join(', ')}`);
  if (unreachable.length) parts.push(`unreachable: ${unreachable.join(', ')}`);
  return { status: low.length ? ALERT : unreachable.length ? UNKNOWN : OK, count: low.length, message: parts.join('; ') };
}

export function knownNow(now, list = KNOWN_FAILURES) {
  return new Set(list.filter((k) => now.getTime() < Date.parse(k.until)).map((k) => k.check));
}

function telegramConfig(env) {
  const token = String(env.TELEGRAM_BOT_TOKEN || ''), chat = String(env.TELEGRAM_CHAT_ID || '');
  if (!token || !chat) return null;
  if (!TG_TOKEN_RE.test(token) || !TG_CHAT_RE.test(chat)) {
    console.error('monitor: telegram secrets malformed, not used');
    return null;
  }
  return { token, chat };
}

async function telegram(tg, text, fetchImpl) {
  try {
    const r = await fetchImpl('https://api.telegram.org/bot' + tg.token + '/sendMessage', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ chat_id: tg.chat, text: text.slice(0, 3500), disable_web_page_preview: true }),
      signal: AbortSignal.timeout(TG_TIMEOUT_MS),
    });
    if (!r.ok) { console.error('monitor: telegram HTTP', r.status); return false; }
    return true;
  } catch (e) {
    console.error('monitor: telegram failed', e && e.name === 'TimeoutError' ? 'timeout' : 'network'); // never the URL: it holds the token
    return false;
  }
}

const SQL_ROW = 'INSERT OR IGNORE INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)';
const writeRow = (db, now, action, entityId, requestId, detail) =>
  db.prepare(SQL_ROW).bind(iso(now), 'system', action, 'monitor', entityId, requestId, JSON.stringify(detail || {})).run();

async function lastRow(db, requestId, action) {
  return db.prepare('SELECT at, detail_json FROM audit_log WHERE request_id = ?1 AND action = ?2 ORDER BY id DESC LIMIT 1').bind(requestId, action).first();
}

/** Returns {skipped:true[, reason]} when off or off-tick, else a counts-only summary. Never throws. */
export async function runMonitor(env, { fetchImpl = (...a) => fetch(...a), mailer = null, now }) {
  if (env.MONITOR_ENABLED !== '1') return { skipped: true };
  if (now.getUTCMinutes() % EVERY_MIN !== 0) return { skipped: true, reason: 'not_this_tick' };
  const db = env.DB;
  const switchAt = parseSwitchAt(env);
  let prev = {}, stateLost = false;
  if (db) {
    try {
      const row = await lastRow(db, 'monitor.state', 'monitor.run');
      prev = row ? JSON.parse(row.detail_json || '{}') : {};
    } catch {
      // D1 itself failing: the streak cannot be read back, so a check that cannot run now counts as blind at once.
      console.error('monitor: state read failed');
      stateLost = true;
    }
  }
  const streak = stateLost ? Object.fromEntries(CHECKS.map((n) => [n, BLIND_AFTER - 1])) : { ...(prev.streak || {}) };
  const prevSupp = Number.isInteger(prev.suppression_total) ? prev.suppression_total : null;
  const certDue = now.getUTCMinutes() < EVERY_MIN || !prev.cert_at || now.getTime() - Date.parse(prev.cert_at) >= 3600 * 1000;
  const q = db ? reader(db) : null;
  const runners = {
    failed_deliveries: () => failedDeliveries(q, now),
    dry_run_after_switch: () => dryRunAfterSwitch(q, now, switchAt),
    mail_caps: () => mailCaps(q, now, prevSupp),
    cert_expiry: () => certExpiry(now, fetchImpl),
    no_applications: () => noApplications(q, now, switchAt),
    signin_links: () => signinLinks(q, now, switchAt),
  };
  const known = knownNow(now);
  const results = {};
  for (const name of CHECKS) {
    if (name === 'cert_expiry' && !certDue) { results[name] = { status: 'not_due', count: 0, message: 'checked hourly' }; continue; }
    let r, countsToBlind = true;
    if (!q && DB_CHECKS.has(name)) r = { status: UNKNOWN, message: 'cannot run: no DB binding' };
    else {
      try {
        r = await runners[name]();
      } catch (e) {
        if (e instanceof MissingTable) { r = { status: UNKNOWN, message: 'a table this check reads does not exist in this database' }; countsToBlind = false; }
        else r = { status: UNKNOWN, message: `cannot run: ${e instanceof CheckError ? e.message : 'error'}` };
      }
    }
    streak[name] = r.status === UNKNOWN && countsToBlind ? (streak[name] || 0) + 1 : 0;
    if (r.status === UNKNOWN && streak[name] >= BLIND_AFTER) r = { ...r, status: ALERT, blind: true, message: `monitor blind: ${name} (${streak[name]} runs could not check)` };
    else if (r.status === ALERT && known.has(name)) r = { ...r, status: NOTE, message: r.message + ' (known failure, downgraded)' };
    results[name] = r;
  }

  const hour = iso(now).slice(0, 13);
  const alerts = CHECKS.filter((n) => results[n].status === ALERT);
  const fresh = [];
  if (db) {
    for (const n of alerts) {
      const key = `${n}@${hour}`;
      try {
        const seen = await db.prepare('SELECT 1 AS x FROM audit_log WHERE request_id = ?1 AND action = ?2 LIMIT 1').bind(`monitor.alert:${key}`, 'monitor.alert').first();
        if (seen) continue;
        const detail = { check: n, status: ALERT, count: Number(results[n].count || 0), blind: !!results[n].blind };
        if (mailer) {
          await mailer.opsAlert(env, db, {
            action: 'monitor.alert', entity: 'monitor', key, detail,
            email: { subject: `GreenJobs monitor: ${n}`, text: [`${n}: ${results[n].message}`, `Checked: ${iso(now)}`, 'The Worker cron checks every 10 minutes; one alert per check per hour.'].join('\n') },
          }, now);
        } else {
          await writeRow(db, now, 'monitor.alert', key, `monitor.alert:${key}`, detail);
        }
        fresh.push(n);
      } catch {
        console.error('monitor: alert row failed', n);
        fresh.push(n); // cannot dedupe: alert anyway (fail loud), at most once per tick
      }
    }
  } else {
    fresh.push(...alerts); // no DB: nothing to dedupe against
  }
  for (const n of alerts) console.error('monitor: alert', n, results[n].count ?? '');

  const tg = telegramConfig(env);
  let telegramState = 'none', heartbeat = 'not_due';
  if (fresh.length) {
    const line = 'GreenJobs monitor ALERT: ' + fresh.map((n) => (results[n].blind ? `monitor blind: ${n}` : `${n}: ${results[n].message}`)).join('; ');
    telegramState = tg ? ((await telegram(tg, line, fetchImpl)) ? 'sent' : 'failed') : 'not_configured';
    if (db && telegramState !== 'failed') {
      try { await writeRow(db, now, 'monitor.heartbeat', iso(now), 'monitor.heartbeat', { covered_by_alert: true }); heartbeat = 'covered_by_alert'; } catch { /* the next tick retries */ }
    }
  } else if (db) {
    const hbH = Number(env.MONITOR_HEARTBEAT_HOURS) > 0 ? Number(env.MONITOR_HEARTBEAT_HOURS) : 24;
    let last = null;
    try { last = await lastRow(db, 'monitor.heartbeat', 'monitor.heartbeat'); } catch { console.error('monitor: heartbeat read failed'); }
    if (!last || now.getTime() - Date.parse(last.at) >= hbH * 3600 * 1000) {
      const okN = CHECKS.filter((n) => [OK, NOTE, 'not_due'].includes(results[n].status)).length;
      const line = `GreenJobs monitor alive: ${okN}/${CHECKS.length} checks ok at ${iso(now)}`;
      telegramState = tg ? ((await telegram(tg, line, fetchImpl)) ? 'sent' : 'failed') : 'not_configured';
      if (telegramState !== 'failed') {
        try { await writeRow(db, now, 'monitor.heartbeat', iso(now), 'monitor.heartbeat', { ok: okN, of: CHECKS.length }); heartbeat = 'sent'; } catch { console.error('monitor: heartbeat row failed'); }
      } else heartbeat = 'send_failed';
    }
  }

  if (db) {
    const state = {
      streak,
      suppression_total: Number.isInteger(results.mail_caps.suppression_total) ? results.mail_caps.suppression_total : prevSupp,
      cert_at: certDue ? iso(now) : prev.cert_at || null,
      status: Object.fromEntries(CHECKS.map((n) => [n, results[n].status])),
    };
    try { await writeRow(db, now, 'monitor.run', iso(now).slice(0, 16), 'monitor.state', state); } catch { console.error('monitor: state write failed'); }
  }
  return {
    at: iso(now),
    checks: Object.fromEntries(CHECKS.map((n) => [n, { status: results[n].status, count: Number(results[n].count || 0) }])),
    alerts: alerts.length,
    new_alerts: fresh.length,
    telegram: telegramState,
    heartbeat,
  };
}
