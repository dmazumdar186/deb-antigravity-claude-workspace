// Migration 0008: legacy password sign-in (src/accounts/passwords.js + POST /{site}/account/password), the imported
// suppression list honoured by every send (src/listmail/suppression.js, core.js sendListMail, mail.js deliver), and
// alert continuity (consented imports stay active; only unconsented ones get a confirm mail). Data comes from the REAL
// importer: tests/greenjobs_redesign/fixtures/strategies/accounts_mail/ (make_fixtures.py) -> accounts_import.py -> D1.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { FakeD1, makeWorld, REPO, seedJob, workerModule } from './helpers.mjs';

const P = await workerModule('accounts/passwords.js');
const { blockedFor } = await workerModule('listmail/suppression.js');
const { sendListMail, newRun } = await workerModule('listmail/core.js');
const { createMailer } = await workerModule('mail.js');

const KEY = 'test-account-signing-key-0123456789abcdef';
const LKEY = 'test-signing-key-0123456789abcdef-not-real';
const FX = resolve(REPO, 'tests/greenjobs_redesign/fixtures/strategies/accounts_mail');
const AI = resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/accounts_import.py');
const enc = new TextEncoder();
const hex = (alg, s) => createHash(alg).update(s).digest('hex');
const b64 = (alg, s) => createHash(alg).update(s).digest('base64');

// The importer stamps its SQL with the real time, and an alert only lists jobs posted after its import: pin the stamp,
// or the jobs these tests post in January 2027 fall before the import.
const IMPORT_AT = '2026-11-20T00:00:00Z';
let sqlCache = null;
function importSql() {
  if (sqlCache) return sqlCache;
  const dir = mkdtempSync(join(tmpdir(), 'gj-0008-'));
  const run = (args, out) => {
    const r = spawnSync('python3', [AI, '--site', 'ie', '--as-of', IMPORT_AT.slice(0, 10), ...args, '--emit-sql', join(dir, out)], { encoding: 'utf-8' });
    assert.equal(r.status, 0, r.stdout + r.stderr);
    const sql = readFileSync(join(dir, out), 'utf8');
    const stamp = /generated=(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)/.exec(sql);
    assert.ok(stamp, `${out}: the importer's time stamp`);
    return sql.replaceAll(stamp[1], IMPORT_AT);
  };
  sqlCache = [
    run(['--suppression-csv', `${FX}/ie_suppression.csv`], 'sup.sql'), // the full export's lists arrive first
    run(['--registration-csv', `${FX}/ie_registration.csv`, '--alerts-csv', `${FX}/ie_alerts.csv`, '--recruiters-csv', `${FX}/ie_recruiters.csv`, '--skip-cross-site-gate',
      '--alert-confirm-mail'], 'main.sql'), // opt-in: these tests cover the confirm mail; the default is no mail (panel 24 Nov)
    legacyHashSql(`${FX}/ie_passwords_sha1.csv`, 'sha1'),
    legacyHashSql(`${FX}/ie_passwords_bcrypt.csv`, 'bcrypt'),
  ];
  return sqlCache;
}

