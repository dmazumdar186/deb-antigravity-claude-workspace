// H34: an alert imported from the old site holds its salary floor in pence/cents, jobs hold whole pounds/euro, so those
// alerts dropped every job with a stated salary. Invented alerts and jobs only.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { REPO, makeWorld, seedJob, workerModule } from './helpers.mjs';

const { jobMatches, savedQuery, describeQuery } = await workerModule('listmail/alerts.js');
const MIGRATION = readFileSync(resolve(REPO, 'deliverables/greenjobs_migration_2026-11-06/build/d1/migrations/0004_job_alerts_newsletter.sql'), 'utf8');

const imported = (q) => savedQuery({ id: 'uk:strat:alert-1', query_json: JSON.stringify(q) });
const signup = (q) => savedQuery({ id: 'uk:gj:alert-1', query_json: JSON.stringify(q) });
const job = (o) => ({ site: 'uk', currency: 'GBP', title: 'Site Engineer', sal_min: null, sal_max: null, period: 'year', ...o });

test('an imported floor in pence is compared in pounds: above and equal match, below does not', () => {
  const q = imported({ sal_min: 4200000, sal_max: 6000000 });
  assert.deepEqual([q.sal_min, q.sal_max], [42000, 60000]);
  assert.equal(jobMatches(job({ sal_min: 40000, sal_max: 45000 }), q), true, 'the top of the range reaches the floor');
  assert.equal(jobMatches(job({ sal_max: 42000 }), q), true, 'equal');
  assert.equal(jobMatches(job({ sal_max: 41999 }), q), false);
  assert.equal(jobMatches(job({}), q), true, 'no stated salary is kept, as before');
  assert.equal(imported({ sal_min: 150000 }).sal_min, 1500, 'by where the row came from, not by its size');
});

test('a search saved on this site is read as it is, whatever its size', () => {
  for (const v of [42000, 150000, 4200000]) assert.equal(signup({ sal_min: v }).sal_min, v);
  assert.equal(jobMatches(job({ sal_max: 45000 }), signup({ sal_min: 42000 })), true);
  assert.equal(jobMatches(job({ sal_max: 41999 }), signup({ sal_min: 42000 })), false);
  assert.equal(savedQuery({ id: 'uk:gj:strat:x', query_json: '{"sal_min":42000}' }).sal_min, 42000, 'the marker is the source part of the id only');
});

test('a missing, zero or garbage floor filters nothing and never throws', () => {
  const low = job({ sal_max: 20000 });
  for (const v of [undefined, null, 0, '', 'abc', -5, '1e999', [], {}, true]) assert.equal(jobMatches(low, imported({ label: 'x', sal_min: v })), true, String(v));
  assert.equal(imported({ sal_min: '4200000' }).sal_min, 42000);
  for (const s of [null, '', '{', '[]', '7', 'null']) assert.equal(typeof savedQuery({ id: 'ie:strat:alert-1', query_json: s }), 'object');
  assert.deepEqual(savedQuery({ query_json: '{"sal_min":5}' }), { sal_min: 5 }, 'no id: untouched');
});

test('an hourly or daily rate is never compared with a yearly floor', () => {
  const q = imported({ sal_min: 4200000 });
  assert.equal(jobMatches(job({ sal_min: 21, sal_max: 25, period: 'hour' }), q), true);
  assert.equal(jobMatches(job({ sal_max: 350, period: 'day' }), q), true);
  assert.equal(jobMatches(job({ sal_max: 350, period: null }), q), true, 'a rate stored without its period');
  assert.equal(jobMatches(job({ sal_max: 30000, period: null }), q), false, 'no period = a year, as everywhere on the board');
  const daily = imported({ sal_min: 30000, period: 'day' });
  assert.equal(jobMatches(job({ sal_max: 350, period: 'day' }), daily), true, 'same period: compared');
  assert.equal(jobMatches(job({ sal_max: 250, period: 'day' }), daily), false);
  assert.equal(jobMatches(job({ sal_max: 30000 }), daily), true);
});

test('describeQuery never shows a raw pence amount', () => {
  assert.equal(describeQuery(imported({ label: 'Engineer', sal_min: 4200000, sal_max: 6000000 })), 'Engineer');
});

test('digest: an imported and a signed-up alert each mail the jobs above their own floor', async () => {
  const w = await makeWorld({
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ALERTS_ENABLED: '1', LIST_MAIL_SIGNING_KEY: 'test-signing-key-0123456789abcdef-not-real',
    LIST_FROM_IE: 'GreenJobs.ie <alerts@mail.greenjobs.ie>', LIST_FROM_UK: 'GreenJobs.co.uk <alerts@mail.greenjobs.co.uk>',
  });
  w.db.sqlite.exec(MIGRATION);
  const add = w.db.sqlite.prepare(`INSERT INTO alert_subscriptions (id, site, email_norm, query_json, query_hash, frequency, status, consent_at, created_at, updated_at)
    VALUES (?1, 'ie', ?2, ?3, ?1, 'daily', 'active', '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z')`);
  add.run('ie:strat:alert-a', 'old@example.ie', '{"label":"Engineer","sal_min":4200000}');
  add.run('ie:gj:alert-b', 'new@example.ie', '{"sal_min":70000}');
  const seed = (title, lo, hi, period) => {
    const id = seedJob(w, { title, posted_at: '2026-11-08T20:00:00Z' });
    w.db.sqlite.prepare("UPDATE jobs SET sal_min = ?2, sal_max = ?3, currency = 'EUR', period = ?4 WHERE id = ?1").run(id, lo, hi, period);
  };
  seed('Above Both', 70000, 80000, 'year');
  seed('Above One', 40000, 45000, 'year');
  seed('Below Both', 25000, 30000, 'year');
  seed('Monthly Contractor', 8500, 9000, 'month');
  w.clock.now = new Date('2026-11-09T08:00:00Z');
  await w.handler.scheduled({}, w.env, {});
  const titles = (to) => {
    const mails = w.mail.calls.filter((c) => JSON.stringify(c.payload.to).includes(to));
    assert.equal(mails.length, 1, to);
    return ['Above Both', 'Above One', 'Below Both', 'Monthly Contractor'].filter((t) => mails[0].payload.text.includes(t));
  };
  assert.deepEqual(titles('old@example.ie'), ['Above Both', 'Above One', 'Monthly Contractor']);
  assert.deepEqual(titles('new@example.ie'), ['Above Both', 'Monthly Contractor']);
});
