// GET /api/admin/signups.csv: staff-only weekly export of new marketing sign-ups (old-platform registrations, new
// registrations, newsletter form; consented, per board, deduped, unsuppressed).
import test from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, workerModule } from './helpers.mjs';

const SVC = 'svc-smoke.access';
const { listHash } = await workerModule('listmail/suppression.js');
const { lastWeek, parseSignupParams, localMidnightUtc } = await workerModule('routes/signups.js');

function sub(w, { site = 'ie', email, status = 'active', consent_at = '2026-11-03T09:00:00Z', created_at = '2026-11-03T09:00:00Z' }) {
  w.db.sqlite.prepare(`INSERT INTO newsletter_subscribers (id, site, email_norm, status, consent_at, created_at, updated_at)
    VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?6)`).run(`${site}:nl:${email}`, site, email, status, consent_at, created_at);
}

async function csv(w, qs, o = {}) {
  const r = await w.fetch(await adminRequest('GET', `/api/admin/signups.csv${qs}`, o));
  return { r, text: r.status === 200 ? await r.text() : null };
}
const rowsOf = (text) => text.trim().split('\r\n').slice(1);
const RANGE = '?site=ie&from=2026-11-02&to=2026-11-08';

async function world(env = {}) {
  return makeWorld({ ACCESS_SERVICE_TOKEN_IDS: SVC, ...env });
}

test('default range is the previous Monday..Sunday (UTC)', () => {
  assert.deepEqual(lastWeek(new Date('2026-12-07T08:00:00Z')), { from: '2026-11-30', to: '2026-12-06' }); // a Monday
  assert.deepEqual(lastWeek(new Date('2026-12-06T23:59:00Z')), { from: '2026-11-23', to: '2026-11-29' }); // a Sunday
  assert.deepEqual(lastWeek(new Date('2026-11-07T10:00:00Z')), { from: '2026-10-26', to: '2026-11-01' });
});

test('consented active rows only, headers, filename, name joined', async () => {
  const w = await world();
  sub(w, { email: 'a.one@example.com' });
  sub(w, { email: 'pending@example.com', status: 'pending', consent_at: null });
  sub(w, { email: 'gone@example.com', status: 'unsubscribed' });
  sub(w, { email: 'noconsent@example.com', consent_at: null });
  w.db.sqlite.prepare(`INSERT INTO accounts (id, email_norm, status, first_name, last_name, created_at, updated_at)
    VALUES ('acct:1', 'a.one@example.com', 'active', 'Aoife', 'Byrne', '2026-11-03T09:00:00Z', '2026-11-03T09:00:00Z')`).run();
  const { r, text } = await csv(w, RANGE);
  assert.equal(r.status, 200);
  assert.match(r.headers.get('Content-Type'), /^text\/csv/);
  assert.equal(r.headers.get('Content-Disposition'), 'attachment; filename="greenjobs-ie-signups-2026-11-02_2026-11-08.csv"');
  assert.equal(r.headers.get('Cache-Control'), 'no-store');
  assert.equal(text.split('\r\n')[0], 'email,name,site,signed_up_at');
  assert.deepEqual(rowsOf(text), ['a.one@example.com,Aoife Byrne,ie,2026-11-03 09:00']);
});

test('site isolation: the uk file never carries an ie row', async () => {
  const w = await world();
  sub(w, { email: 'ie.only@example.com' });
  sub(w, { site: 'uk', email: 'uk.only@example.com' });
  const ie = await csv(w, RANGE);
  const uk = await csv(w, '?site=uk&from=2026-11-02&to=2026-11-08');
  assert.deepEqual(rowsOf(ie.text).map((x) => x.split(',')[0]), ['ie.only@example.com']);
  assert.deepEqual(rowsOf(uk.text).map((x) => x.split(',')[0]), ['uk.only@example.com']);
});