// 2026-11-24: accounts_import.py no longer imports password hashes (password sign-in is off; the DPA lists none). The
// Worker's legacy verifier (PASSWORD_SIGNIN_ENABLED, off in every environment) is still shipped code, so its tests seed
// account_passwords straight from the synthetic fixtures, in the shape the importer used to write.
function legacyHashSql(file, scheme) {
  const q = (v) => (v == null || v === '' ? 'NULL' : `'${String(v).replace(/'/g, "''")}'`);
  const [head, ...rows] = readFileSync(file, 'utf8').trim().split(/\r?\n/).map((l) => l.split(','));
  const col = (r, n) => r[head.indexOf(n)] || '';
  const now = IMPORT_AT;
  const out = [];
  for (const r of rows) {
    const [kind, sid] = col(r, 'CandidatePK') ? ['candidate', col(r, 'CandidatePK')] : ['employer', col(r, 'ClientPK')];
    const h = col(r, 'Password');
    const valid = scheme === 'bcrypt' ? /^\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}$/.test(h) : /^[0-9a-fA-F]{40}$/.test(h);
    const src = `(SELECT account_id FROM account_sources WHERE site = 'ie' AND kind = ${q(kind)} AND source_id = ${q(sid)})`;
    const ok = `EXISTS (SELECT 1 FROM accounts WHERE id = ${src} AND status <> 'deleted')`;
    if (valid) {
      out.push(`INSERT INTO account_passwords (account_id, cred_id, scheme, hash, salt, iterations, origin, created_at, updated_at) `
        + `SELECT ${src}, ${q(`ie:${kind}:${sid}`)}, ${q(scheme)}, ${q(h)}, NULL, NULL, 'import', ${q(now)}, ${q(now)} WHERE ${ok} `
        + `AND NOT EXISTS (SELECT 1 FROM account_passwords WHERE account_id = ${src} AND origin = 'rehash') `
        + `ON CONFLICT (account_id, cred_id) DO NOTHING;`);
    }
    const login = col(r, 'Username').trim().toLowerCase();
    if (login) {
      out.push(`INSERT INTO account_login_names (site, login_norm, account_id, created_at) SELECT 'ie', ${q(login)}, ${src}, ${q(now)} `
        + `WHERE ${ok} ON CONFLICT (site, login_norm) DO NOTHING;`);
    }
  }
  return out.join('\n');
}

const LIVE = {
  ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, ACCOUNT_CV_STORE: 'r2', DRY_RUN: '0', LIVE_CONFIRM: 'send-applications',
  PASSWORD_SIGNIN_ENABLED: '1', LEGACY_PASSWORD_SCHEMES: 'sha1,bcrypt',
  ALERTS_ENABLED: '1', NEWSLETTER_ENABLED: '1', LIST_MAIL_SIGNING_KEY: LKEY, LIST_FROM_IE: 'GreenJobs.ie <alerts@mail.greenjobs.ie>',
  LIST_MAIL_RUN_CAP: '100', ALERT_RECONFIRM_ENABLED: '1', // the re-confirm mail is under test here; production ships it OFF
};

async function world(env = {}) {
  const w = await makeWorld({ ...LIVE, ...env });
  for (const sql of importSql()) w.db.sqlite.exec(sql);
  w.cron = () => w.handler.scheduled({}, w.env, {});
  w.at = (iso) => { w.clock.now = new Date(iso); };
  return w;
}

function req(path, body, { ip = '203.0.113.60', json = true } = {}) {
  const h = new Headers({ 'CF-Connecting-IP': ip, Origin: 'https://greenjobs.ie', 'Content-Type': 'application/json' });
  if (json) h.set('Accept', 'application/json');
  return new Request(`https://greenjobs.ie${path}`, { method: 'POST', headers: h, body: JSON.stringify(body) });
}
const pw = (w, login, password, ip) => w.fetch(req('/ie/account/password', { login, password }, { ip }));
const acctId = (w, email) => w.db.q('SELECT id FROM accounts WHERE email_norm = ?1', email)[0].id;
const creds = (w, email) => w.db.q('SELECT cred_id, scheme, origin FROM account_passwords WHERE account_id = ?1 ORDER BY cred_id', acctId(w, email));

// ---------- the verifier ----------

