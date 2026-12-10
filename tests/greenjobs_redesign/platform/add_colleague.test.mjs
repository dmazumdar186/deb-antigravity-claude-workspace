// Staff console: add a colleague's login to a recruiter account (final check 25 Nov, operator risk 3). Accounts come
// from the REAL importer on the synthetic export (fake people only), exactly as accounts.test.mjs does.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { adminRequest, makeWorld, REPO } from './helpers.mjs';

const KEY = 'test-account-signing-key-0123456789abcdef';
const SVC = 'svc-smoke.access';
const FX = resolve(REPO, 'tests/greenjobs_redesign/fixtures/strategies/accounts');
const IMPORT = resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/strategies_import.py');
const PATH = '/api/admin/accounts/add-colleague';
const COLLEAGUE = 'second.recruiter@acme-ecology.example';

let sql = null;
function importSql() {
  if (sql) return sql;
  const dir = mkdtempSync(join(tmpdir(), 'gj-colleague-'));
  const r = spawnSync('python3', [IMPORT, '--report', 'accounts', '--site', 'ie', '--registration-csv', `${FX}/ie_registration.csv`,
    '--recruiters-csv', `${FX}/ie_recruiters.csv`, '--skip-cross-site-gate', '--emit-sql', join(dir, 'ie.sql')], { encoding: 'utf-8' });
  assert.equal(r.status, 0, r.stdout + r.stderr);
  sql = readFileSync(join(dir, 'ie.sql'), 'utf8');
  return sql;
}

async function world() {
  const w = await makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, EMPLOYER_POSTING_ENABLED: '1',
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ACCESS_SERVICE_TOKEN_IDS: SVC,
  });
  w.db.sqlite.exec(importSql());
  return w;
}

const add = async (w, body, o = {}) => w.fetch(await adminRequest('POST', PATH, { body: { recruiter: '900', email: COLLEAGUE, ticket: 'GJ-777', ...body }, ...o }));
const audits = (w) => w.db.q("SELECT actor, entity_id, detail_json FROM audit_log WHERE action = 'account.colleague_add'");

test('add colleague: dry run by default writes nothing and sends nothing', async () => {
  const w = await world();
  const r = await add(w, {});
  assert.equal(r.status, 200);
  const j = await r.json();
  assert.equal(j.status, 'would_add');
  assert.equal(j.dry_run, true);
  assert.equal(j.employer_id, 'ie:strat:900');
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM accounts WHERE email_norm = ?1', COLLEAGUE)[0].n, 0);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM employer_accounts WHERE email_norm = ?1', COLLEAGUE)[0].n, 0);
  assert.equal(audits(w).length, 0);
  assert.equal(w.mail.calls.length, 0);
});

test('add colleague: apply is idempotent with one audit row (no address in it)', async () => {
  const w = await world();
  const idem = crypto.randomUUID();
  const r = await add(w, { apply: true, email: 'Second.Recruiter@Acme-Ecology.example' }, { idem });
  assert.equal(r.status, 201, await r.clone().text());
  const j = await r.json();
  assert.equal(j.status, 'added');
  assert.equal(j.mail, null); // no mail unless asked
  assert.equal(w.mail.calls.length, 0);
  const a = w.db.q('SELECT id, status, origin FROM accounts WHERE email_norm = ?1', COLLEAGUE)[0];
  assert.deepEqual({ ...a }, { id: j.account_id, status: 'active', origin: 'signup' });
  const ea = w.db.q('SELECT status, created_by FROM employer_accounts WHERE email_norm = ?1', COLLEAGUE);
  assert.deepEqual(ea.map((x) => [x.status, x.created_by]), [['active', 'keith@greenjobs.ie']]);
  for (const o of [{ idem }, {}]) { // same key replayed, then a fresh key: both converge, no second row
    const again = await add(w, { apply: true }, o);
    assert.equal(again.status, 200);
    assert.equal((await again.json()).status, 'exists');
  }
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM employer_accounts WHERE email_norm = ?1', COLLEAGUE)[0].n, 1);
  const au = audits(w);
  assert.equal(au.length, 1);
  assert.equal(au[0].actor, 'keith@greenjobs.ie');
  assert.equal(au[0].entity_id, 'ie:strat:900');
  assert.equal(JSON.parse(au[0].detail_json).ticket, 'GJ-777');
  assert.ok(!au[0].detail_json.toLowerCase().includes('second.recruiter'));
});