test('suppressed addresses are excluded (mail_suppression any/all board and list_suppression)', async () => {
  const w = await world();
  for (const e of ['keep@example.com', 'bounce@example.com', 'nl@example.com', 'listsup@example.com', 'otherboard@example.com']) sub(w, { email: e });
  const ins = w.db.sqlite.prepare(`INSERT INTO mail_suppression (site, email_hash, scope, reason, origin, created_at) VALUES (?1, ?2, ?3, ?4, 'staff', '2026-11-01T00:00:00Z')`);
  ins.run('all', await listHash('bounce@example.com'), 'all', 'hard_bounce');
  ins.run('ie', await listHash('nl@example.com'), 'newsletter', 'unsubscribe');
  ins.run('uk', await listHash('otherboard@example.com'), 'newsletter', 'unsubscribe'); // the uk board only: still exported on ie
  w.db.sqlite.prepare(`INSERT INTO list_suppression (site, email_hash, reason, created_at) VALUES ('ie', ?1, 'newsletter_unsubscribed', '2026-11-01T00:00:00Z')`)
    .run(await listHash('listsup@example.com'));
  const { text } = await csv(w, RANGE);
  assert.deepEqual(rowsOf(text).map((x) => x.split(',')[0]).sort(), ['keep@example.com', 'otherboard@example.com']);
});

test('date bounds are inclusive local days; rows sorted by signed_up_at', async () => {
  const w = await world();
  sub(w, { email: 'before@example.com', consent_at: '2026-11-01T23:59:59Z' });
  sub(w, { email: 'first@example.com', consent_at: '2026-11-02T00:00:00Z' });
  sub(w, { email: 'last@example.com', consent_at: '2026-11-08T23:59:59Z' });
  sub(w, { email: 'after@example.com', consent_at: '2026-11-09T00:00:00Z' });
  sub(w, { email: 'spaced@example.com', consent_at: '2026-11-02 08:00:00' }); // import-style stamp, first day
  const { text } = await csv(w, RANGE);
  assert.deepEqual(rowsOf(text).map((x) => x.split(',')[0]), ['first@example.com', 'spaced@example.com', 'last@example.com']);
});

test('CSV injection in a name is neutralised', async () => {
  const w = await world();
  sub(w, { email: 'evil@example.com' });
  w.db.sqlite.prepare(`INSERT INTO accounts (id, email_norm, status, first_name, last_name, created_at, updated_at)
    VALUES ('acct:2', 'evil@example.com', 'active', '=cmd|''/c calc''!A1', NULL, '2026-11-03T09:00:00Z', '2026-11-03T09:00:00Z')`).run();
  const { text } = await csv(w, RANGE);
  const name = rowsOf(text)[0].split(',')[1];
  assert.ok(name.startsWith("'="), name);
});

test('empty range returns the header only; params validated; range capped at 92 days', async () => {
  const w = await world();
  const { r, text } = await csv(w, RANGE);
  assert.equal(r.status, 200);
  assert.equal(text, 'email,name,site,signed_up_at\r\n');
  for (const qs of ['?site=fr', '?site=ie&from=2026-13-01', '?site=ie&from=2026-02-30&to=2026-03-01', '?site=ie&from=2026-11-08&to=2026-11-02',
    '?site=ie&from=2026-01-01&to=2026-04-03', '?site=ie&to=x']) {
    assert.equal((await csv(w, qs)).r.status, 400, qs);
  }
  assert.equal((await csv(w, '?site=ie&from=2026-01-01&to=2026-04-02')).r.status, 200); // exactly 92 days
  // no params: host board + last week
  const d = await csv(w, '');
  assert.equal(d.r.headers.get('Content-Disposition'), 'attachment; filename="greenjobs-ie-signups-2026-10-26_2026-11-01.csv"');
  assert.ok(parseSignupParams(new URL('https://x/?site=uk'), 'ie', new Date('2026-12-07T00:00:00Z')).ok);
});

test('paginates past one D1 page', async () => {
  const w = await world();
  for (let i = 0; i < 1203; i++) sub(w, { email: `p${String(i).padStart(4, '0')}@example.com`, consent_at: '2026-11-04T10:00:00Z' });
  const { text } = await csv(w, RANGE);
  assert.equal(rowsOf(text).length, 1203);
  assert.equal(new Set(rowsOf(text)).size, 1203);
});

test('non-staff 401/403 and service token 403; no address in logs', async () => {
  const w = await world();
  sub(w, { email: 'secret.person@example.com' });
  assert.equal((await csv(w, RANGE, { token: null })).r.status, 401);
  const outsider = (await csv(w, RANGE, { claims: { email: 'someone@evil.example' } })).r.status;
  assert.equal(outsider, 403); // signed in via Access but not on STAFF_EMAILS
  assert.equal((await csv(w, RANGE, { claims: { email: undefined, sub: '', common_name: SVC } })).r.status, 403);
  const logs = [];
  const orig = console.log;
  console.log = (...a) => logs.push(a.join(' '));
  try {
    assert.equal((await csv(w, RANGE)).r.status, 200);
  } finally {
    console.log = orig;
  }
  assert.ok(logs.some((l) => l.includes('admin.signups_export')));
  assert.ok(!logs.some((l) => l.includes('secret.person')));
});