test('legacy verifier: every scheme, hex or base64, salts both sides, encodings; a wrong password and a tampered hash fail', async () => {
  const env = { LEGACY_PASSWORD_SCHEMES: P.LEGACY_SCHEMES.join(',') };
  const ok = (row, p = 'S3cret!') => P.verifyCredential(env, row, p);
  for (const alg of ['md5', 'sha1', 'sha256']) {
    assert.equal(await ok({ scheme: alg, hash: hex(alg, 'S3cret!') }), true, `${alg} hex`);
    assert.equal(await ok({ scheme: alg, hash: hex(alg, 'S3cret!').toUpperCase() }), true, `${alg} HEX`);
    assert.equal(await ok({ scheme: alg, hash: b64(alg, 'S3cret!') }), true, `${alg} base64`);
    assert.equal(await ok({ scheme: alg, hash: hex(alg, 'S3cret!') }, 'S3cret?'), false, `${alg} wrong password`);
    assert.equal(await ok({ scheme: alg, hash: hex(alg, 'S3cret?') }), false, `${alg} other hash`);
    assert.equal(await ok({ scheme: `${alg}-salt-pre`, hash: hex(alg, 'NaClS3cret!'), salt: 'NaCl' }), true, `${alg} salt+pw`);
    assert.equal(await ok({ scheme: `${alg}-salt-post`, hash: hex(alg, 'S3cret!NaCl'), salt: 'NaCl' }), true, `${alg} pw+salt`);
    assert.equal(await ok({ scheme: `${alg}-salt-post`, hash: hex(alg, 'NaClS3cret!'), salt: 'NaCl' }), false, `${alg} wrong side`);
  }
  // MD5 against RFC 1321 vectors (WebCrypto has no MD5: ours is pure JS)
  assert.equal(Buffer.from(P.md5(enc.encode(''))).toString('hex'), 'd41d8cd98f00b204e9800998ecf8427e');
  assert.equal(Buffer.from(P.md5(enc.encode('a'.repeat(1000)))).toString('hex'), hex('md5', 'a'.repeat(1000)));
  // classic ASP / .NET "Unicode" = UTF-16LE
  const u16 = createHash('sha1').update(Buffer.from('Pässwörd', 'utf16le')).digest('hex');
  assert.equal(await P.verifyCredential({ ...env, LEGACY_PASSWORD_TEXT_ENCODING: 'utf16le' }, { scheme: 'sha1', hash: u16 }, 'Pässwörd'), true);
  assert.equal(await P.verifyCredential(env, { scheme: 'sha1', hash: u16 }, 'Pässwörd'), false, 'utf8 by default');
  // bcrypt: published OpenBSD/Openwall vectors + one made with pyca/bcrypt
  const bc = (pwd, h) => P.verifyCredential(env, { scheme: 'bcrypt', hash: h }, pwd);
  assert.equal(P.bcryptHash(enc.encode('U*U'), '$2a$05$CCCCCCCCCCCCCCCCCCCCC.'), '$2a$05$CCCCCCCCCCCCCCCCCCCCC.E5YPO9kmyuRGyh0XouQYb4YMJKvyOeW');
  assert.equal(P.bcryptHash(enc.encode(''), '$2a$05$CCCCCCCCCCCCCCCCCCCCC.'), '$2a$05$CCCCCCCCCCCCCCCCCCCCC.7uG0VCzI2bS7j6ymqJi9CdcdxiRTWNy');
  assert.equal(await bc('pässwörd', '$2y$04$abcdefghijklmnopqrstuuyx2n0Zzopyr9QuYTMCfOJJOj526QVoC'), true);
  assert.equal(await bc('Many-pass-3', '$2b$04$manymanymanymanymanymuzGccho6/WJm/IvxaF.O8J8F/ITuKNAy'), true);
  assert.equal(await bc('Many-pass-4', '$2b$04$manymanymanymanymanymuzGccho6/WJm/IvxaF.O8J8F/ITuKNAy'), false);
  assert.equal(await bc('x', '$2b$31$manymanymanymanymanymuzGccho6/WJm/IvxaF.O8J8F/ITuKNAy'), false, 'cost above 16 is refused');
  // PBKDF2 with the row's salt + iterations; key length from the stored hash
  const { pbkdf2Sync } = await import('node:crypto');
  for (const h of ['sha1', 'sha256', 'sha512']) {
    const dk = pbkdf2Sync('S3cret!', 'saltsalt', 1000, 20, h).toString('base64');
    assert.equal(await ok({ scheme: `pbkdf2-${h}`, hash: dk, salt: 'saltsalt', iterations: 1000 }), true, `pbkdf2-${h}`);
    assert.equal(await ok({ scheme: `pbkdf2-${h}`, hash: dk, salt: 'saltsalt', iterations: 999 }), false);
  }
  const hexSalt = pbkdf2Sync('S3cret!', Buffer.from('a1b2c3d4', 'hex'), 10, 32, 'sha256').toString('hex');
  assert.equal(await P.verifyCredential({ ...env, LEGACY_PASSWORD_SALT_ENCODING: 'hex' }, { scheme: 'pbkdf2-sha256', hash: hexSalt, salt: 'a1b2c3d4', iterations: 10 }, 'S3cret!'), true);
  // not allowed by config = false; malformed rows never throw
  assert.equal(await P.verifyCredential({ LEGACY_PASSWORD_SCHEMES: 'md5' }, { scheme: 'sha1', hash: hex('sha1', 'S3cret!') }, 'S3cret!'), false);
  assert.equal(await P.verifyCredential({}, { scheme: 'md5', hash: hex('md5', 'S3cret!') }, 'S3cret!'), false, 'empty allowlist = no legacy scheme');
  for (const row of [null, { scheme: 'md5', hash: 'zz' }, { scheme: 'bcrypt', hash: '$2b$xx' }, { scheme: 'pbkdf2-sha256', hash: 'AAAA' }, { scheme: 'nope', hash: 'x' }]) {
    assert.equal(await ok(row), false);
  }
  assert.equal(await ok({ scheme: 'md5', hash: hex('md5', 'x'.repeat(2000)) }, 'x'.repeat(2000)), false, 'over PASSWORD_MAX');
  // modern: PBKDF2-SHA256 at the Workers maximum (100,000), random salt
  const m = await P.hashModern('New-pass');
  assert.equal(m.scheme, 'gj-pbkdf2-sha256');
  assert.equal(m.iterations, 100000);
  assert.notEqual((await P.hashModern('New-pass')).salt, m.salt);
  assert.equal(await P.verifyCredential({}, m, 'New-pass'), true, 'the modern scheme needs no allowlist');
  assert.equal(await P.verifyCredential({}, m, 'new-pass'), false);
  assert.equal(P.equalBytes(new Uint8Array([1, 2]), new Uint8Array([1, 2])), true);
  assert.equal(P.equalBytes(new Uint8Array([1, 2]), new Uint8Array([1, 3])), false);
  assert.equal(P.equalBytes(new Uint8Array([1]), new Uint8Array([1, 2])), false);
});

