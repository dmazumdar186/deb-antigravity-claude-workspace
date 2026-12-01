// Floor-walk-2 audit fixes (1 Dec 2026, .tmp/gj_audit_2026-12-01/fw2_fixes.md):
//   D1  an application is never accepted when the environment is meant to be live but mail cannot send (no sending
//       key yet): 503 mail_not_ready, nothing stored, audited or uploaded; staging / DRY_RUN "1" unchanged.
//   D2  held 'dry_run' list-mail and expiry rows never consume LIST_MAIL_DAILY_CAP / EXPIRY_MAIL_DAILY_CAP; live
//       sends still do.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { PDF_BYTES, REPO, UPSERTS_PATH, applyRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const LIVE_NO_KEY = { DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', RESEND_API_KEY: '' };
const count = (w, sql) => w.db.sqlite.prepare(sql).get().n;

// ---------- D1: mail_not_ready ----------

test('D1: live-intended + no sending key -> 503 mail_not_ready; nothing stored, audited, uploaded or mailed', async () => {
  const w = await makeWorld({ ...LIVE_NO_KEY, CV_STORAGE: 'r2' });
  const jid = seedJob(w);
  const r = await w.fetch(applyRequest({ job_id: jid }, { cv: PDF_BYTES }));
  assert.equal(r.status, 503);
  const body = await r.json();
  assert.equal(body.error, 'mail_not_ready');
  assert.match(body.message, /finishing an update/);
  assert.equal(r.headers.get('Retry-After'), '60');
  assert.equal(count(w, 'SELECT COUNT(*) AS n FROM applications'), 0);
  assert.equal(count(w, "SELECT COUNT(*) AS n FROM audit_log WHERE action LIKE 'application.%'"), 0);
  assert.equal(w.r2.objects ? w.r2.objects.size : 0, 0, 'no CV uploaded');
  assert.equal(w.mail.calls.length, 0);
});

test('D1: live + key -> normal (201 sent, CV attached); staging DRY_RUN "1" without a key -> still accepted dry_run', async () => {
  const live = await makeWorld({ DRY_RUN: '0', LIVE_CONFIRM: 'send-applications' });
  const lj = seedJob(live);
  const r = await live.fetch(applyRequest({ job_id: lj }, { cv: PDF_BYTES }));
  assert.equal(r.status, 201);
  assert.equal((await r.json()).delivery, 'sent');
  assert.equal(live.mail.calls.length, 1);
  assert.equal(count(live, "SELECT COUNT(*) AS n FROM applications WHERE delivery_status = 'sent'"), 1);

  const dry = await makeWorld({ DRY_RUN: '1', LIVE_CONFIRM: '', RESEND_API_KEY: '' });
  const dj = seedJob(dry);
  const d = await dry.fetch(applyRequest({ job_id: dj }, { cv: PDF_BYTES }));
  assert.equal(d.status, 201);
  assert.equal((await d.json()).delivery, 'dry_run');
  assert.equal(count(dry, 'SELECT COUNT(*) AS n FROM applications'), 1);
  assert.equal(dry.mail.calls.length, 0);
});