test('staff console shows the card with last week defaults; the employer page builder does not', async () => {
  const w = await world();
  const html = await (await w.fetch(await adminRequest('GET', '/admin/'))).text();
  assert.match(html, /Download new sign-ups/);
  assert.match(html, /action="\/api\/admin\/signups\.csv"/);
  assert.match(html, /name="from" value="2026-10-26"/);
  assert.match(html, /name="to" value="2026-11-01"/);
  const { consoleHtml } = await workerModule('routes/console.js');
  assert.doesNotMatch(await consoleHtml('ie', 'x@example.com').text(), /signups/);
});

test('week bounds follow Irish/UK local time (IST/BST in summer, GMT in winter)', async () => {
  assert.equal(localMidnightUtc(Date.parse('2026-07-06T00:00:00Z')), '2026-07-05 23:00:00'); // IST = UTC+1
  assert.equal(localMidnightUtc(Date.parse('2026-12-07T00:00:00Z')), '2026-12-07 00:00:00'); // GMT
  assert.deepEqual(lastWeek(new Date('2026-07-05T23:30:00Z')), { from: '2026-06-29', to: '2026-07-05' }); // 00:30 Mon IST
  const w = await world();
  sub(w, { email: 'mon.early@example.com', consent_at: '2026-07-05T23:30:00Z' }); // Mon 6 Jul 00:30 IST
  sub(w, { email: 'sun.late@example.com', consent_at: '2026-07-05T22:30:00Z' }); // Sun 5 Jul 23:30 IST
  sub(w, { email: 'import.style@example.com', consent_at: '2026-07-08 10:15' });
  const { r, text } = await csv(w, '?site=ie&from=2026-07-06&to=2026-07-12');
  assert.equal(r.status, 200);
  const emails = rowsOf(text).map((l) => l.split(',')[0]).sort();
  assert.deepEqual(emails, ['import.style@example.com', 'mon.early@example.com']);
});

test('body starts with a UTF-8 BOM so Excel shows accented names', async () => {
  const w = await world();
  sub(w, { email: 'a@example.com' });
  const r = await w.fetch(await adminRequest('GET', `/api/admin/signups.csv${RANGE}`));
  const bytes = new Uint8Array(await r.arrayBuffer());
  assert.deepEqual([...bytes.slice(0, 3)], [0xef, 0xbb, 0xbf]);
});

// --- all three sources ----------------------------------------------------------------------------------------------

let acctN = 0;
function account(w, { email, first = null, last = null, status = 'active', deleted_at = null }) {
  const id = `acct:${String(++acctN).padStart(24, '0')}`;
  w.db.sqlite.prepare(`INSERT INTO accounts (id, email_norm, status, first_name, last_name, created_at, updated_at, deleted_at)
    VALUES (?1, ?2, ?3, ?4, ?5, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z', ?6)`).run(id, email, status, first, last, deleted_at);
  return id;
}
/** Old-platform registration as migrated: one account_profile_fields row per column. */
function oldReg(w, { site = 'ie', email, registered, marketing = 'True', consent = 'YES', tag, fields: extra = {}, ...a }) {
  const id = account(w, { email, ...a });
  const ins = w.db.sqlite.prepare(`INSERT INTO account_profile_fields (account_id, site, field, value, origin, updated_at)
    VALUES (?1, ?2, ?3, ?4, 'import', '2026-11-22T00:00:00Z')`);
  const fields = { registered, site_tag: tag || (site === 'ie' ? 'GRJ2' : 'GJUK'), marketing, consent, ...extra };
  for (const [f, v] of Object.entries(fields)) if (v !== null) ins.run(id, site, f, v);
  return id;
}
function newReg(w, { site = 'ie', email, kind = 'candidate', marketing = 1, consent_at = '2026-12-02T10:00:00Z', ...a }) {
  const id = account(w, { email, ...a });
  w.db.sqlite.prepare(`INSERT INTO account_registrations (account_id, site, kind, marketing_consent, consent_at, privacy_ack_at, created_at, updated_at)
    VALUES (?1, ?2, ?3, ?4, ?5, ?5, ?5, ?5)`).run(id, site, kind, marketing, consent_at);
  return id;
}
const WEEK = '?site=ie&from=2026-11-30&to=2026-12-06';
const rowMap = (text) => Object.fromEntries(rowsOf(text).map((l) => { const c = l.split(','); return [c[0], c.slice(1).join(',')]; }));

