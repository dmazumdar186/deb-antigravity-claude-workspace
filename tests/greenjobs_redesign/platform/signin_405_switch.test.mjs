// P0 14 Dec 2026: "sign in not working on production ... HTTP ERROR 405".
// Cause: the IE/UK switch on Worker-rendered account pages (and form result pages) linked to the other edition
// on the CURRENT host (www.greenjobs.ie/uk/...). No Worker route covers /uk/* on the .ie zone (or /ie/* on .co.uk),
// so Pages served a stale static sign-in page whose form POST returned an empty 405.
// Fix: those pages pass edOrigins to shellCtx, so the switch goes to the other edition's own board origin,
// exactly as the jobs pages already did (golive_audit M2).

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeWorld, seedJob } from './helpers.mjs';

const ORIGINS = { CANONICAL_ORIGIN_IE: 'https://www.greenjobs.ie', CANONICAL_ORIGIN_UK: 'https://www.greenjobs.co.uk' };
const CASES = [
  ['www.greenjobs.ie', 'ie', 'uk', 'https://www.greenjobs.co.uk'],
  ['www.greenjobs.co.uk', 'uk', 'ie', 'https://www.greenjobs.ie'],
];
const href = (html, e) => (new RegExp(`<a href="([^"]*)" data-edswitch="${e}"`).exec(html) || [])[1];

test('account (sign-in) page: the edition switch goes to the other edition\'s own host', async () => {
  const w = await makeWorld({ ...ORIGINS, ACCOUNTS_ENABLED: '1' });
  for (const [host, site, other, otherOrigin] of CASES) {
    const r = await w.fetch(new Request(`https://${host}/${site}/account/`));
    assert.equal(r.status, 200, `${site}: account page renders`);
    const html = await r.text();
    const to = href(html, other);
    assert.ok(to, `${site}: switch link to ${other} present`);
    assert.ok(to.startsWith(`${otherOrigin}/${other}/`), `${site}: switch to ${other} must leave ${host}, got ${to}`);
    assert.ok(!to.startsWith(`https://${host}/`), `${site}: switch never stays on ${host}`);
  }
});

test('form result page (no-JS POST): the edition switch goes to the other edition\'s own host', async () => {
  const w = await makeWorld(ORIGINS);
  for (const [host, site, other, otherOrigin] of CASES) {
    const r = await w.fetch(new Request(`https://${host}/api/newsletter`, {
      method: 'POST',
      headers: { Accept: 'text/html', Origin: `https://${host}`, 'Content-Type': 'application/x-www-form-urlencoded', 'CF-Connecting-IP': '203.0.113.71' },
      body: 'email=',
    }));
    const html = await r.text();
    assert.match(r.headers.get('Content-Type') || '', /text\/html/, `${site}: HTML result page`);
    const to = href(html, other);
    assert.ok(to, `${site}: switch link to ${other} present`);
    assert.ok(to.startsWith(`${otherOrigin}/${other}/`), `${site}: switch to ${other} must leave ${host}, got ${to}`);
  }
  assert.equal(w.mail.calls.length, 0, 'no mail sent');
});

test('no CANONICAL_ORIGIN (tests, parity): the account page switch stays relative', async () => {
  const w = await makeWorld({ ACCOUNTS_ENABLED: '1' });
  const html = await (await w.fetch(new Request('https://greenjobs.ie/ie/account/'))).text();
  const to = href(html, 'uk');
  assert.ok(to && !/^https?:/.test(to) || (to || '').startsWith('https://greenjobs.ie/'), `relative or same-origin root, got ${to}`);
});

// Same pattern, found in the 14 Dec same-pattern audit: the applications page switch, and links to a job of the OTHER
// edition (applications list, dashboard saved jobs) built on the current host, where Pages answers 404 / a stale copy.
test('signed-in pages: applications switch and other-edition job links go to that edition\'s own host', async () => {
  const { createHash } = await import('node:crypto');
  const w = await makeWorld({ ...ORIGINS, ACCOUNTS_ENABLED: '1' });
  const TS = '2026-11-01T09:00:00Z';
  const ukJob = seedJob(w, { site: 'uk', title: 'UK Ecologist' });
  const ieJob = seedJob(w, { site: 'ie', title: 'IE Ecologist' });
  const db = w.db.sqlite;
  db.prepare(`INSERT INTO accounts (id, email_norm, status, created_at, updated_at) VALUES ('acct:x', 'x405@example.com', 'active', ?1, ?1)`).run(TS);
  const cookie = 'e'.repeat(32);
  db.prepare(`INSERT INTO account_sessions (session_hash, account_id, site, created_at, expires_at, last_seen_at) VALUES (?1, 'acct:x', 'ie', ?2, '2027-01-01T00:00:00Z', ?2)`)
    .run(createHash('sha256').update(cookie).digest('hex'), TS);
  for (const [i, job, site] of [[1, ukJob, 'uk'], [2, ieJob, 'ie']]) {
    db.prepare(`INSERT INTO applications (id, site, source, source_id, job_id, applicant_name, applicant_email, dedupe_key, submitted_at, created_at, updated_at)
      VALUES (?1, ?2, 'apply', ?3, ?4, 'X', 'x405@example.com', ?5, ?6, ?6, ?6)`).run(`${site}:apply:${i}`, site, String(i), job, `dk${i}`, TS);
    db.prepare(`INSERT INTO account_saved_jobs (account_id, job_id, origin, saved_at) VALUES ('acct:x', ?1, 'account', ?2)`).run(job, TS);
  }
  const page = async (path) => {
    const r = await w.fetch(new Request(`https://www.greenjobs.ie${path}`, { headers: { Accept: 'text/html', Cookie: `__Host-gj_acct=${cookie}` } }));
    assert.equal(r.status, 200, `${path} renders`);
    return r.text();
  };
  const ukSlug = ukJob.split(':').pop();
  const ieSlug = ieJob.split(':').pop();
  for (const path of ['/ie/account/applications', '/ie/account/']) {
    const html = await page(path);
    assert.ok((href(html, 'uk') || '').startsWith('https://www.greenjobs.co.uk/uk/'), `${path}: switch to uk leaves the .ie host, got ${href(html, 'uk')}`);
    const links = [...html.matchAll(/<a href="([^"]*\/jobs\/[^"]*)">/g)].map((m) => m[1]);
    const uk = links.filter((l) => l.includes('/uk/jobs/'));
    const ie = links.filter((l) => l.includes('/ie/jobs/') && l.includes(ieSlug));
    assert.ok(uk.length >= 1, `${path}: a link to the UK job is present (${links.join(' ')})`);
    for (const l of uk) assert.ok(l.startsWith('https://www.greenjobs.co.uk/uk/jobs/') && l.includes(ukSlug), `${path}: UK job link goes to the UK host, got ${l}`);
    assert.ok(ie.length >= 1 && ie.every((l) => l.startsWith('/ie/jobs/')), `${path}: same-edition job link stays relative (${ie.join(' ')})`);
  }
  assert.equal(w.mail.calls.length, 0, 'no mail sent');
});
