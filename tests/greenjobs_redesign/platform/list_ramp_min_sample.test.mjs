// List-mail ramp (src/mail_events.js rampCap): the percentage rules need a minimum sample, small days pause on absolute
// counts, and a confirmation mail (a person's own request) is never held by a pause. Production 14-28 Dec 2026: five
// days paused on 1 to 3 bounces out of 4 to 13 sends, and every sign-up on those days was refused and its mail lost.
// Offline: FakeD1, a recording transport, a fixed clock.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeWorld, seedJob, workerModule } from './helpers.mjs';

const { rampCap } = await workerModule('mail_events.js');
const { listMeasures } = await workerModule('listmail/measures.js');

const RAMP = { LIST_MAIL_RAMP_START: '2000' };
const LIVE = {
  ...RAMP, DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ALERTS_ENABLED: '1', NEWSLETTER_ENABLED: '1',
  LIST_MAIL_SIGNING_KEY: 'test-signing-key-0123456789abcdef-not-real', LIST_MAIL_DAILY_CAP: '1000', LIST_MAIL_RUN_CAP: '50',
  LIST_FROM_IE: 'GreenJobs.ie <alerts@mail.greenjobs.ie>', LIST_FROM_UK: 'GreenJobs.co.uk <alerts@mail.greenjobs.co.uk>',
};
const DAY = 86400000;
const iso = (d) => d.toISOString().replace(/\.\d+Z$/, 'Z');
const dayOf = (now, off) => new Date(now.getTime() + off * DAY).toISOString().slice(0, 10);

let seq = 0;
function seedSends(w, day, n) {
  const ins = w.db.sqlite.prepare("INSERT INTO list_mail_ledger (kind, key, period, site, status, attempts, day, created_at, updated_at) VALUES ('digest', ?1, 'seed', 'ie', 'sent', 1, ?2, ?3, ?3)");
  for (let i = 0; i < n; i++) ins.run(`seed-${++seq}`, day, `${day}T07:00:00Z`);
}
function seedEvents(w, day, kind, n) {
  const ins = w.db.sqlite.prepare("INSERT INTO mail_events (event_id, stream, kind, email_hash, day, created_at) VALUES (?1, 'list', ?2, 'h', ?3, 't')");
  for (let i = 0; i < n; i++) ins.run(`ev-${++seq}`, kind, day);
}
/** A world whose yesterday had `sent` list sends, `bounces` hard bounces and `complaints` complaints. */
async function yesterday({ sent = 0, bounces = 0, complaints = 0 }, env = LIVE) {
  const w = await makeWorld(env);
  const y = dayOf(w.clock.now, -1);
  seedSends(w, y, sent);
  seedEvents(w, y, 'hard_bounce', bounces);
  seedEvents(w, y, 'complaint', complaints);
  w.ramp = (over = {}) => rampCap({ ...RAMP, ...over }, w.env.DB, w.clock.now);
  w.cron = () => w.handler.scheduled({}, w.env, {});
  return w;
}
const PAUSED = { cap: 0, paused: true };
const post = (w, path, body, ip = '198.51.100.20') => w.fetch(new Request(`https://greenjobs.ie${path}`, {
  method: 'POST', headers: { 'Content-Type': 'application/json', 'CF-Connecting-IP': ip }, body: JSON.stringify({ consent: true, ...body }),
}));
const ledger = (w, kind) => w.db.q('SELECT key, period, status, attempts, reason FROM list_mail_ledger WHERE kind = ?1 ORDER BY created_at, key, period', kind);
const to = (w) => w.mail.calls.map((c) => c.payload.to[0]);
/** An active daily alert that matches a job posted an hour ago: a digest is due. */
function seedDueDigest(w, email) {
  const t = iso(new Date(w.clock.now.getTime() - 3600000));
  seedJob(w, { title: 'Wind engineer', posted_at: t });
  seq++;
  const id = `ie:gj:alert-due-${seq}`;
  w.db.sqlite.prepare(`INSERT INTO alert_subscriptions (id, site, email_norm, query_json, query_hash, frequency, status, consent_at, created_at, updated_at)
    VALUES (?1, 'ie', ?2, '{"keywords":"wind"}', ?1, 'daily', 'active', '2026-11-01T00:00:00Z', 't', 't')`).run(id, email);
  return id;
}
// ---------- minimum sample ----------