test('old-platform registrations: R8a consent, site tag, active accounts, DD/MM range across a month boundary', async () => {
  const w = await world();
  oldReg(w, { email: 'first.day@example.com', first: 'Siobhán', last: 'Ní Bhriain', registered: '30/11/2026 00:00:01' });
  oldReg(w, { email: 'month.edge@example.com', registered: '01/12/2026 23:59:59' });
  oldReg(w, { email: 'last.day@example.com', registered: '06/12/2026 23:59:59' });
  oldReg(w, { email: 'before@example.com', registered: '29/11/2026 23:59:59' });
  oldReg(w, { email: 'after@example.com', registered: '07/12/2026 00:00:00' });
  oldReg(w, { email: 'lexical.trap@example.com', registered: '05/01/2026 10:00:00' }); // sorts inside 30/11..06/12 as text
  oldReg(w, { email: 'other.year@example.com', registered: '02/12/2025 10:00:00' });
  oldReg(w, { email: 'no.marketing@example.com', registered: '02/12/2026 10:00:00', marketing: 'False' });
  oldReg(w, { email: 'no.consent@example.com', registered: '02/12/2026 10:00:00', consent: 'NO' });
  oldReg(w, { email: 'missing.consent@example.com', registered: '02/12/2026 10:00:00', consent: null });
  oldReg(w, { email: 'uk.tag@example.com', registered: '02/12/2026 10:00:00', tag: 'GJUK' });
  oldReg(w, { email: 'deleted@example.com', registered: '02/12/2026 10:00:00', deleted_at: '2026-12-01T00:00:00Z' });
  oldReg(w, { email: 'recovery@example.com', registered: '02/12/2026 10:00:00', status: 'needs_recovery' });
  const { r, text } = await csv(w, WEEK);
  assert.equal(r.status, 200);
  assert.deepEqual(rowsOf(text), [
    'first.day@example.com,Siobhán Ní Bhriain,ie,2026-11-30 00:00',
    'month.edge@example.com,,ie,2026-12-01 23:59',
    'last.day@example.com,,ie,2026-12-06 23:59',
  ]);
  const uk = await csv(w, '?site=uk&from=2026-11-30&to=2026-12-06');
  assert.deepEqual(rowsOf(uk.text), ['uk.tag@example.com,,uk,2026-12-02 10:00']);
});

test('new-platform registrations: marketing_consent=1 only, local week bounds, active accounts', async () => {
  const w = await world();
  newReg(w, { email: 'cand@example.com', first: 'Cian', consent_at: '2026-12-02T10:00:00Z' });
  newReg(w, { email: 'monday@example.com', consent_at: '2026-11-30T00:00:00Z' });
  newReg(w, { email: 'emp@example.com', kind: 'employer', marketing: 0 }); // register.js stores employers with 0
  newReg(w, { email: 'no.marketing@example.com', marketing: 0 });
  newReg(w, { email: 'other.board@example.com', site: 'uk' });
  newReg(w, { email: 'late@example.com', consent_at: '2026-12-07T00:00:00Z' });
  newReg(w, { email: 'early@example.com', consent_at: '2026-11-29T23:59:59Z' });
  newReg(w, { email: 'deleted@example.com', deleted_at: '2026-12-03T00:00:00Z' });
  const { text } = await csv(w, WEEK);
  assert.deepEqual(rowsOf(text), ['monday@example.com,,ie,2026-11-30 00:00', 'cand@example.com,Cian,ie,2026-12-02 10:00']);
});