test('D1: the form wording (api.js applyOutcome, formpage applyMessage) and the gate predicate', async () => {
  const { mailNotReady } = await workerModule('routes/apply.js');
  assert.equal(mailNotReady({ DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', MAIL_PROVIDER: 'resend', RESEND_API_KEY: '' }), true);
  assert.equal(mailNotReady({ DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', MAIL_PROVIDER: 'resend', RESEND_API_KEY: 'k' }), false);
  assert.equal(mailNotReady({ DRY_RUN: '1', LIVE_CONFIRM: 'send-applications', MAIL_PROVIDER: 'resend', RESEND_API_KEY: '' }), false);
  assert.equal(mailNotReady({ DRY_RUN: '0', LIVE_CONFIRM: '', MAIL_PROVIDER: 'resend', RESEND_API_KEY: '' }), false);
  assert.equal(mailNotReady({ DRY_RUN: '0', LIVE_CONFIRM: 'yes', MAIL_PROVIDER: 'resend', RESEND_API_KEY: '' }), false, 'mistyped confirm: dry by default');
  const { applyMessage } = await workerModule('formpage.js');
  const m = applyMessage(503, { error: 'mail_not_ready' });
  assert.equal(m.ok, false);
  assert.match(m.text, /finishing an update.*try again in a minute/);
  const mod = await import(resolve(REPO, 'deliverables/greenjobs_redesign_2026-09-22/src/js/api.js'));
  const A = mod.default || mod;
  const o = A.applyOutcome(503, { error: 'mail_not_ready' });
  assert.equal(o.ok, false);
  assert.match(o.text, /finishing an update\. Please try again in a minute/);
});

// ---------- D2: dry rows do not consume the caps ----------

const MIGRATION = readFileSync(resolve(REPO, 'deliverables/greenjobs_migration_2026-11-06/build/d1/migrations/0004_job_alerts_newsletter.sql'), 'utf8');
const IMPORT_ALERT_SQL = readFileSync(UPSERTS_PATH, 'utf8').replace(/--[^\n]*/g, '').split(';').map((x) => x.trim()).find((x) => x.startsWith('INSERT INTO alert_subscriptions'));
const LIST_ENV = {
  DRY_RUN: '1', LIVE_CONFIRM: 'send-applications', ALERTS_ENABLED: '1', NEWSLETTER_ENABLED: '1', ALERT_RECONFIRM_ENABLED: '1',
  LIST_MAIL_SIGNING_KEY: 'test-signing-key-0123456789abcdef-not-real',
  LIST_FROM_IE: 'GreenJobs.ie <alerts@mail.greenjobs.ie>', LIST_FROM_UK: 'GreenJobs.co.uk <alerts@mail.greenjobs.co.uk>',
  LIST_MAIL_RUN_CAP: '20', LIST_MAIL_DAILY_CAP: '3',
};
let n = 0;
async function seedPerson(w, email) {
  const { canonicalJson } = await workerModule('listmail/alerts.js');
  w.db.sqlite.prepare(`INSERT INTO candidates (id, site, source, source_id, email_norm, consent_marketing, strategies_consent, created_at, updated_at)
    VALUES (?1, 'ie', 'strategies', ?2, ?3, 1, 1, 't', 't')`).run(`ie:strat:c-${email}`, `c-${email}`, email);
  n++;
  const q = canonicalJson({ keywords: 'wind' });
  w.db.sqlite.prepare(IMPORT_ALERT_SQL).run(`ie:strat:fw2-${n}`, 'ie', email, q, `fw2h${n}-${q}`, 'weekly', null, null, null, '2026-11-01T00:00:00Z');
}

test('D2: held dry_run list rows do not count against LIST_MAIL_DAILY_CAP; live sends still do', async () => {
  const w = await makeWorld(LIST_ENV);
  w.db.sqlite.exec(MIGRATION);
  for (const e of ['a@example.ie', 'b@example.ie', 'c@example.ie']) await seedPerson(w, e);
  await w.handler.scheduled({}, w.env, {});
  assert.equal(count(w, "SELECT COUNT(*) AS n FROM list_mail_ledger WHERE status = 'dry_run'"), 3, 'held while dry');
  assert.equal(w.mail.calls.length, 0);
  w.env.DRY_RUN = '0'; // the key arrives: same day
  await w.handler.scheduled({}, w.env, {});
  assert.equal(w.mail.calls.length, 3, 'all 3 held rows go out: the dry rows did not use the cap of 3');
  assert.equal(count(w, "SELECT COUNT(*) AS n FROM list_mail_ledger WHERE status = 'sent'"), 3);
  await seedPerson(w, 'd@example.ie');
  await w.handler.scheduled({}, w.env, {});
  assert.equal(w.mail.calls.length, 3, 'the 3 live sends fill the day: the 4th waits');
});

test('D2: held dry_run expiry reminders do not count against EXPIRY_MAIL_DAILY_CAP; live sends still do', async () => {
  const w = await makeWorld({});
  const { runExpiryReminders } = await workerModule('listmail/expiry.js');
  const TS = '2026-11-01T09:00:00Z';
  const EMP = 'ie:strat:emp-fw2';
  w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES (?1, 'ie', 'strategies', 'emp-fw2', 'Fw2 Ltd', 'fw2 ltd', ?2, ?2)`).run(EMP, TS);
  w.db.sqlite.exec(`INSERT INTO employer_mail_prefs (employer_id, site, expiry_reminder, expiry_to, pending, source, created_at, updated_at)
    VALUES ('${EMP}', 'ie', 1, 'ads@fw2.example', 0, 'import', '${TS}', '${TS}')`);
  const ids = ['ie:strat:9201', 'ie:strat:9202'].map((id) => seedJob(w, { id, closing_at: '2026-11-09T23:59:59Z' }));
  w.db.sqlite.exec(`UPDATE jobs SET employer_id = '${EMP}' WHERE id IN ('${ids.join("','")}')`);
  const calls = [];
  const ctx = (env) => ({ env: { ...w.env, ...env }, db: w.db, now: new Date('2026-11-07T10:00:00Z'), run: { count: 0, cap: 20 },
    transport: async (p) => { calls.push(p); return { ok: true }; } });
  const cap = { EXPIRY_MAIL_DAILY_CAP: '2' };
  assert.equal((await runExpiryReminders(ctx(cap))).dry_run, 2);
  const live = { ...cap, DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', LIST_FROM_IE: 'GreenJobs.ie <jobs@mail.greenjobs.ie>' };
  const sent = await runExpiryReminders(ctx(live));
  assert.equal(sent.sent, 2, 'both held reminders go out the same day');
  assert.equal(sent.capped, false);
  const third = seedJob(w, { id: 'ie:strat:9203', closing_at: '2026-11-09T23:59:59Z' });
  w.db.sqlite.exec(`UPDATE jobs SET employer_id = '${EMP}' WHERE id = '${third}'`);
  const over = await runExpiryReminders(ctx(live));
  assert.equal(over.sent, 0);
  assert.equal(over.capped, true, 'the 2 live sends used the day\'s cap');
  assert.equal(calls.length, 2);
});
