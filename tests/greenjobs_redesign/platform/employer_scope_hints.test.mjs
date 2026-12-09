// Incident 9 Dec 2026: an employer login linked only to its 'ie' employer row signed in on greenjobs.co.uk and saw what
// looked like a candidate account, no word of why. EMPLOYER_SCOPE_HINTS_ENABLED (src/accounts/scope_hints.js) adds a
// notice: the other board (other_site) or "your company already has an employer account" (company_domain, never for a
// public webmail domain). Message only, fail open, no employer name or other address in the text.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeWorld, workerModule } from './helpers.mjs';

const KEY = 'test-account-signing-key-0123456789abcdef';
const T0 = '2026-11-01T09:00:00Z';
const host = (site) => (site === 'uk' ? 'www.greenjobs.co.uk' : 'www.greenjobs.ie'); // the canonical board hosts

async function world(env = {}) {
  const w = await makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, EMPLOYER_POSTING_ENABLED: '1', EMPLOYER_SCOPE_HINTS_ENABLED: '1',
    CANONICAL_ORIGIN_IE: 'https://www.greenjobs.ie', CANONICAL_ORIGIN_UK: 'https://www.greenjobs.co.uk', ...env,
  });
  const emp = w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, contact_email, created_at, updated_at)
    VALUES (?1, ?2, 'strategies', ?1, ?3, ?4, ?5, ?6, ?6)`);
  emp.run('ie:strat:1', 'ie', 'Secret <Co> Ltd', 'secret co', 'boss@acme-wind.example', T0);
  emp.run('uk:strat:2', 'uk', 'Other UK Co', 'other uk co', 'Hiring@Acme-Wind.example ', T0);
  emp.run('uk:strat:3', 'uk', 'Gmail Users Co', 'gmail users co', 'someone@gmail.com', T0);
  return w;
}

async function signIn(w, email, site) {
  const id = `acct:${email.replace(/[^a-z0-9]/g, '').padEnd(24, 'x').slice(0, 24)}`;
  w.db.sqlite.prepare(`INSERT INTO accounts (id, email_norm, status, first_name, origin, created_at, updated_at) VALUES (?1, ?2, 'active', 'Pat', 'import', ?3, ?3)`)
    .run(id, email, T0);
  const { createSession } = await workerModule('accounts/core.js');
  const s = await createSession(w.env, id, site, w.clock.now);
  return s.cookie.split(';')[0];
}

const link = (w, email, employerId, status = 'active', expires = null) => w.db.sqlite.prepare(`INSERT INTO employer_accounts
  (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES (?1, ?2, ?3, ?4, 'keith@greenjobs.ie', ?5, ?5)`)
  .run(email, employerId, status, expires, T0);

async function page(w, cookie, site, json = false) {
  const h = new Headers({ Cookie: cookie, 'CF-Connecting-IP': '198.51.100.77', Accept: json ? 'application/json' : 'text/html' });
  const r = await w.fetch(new Request(`https://${host(site)}/${site}/account/`, { headers: h }));
  return { status: r.status, body: json ? await r.json() : await r.text() };
}

test('cross-site: linked to the ie employer only, signed in on .co.uk -> "Your employer account is on greenjobs.ie" + link', async () => {
  const w = await world();
  link(w, 'jo@acme-wind.example', 'ie:strat:1');
  const cookie = await signIn(w, 'jo@acme-wind.example', 'uk');
  const { status, body } = await page(w, cookie, 'uk');
  assert.equal(status, 200);
  assert.match(body, /<strong>Your employer account is on greenjobs\.ie\.<\/strong> To post and manage your jobs, sign in on greenjobs\.ie with this email address\./);
  assert.ok(body.includes('href="https://www.greenjobs.ie/ie/account/"'));
  assert.doesNotMatch(body, /Post and manage your jobs<\/a>/);
  assert.ok(!body.includes('Secret') && !body.includes('boss@'), 'no employer name or other address');
  const j = (await page(w, cookie, 'uk', true)).body;
  assert.deepEqual(j.employer.hint, { kind: 'other_site', site: 'ie' });
  assert.equal(j.employer.posting, false);
  // the same login on its own board: posting button, no hint
  const ie = await signIn(w, 'jo2@acme-wind.example', 'ie');
  link(w, 'jo2@acme-wind.example', 'ie:strat:1');
  const own = await page(w, ie, 'ie');
  assert.match(own.body, /Post and manage your jobs/);
  assert.doesNotMatch(own.body, /employer-scope-hint/);
});

