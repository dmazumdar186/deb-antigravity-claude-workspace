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

async function world(extra = {}) {
  const w = await makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, EMPLOYER_POSTING_ENABLED: '1',
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ACCESS_SERVICE_TOKEN_IDS: SVC, ...extra,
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

const body = (o = {}) => ({ company_name: 'Tidal Power Ltd', website: 'tidal-power.example', contact_name: 'Ciara Walsh', contact_email: CONTACT, phone: '+353 (21) 123-4567', job_credits: 3, ticket: 'GJ-901', ...o });
const create = async (w, b = {}, o = {}) => w.fetch(await adminRequest('POST', PATH, { body: body(b), ...o }));
const n = (w, sql, ...p) => w.db.q(sql, ...p)[0].n;

test('create company: happy path (approved, credits, ledger, login, client mail + one per admin, audit without the address); contact can post', async () => {
  const w = await world();
  const r = await create(w, { contact_email: '  Ciara@Tidal-Power.example ' });
  assert.equal(r.status, 201, await r.clone().text());
  const j = await r.json();
  assert.match(j.employer_id, /^ie:gj:[0-9a-f-]{36}$/);
  assert.equal(j.job_credits, 3);
  assert.equal(j.mail, 'sent');
  assert.deepEqual(j.staff_mail, { to: 2, sent: 2, dry_run: 0, failed: 0 });
  const e = w.db.q('SELECT site, source, name, name_norm, website, contact_email, phone FROM employers WHERE id = ?1', j.employer_id)[0];
  assert.deepEqual({ ...e }, { site: 'ie', source: 'console', name: 'Tidal Power Ltd', name_norm: 'tidal power', website: 'https://tidal-power.example/', contact_email: CONTACT, phone: '+353 (21) 123-4567' });
  assert.deepEqual(w.db.q('SELECT pending, job_credits FROM employer_entitlements WHERE employer_id = ?1', j.employer_id), [{ pending: 0, job_credits: 3 }]);
  assert.deepEqual(w.db.q("SELECT delta FROM employer_entitlement_ledger WHERE employer_id = ?1 AND kind = 'adjust'", j.employer_id), [{ delta: 3 }]);
  assert.deepEqual(w.db.q('SELECT id, status FROM accounts WHERE email_norm = ?1', CONTACT), [{ id: j.account_id, status: 'active' }]);
  assert.deepEqual(w.db.q('SELECT employer_id, status, created_by FROM employer_accounts WHERE email_norm = ?1', CONTACT),
    [{ employer_id: j.employer_id, status: 'active', created_by: 'keith@greenjobs.ie' }]);
  assert.equal(w.mail.calls.length, 3);
  assert.deepEqual(w.mail.calls[0].payload.to, [CONTACT]);
  assert.match(w.mail.calls[0].payload.text, /Your company has 3 job credits/);
  assert.match(w.mail.calls[0].payload.text, /\/ie\/account\//);
  assert.match(w.mail.calls[0].payload.text, /greenjobs\.ie/); // the client mail names the site
  // one admin copy per address in STAFF_EMAILS (test config), each to exactly one admin, with the site and the details
  assert.deepEqual(w.mail.calls.slice(1).map((c) => c.payload.to[0]).sort(), ['keith@greenjobs.ie', 'staff@greenjobs.ie']);
  for (const c of w.mail.calls.slice(1)) {
    assert.equal(c.payload.to.length, 1);
    assert.match(c.payload.text, /^Site: IE \(greenjobs\.ie\)$/m);
    assert.match(c.payload.text, /^Company: Tidal Power Ltd$/m);
    assert.match(c.payload.text, /^Contact email: ciara@tidal-power\.example$/m);
    assert.match(c.payload.text, /^Phone: \+353 \(21\) 123-4567$/m);
    assert.match(c.payload.text, /^Ticket: GJ-901$/m);
    assert.ok(!c.payload.html, 'text/plain only');
  }
  const au = w.db.q("SELECT actor, entity_id, detail_json FROM audit_log WHERE action = 'employer.console_create'");
  assert.equal(au.length, 1);
  assert.equal(JSON.parse(au[0].detail_json).ticket, 'GJ-901');
  assert.ok(!au[0].detail_json.toLowerCase().includes('ciara'));
  // the contact signs in with the normal email link and posts (one credit used)
  const ip = { 'CF-Connecting-IP': '203.0.113.71' };
  const si = await w.fetch(new Request('https://greenjobs.ie/ie/account/sign-in', { method: 'POST', body: JSON.stringify({ email: CONTACT }),
    headers: { 'Content-Type': 'application/json', Accept: 'application/json', Origin: 'https://greenjobs.ie', ...ip } }));
  assert.equal(si.status, 200);
  const t = decodeURIComponent(/verify\?t=([^\s]+)/.exec(w.mail.calls[3].payload.text)[1]);
  const v = await w.fetch(new Request('https://greenjobs.ie/ie/account/verify', { method: 'POST', body: JSON.stringify({ t }),
    headers: { 'Content-Type': 'application/json', Accept: 'application/json', Origin: 'https://greenjobs.ie', ...ip } }));
  const cookie = (v.headers.get('Set-Cookie') || '').split(';')[0];
  const p = await w.fetch(new Request('https://greenjobs.ie/api/employer/jobs', { method: 'POST',
    body: JSON.stringify({ title: 'Tidal Analyst', location: 'Cork', description: 'Analyse tidal resource data for projects in Munster.', sectors: ['Wind energy'], status: 'live', closing: '2026-12-20' }),
    headers: { Cookie: cookie, Origin: 'https://greenjobs.ie', 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID(), ...ip } }));
  assert.equal(p.status, 201, await p.clone().text());
  assert.equal(w.db.q('SELECT job_credits FROM employer_entitlements WHERE employer_id = ?1', j.employer_id)[0].job_credits, 2);
});

test('create company: credits 0 -> no ledger row; every field is mandatory (400 names each missing field)', async () => {
  const w = await world();
  const r = await create(w, { job_credits: 0 });
  assert.equal(r.status, 201);
  const j = await r.json();
  assert.deepEqual(w.db.q('SELECT pending, job_credits FROM employer_entitlements WHERE employer_id = ?1', j.employer_id), [{ pending: 0, job_credits: 0 }]);
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM employer_entitlement_ledger WHERE employer_id = ?1', j.employer_id), 0);
  assert.match(w.mail.calls[0].payload.text, /no job credits yet/);
  const w2 = await world();
  const fields = ['company_name', 'website', 'contact_name', 'contact_email', 'phone', 'job_credits', 'ticket'];
  for (const f of fields) {
    for (const v of [undefined, '', '   ', null]) {
      const res = await create(w2, { [f]: v });
      assert.equal(res.status, 400, `${f}=${JSON.stringify(v)}`);
      assert.deepEqual((await res.json()).fields, [f], `${f}=${JSON.stringify(v)}`);
    }
  }
  const all = await w2.fetch(await adminRequest('POST', PATH, { body: {} }));
  assert.equal(all.status, 400);
  assert.deepEqual((await all.json()).fields, fields);
  assert.equal(n(w2, "SELECT COUNT(*) AS n FROM employers WHERE source = 'console'"), 0);
  assert.equal(w2.mail.calls.length, 0);
});

test('create company: no HTML or markup in any field (< > entities script: control chars), trimmed, length-capped', async () => {
  const w = await world({ RATE_ADMIN_PER_MIN: '1000' });
  const hostile = ['<b>x</b>', 'Bee &amp; Co', 'A &#60;b', 'A &#x3c;b', 'javascript:alert(1)', 'JavaScript :x', 'data:text/html,x',
    'A\u0000B', 'A\u0007B', 'Line\nBreak', 'Tab\there', 'A\u202eB', 'Zero\u200bWidth', 'x>y'];
  for (const f of ['company_name', 'website', 'contact_name', 'contact_email', 'phone', 'ticket']) {
    for (const h of hostile) {
      const res = await create(w, { [f]: h });
      assert.equal(res.status, 400, `${f}=${JSON.stringify(h)}`);
      assert.ok((await res.json()).fields.includes(f), `${f}=${JSON.stringify(h)}`);
    }
  }
  // length caps (after trimming): one over the cap is refused, padding outside the cap is trimmed away
  const over = { company_name: 'C'.repeat(201), website: `https://${'w'.repeat(190)}.example`, contact_name: 'Ann ' + 'B'.repeat(117), contact_email: `${'e'.repeat(64)}@${'d'.repeat(63)}.${'d'.repeat(63)}.${'d'.repeat(63)}.ie`, phone: '1'.repeat(21), ticket: 'T'.repeat(65) };
  for (const [f, v] of Object.entries(over)) assert.deepEqual((await (await create(w, { [f]: v })).json()).fields, [f], f);
  // phone: digits + - ( ) and spaces only, 7..20 characters, at least 7 digits
  for (const ph of ['12345', '+1 23 45', '123.456.7890', '0861234567x', '+353/21/1234567', '(+) ---- ( )', '012345a']) {
    assert.deepEqual((await (await create(w, { phone: ph })).json()).fields, ['phone'], ph);
  }
  assert.equal(n(w, "SELECT COUNT(*) AS n FROM employers WHERE source = 'console'"), 0);
  // a plain ampersand is fine; values are trimmed before they are stored
  const ok = await create(w, { company_name: '  Bee & Sea Energy  ', website: ' bee-sea.example ', contact_name: '  Ann Lee ', contact_email: ' ann@bee-sea.example ', phone: '  086 123 4567  ', ticket: ' GJ-7 ' });
  assert.equal(ok.status, 201, await ok.clone().text());
  const e = w.db.q("SELECT name, contact_name, contact_email, phone FROM employers WHERE source = 'console'")[0];
  assert.deepEqual({ ...e }, { name: 'Bee & Sea Energy', contact_name: 'Ann Lee', contact_email: 'ann@bee-sea.example', phone: '086 123 4567' });
  assert.equal(JSON.parse(w.db.q("SELECT detail_json FROM audit_log WHERE action = 'employer.console_create'")[0].detail_json).ticket, 'GJ-7');
});

test('create company: admin recipients come from config (STAFF_EMAILS + REGISTRATION_NOTIFY_EMAIL, deduped; else OPS_ALERT_EMAIL)', async () => {
  const { adminRecipients, companyCreatedStaffEmail, mailText } = await import('../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/accounts/register.js');
  assert.deepEqual(adminRecipients({ STAFF_EMAILS: 'a@x.example, B@x.example', REGISTRATION_NOTIFY_EMAIL: 'b@x.example,c@x.example,not-an-address' }),
    ['a@x.example', 'b@x.example', 'c@x.example']);
  assert.deepEqual(adminRecipients({ OPS_ALERT_EMAIL: 'ops@x.example' }), ['ops@x.example']);
  assert.deepEqual(adminRecipients({}), []);
  // the mail body never carries markup or line breaks from a value (defence in depth behind the 400s)
  assert.equal(mailText('a<b>\r\nc'), 'ab c');
  const m = companyCreatedStaffEmail({ MAIL_FROM: 'GreenJobs <applications@greenjobs.ie>' }, { to: 'a@x.example', site: 'uk', origin: 'https://greenjobs.co.uk', eid: 'uk:gj:1',
    company: 'Evil <script>\nCo', website: 'https://e.example/', contact: 'A B', email: 'a@e.example', phone: '0123 456 789', credits: 1, ticket: 'T-1', actor: 'staff@x.example' });
  assert.ok(!/[<>]/.test(m.text.replace(/^.*GreenJobs <applications@greenjobs\.ie>.*$/m, '')));
  assert.match(m.text, /^Site: UK \(greenjobs\.co\.uk\)$/m);
  assert.match(m.text, /^Company: Evil script Co$/m);
  assert.ok(!/[\r\n]/.test(m.subject));
});

test('create company: mail failure keeps the company, logs loudly with counts only and an audit row', async () => {
  const w = await world();
  w.mail.ok = false;
  const logged = [];
  const orig = console.error;
  console.error = (...a) => logged.push(a.join(' '));
  let r;
  try { r = await create(w); } finally { console.error = orig; }
  assert.equal(r.status, 201, await r.clone().text());
  const j = await r.json();
  assert.notEqual(j.mail, 'sent');
  assert.equal(j.staff_mail.failed, 2);
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM employers WHERE id = ?1', j.employer_id), 1);
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM employer_accounts WHERE employer_id = ?1', j.employer_id), 1);
  const loud = logged.filter((l) => l.includes('COMPANY CREATED BUT MAIL NOT DELIVERED'));
  assert.equal(loud.length, 1);
  assert.ok(!/@/.test(loud[0]) && !/ciara/i.test(loud[0]), 'no address or name in the log');
  const au = w.db.q("SELECT detail_json FROM audit_log WHERE action = 'employer.console_create_mail_failed'");
  assert.equal(au.length, 1);
  assert.ok(!au[0].detail_json.includes('@'));
});

test('create company: staging-style dry run (DRY_RUN=1) sends nothing but reports dry_run for the client and every admin', async () => {
  const w = await makeWorld({ ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, EMPLOYER_POSTING_ENABLED: '1', DRY_RUN: '1', MAIL_PROVIDER: 'none',
    STAFF_EMAILS: 'keith@greenjobs.ie,a1@greenjobs.ie,a2@greenjobs.ie', REGISTRATION_NOTIFY_EMAIL: 'a1@greenjobs.ie,a3@greenjobs.ie' });
  const r = await create(w);
  assert.equal(r.status, 201, await r.clone().text());
  const j = await r.json();
  assert.equal(j.mail, 'dry_run');
  assert.deepEqual(j.staff_mail, { to: 4, sent: 0, dry_run: 4, failed: 0 });
  assert.equal(w.mail.calls.length, 0);
  assert.equal(n(w, "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'employer.console_create_mail_failed'"), 0);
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
  assert.equal((await create(w, { company_name: 'Sub Co', website: 'notacme-ecology.example', contact_email: 'sub@notacme-ecology.example' })).status, 201);
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM employers'), before + 1);
  assert.equal(w.mail.calls.length, 3); // only the one created company mailed (client + 2 admins)
  // another board's console may hold the same name
  assert.equal((await w.fetch(await adminRequest('POST', PATH, { host: 'greenjobs.co.uk', body: body({ company_name: 'Acme Ecology', website: 'acme-ecology-uk.example', contact_email: 'uk@acme-ecology-uk.example' }) }))).status, 201);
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
  assert.equal(w.mail.calls.length, 3);
  // the same Idempotency-Key again: same ids, no new rows, no second mail
  const w2 = await world();
  const k = crypto.randomUUID();
  const a = await (await create(w2, {}, { idem: k })).json();
  const again = await create(w2, {}, { idem: k });
  assert.equal(again.status, 200);
  const b = await again.json();
  assert.deepEqual([b.replayed, b.employer_id, b.account_id, b.mail], [true, a.employer_id, a.account_id, null]);
  assert.equal(w2.mail.calls.length, 3);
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
  const second = await create(w, { company_name: 'Another Co', website: 'another-co.example', contact_email: 'CIARA@tidal-power.example' });
  assert.equal(second.status, 409);
  assert.deepEqual(await second.json(), { error: 'email_in_use', employer_id: ok.employer_id });
  assert.equal(w.mail.calls.length, 3);
});

test('create company: bad input 400 with fields; staff only; CSRF/JSON/key guards; form on the console', async () => {
  const w = await world();
  const bad = await create(w, { company_name: '<b>', website: 'not a url at all', contact_name: 'x<y', contact_email: 'nope', phone: 'call me', job_credits: 1001, ticket: '!' });
  assert.equal(bad.status, 400);
  assert.deepEqual((await bad.json()).fields.sort(), ['company_name', 'contact_email', 'contact_name', 'job_credits', 'phone', 'ticket', 'website']);
  for (const jc of [-1, 1.5, '3']) assert.equal((await create(w, { job_credits: jc })).status, 400);
  assert.equal((await create(w, {}, { claims: { email: undefined, sub: '', common_name: SVC } })).status, 403);
  assert.equal((await create(w, {}, { token: null })).status !== 201, true);
  assert.equal((await create(w, {}, { origin: 'https://evil.example' })).status, 403);
  assert.equal((await create(w, {}, { idem: null })).status, 400);
  assert.equal(n(w, "SELECT COUNT(*) AS n FROM employers WHERE source = 'console'"), 0);
  assert.equal(w.mail.calls.length, 0);
  const page = await (await w.fetch(await adminRequest('GET', '/admin/accounts'))).text();
  assert.match(page, /<h2>Create a company account<\/h2>/);
  // every input of the create form is required in the browser too, and each pattern compiles under the v flag
  const form = /<form id="company">([\s\S]*?)<\/form>/.exec(page)[1];
  const inputs = [...form.matchAll(/<input ([^>]*)>/g)].map((m) => m[1]);
  assert.deepEqual(inputs.map((a) => /name="([^"]+)"/.exec(a)[1]), ['company_name', 'website', 'contact_name', 'contact_email', 'phone', 'job_credits', 'ticket']);
  for (const a of inputs) {
    assert.match(a, /\brequired\b/, a);
    const pat = /pattern="([^"]+)"/.exec(a);
    if (pat) new RegExp(`^(?:${pat[1]})$`, 'v');
  }
  assert.ok(!/name="job_credits"[^>]*value=/.test(form), 'no default credits');
  assert.match(page, /id="company-result" role="status"/);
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
  const r = await create(w, { website: 'tidal-renamed.example' });
  assert.equal(r.status, 409, await r.clone().text());
  const j = await r.json();
  assert.equal(j.error, 'company_exists');
  assert.equal(j.match, 'name');
  assert.equal(j.employer_id, 'ie:gj:gone');
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM employers'), before);
  assert.equal(w.mail.calls.length, 0);
});