test('one row per address across all three sources (case-insensitive), earliest sign-up kept, then suppression', async () => {
  const w = await world();
  oldReg(w, { email: 'all.three@example.com', first: 'Órla', registered: '03/12/2026 09:15:00' });
  sub(w, { email: 'all.three@example.com', consent_at: '2026-12-01T08:00:00Z' });
  newReg(w, { email: 'reg.and.nl@example.com', consent_at: '2026-12-04T12:30:00Z' });
  sub(w, { email: 'reg.and.nl@example.com', consent_at: '2026-12-04T12:30:00Z' });
  oldReg(w, { email: 'old.only@example.com', registered: '05/12/2026 18:00:00' });
  sub(w, { email: 'nl.only@example.com', consent_at: '2026-12-06T23:30:00Z' });
  sub(w, { email: 'Mixed.Case@Example.com', consent_at: '2026-12-02T10:00:00Z' });
  oldReg(w, { email: 'mixed.case@example.com', registered: '02/12/2026 11:00:00' });
  oldReg(w, { email: 'suppressed.old@example.com', registered: '02/12/2026 11:00:00' });
  newReg(w, { email: 'suppressed.reg@example.com' });
  const ins = w.db.sqlite.prepare(`INSERT INTO mail_suppression (site, email_hash, scope, reason, origin, created_at) VALUES (?1, ?2, ?3, ?4, 'staff', '2026-11-01T00:00:00Z')`);
  ins.run('ie', await listHash('suppressed.old@example.com'), 'newsletter', 'unsubscribe');
  ins.run('all', await listHash('suppressed.reg@example.com'), 'all', 'hard_bounce');
  const { text } = await csv(w, WEEK);
  assert.deepEqual(rowsOf(text), [
    'all.three@example.com,Órla,ie,2026-12-01 08:00',
    'mixed.case@example.com,,ie,2026-12-02 10:00',
    'reg.and.nl@example.com,,ie,2026-12-04 12:30',
    'old.only@example.com,,ie,2026-12-05 18:00',
    'nl.only@example.com,,ie,2026-12-06 23:30',
  ]);
});

test('summer week: new rows shown in Irish local time, old rows as recorded', async () => {
  const w = await world();
  newReg(w, { email: 'ist@example.com', consent_at: '2026-07-05T23:30:00Z' }); // Mon 6 Jul 00:30 IST
  oldReg(w, { email: 'old.summer@example.com', registered: '06/07/2026 00:10:00' });
  const { text } = await csv(w, '?site=ie&from=2026-07-06&to=2026-07-12');
  assert.deepEqual(rowsOf(text), ['old.summer@example.com,,ie,2026-07-06 00:10', 'ist@example.com,,ie,2026-07-06 00:30']);
});

test('empty week with every source present elsewhere: header only', async () => {
  const w = await world();
  oldReg(w, { email: 'old@example.com', registered: '23/11/2026 10:00:00' });
  newReg(w, { email: 'reg@example.com', consent_at: '2026-11-24T10:00:00Z' });
  sub(w, { email: 'nl@example.com', consent_at: '2026-11-25T10:00:00Z' });
  const { r, text } = await csv(w, WEEK);
  assert.equal(r.status, 200);
  assert.equal(text, 'email,name,site,signed_up_at\r\n');
});

// --- round-1 audit fixes --------------------------------------------------------------------------------------------

test('an unsubscribed newsletter row for the board excludes the address from every source', async () => {
  const w = await world();
  oldReg(w, { email: 'left.old@example.com', registered: '02/12/2026 10:00:00' });
  sub(w, { email: 'left.old@example.com', status: 'unsubscribed', consent_at: null });
  newReg(w, { email: 'left.new@example.com' });
  sub(w, { email: 'left.new@example.com', status: 'unsubscribed', consent_at: null });
  oldReg(w, { email: 'left.uk.only@example.com', registered: '02/12/2026 11:00:00' });
  sub(w, { site: 'uk', email: 'left.uk.only@example.com', status: 'unsubscribed', consent_at: null }); // other board
  sub(w, { email: 'nl.left@example.com', status: 'unsubscribed' });
  const { text } = await csv(w, WEEK);
  assert.deepEqual(rowsOf(text), ['left.uk.only@example.com,,ie,2026-12-02 11:00']);
});

test('R8a: marketing and marketing__reg both read; an explicit no anywhere excludes; stored encodings normalised', async () => {
  const w = await world();
  const reg = '02/12/2026 10:00:00';
  oldReg(w, { email: 'reg.says.no@example.com', registered: reg, fields: { marketing__reg: 'False' } });
  oldReg(w, { email: 'profile.no.reg.yes@example.com', registered: reg, marketing: 'False', fields: { marketing__reg: 'True' } });
  oldReg(w, { email: 'reg.only.yes@example.com', registered: reg, marketing: null, fields: { marketing__reg: 'true' } });
  oldReg(w, { email: 'digits@example.com', registered: reg, marketing: '1', consent: '1' });
  oldReg(w, { email: 'words@example.com', registered: reg, marketing: 'yes', consent: 'Yes' });
  oldReg(w, { email: 'zero.consent@example.com', registered: reg, consent: '0' });
  oldReg(w, { email: 'garbled@example.com', registered: reg, marketing: 'maybe' });
  oldReg(w, { email: 'no.marketing.at.all@example.com', registered: reg, marketing: null });
  const { text } = await csv(w, WEEK);
  assert.deepEqual(rowsOf(text).map((l) => l.split(',')[0]).sort(), ['digits@example.com', 'reg.only.yes@example.com', 'words@example.com']);
});

