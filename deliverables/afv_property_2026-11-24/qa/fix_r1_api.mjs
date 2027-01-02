#!/usr/bin/env node
// AFV fix round 1: API suite against local `wrangler pages dev` instances (never production: it writes rows).
// Instances (see HANDOFF runbook "Local test"):
//   A  --base   AFV_DEV=1, TOKEN_SECRET, IP_SALT, TURNSTILE_SECRET=1x0000000000000000000000000000000AA (always passes),
//               ENQUIRY_RATE_MAX=14, TELEGRAM_* -> mock on 127.0.0.1:8799, MOCK_EMAIL=ok
//   B  --bad    same but TURNSTILE_SECRET=2x0000000000000000000000000000000AA (always fails)
//   C  --nosec  no TOKEN_SECRET / IP_SALT / TURNSTILE_SECRET and no AFV_DEV (production-like misconfiguration)
// usage: node qa/fix_r1_api.mjs --base http://127.0.0.1:8791 --bad http://127.0.0.1:8789 --nosec http://127.0.0.1:8790 --mock http://127.0.0.1:8799 --state <persist dir> [--json out.json]
import { spawnSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > -1 ? process.argv[i + 1] : d; };
const A = arg('--base', 'http://127.0.0.1:8791'), B = arg('--bad', 'http://127.0.0.1:8789'), C = arg('--nosec', 'http://127.0.0.1:8790');
const MOCK = arg('--mock', 'http://127.0.0.1:8799'), STATE = arg('--state', null);
const SITE = resolve(dirname(fileURLToPath(import.meta.url)), '..', 'site');
const DUMMY = 'XXXX.DUMMY.TOKEN.XXXX';
const RUN = Date.now().toString(36);
const results = []; let fails = 0;
const ok = (name, pass, detail = '') => { results.push({ name, pass: !!pass, detail }); if (!pass) fails++; console.log(`${pass ? 'PASS' : 'FAIL'}  ${name}${detail ? `  (${detail})` : ''}`); };
const post = async (base, path, body, type = 'json') => {
  const r = await fetch(base + path, { method: 'POST', headers: { 'content-type': type === 'json' ? 'application/json' : 'application/x-www-form-urlencoded', referer: `${base}/contact` }, body: type === 'json' ? JSON.stringify(body) : new URLSearchParams(body).toString() });
  const t = await r.text(); let j = null; try { j = JSON.parse(t); } catch {}
  return { status: r.status, j, t, h: r.headers };
};
const sql = (q) => {
  const r = spawnSync('npx', ['wrangler', 'd1', 'execute', 'afv-enquiries', '--local', ...(STATE ? ['--persist-to', STATE] : []), '--json', '--command', q], { cwd: SITE, encoding: 'utf8' });
  try { return JSON.parse(r.stdout)[0].results; } catch { console.error(r.stdout, r.stderr); return null; }
};
const enq = (over = {}) => ({ name: 'QA Tester', email: `qa+${RUN}@example.com`, category: 'selling', message: 'test', page: `/qa-${RUN}`, session_key: `s-${RUN}-${Math.random()}`, turnstile: DUMMY, ...over });
const mockMsgs = async () => (await fetch(`${MOCK}/msgs`)).json();
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// --- ENQUIRY_RATE_MAX clamp (pure, no server needed)
{ const { rateMax } = await import(resolve(SITE, 'lib', 'limits.js'));
  const cases = [[undefined, 6], ['', 6], ['abc', 6], ['0', 1], ['-5', 1], ['1', 1], ['3.7', 3], ['14', 14], ['20', 20], ['21', 20], ['1000', 20]];
  const bad = cases.filter(([v, want]) => rateMax({ ENQUIRY_RATE_MAX: v }) !== want);
  ok('ENQUIRY_RATE_MAX clamped to 1..20, default 6', !bad.length, bad.map(([v, w]) => `${v}->${rateMax({ ENQUIRY_RATE_MAX: v })} want ${w}`).join(' ')); }

// --- health + misconfiguration (503, never a silent fallback secret)
let r = await fetch(`${A}/api/health`); ok('health 200 + ok', r.status === 200 && (await r.json()).ok === true);
r = await post(C, '/api/enquiry', enq()); ok('no secrets: enquiry 503', r.status === 503, `got ${r.status}`);
r = await post(C, '/api/callback', { id: 1, token: 'x', phone: '07700 900000' }); ok('no secrets: callback 503', r.status === 503, `got ${r.status}`);
r = await post(C, '/api/event', { name: 'page_view', page: '/' }); ok('no secrets: event 503', r.status === 503, `got ${r.status}`);