test('create company: shared hosts (gov.uk, gov.ie, LinkedIn, placeholders) never count as the same company; a council subdomain still does; the name rule still applies', async () => {
  const w = await world();
  const s = w.db.sqlite;
  const emp = s.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, website, created_at, updated_at)
    VALUES (?1, 'ie', 'strategies', ?2, ?3, ?4, ?5, ?6, ?6)`);
  emp.run('ie:strat:601', '601', 'Natural Body One', 'natural body one', 'https://www.gov.uk/government/organisations/body-one', T0);
  emp.run('ie:strat:602', '602', 'Some Council', 'some council', 'https://www.somecouncil.gov.uk/jobs', T0);
  emp.run('ie:strat:603', '603', 'Linked Co', 'linked co', 'https://uk.linkedin.com/company/linked-co', T0);
  // the 0019 backfill would have claimed these hosts for the rows above
  const claim = s.prepare(`INSERT INTO employer_dedupe_keys (site, kind, key, employer_id, created_at) VALUES ('ie', 'domain', ?1, ?2, ?3)`);
  claim.run('gov.uk', 'ie:strat:601', T0);
  claim.run('somecouncil.gov.uk', 'ie:strat:602', T0);
  claim.run('uk.linkedin.com', 'ie:strat:603', T0);
  const ok = [
    { company_name: 'Natural Body Two', website: 'https://www.gov.uk/government/organisations/body-two', contact_email: 'a@body-two.example' },
    { company_name: 'Department Three', website: 'gov.ie/en/organisation/dept-three', contact_email: 'b@dept-three.example' },
    { company_name: 'Other Linked Co', website: 'https://ie.linkedin.com/company/other', contact_email: 'c@other.example' },
    { company_name: 'Placeholder Site Co', website: 'greenjobs.ie', contact_email: 'd@placeholder.example' },
  ];
  for (const [i, b] of ok.entries()) {
    const r = await create(w, b, { headers: { 'Idempotency-Key': `shared-host-${i}` } });
    assert.equal(r.status, 201, `${b.website}: ${await r.clone().text()}`);
  }
  const council = await create(w, { company_name: 'Different Council Name', website: 'https://somecouncil.gov.uk/', contact_email: 'e@council.example' }, { headers: { 'Idempotency-Key': 'shared-host-c' } });
  assert.equal(council.status, 409);
  assert.equal((await council.json()).match, 'domain');
  const sameName = await create(w, { company_name: 'Natural Body One', website: 'https://www.gov.uk/x', contact_email: 'f@x.example' }, { headers: { 'Idempotency-Key': 'shared-host-n' } });
  assert.equal(sameName.status, 409);
  assert.equal((await sameName.json()).match, 'name');
  const { dedupeDomain } = await import('../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/accounts/register.js');
  assert.equal(dedupeDomain('https://www.gov.uk/a'), null);
  assert.equal(dedupeDomain('https://m.facebook.com/x'), null);
  assert.equal(dedupeDomain('https://www.rwe.com/careers'), 'rwe.com');
  assert.equal(dedupeDomain('https://forestry.gov.uk'), 'forestry.gov.uk');
  assert.equal(dedupeDomain('https://notlinkedin.com'), 'notlinkedin.com');
});

test('create company: the same contact on the OTHER board links the existing login (409 linkable, then 201 with link_existing); never a second account', async () => {
  const w = await world();
  const ie = await (await create(w)).json();
  const uk = { host: 'greenjobs.co.uk', origin: 'https://greenjobs.co.uk' };
  const ask = await create(w, { company_name: 'Tidal Power UK Ltd', website: 'tidal-power.co.uk', contact_email: 'Ciara@Tidal-Power.example' }, uk);
  assert.equal(ask.status, 409);
  assert.deepEqual(await ask.json(), { error: 'email_in_use', employer_id: ie.employer_id, linkable: true, other_site: 'ie' });
  assert.equal(n(w, "SELECT COUNT(*) AS n FROM employers WHERE site = 'uk'"), 0, 'nothing written before the staff choice');
  const r = await create(w, { company_name: 'Tidal Power UK Ltd', website: 'tidal-power.co.uk', contact_email: 'Ciara@Tidal-Power.example', link_existing: true }, uk);
  assert.equal(r.status, 201, await r.clone().text());
  const j = await r.json();
  assert.match(j.employer_id, /^uk:gj:[0-9a-f-]{36}$/);
  assert.equal(j.linked_existing, true);
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM accounts WHERE email_norm = ?1', CONTACT), 1, 'one account, no duplicate');
  assert.deepEqual(w.db.q("SELECT employer_id FROM employer_accounts WHERE email_norm = ?1 AND status = 'active' ORDER BY employer_id", CONTACT).map((x) => x.employer_id), [ie.employer_id, j.employer_id]);
  // the same board is never "linkable" (one company per contact per board), and a candidate's address never is
  const same = await create(w, { company_name: 'Another Co', website: 'another-co.example', link_existing: true });
  assert.deepEqual(await same.json(), { error: 'email_in_use', employer_id: ie.employer_id });
  const cand = await create(w, { company_name: 'Cand Co', website: 'cand-co.example', contact_email: 'cand@example.com', link_existing: true });
  assert.equal(cand.status, 409);
  assert.equal((await cand.json()).linkable, undefined);
  // the console message points to a path that works
  const js = await (await w.fetch(await adminRequest('GET', '/admin/accounts.js'))).text();
  assert.ok(js.includes('link_existing'));
});