// ---------- the sign-in route ----------

test('legacy sign-in: the old password works; first success re-hashes to PBKDF2 and clears every legacy hash; then it works again', async () => {
  const w = await world();
  assert.deepEqual(creds(w, 'keen@example.com'), [{ cred_id: 'ie:candidate:6101', scheme: 'sha1', origin: 'import' }]);
  const r = await pw(w, 'Keen@Example.com', 'Keen-pass-1');
  assert.equal(r.status, 200, await r.clone().text());
  assert.match(r.headers.get('Set-Cookie'), /^__Host-gj_acct=[A-Za-z0-9_-]{40,};.*HttpOnly/);
  assert.deepEqual(creds(w, 'keen@example.com'), [{ cred_id: 'gj', scheme: 'gj-pbkdf2-sha256', origin: 'rehash' }]);
  const stored = w.db.q('SELECT hash, salt, iterations FROM account_passwords WHERE cred_id = ?1', 'gj')[0];
  assert.equal(stored.iterations, 100000);
  assert.notEqual(stored.hash, hex('sha1', 'Keen-pass-1'));
  const audit = w.db.q("SELECT detail_json FROM audit_log WHERE action = 'account.sign_in'").map((x) => JSON.parse(x.detail_json));
  assert.deepEqual(audit.at(-1), { site: 'ie', via: 'password', rehashed: true });
  // the modern hash signs in; LEGACY_PASSWORD_SCHEMES no longer matters for this holder
  const w2env = { ...w.env, LEGACY_PASSWORD_SCHEMES: '' };
  const again = await w.handler.fetch(req('/ie/account/password', { login: 'keen@example.com', password: 'Keen-pass-1' }, { ip: '203.0.113.61' }), w2env, {});
  assert.equal(again.status, 200);
  assert.equal((await pw(w, 'keen@example.com', 'Keen-pass-0', '203.0.113.62')).status, 401);
  // a re-import (the 3 Dec delta) never brings a legacy hash back over the re-hash
  for (const sql of importSql()) w.db.sqlite.exec(sql);
  assert.deepEqual(creds(w, 'keen@example.com'), [{ cred_id: 'gj', scheme: 'gj-pbkdf2-sha256', origin: 'rehash' }]);
});