test('add colleague: refusals (email of another account, disabled login, other site, unknown, service token, bad input)', async () => {
  const w = await world();
  const taken = await add(w, { apply: true, email: 'ana.test@example.com' }); // a candidate's address
  assert.equal(taken.status, 409);
  assert.equal((await taken.json()).error, 'email_in_use');
  const owner = await add(w, { apply: true, recruiter: '901', email: 'jobs@acme-ecology.example' }); // recruiter 900's login
  assert.equal(owner.status, 409);
  // a login staff disabled is never silently re-enabled
  await add(w, { apply: true });
  w.db.sqlite.exec(`UPDATE employer_accounts SET status = 'disabled' WHERE email_norm = '${COLLEAGUE}'`);
  const dis = await add(w, { apply: true });
  assert.equal(dis.status, 409);
  assert.equal((await dis.json()).error, 'login_disabled');
  assert.equal((await add(w, { apply: true, recruiter: 'uk:strat:900', email: 'x@acme.example' })).status, 400);
  assert.equal((await add(w, { apply: true, recruiter: '424242', email: 'x@acme.example' })).status, 404);
  const svc = await add(w, { apply: true, email: 'y@acme.example' }, { claims: { email: undefined, sub: '', common_name: SVC } });
  assert.equal(svc.status, 403);
  const bad = await add(w, { apply: 'yes', ticket: '', email: 'nope' });
  assert.equal(bad.status, 400);
  assert.deepEqual((await bad.json()).fields.sort(), ['apply', 'email', 'ticket']);
  assert.equal(audits(w).length, 1); // only the one real add
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM accounts WHERE email_norm IN ('x@acme.example', 'y@acme.example')")[0].n, 0);
});

test('add colleague: send_link mails the normal sign-in link once; the colleague then reaches the employer console', async () => {
  const w = await world();
  const r = await add(w, { apply: true, send_link: true });
  assert.equal(r.status, 201);
  assert.equal((await r.json()).mail, 'sent');
  assert.equal(w.mail.calls.length, 1);
  assert.deepEqual(w.mail.calls[0].payload.to, [COLLEAGUE]);
  const again = await add(w, { apply: true, send_link: true });
  assert.equal((await again.json()).mail, null); // an existing login gets no second mail from here
  assert.equal(w.mail.calls.length, 1);
  const t = decodeURIComponent(/verify\?t=([^\s]+)/.exec(w.mail.calls[0].payload.text)[1]);
  const v = await w.fetch(new Request('https://greenjobs.ie/ie/account/verify', {
    method: 'POST', body: JSON.stringify({ t }),
    headers: { 'Content-Type': 'application/json', Accept: 'application/json', Origin: 'https://greenjobs.ie', 'CF-Connecting-IP': '203.0.113.61' },
  }));
  assert.equal(v.status, 200);
  const cookie = (v.headers.get('Set-Cookie') || '').split(';')[0];
  const list = await w.fetch(new Request('https://greenjobs.ie/api/employer/jobs', { headers: { Cookie: cookie, 'CF-Connecting-IP': '203.0.113.61' } }));
  assert.equal(list.status, 200);
  const page = await (await w.fetch(await adminRequest('GET', '/admin/accounts'))).text();
  assert.match(page, /Add a colleague to a recruiter account/);
});

test('add colleague: a company made with Create company (id ie:gj:<uuid>) is accepted; another board\'s gj id is refused', async () => {
  const w = await world();
  const c = await (await w.fetch(await adminRequest('POST', '/api/admin/accounts/create-company', { body: { company_name: 'Tidal Power Ltd', website: 'tidal-power.example',
    contact_name: 'Ciara Walsh', contact_email: 'ciara@tidal-power.example', phone: '+353 21 123 4567', job_credits: 0, ticket: 'GJ-901' } }))).json();
  assert.match(c.employer_id, /^ie:gj:/);
  const r = await add(w, { apply: true, recruiter: c.employer_id, email: 'second@tidal-power.example' });
  assert.equal(r.status, 201, await r.clone().text());
  assert.equal((await r.json()).employer_id, c.employer_id);
  assert.equal(w.db.q("SELECT status FROM employer_accounts WHERE email_norm = 'second@tidal-power.example' AND employer_id = ?1", c.employer_id)[0].status, 'active');
  assert.equal((await add(w, { apply: true, recruiter: c.employer_id.replace(/^ie:/, 'uk:'), email: 'third@tidal-power.example' })).status, 400);
});