// --- Turnstile
r = await post(B, '/api/enquiry', enq()); ok('turnstile failing token rejected 403', r.status === 403, `got ${r.status}`);
r = await post(A, '/api/enquiry', enq({ turnstile: '' })); ok('turnstile missing token rejected 403', r.status === 403, `got ${r.status}`);
await fetch(`${MOCK}/reset`);
const s1 = enq({ page: `/qa-${RUN}-a` });
r = await post(A, '/api/enquiry', s1); ok('turnstile pass + step 1 saved', r.status === 200 && r.j.ok && r.j.id > 0, JSON.stringify(r.j));
const id1 = r.j.id, tok1 = r.j.token;

// --- dedupe on session_key
r = await post(A, '/api/enquiry', s1); ok('same session + same content -> same id', r.j.id === id1 && r.j.duplicate === true);
r = await post(A, '/api/enquiry', { ...s1, message: 'a second, different message' }); ok('same session + new message -> new row', r.j.ok && r.j.id !== id1);
r = await post(A, '/api/enquiry', { ...s1, session_key: `s-${RUN}-other` }); ok('new session + same content -> new row', r.j.ok && r.j.id !== id1);

// --- consent stored
r = await post(A, '/api/enquiry', enq({ followup_consent: true, page: `/qa-${RUN}-consent` })); const idC = r.j.id;
r = await post(A, '/api/enquiry', enq({ followup_consent: false, page: `/qa-${RUN}-noconsent` })); const idN = r.j.id;
// --- repossession PRIORITY in both channels
r = await post(A, '/api/enquiry', enq({ category: 'repossession', page: `/qa-${RUN}-repo` })); const idR = r.j.id;
await sleep(1500);
let msgs = await mockMsgs();
ok('step-1 alert sent to Telegram', msgs.some((m) => m.includes(`#${id1}`)));
ok('repossession alert flagged PRIORITY on Telegram', msgs.some((m) => m.startsWith('PRIORITY') && m.includes(`#${idR}`)));
// --- Telegram failure -> email fallback + failed_alerts row
await fetch(`${MOCK}/fail?on=1`);
r = await post(A, '/api/enquiry', enq({ page: `/qa-${RUN}-tgfail` })); const idF = r.j.id;
await sleep(1500);
await fetch(`${MOCK}/fail?on=0`);

// --- no-JS form posts (form-encoded) get HTML answers, never a GET URL
r = await post(A, '/api/enquiry', { name: 'QA NoJS', email: `nojs+${RUN}@example.com`, category: 'buying', message: 'no js', 'cf-turnstile-response': DUMMY }, 'form');
const m = /name="id" value="(\d+)".*name="token" value="([0-9a-f]+)"/s.exec(r.t || '');
ok('no-JS step 1 -> HTML with callback form', r.status === 200 && /text\/html/.test(r.h.get('content-type')) && !!m);
if (m) { r = await post(A, '/api/callback', { id: m[1], token: m[2], phone: '07700 900008', best_time: 'Any time' }, 'form'); ok('no-JS callback -> HTML confirmation', /text\/html/.test(r.h.get('content-type')) && r.status === 200 && /Callback requested/.test(r.t)); }
r = await post(A, '/api/enquiry', { name: 'QA NoJS', email: `nojs2+${RUN}@example.com`, category: 'buying' }, 'form');
ok('no-JS without Turnstile token -> 403 HTML explaining JavaScript is needed', r.status === 403 && /JavaScript/.test(r.t));

// --- callback: cap 3 writes per enquiry, 1 alert email, per-IP limit 5/hour
const cb = (id, token, phone, best = 'Any time') => post(A, '/api/callback', { id, token, phone, best_time: best });
r = await cb(id1, 'bad-token', '07700 900001'); ok('callback bad token 403', r.status === 403);
r = await cb(id1, tok1, '12'); ok('callback bad phone 422', r.status === 422);
r = await cb(id1, tok1, '07700 900001'); ok('callback created', r.j && r.j.ok && !r.j.duplicate);
r = await cb(id1, tok1, '07700 900001'); ok('identical callback -> duplicate, no alert', r.j && r.j.duplicate === true);
r = await cb(id1, tok1, '07700 900002'); ok('callback change 2 accepted', r.j && r.j.ok);
r = await cb(id1, tok1, '07700 900003'); ok('callback change 3 accepted', r.j && r.j.ok);
r = await cb(id1, tok1, '07700 900004'); ok('callback change 4 rejected (max 3 per enquiry)', r.status === 429, `got ${r.status}`);
// with the no-JS callback above, one more write reaches the per-IP limit (5 writes/hour); the next is refused
const e2 = await post(A, '/api/enquiry', enq({ page: `/qa-${RUN}-cb2` })), e3 = await post(A, '/api/enquiry', enq({ page: `/qa-${RUN}-cb3` })), e4 = await post(A, '/api/enquiry', enq({ page: `/qa-${RUN}-cb4` }));
r = await cb(e2.j.id, e2.j.token, '07700 900005'); ok('callback 5th write this hour ok', r.j && r.j.ok);
r = await cb(e3.j.id, e3.j.token, '07700 900006'); ok('callback 6th write this hour -> 429 (per-IP limit 5/h)', r.status === 429, `got ${r.status}`);
void e4;