test('recruiters sign in with their old username (case-insensitive) or their email; bcrypt holders too', async () => {
  const w = await world();
  assert.equal((await pw(w, 'greenboss', 'Boss-pass-2')).status, 200, 'username, as clientLogin.asp');
  const w2 = await world();
  assert.equal((await pw(w2, 'boss@greenco.example', 'Boss-pass-2')).status, 200, 'email works too');
  assert.equal((await pw(w2, 'many@example.com', 'Many-pass-3', '203.0.113.70')).status, 200, 'bcrypt');
  assert.deepEqual(creds(w2, 'many@example.com').map((c) => c.scheme), ['gj-pbkdf2-sha256']);
});

test('no enumeration: unknown login, no hash, unreadable hash, wrong password and a disallowed scheme get the same answer', async () => {
  const w = await world({ LEGACY_PASSWORD_SCHEMES: 'sha1' }); // bcrypt not allowed here
  const answers = [];
  for (const [login, pass, ip] of [
    ['nobody@example.com', 'x', '198.51.100.1'], ['nopass@example.com', 'x', '198.51.100.2'], ['quiet@example.com', 'x', '198.51.100.3'],
    ['keen@example.com', 'wrong', '198.51.100.4'], ['many@example.com', 'Many-pass-3', '198.51.100.5'], ['no-such-user', 'x', '198.51.100.6'],
  ]) {
    const r = await pw(w, login, pass, ip);
    answers.push([r.status, await r.text()]);
  }
  assert.ok(answers.every((a) => a[0] === 401 && a[1] === answers[0][1]), JSON.stringify(answers));
  // the HTML answer is the sign-in page with one message, and the email link is offered as fallback
  const html = await (await w.fetch(req('/ie/account/password', { login: 'keen@example.com', password: 'nope' }, { json: false, ip: '198.51.100.9' }))).text();
  assert.match(html, /do not match/);
  assert.match(html, /Email me a sign-in link/);
  assert.match(html, /autocomplete="current-password"/);
});

test('rate limits: 5 failures per login per 15 min (known or not, same answer), 10 attempts per IP per 10 min', async () => {
  const w = await world();
  for (let i = 0; i < 5; i++) assert.equal((await pw(w, 'keen@example.com', `bad${i}`, `198.51.100.${10 + i}`)).status, 401);
  assert.equal((await pw(w, 'keen@example.com', 'Keen-pass-1', '198.51.100.30')).status, 429, 'locked even with the right password');
  for (let i = 0; i < 5; i++) await pw(w, 'ghost@example.com', `bad${i}`, `198.51.100.${40 + i}`);
  const ghost = await pw(w, 'ghost@example.com', 'x', '198.51.100.50');
  const keen = await pw(w, 'keen@example.com', 'x', '198.51.100.51');
  assert.equal(ghost.status, 429);
  assert.equal(await ghost.text(), await keen.text(), 'a locked and an unknown login look the same');
  w.advance(16 * 60 * 1000);
  assert.equal((await pw(w, 'keen@example.com', 'Keen-pass-1', '198.51.100.31')).status, 200, 'the window ends');
  const w2 = await world();
  for (let i = 0; i < 10; i++) await pw(w2, `u${i}@example.com`, 'x', '198.51.100.99');
  assert.equal((await pw(w2, 'keen@example.com', 'Keen-pass-1', '198.51.100.99')).status, 429, 'per-IP limit');
});

