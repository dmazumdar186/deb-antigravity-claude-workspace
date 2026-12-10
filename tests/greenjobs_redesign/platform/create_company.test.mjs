// Staff console "Create company" (Diana 10 Dec 2026): POST /api/admin/accounts/create-company (register.js
// staffCreateCompany) + the form on /admin/accounts. Synthetic people and companies only.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, FakeD1, makeWorld, MIGRATIONS, MIGRATIONS_DIR } from './helpers.mjs';
import { readdirSync } from 'node:fs';

const KEY = 'test-account-signing-key-0123456789abcdef';
const SVC = 'svc-smoke.access';
const PATH = '/api/admin/accounts/create-company';
const T0 = '2026-11-01T09:00:00Z';
const CONTACT = 'ciara@tidal-power.example';

async function world() {
  const w = await makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, EMPLOYER_POSTING_ENABLED: '1',
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ACCESS_SERVICE_TOKEN_IDS: SVC,
  });
  const s = w.db.sqlite;
  s.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, website, created_at, updated_at)
    VALUES (?1, ?2, 'strategies', ?3, ?4, ?5, ?6, ?7, ?7)`).run('ie:strat:500', 'ie', '500', 'Acme Ecology Ltd', 'acme ecology', 'https://www.acme-ecology.example/about', T0);
  const acct = s.prepare(`INSERT INTO accounts (id, email_norm, status, origin, created_at, updated_at) VALUES (?1, ?2, ?3, 'import', ?4, ?4)`);
  acct.run('acct:aaaaaaaaaaaaaaaaaaaaaaaa', 'cand@example.com', 'active', T0);
  acct.run('acct:bbbbbbbbbbbbbbbbbbbbbbbb', 'off@old-co.example', 'active', T0);
  s.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, created_by, created_at, updated_at) VALUES (?1, ?2, ?3, 'import', ?4, ?4)`)
    .run('off@old-co.example', 'ie:strat:500', 'disabled', T0);
  return w;
}

const body = (o = {}) => ({ company_name: 'Tidal Power Ltd', website: 'tidal-power.example', contact_name: 'Ciara Walsh', contact_email: CONTACT, job_credits: 3, ticket: 'GJ-901', ...o });
const create = async (w, b = {}, o = {}) => w.fetch(await adminRequest('POST', PATH, { body: body(b), ...o }));
const n = (w, sql, ...p) => w.db.q(sql, ...p)[0].n;