// --- events: allow-list, source, per-minute write guard
r = await post(A, '/api/event', { name: 'page_view', page: `/qa-${RUN}`, source: 'qa-src' }); ok('event page_view 200', r.status === 200);
r = await post(A, '/api/event', { name: 'form_start', page: `/qa-${RUN}`, source: 'qa-src' }); ok('event form_start 200', r.status === 200);
r = await post(A, '/api/event', { name: 'evil', page: '/' }); ok('unknown event 422', r.status === 422);
let sampled = 0; for (let i = 0; i < 25; i++) { const x = await post(A, '/api/event', { name: 'page_view', page: `/qa-${RUN}-cap` }); if (x.status === 202) sampled++; }
ok('page_view write guard samples beyond the per-minute cap', sampled > 0, `${sampled} of 25 sampled`);

// --- bounded lazy retention on insert: 55 rows older than RETENTION_DAYS -> one new enquiry deletes the oldest 50 (+ their callbacks)
if (sql(`WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 55) INSERT INTO enquiries (page, category, name, email, status, created_at) SELECT '/qa-${RUN}-old', 'selling', 'Old', 'old@example.com', 'test', '2020-01-01T00:00:00.000Z' FROM c`) !== null) {
  sql(`INSERT INTO callbacks (enquiry_id, phone) SELECT MIN(id), '07700900000' FROM enquiries WHERE page = '/qa-${RUN}-old'`);
  const firstOld = (sql(`SELECT MIN(id) AS m, MAX(id) AS x FROM enquiries WHERE page = '/qa-${RUN}-old'`) || [{}])[0];
  const lr = await post(A, '/api/enquiry', enq({ page: `/qa-${RUN}-ret` }));
  await sleep(1500);
  const left = sql(`SELECT COUNT(*) AS n, MIN(id) AS m FROM enquiries WHERE page = '/qa-${RUN}-old'`)?.[0] || {};
  const cbLeft = sql(`SELECT COUNT(*) AS n FROM callbacks WHERE enquiry_id = ${firstOld.m}`)?.[0] || {};
  ok('lazy retention: insert deletes at most 50 expired rows, oldest first', lr.status === 200 && left.n === 5 && left.m === firstOld.x - 4, JSON.stringify({ status: lr.status, left }));
  ok('lazy retention: callbacks of deleted enquiries removed', cbLeft.n === 0);
  const fresh = sql(`SELECT COUNT(*) AS n FROM enquiries WHERE page = '/qa-${RUN}-ret'`)?.[0] || {};
  ok('lazy retention keeps recent rows', fresh.n === 1);
} else ok('lazy retention: seed old rows', false, 'local sql failed');

// --- enquiry per-IP rate limit (ENQUIRY_RATE_MAX=14 on A)
let limited = false; for (let i = 0; i < 16 && !limited; i++) { const x = await post(A, '/api/enquiry', enq({ page: `/qa-${RUN}-rl${i}` })); if (x.status === 429) limited = true; }
ok('enquiry per-IP rate limit -> 429', limited);