test('flag off: no password form, the route is 404, the email link still signs everyone in', async () => {
  const w = await world({ PASSWORD_SIGNIN_ENABLED: '0' });
  assert.equal((await pw(w, 'keen@example.com', 'Keen-pass-1')).status, 404);
  const page = await (await w.fetch(new Request('https://greenjobs.ie/ie/account/'))).text();
  assert.doesNotMatch(page, /type="password"/);
  assert.match(page, /Email me a sign-in link/);
  const on = await (await (await world()).fetch(new Request('https://greenjobs.ie/ie/account/'))).text();
  assert.match(on, /type="password"/);
  assert.match(on, /Email me a sign-in link/, 'the email link stays as fallback');
});

test('no hash, password, salt or login is ever logged; deleting the account deletes its hashes and username', async () => {
  const logs = [];
  const orig = { log: console.log, error: console.error, warn: console.warn };
  for (const k of Object.keys(orig)) console[k] = (...a) => logs.push(a.join(' '));
  let w;
  try {
    w = await world();
    await pw(w, 'keen@example.com', 'Keen-pass-1');
    await pw(w, 'greenboss', 'Wrong-pass', '198.51.100.70');
    await pw(w, 'many@example.com', 'Many-pass-3', '198.51.100.71');
  } finally {
    Object.assign(console, orig);
  }
  const all = logs.join('\n');
  for (const s of ['Keen-pass-1', 'Wrong-pass', 'Many-pass-3', hex('sha1', 'Keen-pass-1'), 'greenboss', 'manymanymany']) assert.ok(!all.includes(s), s);
  const { deleteAccount } = await workerModule('accounts/routes.js');
  const acct = w.db.q('SELECT * FROM accounts WHERE email_norm = ?1', 'boss@greenco.example')[0];
  assert.equal(await deleteAccount(w.env, acct, w.clock.now), true);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM account_passwords WHERE account_id = ?1', acct.id)[0].n, 0);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM account_login_names WHERE account_id = ?1', acct.id)[0].n, 0);
});

// ---------- suppression ----------

test('suppression import: unsubscribes, hard bounces, complaints land hashed; soft bounces and unreadable rows do not', async () => {
  const w = await world();
  const h = (e) => createHash('sha256').update(`gj-list|${e}`).digest('hex');
  const rows = w.db.q('SELECT site, email_hash, scope, reason, origin FROM mail_suppression ORDER BY reason, scope');
  assert.deepEqual(rows.map((r) => [r.email_hash, r.site, r.scope, r.reason]).sort(), [
    [h('bounced@example.com'), 'all', 'all', 'hard_bounce'],
    [h('complainer@example.com'), 'all', 'list', 'complaint'],
    [h('gone@example.com'), 'ie', 'alerts', 'unsubscribe'],
    [h('odd@example.com'), 'ie', 'list', 'unsubscribe'],
  ].sort());
  assert.ok(!JSON.stringify(w.db.q('SELECT * FROM mail_suppression')).includes('@'), 'hashes only');
  // a suppressed address's alert is kept (zero data loss) but imported 'unsubscribed'
  assert.deepEqual(w.db.q("SELECT email_norm, status FROM alert_subscriptions WHERE email_norm IN ('gone@example.com','bounced@example.com') ORDER BY email_norm"),
    [{ email_norm: 'bounced@example.com', status: 'unsubscribed' }, { email_norm: 'gone@example.com', status: 'unsubscribed' }]);
});