test('create company: happy path (approved, credits, ledger, login, ONE mail, audit without the address); contact can post', async () => {
  const w = await world();
  const r = await create(w, { contact_email: '  Ciara@Tidal-Power.example ' });
  assert.equal(r.status, 201, await r.clone().text());
  const j = await r.json();
  assert.match(j.employer_id, /^ie:gj:[0-9a-f-]{36}$/);
  assert.equal(j.job_credits, 3);
  assert.equal(j.mail, 'sent');
  const e = w.db.q('SELECT site, source, name, name_norm, website, contact_email FROM employers WHERE id = ?1', j.employer_id)[0];
  assert.deepEqual({ ...e }, { site: 'ie', source: 'console', name: 'Tidal Power Ltd', name_norm: 'tidal power', website: 'https://tidal-power.example/', contact_email: CONTACT });
  assert.deepEqual(w.db.q('SELECT pending, job_credits FROM employer_entitlements WHERE employer_id = ?1', j.employer_id), [{ pending: 0, job_credits: 3 }]);
  assert.deepEqual(w.db.q("SELECT delta FROM employer_entitlement_ledger WHERE employer_id = ?1 AND kind = 'adjust'", j.employer_id), [{ delta: 3 }]);
  assert.deepEqual(w.db.q('SELECT id, status FROM accounts WHERE email_norm = ?1', CONTACT), [{ id: j.account_id, status: 'active' }]);
  assert.deepEqual(w.db.q('SELECT employer_id, status, created_by FROM employer_accounts WHERE email_norm = ?1', CONTACT),
    [{ employer_id: j.employer_id, status: 'active', created_by: 'keith@greenjobs.ie' }]);
  assert.equal(w.mail.calls.length, 1);
  assert.deepEqual(w.mail.calls[0].payload.to, [CONTACT]);
  assert.match(w.mail.calls[0].payload.text, /Your company has 3 job credits/);
  assert.match(w.mail.calls[0].payload.text, /\/ie\/account\//);
  const au = w.db.q("SELECT actor, entity_id, detail_json FROM audit_log WHERE action = 'employer.console_create'");
  assert.equal(au.length, 1);
  assert.equal(JSON.parse(au[0].detail_json).ticket, 'GJ-901');
  assert.ok(!au[0].detail_json.toLowerCase().includes('ciara'));
  // the contact signs in with the normal email link and posts (one credit used)
  const ip = { 'CF-Connecting-IP': '203.0.113.71' };
  const si = await w.fetch(new Request('https://greenjobs.ie/ie/account/sign-in', { method: 'POST', body: JSON.stringify({ email: CONTACT }),
    headers: { 'Content-Type': 'application/json', Accept: 'application/json', Origin: 'https://greenjobs.ie', ...ip } }));
  assert.equal(si.status, 200);
  const t = decodeURIComponent(/verify\?t=([^\s]+)/.exec(w.mail.calls[1].payload.text)[1]);
  const v = await w.fetch(new Request('https://greenjobs.ie/ie/account/verify', { method: 'POST', body: JSON.stringify({ t }),
    headers: { 'Content-Type': 'application/json', Accept: 'application/json', Origin: 'https://greenjobs.ie', ...ip } }));
  const cookie = (v.headers.get('Set-Cookie') || '').split(';')[0];
  const p = await w.fetch(new Request('https://greenjobs.ie/api/employer/jobs', { method: 'POST',
    body: JSON.stringify({ title: 'Tidal Analyst', location: 'Cork', description: 'Analyse tidal resource data for projects in Munster.', sectors: ['Wind energy'], status: 'live', closing: '2026-12-20' }),
    headers: { Cookie: cookie, Origin: 'https://greenjobs.ie', 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID(), ...ip } }));
  assert.equal(p.status, 201, await p.clone().text());
  assert.equal(w.db.q('SELECT job_credits FROM employer_entitlements WHERE employer_id = ?1', j.employer_id)[0].job_credits, 2);
});

test('create company: credits 0 -> no ledger row; no contact email -> company only, no login, no mail', async () => {
  const w = await world();
  const r = await create(w, { job_credits: 0, contact_email: '', contact_name: undefined });
  assert.equal(r.status, 201);
  const j = await r.json();
  assert.equal(j.account_id, null);
  assert.equal(j.mail, null);
  assert.deepEqual(w.db.q('SELECT pending, job_credits FROM employer_entitlements WHERE employer_id = ?1', j.employer_id), [{ pending: 0, job_credits: 0 }]);
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM employer_entitlement_ledger WHERE employer_id = ?1', j.employer_id), 0);
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM employer_accounts WHERE employer_id = ?1', j.employer_id), 0);
  assert.equal(w.mail.calls.length, 0);
  // job_credits left out = 0
  const d = await create(w, { company_name: 'Default Credits Co', website: '', contact_email: undefined, job_credits: undefined });
  assert.equal((await d.json()).job_credits, 0);
});

test('create company: duplicates create nothing and show the existing record (name, website domain, same site only)', async () => {
  const w = await world();
  const before = n(w, 'SELECT COUNT(*) AS n FROM employers');
  const byName = await create(w, { company_name: 'ACME Ecology Limited', website: 'other.example' });
  assert.equal(byName.status, 409);
  const a = await byName.json();
  assert.equal(a.error, 'company_exists');
  assert.equal(a.match, 'name');
  assert.deepEqual(a.employer, { id: 'ie:strat:500', name: 'Acme Ecology Ltd', website: 'https://www.acme-ecology.example/about' });
  const byDomain = await create(w, { company_name: 'Totally Different Name', website: 'http://ACME-ecology.example/jobs' });
  assert.equal(byDomain.status, 409);
  assert.equal((await byDomain.json()).match, 'domain');
  // a longer domain that merely contains it is not a match
  assert.equal((await create(w, { company_name: 'Sub Co', website: 'notacme-ecology.example', contact_email: '' })).status, 201);
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM employers'), before + 1);
  assert.equal(w.mail.calls.length, 0);
  // another board's console may hold the same name
  assert.equal((await w.fetch(await adminRequest('POST', PATH, { host: 'greenjobs.co.uk', body: body({ company_name: 'Acme Ecology', website: '', contact_email: '' }) }))).status, 201);
});

test('create company: double submit with fresh keys creates exactly 1 company and 1 mail; a replayed key answers the same ids', async () => {
  const w = await world();
  const idem = crypto.randomUUID();
  const [r1, r2] = await Promise.all([create(w, {}, { idem }), create(w, {})]);
  const codes = [r1.status, r2.status].sort();
  assert.deepEqual(codes, [201, 409]);
  const first = await (r1.status === 201 ? r1 : r2).json();
  assert.equal(n(w, "SELECT COUNT(*) AS n FROM employers WHERE name_norm = 'tidal power'"), 1);
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM employer_accounts WHERE email_norm = ?1', CONTACT), 1);
  assert.equal(n(w, "SELECT COUNT(*) AS n FROM employer_dedupe_keys WHERE site = 'ie'"), 2);
  assert.equal(w.mail.calls.length, 1);
  // the same Idempotency-Key again: same ids, no new rows, no second mail
  const w2 = await world();
  const k = crypto.randomUUID();
  const a = await (await create(w2, {}, { idem: k })).json();
  const again = await create(w2, {}, { idem: k });
  assert.equal(again.status, 200);
  const b = await again.json();
  assert.deepEqual([b.replayed, b.employer_id, b.account_id, b.mail], [true, a.employer_id, a.account_id, null]);
  assert.equal(w2.mail.calls.length, 1);
  assert.equal(n(w2, "SELECT COUNT(*) AS n FROM employer_entitlement_ledger WHERE kind = 'adjust'"), 1);
  assert.equal(n(w2, "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'employer.console_create'"), 1);
  // the database itself refuses a second claim of the same normalised name on the site
  assert.throws(() => w2.db.sqlite.prepare("INSERT INTO employer_dedupe_keys (site, kind, key, employer_id, created_at) VALUES ('ie', 'name', 'tidal power', 'x', 'y')").run(), /UNIQUE|PRIMARY/);
  void first;
});

test('create company: login refusals (disabled login, existing account, address case/space) create nothing', async () => {
  const w = await world();
  const before = n(w, 'SELECT COUNT(*) AS n FROM employers');
  const dis = await create(w, { contact_email: 'OFF@old-co.example' });
  assert.equal(dis.status, 409);
  assert.equal((await dis.json()).error, 'login_disabled');
  assert.equal(w.db.q('SELECT status FROM employer_accounts WHERE email_norm = ?1', 'off@old-co.example')[0].status, 'disabled', 'never re-enabled');
  const cand = await create(w, { contact_email: ' Cand@Example.com' });
  assert.equal(cand.status, 409);
  assert.equal((await cand.json()).error, 'email_in_use');
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM employers'), before);
  // a second company for a contact who already has a login is refused (show the existing one)
  const ok = await (await create(w)).json();
  const second = await create(w, { company_name: 'Another Co', website: '', contact_email: 'CIARA@tidal-power.example' });
  assert.equal(second.status, 409);
  assert.deepEqual(await second.json(), { error: 'email_in_use', employer_id: ok.employer_id });
  assert.equal(w.mail.calls.length, 1);
});

test('create company: bad input 400 with fields; staff only; CSRF/JSON/key guards; form on the console', async () => {
  const w = await world();
  const bad = await create(w, { company_name: '<b>', website: 'not a url at all', contact_name: 'x<y', contact_email: 'nope', job_credits: 1001, ticket: '!' });
  assert.equal(bad.status, 400);
  assert.deepEqual((await bad.json()).fields.sort(), ['company_name', 'contact_email', 'contact_name', 'job_credits', 'ticket', 'website']);
  for (const jc of [-1, 1.5, '3']) assert.equal((await create(w, { job_credits: jc })).status, 400);
  assert.equal((await create(w, {}, { claims: { email: undefined, sub: '', common_name: SVC } })).status, 403);
  assert.equal((await create(w, {}, { token: null })).status !== 201, true);
  assert.equal((await create(w, {}, { origin: 'https://evil.example' })).status, 403);
  assert.equal((await create(w, {}, { idem: null })).status, 400);
  assert.equal(n(w, "SELECT COUNT(*) AS n FROM employers WHERE source = 'console'"), 0);
  assert.equal(w.mail.calls.length, 0);
  const page = await (await w.fetch(await adminRequest('GET', '/admin/accounts'))).text();
  assert.match(page, /<h2>Create a company account<\/h2>/);
  assert.match(page, /Add a colleague to a recruiter account/);
  const js = await (await w.fetch(await adminRequest('GET', '/admin/accounts.js'))).text();
  assert.ok(js.includes('/api/admin/accounts/create-company') && !/innerHTML/.test(js));
});

test('migration 0019 backfill: existing duplicates never fail it; first claim (lowest id) wins; re-run adds nothing; matches websiteDomain', async () => {
  const names = readdirSync(MIGRATIONS_DIR).filter((f) => f.endsWith('.sql')).sort();
  const i19 = names.indexOf('0019_employer_dedupe_keys.sql');
  assert.ok(i19 >= 0);
  const d = new FakeD1({ migrate: false });
  for (const m of MIGRATIONS.slice(0, i19)) d.sqlite.exec('BEGIN;\n' + m + '\nCOMMIT;');
  const ins = d.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, website, created_at, updated_at)
    VALUES (?1, ?2, 'strategies', ?3, ?4, ?5, ?6, ?7, ?7)`);
  const rows = [
    ['ie:strat:2', 'ie', '2', 'Dup Co Ltd', 'dup co', 'https://www.dup.example/jobs', T0],
    ['ie:strat:1', 'ie', '1', 'Dup Co', 'dup co', 'HTTP://Dup.Example:8080/?x=1', T0],
    ['ie:strat:3', 'ie', '3', 'Other', 'other', 'dup.example.', T0],
    ['uk:strat:1', 'uk', '1', 'Dup Co', 'dup co', 'https://dup.example', T0],
    ['ie:strat:4', 'ie', '4', 'Odd Web', 'odd web', 'https://user@bad host.example', T0],
    ['ie:strat:5', 'ie', '5', 'No Web', 'no web', null, T0],
  ];
  for (const r of rows) ins.run(...r);
  const m19 = MIGRATIONS[i19];
  d.sqlite.exec('BEGIN;\n' + m19 + '\nCOMMIT;'); // would throw on a PRIMARY KEY clash
  const keys = () => d.q('SELECT site, kind, key, employer_id FROM employer_dedupe_keys ORDER BY site, kind, key');
  const first = keys();
  assert.deepEqual(first, [
    { site: 'ie', kind: 'domain', key: 'dup.example', employer_id: 'ie:strat:1' },
    { site: 'ie', kind: 'name', key: 'dup co', employer_id: 'ie:strat:1' },
    { site: 'ie', kind: 'name', key: 'no web', employer_id: 'ie:strat:5' },
    { site: 'ie', kind: 'name', key: 'odd web', employer_id: 'ie:strat:4' },
    { site: 'ie', kind: 'name', key: 'other', employer_id: 'ie:strat:3' },
    { site: 'uk', kind: 'domain', key: 'dup.example', employer_id: 'uk:strat:1' },
    { site: 'uk', kind: 'name', key: 'dup co', employer_id: 'uk:strat:1' },
  ]);
  assert.equal(d.q('SELECT COUNT(*) AS n FROM employers')[0].n, rows.length); // no employer touched
  d.sqlite.exec('BEGIN;\n' + m19 + '\nCOMMIT;');
  assert.deepEqual(keys(), first); // idempotent
  const { websiteDomain } = await import('../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/accounts/register.js');
  for (const u of ['https://www.dup.example/jobs', 'https://dup.example:8080/?x=1', 'https://dup.example.']) assert.equal(websiteDomain(u), 'dup.example');
});

test('create company: a name claim with no employer row (renamed) answers 409 company_exists without a website, nothing written', async () => {
  const w = await world();
  w.db.sqlite.prepare("INSERT INTO employer_dedupe_keys (site, kind, key, employer_id, created_at) VALUES ('ie', 'name', 'tidal power', 'ie:gj:gone', ?1)").run(T0);
  const before = n(w, 'SELECT COUNT(*) AS n FROM employers');
  const r = await create(w, { website: '', contact_email: '' });
  assert.equal(r.status, 409, await r.clone().text());
  const j = await r.json();
  assert.equal(j.error, 'company_exists');
  assert.equal(j.match, 'name');
  assert.equal(j.employer_id, 'ie:gj:gone');
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM employers'), before);
  assert.equal(w.mail.calls.length, 0);
});
