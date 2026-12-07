// GET /api/admin/signups.csv: staff-only weekly export of new newsletter sign-ups (consented, per board, unsuppressed).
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
  assert.deepEqual(rowsOf(text), ['a.one@example.com,Aoife Byrne,ie,2026-11-03T09:00:00Z']);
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

test('date bounds are inclusive days in UTC', async () => {
  const w = await world();
  sub(w, { email: 'before@example.com', consent_at: '2026-11-01T23:59:59Z' });
  sub(w, { email: 'first@example.com', consent_at: '2026-11-02T00:00:00Z' });
  sub(w, { email: 'last@example.com', consent_at: '2026-11-08T23:59:59Z' });
  sub(w, { email: 'after@example.com', consent_at: '2026-11-09T00:00:00Z' });
  sub(w, { email: 'spaced@example.com', consent_at: '2026-11-02 08:00:00' }); // import-style stamp, first day
  const { text } = await csv(w, RANGE);
  assert.deepEqual(rowsOf(text).map((x) => x.split(',')[0]), ['spaced@example.com', 'first@example.com', 'last@example.com']);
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