test('no suppressed address ever receives mail: alerts cron, confirm, newsletter, sign-in link and application mail', async () => {
  const w = await world();
  seedJob(w, { id: 'ie:strat:wind1', title: 'Wind Engineer', posted_at: '2027-01-05T06:00:00Z', closing_at: null });
  w.at('2027-01-05T08:00:00Z');
  const out = await w.cron();
  const to = w.mail.calls.map((c) => c.payload.to[0]);
  for (const bad of ['gone@example.com', 'bounced@example.com', 'refuser@example.com']) assert.ok(!to.includes(bad), `${bad} mailed`);
  assert.equal(to.filter((x) => x === 'keen@example.com').length, 1, 'keen: one digest (the wind alert), no re-confirmation');
  assert.match(w.mail.calls.find((c) => c.payload.to[0] === 'keen@example.com').payload.text, /Wind Engineer/);
  assert.equal(to.filter((x) => x === 'quiet@example.com').length, 1, 'quiet (no consent recorded): one confirm mail');
  assert.match(w.mail.calls.find((c) => c.payload.to[0] === 'quiet@example.com').payload.subject, /Keep your GreenJobs.ie job alerts/);
  assert.ok(out.alerts, JSON.stringify(out));
  // a re-run is a no-op
  const n = w.mail.calls.length;
  await w.cron();
  assert.equal(w.mail.calls.length, n);
  // the ledger records the gate (an unsubscribed row is never even a candidate; a late suppression is 'skipped')
  w.db.sqlite.exec("UPDATE alert_subscriptions SET status = 'active', consent_at = '2027-01-01T00:00:00Z' WHERE email_norm = 'gone@example.com'");
  w.at('2027-01-06T08:00:00Z');
  seedJob(w, { id: 'ie:strat:wind2', title: 'Wind Analyst', posted_at: '2027-01-06T06:00:00Z', closing_at: null });
  await w.cron();
  assert.ok(!w.mail.calls.map((c) => c.payload.to[0]).includes('gone@example.com'), 're-activated by mistake: still never mailed');
  assert.equal(w.db.q("SELECT status, reason FROM list_mail_ledger WHERE kind = 'digest' AND key = (SELECT id FROM alert_subscriptions WHERE email_norm = 'gone@example.com')")[0].reason, 'suppressed');
  // newsletter: a complaint blocks it
  const ctx = { env: w.env, db: w.db, now: w.clock.now, run: newRun(w.env, 5), transport: async () => ({ ok: true }) };
  const nl = await sendListMail(ctx, { channel: 'newsletter', kind: 'newsletter', key: 'ie:nl:x', period: 'v1', site: 'ie',
    build: async () => ({ from: 'GreenJobs.ie <alerts@mail.greenjobs.ie>', to: ['complainer@example.com'], subject: 's', text: 't' }) });
  assert.deepEqual(nl, { status: 'skipped', reason: 'suppressed' });
  const ok = await sendListMail(ctx, { channel: 'newsletter', kind: 'newsletter', key: 'ie:nl:y', period: 'v1', site: 'ie',
    build: async () => ({ from: 'GreenJobs.ie <alerts@mail.greenjobs.ie>', to: ['gone@example.com'], subject: 's', text: 't' }) });
  assert.equal(ok.status, 'sent', 'an alerts-only unsubscribe does not stop the newsletter');
  // transactional: a hard bounce gets nothing (sign-in answer unchanged); an unsubscribe still gets the link it asked for
  const before = w.mail.calls.length;
  const r = await w.fetch(req('/ie/account/sign-in', { email: 'bounced@example.com' }));
  assert.equal(r.status, 200);
  assert.equal(w.mail.calls.length, before, 'hard bounce: no sign-in mail');
  await w.fetch(req('/ie/account/sign-in', { email: 'gone@example.com' }, { ip: '203.0.113.90' }));
  assert.equal(w.mail.calls.at(-1).payload.to[0], 'gone@example.com', 'nobody loses access: a list unsubscribe never blocks sign-in');
  const sent = [];
  const mailer = createMailer({ transport: async (p) => { sent.push(p); return { ok: true }; } });
  const res = await mailer.deliver(w.env, w.db, { from: 'a@greenjobs.ie', to: ['Bounced <BOUNCED@example.com>'], subject: 's', text: 't' }, { idempotencyKey: 'app-x', now: w.clock.now });
  assert.deepEqual(res, { status: 'failed', reason: 'suppressed' });
  assert.equal(sent.length, 0);
});