test('domain: only with employer intent (any employer link, or /employer/); a candidate with no link gets no hint', async () => {
  const w = await world();
  // a candidate on a company domain, no employer link anywhere: no hint, one primary-key probe only
  const cand = await signIn(w, 'new.person@acme-wind.example', 'uk');
  w.db.log.length = 0;
  const c = await page(w, cand, 'uk');
  assert.equal(c.status, 200);
  assert.doesNotMatch(c.body, /employer-scope-hint|already has an employer account/);
  assert.ok(!w.db.log.some((s) => /instr\(trim\(contact_email\)/.test(s)), 'no domain query for a candidate');
  // a disabled link elsewhere is employer intent but no scope: the domain hint, not "other site"
  link(w, 'old@acme-wind.example', 'ie:strat:1', 'disabled');
  const cookie = await signIn(w, 'old@acme-wind.example', 'uk');
  const { status, body } = await page(w, cookie, 'uk');
  assert.equal(status, 200);
  assert.match(body, /It looks like your company already has an employer account on GreenJobs\. Ask your colleague to add you, or <a href="\/uk\/contact\/index\.html">contact GreenJobs<\/a>\./);
  assert.ok(!body.includes('Other UK Co') && !body.toLowerCase().includes('hiring@acme') && !body.includes('Secret'), 'never which employer');
  assert.deepEqual((await page(w, cookie, 'uk', true)).body.employer.hint, { kind: 'company_domain', site: 'uk' });
  // the same candidate asking for /employer/ (intent) gets the hint there
  const { employerScopeHintHtml } = await workerModule('accounts/scope_hints.js');
  const html = await employerScopeHintHtml(w.env, { email: 'new.person@acme-wind.example', site: 'uk', now: w.clock.now, url: new URL('https://www.greenjobs.co.uk/employer/') });
  assert.match(html, /already has an employer account/);
});

test('company_here: linked on .ie, the same company (name_norm) has a .co.uk employer the user is not on -> "ask to add you", not "other site"', async () => {
  const w = await world();
  w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, contact_email, created_at, updated_at)
    VALUES ('uk:strat:9', 'uk', 'strategies', 'uk:strat:9', 'Secret Co UK', 'secret co', NULL, ?1, ?1)`).run(T0);
  link(w, 'jo@other.example', 'ie:strat:1');
  const cookie = await signIn(w, 'jo@other.example', 'uk');
  const { status, body } = await page(w, cookie, 'uk');
  assert.equal(status, 200);
  assert.match(body, /already has an employer account on GreenJobs\. Ask your colleague to add you/);
  assert.doesNotMatch(body, /Your employer account is on/);
  assert.ok(!body.includes('Secret'), 'no employer name');
  assert.deepEqual((await page(w, cookie, 'uk', true)).body.employer.hint, { kind: 'company_here', site: 'uk' });
});

test('other_site only for a usable link: pending approval, 0 credits or expired -> no "other site" notice', async () => {
  const ent = (w, pending, credits) => w.db.sqlite.prepare(`INSERT INTO employer_entitlements (employer_id, site, job_credits, pending, source, created_at, updated_at)
    VALUES ('ie:strat:1', 'ie', ?1, ?2, 'console', ?3, ?3)`).run(credits, pending, T0);
  for (const [name, setup] of [
    ['pending', (w) => { link(w, 'jo@other.example', 'ie:strat:1'); ent(w, 1, 5); }],
    ['zero credits', (w) => { link(w, 'jo@other.example', 'ie:strat:1'); ent(w, 0, 0); }],
    ['expired', (w) => link(w, 'jo@other.example', 'ie:strat:1', 'active', '2026-01-01T00:00:00Z')],
  ]) {
    const w = await world();
    setup(w);
    const cookie = await signIn(w, 'jo@other.example', 'uk');
    const { status, body } = await page(w, cookie, 'uk');
    assert.equal(status, 200, name);
    assert.doesNotMatch(body, /employer-scope-hint/, name);
  }
  // credits left: the notice shows
  const w = await world();
  link(w, 'jo@other.example', 'ie:strat:1');
  ent(w, 0, 3);
  const cookie = await signIn(w, 'jo@other.example', 'uk');
  assert.deepEqual((await page(w, cookie, 'uk', true)).body.employer.hint, { kind: 'other_site', site: 'ie' });
});

test('webmail: a gmail address matching a gmail employer contact gets no hint', async () => {
  const w = await world();
  const cookie = await signIn(w, 'someone.else@gmail.com', 'uk');
  const { status, body } = await page(w, cookie, 'uk');
  assert.equal(status, 200);
  assert.doesNotMatch(body, /employer-scope-hint|already has an employer account/);
  assert.equal((await page(w, cookie, 'uk', true)).body.employer.hint, undefined);
  const { companyDomain } = await workerModule('accounts/scope_hints.js');
  for (const e of ['a@gmail.com', 'a@outlook.ie', 'a@hotmail.co.uk', 'a@yahoo.fr', 'a@icloud.com', 'a@live.ie', 'a@eircom.net', 'a@greenjobs.ie', 'nope']) {
    assert.equal(companyDomain(e), null, e);
  }
  assert.equal(companyDomain('x@Acme-Wind.example'), 'acme-wind.example');
});

test('scope present on this board: no hint, the posting button as before', async () => {
  const w = await world();
  link(w, 'pat@acme-wind.example', 'uk:strat:2');
  link(w, 'pat@acme-wind.example', 'ie:strat:1');
  const cookie = await signIn(w, 'pat@acme-wind.example', 'uk');
  const { body } = await page(w, cookie, 'uk');
  assert.match(body, /Post and manage your jobs/);
  assert.doesNotMatch(body, /employer-scope-hint/);
  assert.equal((await page(w, cookie, 'uk', true)).body.employer.hint, undefined);
});

test('flag off (or posting off): no hint and no hint query', async () => {
  for (const env of [{ EMPLOYER_SCOPE_HINTS_ENABLED: '0' }, { EMPLOYER_SCOPE_HINTS_ENABLED: undefined }, { EMPLOYER_POSTING_ENABLED: '0' }]) {
    const w = await world(env);
    link(w, 'jo@acme-wind.example', 'ie:strat:1');
    const cookie = await signIn(w, 'jo@acme-wind.example', 'uk');
    w.db.log.length = 0;
    const { status, body } = await page(w, cookie, 'uk');
    assert.equal(status, 200);
    assert.doesNotMatch(body, /employer-scope-hint|Your employer account is on/);
    assert.ok(!w.db.log.some((s) => /LIMIT 1/.test(s) && /employer_accounts/.test(s) || /instr\(trim\(contact_email\)/.test(s)), JSON.stringify(env));
  }
});

test('hint query throws -> page still 200 without hint, tagged log line, no PII', async () => {
  const w = await world();
  link(w, 'jo@acme-wind.example', 'ie:strat:1');
  const cookie = await signIn(w, 'jo@acme-wind.example', 'uk');
  const real = w.db.prepare.bind(w.db);
  w.db.prepare = (sql) => {
    if (/LIMIT 1/.test(sql) && (/employer_accounts/.test(sql) || /instr\(trim\(contact_email\)/.test(sql))) throw new Error('D1_ERROR: boom jo@acme-wind.example');
    return real(sql);
  };
  const logs = [];
  const orig = console.error;
  console.error = (...a) => logs.push(a.join(' '));
  try {
    const { status, body } = await page(w, cookie, 'uk');
    assert.equal(status, 200);
    assert.match(body, /<h1>Your account<\/h1>/);
    assert.doesNotMatch(body, /employer-scope-hint/);
  } finally {
    console.error = orig;
  }
  assert.ok(logs.some((l) => l.startsWith('accounts: scope_hint_failed')));
  assert.ok(!logs.join('\n').includes('jo@'), 'no address in the log');
});

test('/employer/ helper: the refusal page notice for an empty scope (message only), and the queries use indexes', async () => {
  const w = await world();
  link(w, 'jo@acme-wind.example', 'ie:strat:1');
  const { employerScopeHintHtml, SQL_SCOPE_ON_SITE, SQL_DOMAIN_ON_SITE } = await workerModule('accounts/scope_hints.js');
  const url = new URL('https://greenjobs.co.uk/employer/');
  const html = await employerScopeHintHtml(w.env, { email: 'jo@acme-wind.example', site: 'uk', now: w.clock.now, url });
  assert.match(html, /Your employer account is on greenjobs\.ie/);
  assert.equal(await employerScopeHintHtml({ ...w.env, EMPLOYER_SCOPE_HINTS_ENABLED: '0' }, { email: 'jo@acme-wind.example', site: 'uk', now: w.clock.now, url }), '');
  assert.equal(await employerScopeHintHtml({ ...w.env, DB: { prepare() { throw new Error('x'); } } }, { email: 'jo@acme-wind.example', site: 'uk', now: w.clock.now, url }), '');
  const plan = (sql, ...p) => JSON.stringify(w.db.sqlite.prepare(`EXPLAIN QUERY PLAN ${sql}`).all(...p));
  assert.match(plan(SQL_SCOPE_ON_SITE, 'a@b.c', T0, 'uk'), /sqlite_autoindex_employer_accounts_1|USING (PRIMARY KEY|INDEX)/);
  assert.match(plan(SQL_DOMAIN_ON_SITE, 'uk', 'b.c'), /employers_contact_domain/);
});

test('/employer/ refusal page through the Worker: the hint replaces "Register your company" (still 403); flag off -> as before', async () => {
  for (const [env, hinted] of [[{}, true], [{ EMPLOYER_SCOPE_HINTS_ENABLED: '0' }, false]]) {
    const w = await world(env);
    link(w, 'jo@acme-wind.example', 'ie:strat:1');
    const cookie = await signIn(w, 'jo@acme-wind.example', 'uk');
    const r = await w.fetch(new Request('https://www.greenjobs.co.uk/employer/', { headers: { Cookie: cookie, 'CF-Connecting-IP': '198.51.100.77', Accept: 'text/html,application/xhtml+xml,*/*;q=0.8' } }));
    assert.equal(r.status, 403);
    const html = await r.text();
    assert.match(html, /<h1>No company to post for<\/h1>/);
    if (hinted) {
      assert.match(html, /Your employer account is on greenjobs\.ie\./);
      assert.ok(html.includes('href="https://www.greenjobs.ie/ie/account/"'));
      assert.doesNotMatch(html, /Register your company/);
      assert.ok(!html.includes('Secret'));
    } else {
      assert.match(html, /Register your company/);
      assert.doesNotMatch(html, /employer-scope-hint/);
    }
  }
});