test("'registered' parsed strictly: DD/MM/YYYY [HH:MM[:SS]]; impossible dates skipped and counted in the log only", async () => {
  const w = await world();
  oldReg(w, { email: 'seconds@example.com', registered: '02/12/2026 10:00:59' });
  oldReg(w, { email: 'minutes@example.com', registered: '03/12/2026 11:05' });
  oldReg(w, { email: 'date.only@example.com', registered: '01/12/2026' });
  oldReg(w, { email: 'nov31@example.com', registered: '31/11/2026 10:00:00' });
  oldReg(w, { email: 'day00@example.com', registered: '00/12/2026 10:00:00' });
  oldReg(w, { email: 'month13@example.com', registered: '02/13/2026 10:00:00' });
  oldReg(w, { email: 'hour25@example.com', registered: '02/12/2026 25:00:00' });
  oldReg(w, { email: 'us.style@example.com', registered: '2/12/2026 10:00:00' });
  oldReg(w, { email: 'junk@example.com', registered: '02/12/2026 10:00:00 extra' });
  const logs = [];
  const orig = console.log;
  console.log = (...a) => logs.push(a.join(' '));
  let text;
  try {
    ({ text } = await csv(w, WEEK));
  } finally {
    console.log = orig;
  }
  assert.deepEqual(rowsOf(text), [
    'date.only@example.com,,ie,2026-12-01 00:00',
    'seconds@example.com,,ie,2026-12-02 10:00',
    'minutes@example.com,,ie,2026-12-03 11:05',
  ]);
  const line = JSON.parse(logs.find((l) => l.includes('admin.signups_export')));
  assert.equal(line.bad_registered_dates, 6);
  assert.ok(!logs.some((l) => l.includes('@')));
});

test('old-platform source is skipped for ranges starting after the switch-over day; no OFFSET paging', async () => {
  const w = await world();
  oldReg(w, { email: 'on.switch.day@example.com', registered: '03/12/2026 10:00:00' });
  oldReg(w, { email: 'bogus.late@example.com', registered: '08/12/2026 10:00:00' });
  newReg(w, { email: 'new@example.com', consent_at: '2026-12-08T10:00:00Z' });
  const sqls = [];
  const prep = w.db.prepare.bind(w.db);
  w.db.prepare = (sql) => { sqls.push(sql); return prep(sql); };
  const late = await csv(w, '?site=ie&from=2026-12-04&to=2026-12-10');
  assert.deepEqual(rowsOf(late.text), ['new@example.com,,ie,2026-12-08 10:00']);
  assert.ok(!sqls.some((q) => q.includes('account_profile_fields')));
  const edge = await csv(w, '?site=ie&from=2026-12-03&to=2026-12-09');
  assert.deepEqual(rowsOf(edge.text).map((l) => l.split(',')[0]), ['on.switch.day@example.com', 'bogus.late@example.com', 'new@example.com']);
  assert.ok(!sqls.some((q) => / OFFSET /.test(q)));
});

test('row cap keeps the whole export under 1,000 D1 queries; one more row is a 413', async () => {
  const w = await world();
  const ins = w.db.sqlite.prepare(`INSERT INTO newsletter_subscribers (id, site, email_norm, status, consent_at, created_at, updated_at)
    VALUES (?1, 'ie', ?2, 'active', '2026-12-02T10:00:00Z', '2026-12-02T10:00:00Z', '2026-12-02T10:00:00Z')`);
  for (let i = 0; i <= 20000; i++) ins.run(`ie:nl:cap${i}`, `cap${i}@example.com`);
  assert.equal((await csv(w, WEEK)).r.status, 413);
  w.db.sqlite.prepare("DELETE FROM newsletter_subscribers WHERE id = 'ie:nl:cap0'").run();
  let n = 0;
  const prep = w.db.prepare.bind(w.db);
  w.db.prepare = (sql) => { n++; return prep(sql); };
  const { r, text } = await csv(w, WEEK);
  assert.equal(r.status, 200);
  assert.equal(rowsOf(text).length, 20000);
  assert.ok(n < 1000, `queries: ${n}`);
});