test('suppression gate fails closed for list mail and open for transactional mail when the lookup breaks', async () => {
  const broken = { prepare() { throw new Error('d1 down'); } };
  const orig = console.error;
  console.error = () => {};
  try {
    assert.equal(await blockedFor(broken, 'ie', ['a@example.com'], 'alerts'), true);
    assert.equal(await blockedFor(broken, 'ie', ['a@example.com'], 'newsletter'), true);
    assert.equal(await blockedFor(broken, null, ['a@example.com'], 'transactional'), false);
  } finally {
    console.error = orig;
  }
  const db = new FakeD1();
  assert.equal(await blockedFor(db, 'ie', [], 'alerts'), true, 'no recipient = never sent');
  assert.equal(await blockedFor(db, 'ie', ['a@example.com'], 'alerts'), false);
});

// ---------- alert continuity ----------

test('alert continuity: consented imports active (daily, watermark = import), unconsented pending with one confirm mail, 10 per address', async () => {
  const w = await world();
  const st = (e) => w.db.q('SELECT status, frequency, consent_at FROM alert_subscriptions WHERE email_norm = ?1 ORDER BY id', e);
  assert.deepEqual(st('keen@example.com').map((r) => [r.status, r.frequency]), [['active', 'daily'], ['active', 'daily']]);
  assert.ok(st('keen@example.com').every((r) => r.consent_at));
  assert.deepEqual(st('quiet@example.com').map((r) => r.status), ['pending']);
  assert.deepEqual(st('refuser@example.com').map((r) => r.status), ['pending']);
  const many = st('many@example.com').map((r) => r.status);
  assert.equal(many.filter((s) => s === 'active').length, 10);
  assert.equal(many.length, 11, 'the 11th is kept (zero data loss), pending, never mailed');
  const ic = w.db.q('SELECT s.email_norm, i.verdict, i.mail_ok FROM alert_import_consent i JOIN alert_subscriptions s ON s.id = i.sub_id WHERE i.mail_ok = 1');
  assert.deepEqual(ic, [{ email_norm: 'quiet@example.com', verdict: 'none', mail_ok: 1 }]);
  const meta = w.db.q("SELECT m.last_digest_at, m.confirmed_at FROM alert_meta m JOIN alert_subscriptions s ON s.id = m.sub_id WHERE s.email_norm = 'keen@example.com'");
  assert.equal(meta.length, 2);
  assert.ok(meta.every((m) => m.last_digest_at && m.confirmed_at), 'the first digest only lists jobs after the import');
  // an earlier import (old rule: everything pending) is upgraded by a re-run; an unsubscribed row is never revived
  w.db.sqlite.exec("UPDATE alert_subscriptions SET status = 'pending', consent_at = NULL WHERE email_norm = 'keen@example.com'");
  w.db.sqlite.exec("UPDATE alert_subscriptions SET status = 'unsubscribed' WHERE email_norm = 'many@example.com'");
  for (const sql of importSql()) w.db.sqlite.exec(sql);
  assert.deepEqual(st('keen@example.com').map((r) => r.status), ['active', 'active']);
  assert.ok(st('many@example.com').every((r) => r.status === 'unsubscribed'));
});