// --- database checks
await sleep(1000);
const rows = sql(`SELECT id, followup_consent, followup_consent_version, priority, session_key IS NOT NULL AS sk, dedupe_key IS NOT NULL AS dk FROM enquiries WHERE id IN (${idC}, ${idN}, ${idR}, ${id1})`) || [];
const byId = Object.fromEntries(rows.map((x) => [x.id, x]));
ok('consent ticked stored with version', byId[idC] && byId[idC].followup_consent === 1 && byId[idC].followup_consent_version === '2026-11-24');
ok('consent unticked stored as 0', byId[idN] && byId[idN].followup_consent === 0 && byId[idN].followup_consent_version === null);
ok('repossession stored priority=1', byId[idR] && byId[idR].priority === 1);
ok('session_key + dedupe_key stored', byId[id1] && byId[id1].sk === 1 && byId[id1].dk === 1);
const cbRow = (sql(`SELECT changes, alert_emails FROM callbacks WHERE enquiry_id = ${id1}`) || [])[0] || {};
ok('callback changes=3, alert_emails=1 (email cap)', cbRow.changes === 3 && cbRow.alert_emails === 1, JSON.stringify(cbRow));
const ev = sql(`SELECT name, page FROM events WHERE page LIKE '/qa-${RUN}%'`) || [];
const n = (name, page) => ev.filter((e) => e.name === name && (!page || e.page === page)).length;
ok('callback alert emails logged once for enquiry 1', n('alert:callback:email:ok', `/qa-${RUN}-a`) === 1, `${n('alert:callback:email:ok', `/qa-${RUN}-a`)}`);
// 3 new rows were saved on this page (s1, second message, new session) plus one duplicate post, which must not email again
ok('every new normal enquiry emailed once, duplicate not emailed', n('alert:enquiry:email:ok', `/qa-${RUN}-a`) === 3, `${n('alert:enquiry:email:ok', `/qa-${RUN}-a`)}`);
ok('repossession PRIORITY also emailed', n('alert:enquiry:email:ok', `/qa-${RUN}-repo`) === 1);
ok('telegram failure -> email fallback sent', n('alert:enquiry:telegram:fail', `/qa-${RUN}-tgfail`) === 1 && n('alert:enquiry:email:ok', `/qa-${RUN}-tgfail`) === 1);
const fa = sql(`SELECT kind, channel FROM failed_alerts WHERE enquiry_id = ${idF}`) || [];
ok('failed_alerts row written for the Telegram failure', fa.some((x) => x.kind === 'enquiry' && x.channel === 'telegram'));
ok('form_complete logged with source column', n('form_complete') >= 5);
const ec = sql(`SELECT name, source, n FROM event_counts WHERE page = '/qa-${RUN}'`) || [];
ok('event_counts aggregated with source', ec.some((x) => x.name === 'page_view' && x.source === 'qa-src') && ec.some((x) => x.name === 'form_start'));

// --- daily cap on normal enquiry emails: capped -> Telegram only; repossession and Telegram failure still email
{ const { NORMAL_EMAILS_PER_DAY: CAP } = await import(resolve(SITE, 'lib', 'limits.js'));
  const seed = `/qa-${RUN}-capseed`;
  sql(`WITH RECURSIVE c(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM c WHERE i < ${CAP}) INSERT INTO events (name, page) SELECT 'alert:enquiry:email:ok', '${seed}' FROM c`);
  const seeded = (sql(`SELECT COUNT(*) AS n FROM events WHERE page = '${seed}'`) || [])[0]?.n;
  sql(`UPDATE enquiries SET ip_hash = NULL WHERE page LIKE '/qa-${RUN}%'`); // local test database only: earlier posts used up the per-connection limit
  const c1 = await post(A, '/api/enquiry', enq({ page: `/qa-${RUN}-cap` }));
  const c2 = await post(A, '/api/enquiry', enq({ category: 'repossession', page: `/qa-${RUN}-caprepo` }));
  await sleep(1500);
  await fetch(`${MOCK}/fail?on=1`);
  const c3 = await post(A, '/api/enquiry', enq({ page: `/qa-${RUN}-capfail` }));
  await sleep(1500);
  await fetch(`${MOCK}/fail?on=0`);
  const ce = sql(`SELECT name, page FROM events WHERE page LIKE '/qa-${RUN}-cap%' AND page != '${seed}'`) || [];
  const has = (name, page) => ce.some((e) => e.name === name && e.page === `/qa-${RUN}-${page}`);
  const detail = `seeded ${seeded}, ${[c1, c2, c3].map((x) => x.status).join('/')}`;
  ok('email cap reached: normal enquiry saved, Telegram only', seeded === CAP && c1.status === 200 && has('alert:enquiry:telegram:ok', 'cap') && has('alert:enquiry:email:capped', 'cap') && !has('alert:enquiry:email:ok', 'cap'), detail);
  ok('email cap reached: repossession still emailed', has('alert:enquiry:email:ok', 'caprepo'), detail);
  ok('email cap reached: Telegram failure still emailed', has('alert:enquiry:telegram:fail', 'capfail') && has('alert:enquiry:email:ok', 'capfail'), detail);
  sql(`DELETE FROM events WHERE page = '${seed}'`);
}
// --- mail subject is always one line (header injection)
{ const src = readFileSync(resolve(SITE, 'lib', 'common.js'), 'utf8').match(/export const subjectLine = (.+);\n/);
  const subjectLine = src && (0, eval)(src[1]);
  ok('mail subject strips line breaks', !!subjectLine && subjectLine('AFV enquiry #1: Bob\r\nBcc: x@example.com') === 'AFV enquiry #1: Bob Bcc: x@example.com'); }

console.log(`\n${results.length - fails}/${results.length} pass`);
const out = arg('--json', null); if (out) writeFileSync(out, JSON.stringify({ run: RUN, at: new Date().toISOString(), pass: results.length - fails, total: results.length, results }, null, 1));
process.exit(fails ? 1 : 0);