test('the five production pauses of 14-28 Dec (1 to 3 bounces of 4 to 13 sends) do not pause any more', async () => {
  for (const [day, sent, bounces] of [['14 Dec', 10, 1], ['16 Dec', 11, 3], ['18 Dec', 13, 1], ['21 Dec', 4, 1], ['28 Dec', 6, 1]]) {
    const w = await yesterday({ sent, bounces });
    assert.deepEqual(await w.ramp(), { cap: 2000 }, day);
    assert.equal(w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'list.ramp_paused'")[0].n, 0, day);
  }
});

test('from 50 sends the percentage rules apply: 1 bounce of 50 (2 %) pauses, 1 of 51 does not, 1 complaint of 50 pauses', async () => {
  const w = await yesterday({ sent: 50, bounces: 1 });
  assert.deepEqual(await w.ramp(), PAUSED);
  await w.ramp();
  const rows = w.db.q("SELECT detail_json FROM audit_log WHERE action = 'list.ramp_paused'");
  assert.equal(rows.length, 1, 'one audit row per day');
  const d = JSON.parse(rows[0].detail_json);
  assert.deepEqual([d.sent, d.hard_bounces, d.complaints, d.bounce_pct, d.rule], [50, 1, 0, 2, 'percent']);
  assert.deepEqual(await (await yesterday({ sent: 51, bounces: 1 })).ramp(), { cap: 2000 });
  assert.deepEqual(await (await yesterday({ sent: 50, complaints: 1 })).ramp(), PAUSED);
});

test('under 50 sends absolute counts apply: 5 hard bounces or 2 complaints pause, 4 and 1 do not', async () => {
  assert.deepEqual(await (await yesterday({ sent: 49, bounces: 4 })).ramp(), { cap: 2000 });
  const w = await yesterday({ sent: 49, bounces: 5 });
  assert.deepEqual(await w.ramp(), PAUSED);
  assert.equal(JSON.parse(w.db.q("SELECT detail_json FROM audit_log WHERE action = 'list.ramp_paused'")[0].detail_json).rule, 'count');
  assert.deepEqual(await (await yesterday({ sent: 49, complaints: 1 })).ramp(), { cap: 2000 });
  assert.deepEqual(await (await yesterday({ sent: 49, complaints: 2 })).ramp(), PAUSED);
  assert.deepEqual(await (await yesterday({ sent: 0, bounces: 5 })).ramp(), PAUSED, 'late bounces with no send yesterday still count');
});

test('the thresholds are config vars; an unusable value falls back to the default', async () => {
  const w = await yesterday({ sent: 10, bounces: 1 });
  assert.deepEqual(await w.ramp({ LIST_MAIL_RAMP_MIN_SAMPLE: '10' }), PAUSED);
  assert.deepEqual(await (await yesterday({ sent: 10, bounces: 1 })).ramp({ LIST_MAIL_RAMP_MAX_BOUNCES: '1' }), PAUSED);
  assert.deepEqual(await (await yesterday({ sent: 10, complaints: 1 })).ramp({ LIST_MAIL_RAMP_MAX_COMPLAINTS: '1' }), PAUSED);
  for (const bad of ['0', '', 'x', '-1']) {
    const over = { LIST_MAIL_RAMP_MIN_SAMPLE: bad, LIST_MAIL_RAMP_MAX_BOUNCES: bad, LIST_MAIL_RAMP_MAX_COMPLAINTS: bad };
    assert.deepEqual(await (await yesterday({ sent: 10, bounces: 1 })).ramp(over), { cap: 2000 }, `value ${JSON.stringify(bad)}`);
  }
});

test('a failed lookup is still a pause', async () => {
  const broken = { prepare: () => { throw new Error('D1 down'); } };
  assert.deepEqual(await rampCap(RAMP, broken, new Date('2026-12-28T10:00:00Z')), PAUSED);
});

// ---------- confirmations during a true pause ----------

test('true pause: alert and newsletter confirmations go out, a digest does not; a re-run sends nothing twice', async () => {
  const w = await yesterday({ sent: 100, bounces: 10 });
  seedDueDigest(w, 'reader@example.ie');
  assert.equal((await post(w, '/api/alerts', { email: 'new@example.ie', keywords: 'solar' })).status, 202);
  assert.equal((await post(w, '/api/newsletter', { email: 'news@example.ie' })).status, 202);
  assert.deepEqual(to(w), ['new@example.ie', 'news@example.ie']);
  const out = await w.cron();
  assert.equal(out.alerts.digest.daily_cap, 1, 'the digest was due and is held');
  await w.cron();
  await post(w, '/api/alerts', { email: 'new@example.ie', keywords: 'solar' }, '203.0.113.9');
  assert.deepEqual(to(w), ['new@example.ie', 'news@example.ie'], 'no digest, no second confirmation');
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'list.ramp_paused'")[0].n, 1);
  // the pause lifts: the same digest goes out, once
  w.db.sqlite.exec("DELETE FROM mail_events");
  await w.cron();
  await w.cron();
  assert.deepEqual(to(w).slice(2), ['reader@example.ie']);
});

test('true pause: suppression still stops a confirmation', async () => {
  const { listHash } = await workerModule('listmail/suppression.js');
  const w = await yesterday({ sent: 100, bounces: 10 });
  w.db.sqlite.prepare("INSERT INTO mail_suppression (site, email_hash, scope, reason, origin, source_at, created_at) VALUES ('all', ?1, 'all', 'hard_bounce', 'webhook', 't', 't')").run(await listHash('gone@example.ie'));
  assert.equal((await post(w, '/api/alerts', { email: 'gone@example.ie', keywords: 'solar' })).status, 202);
  assert.equal(w.mail.calls.length, 0);
});

// ---------- confirmations held by the day's cap ----------

test('over LIST_MAIL_DAILY_CAP a confirmation is held, then sent once by the next day\'s cron with a working link', async () => {
  const w = await yesterday({}, { ...LIVE, LIST_MAIL_DAILY_CAP: '3' });
  seedSends(w, dayOf(w.clock.now, 0), 3);
  assert.equal((await post(w, '/api/alerts', { email: 'held@example.ie', keywords: 'solar' })).status, 503);
  assert.equal((await post(w, '/api/newsletter', { email: 'heldnews@example.ie' })).status, 503);
  assert.deepEqual(ledger(w, 'confirm').map((r) => [r.status, r.attempts, r.reason]), [['failed', 0, 'held']]);
  assert.deepEqual(ledger(w, 'nl_confirm').map((r) => [r.status, r.attempts, r.reason]), [['failed', 0, 'held']]);
  assert.equal((await listMeasures(w.env, w.clock.now)).alerts_failed_7d, 0, 'held is not a provider failure');
  await w.cron();
  assert.equal(w.mail.calls.length, 0, 'still over the cap today');
  w.clock.now = new Date(w.clock.now.getTime() + DAY);
  const out = await w.cron();
  assert.deepEqual([out.alerts.held.sent, out.newsletter.held.sent], [1, 1]);
  await w.cron();
  await w.cron();
  assert.deepEqual(to(w), ['held@example.ie', 'heldnews@example.ie'], 'each once');
  for (const [i, ch] of [[0, 'alerts'], [1, 'newsletter']]) {
    const t = new RegExp(`/api/${ch}/confirm\\?t=([A-Za-z0-9_.-]+)`).exec(w.mail.calls[i].payload.text)[1];
    const r = await w.fetch(new Request(`https://greenjobs.ie/api/${ch}/confirm`, { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: new URLSearchParams({ t }).toString() }));
    assert.equal(r.status, 200, ch);
  }
  await w.cron();
  assert.equal(w.db.q("SELECT status FROM alert_subscriptions WHERE email_norm = 'held@example.ie'")[0].status, 'active');
});

test('a held confirmation is dropped when the person signed up again and got a mail (first link stays valid)', async () => {
  const w = await yesterday({}, { ...LIVE, LIST_MAIL_DAILY_CAP: '3' });
  seedSends(w, dayOf(w.clock.now, 0), 3);
  for (const [p, b] of [['/api/alerts', { email: 'again@example.ie', keywords: 'solar' }], ['/api/newsletter', { email: 'again@example.ie' }]]) assert.equal((await post(w, p, b)).status, 503);
  w.clock.now = new Date(w.clock.now.getTime() + DAY);
  for (const [p, b] of [['/api/alerts', { email: 'again@example.ie', keywords: 'solar' }], ['/api/newsletter', { email: 'again@example.ie' }]]) assert.equal((await post(w, p, b)).status, 202);
  await w.cron();
  await w.cron();
  assert.equal(w.mail.calls.length, 2, 'one mail per channel');
});

test('a held confirmation refused by the provider is retried up to the attempt limit, never after a success', async () => {
  const held = async (email) => {
    const w = await yesterday({}, { ...LIVE, LIST_MAIL_DAILY_CAP: '3' });
    seedSends(w, dayOf(w.clock.now, 0), 3);
    assert.equal((await post(w, '/api/alerts', { email, keywords: 'solar' })).status, 503);
    w.clock.now = new Date(w.clock.now.getTime() + DAY);
    w.mail.ok = false;
    await w.cron();
    assert.equal(w.mail.calls.length, 2, 'both tries of the first run');
    return w;
  };
  const w = await held('flaky@example.ie');
  w.mail.ok = true;
  await w.cron();
  assert.equal(w.mail.calls.length, 3, 'the next run sends it');
  await w.cron();
  assert.equal(w.mail.calls.length, 3);
  assert.equal(new Set(w.mail.calls.map((c) => c.key)).size, 1, 'one provider idempotency key');
  const x = await held('dead@example.ie');
  for (let i = 0; i < 5; i++) await x.cron();
  assert.equal(x.mail.calls.length, 4, 'gives up after 4 attempts');
  assert.deepEqual(ledger(x, 'confirm').map((r) => [r.status, r.reason]), [['failed', 'provider']]);
});

test('the held retry never touches an imported subscriber and does nothing in a dry run or after 7 days', async () => {
  const w = await yesterday({}, { ...LIVE, LIST_MAIL_DAILY_CAP: '3' });
  w.db.sqlite.exec(`INSERT INTO alert_subscriptions (id, site, email_norm, query_json, query_hash, frequency, status, created_at, updated_at)
    VALUES ('ie:strat:alert-1', 'ie', 'imported@example.ie', '{}', 'h', 'daily', 'pending', 't', 't')`);
  seedSends(w, dayOf(w.clock.now, 0), 3);
  await post(w, '/api/alerts', { email: 'late@example.ie', keywords: 'solar' });
  w.clock.now = new Date(w.clock.now.getTime() + DAY);
  w.env.DRY_RUN = '1';
  await w.cron();
  assert.deepEqual(ledger(w, 'confirm').map((r) => r.reason), ['held'], 'dry run leaves it held');
  w.env.DRY_RUN = '0';
  w.clock.now = new Date(w.clock.now.getTime() + 7 * DAY);
  await w.cron();
  assert.equal(w.mail.calls.length, 0);
});