test('newsletter rows take no name from a deleted account', async () => {
  const w = await world();
  account(w, { email: 'reused@example.com', first: 'Old', last: 'Holder', deleted_at: '2026-11-01T00:00:00Z' });
  sub(w, { email: 'reused@example.com', consent_at: '2026-12-02T10:00:00Z' });
  const { text } = await csv(w, WEEK);
  assert.deepEqual(rowsOf(text), ['reused@example.com,,ie,2026-12-02 10:00']);
});

test("operator 7 Dec: the old site's newsletter opt-in (new_marketing) counts as marketing yes, per site; consent still required", async () => {
  const w = await world();
  const reg = '02/12/2026 10:00:00';
  oldReg(w, { email: 'nl.yes@example.com', registered: reg, marketing: 'False', fields: { new_marketing: '1' } });
  oldReg(w, { email: 'nl.yes.reg.no@example.com', registered: reg, marketing: 'False', fields: { marketing__reg: 'False', new_marketing: '1' } });
  oldReg(w, { email: 'nl.yes.no.marketing.row@example.com', registered: reg, marketing: null, fields: { new_marketing: '1' } });
  oldReg(w, { email: 'nl.yes.consent.no@example.com', registered: reg, marketing: 'False', consent: 'NO', fields: { new_marketing: '1' } });
  oldReg(w, { email: 'nl.yes.consent.missing@example.com', registered: reg, marketing: 'False', consent: null, fields: { new_marketing: '1' } });
  oldReg(w, { email: 'nl.no@example.com', registered: reg, marketing: 'False', fields: { new_marketing: '0' } });
  oldReg(w, { email: 'marketing.yes.nl.no@example.com', registered: reg, fields: { new_marketing: '0' } });
  // new_marketing 1 stored for the uk board only: no effect on the ie row
  const id = oldReg(w, { email: 'nl.other.site@example.com', registered: reg, marketing: 'False' });
  w.db.sqlite.prepare(`INSERT INTO account_profile_fields (account_id, site, field, value, origin, updated_at)
    VALUES (?1, 'uk', 'new_marketing', '1', 'import', '2026-11-22T00:00:00Z')`).run(id);
  const { text } = await csv(w, WEEK);
  assert.deepEqual(rowsOf(text).map((l) => l.split(',')[0]).sort(), [
    'marketing.yes.nl.no@example.com', 'nl.yes.no.marketing.row@example.com', 'nl.yes.reg.no@example.com', 'nl.yes@example.com',
  ]);
});

test("yesNo mirrors the importer's word sets (Y, N, -1, on/off, t/f), trimmed, any case", async () => {
  const { yesNo } = await import('../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/signups.js');
  for (const v of ['Y', 'y', '-1', ' T ', 'On', 'TRUE', 'yes', '1']) assert.equal(yesNo(v), true, v);
  for (const v of ['N', 'n', ' F', 'OFF', 'False', 'no', '0']) assert.equal(yesNo(v), false, v);
  for (const v of ['maybe', '', null, undefined, '2', '-0']) assert.equal(yesNo(v), null, String(v));
});

test("importer encodings: Y / N / -1 and new_marketing 'True' are read like the importer reads them", async () => {
  const w = await world();
  const reg = '02/12/2026 10:00:00';
  oldReg(w, { email: 'y.word@example.com', registered: reg, marketing: 'Y', consent: 'Y' });
  oldReg(w, { email: 'minus.one@example.com', registered: reg, marketing: '-1', consent: '-1' });
  oldReg(w, { email: 'n.consent@example.com', registered: reg, marketing: 'Y', consent: 'N' });
  oldReg(w, { email: 'n.marketing@example.com', registered: reg, marketing: 'N' });
  oldReg(w, { email: 'nl.true.word@example.com', registered: reg, marketing: 'False', fields: { new_marketing: 'True' } });
  const { text } = await csv(w, WEEK);
  assert.deepEqual(rowsOf(text).map((l) => l.split(',')[0]).sort(), ['minus.one@example.com', 'nl.true.word@example.com', 'y.word@example.com']);
});
