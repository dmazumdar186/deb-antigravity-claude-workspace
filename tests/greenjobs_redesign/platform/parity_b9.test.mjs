// B9 (parity spec, 28 Dec 2026): built behaviours that had no test of their own.
//   1. staff set a company's credits: the limits (0 to 100,000, whole numbers) and the stale-version refusal
//   2. a candidate's profile edit refuses over-long and hostile values and stores nothing
//   3. a company with punctuation in its name and a plus-address is accepted on registration

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld } from './helpers.mjs';

const KEY = 'test-account-signing-key-0123456789abcdef';
const T0 = '2026-11-01T09:00:00Z';
const EMP = 'ie:strat:950';

async function world() {
  const w = await makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, EMPLOYER_POSTING_ENABLED: '1',
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', OPS_ALERT_EMAIL: 'ops@greenjobs.ie',
  });
  w.db.sqlite.prepare(`INSERT INTO accounts (id, email_norm, status, first_name, origin, created_at, updated_at)
    VALUES ('acct:cccccccccccccccccccccccc', 'known@example.com', 'active', 'Kim', 'import', ?1, ?1)`).run(T0);
  w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at)
    VALUES (?1, 'ie', 'strategies', '950', 'Test Ecology', 'test ecology', ?2, ?2)`).run(EMP, T0);
  return w;
}

let ipN = 0;
function req(method, path, { body, cookie } = {}) {
  const h = new Headers({ 'CF-Connecting-IP': `198.51.100.${(ipN++ % 200) + 1}`, Accept: 'application/json' });
  if (cookie) h.set('Cookie', cookie);
  if (method !== 'GET') h.set('Origin', 'https://greenjobs.ie');
  if (body !== undefined) h.set('Content-Type', 'application/json');
  return new Request(`https://greenjobs.ie${path}`, { method, headers: h, body: body === undefined ? undefined : JSON.stringify(body) });
}
const tokenIn = (mail) => decodeURIComponent(/verify\?t=([^\s]+)/.exec(mail.payload.text)[1]);

test('B9 staff credits: out of range, fractional, text and stale versions are refused and change nothing; 0 and 100,000 are accepted', async () => {
  const w = await world();
  const put = async (body) => w.fetch(await adminRequest('PUT', `/api/admin/entitlements/${EMP}`, { body }));
  const row = () => w.db.q(`SELECT job_credits, version FROM employer_entitlements WHERE employer_id = '${EMP}'`)[0] || null;

  for (const job_credits of [-1, 100001, 1.5, '5']) {
    const r = await put({ version: 0, job_credits });
    assert.equal(r.status, 400, String(job_credits));
    assert.deepEqual(await r.json(), { error: 'invalid_input', fields: ['job_credits'] });
  }
  assert.equal(row(), null, 'a refused value writes no row');

  assert.equal((await put({ version: 0, job_credits: 100000 })).status, 200);
  const first = row();
  assert.equal(first.job_credits, 100000);

  const stale = await put({ version: first.version + 1, job_credits: 7 });
  assert.equal(stale.status, 409);
  assert.equal((await stale.json()).error, 'version_conflict');
  assert.deepEqual(row(), first, 'a stale save changes nothing');

  assert.equal((await put({ version: first.version, job_credits: 0 })).status, 200);
  assert.equal(row().job_credits, 0);
});

test('B9 candidate profile: over-long and hostile values are refused by field name and nothing is stored', async () => {
  const w = await world();
  assert.equal((await w.fetch(req('POST', '/ie/account/sign-in', { body: { email: 'known@example.com' } }))).status, 200);
  const v = await w.fetch(req('POST', '/ie/account/verify', { body: { t: tokenIn(w.mail.calls.at(-1)) } }));
  assert.equal(v.status, 200);
  const cookie = (v.headers.get('Set-Cookie') || '').split(';')[0];
  const { csrf } = await (await w.fetch(req('GET', '/ie/account/', { cookie }))).json();
  const stored = () => w.db.q("SELECT first_name, last_name, phone, location, headline FROM accounts WHERE email_norm = 'known@example.com'")[0];
  const before = stored();

  for (const [name, value] of [['first_name', 'a'.repeat(61)], ['last_name', '<script>alert(1)</script>'], ['location', 'x'.repeat(121)],
    ['headline', 'y'.repeat(201)], ['headline', '<img src=x onerror=alert(1)>'], ['phone', "1' OR '1'='1"]]) {
    const r = await w.fetch(req('POST', '/ie/account/profile', { cookie, body: { csrf, first_name: 'Kim', last_name: 'Lee', [name]: value } }));
    assert.equal(r.status, 400, `${name}: ${value.slice(0, 20)}`);
    const j = await r.json();
    assert.equal(j.error, 'invalid_input');
    assert.ok(j.fields.includes(name), JSON.stringify(j.fields));
  }
  assert.deepEqual(stored(), before);
});

test('B9 company registration: punctuation in the name and a plus-address are accepted and stored as typed', async () => {
  const w = await world();
  const r = await w.fetch(req('POST', '/ie/account/register-company', { body: {
    company_name: "O'Neill & Sons (Dublin) Ltd.", contact_name: "Siân O'Neill", email: 'hr+jobs@oneill.example',
    phone: '+353 (0)1 234-5678', website: 'oneill.example', sites: 'ie', privacy: 'yes',
  } }));
  assert.equal(r.status, 200, await r.clone().text());
  const mail = w.mail.calls.at(-1);
  assert.deepEqual(mail.payload.to, ['hr+jobs@oneill.example']);
  const v = await w.fetch(req('POST', '/ie/account/register/verify', { body: { t: tokenIn(mail) } }));
  assert.equal(v.status, 200, await v.clone().text());
  assert.deepEqual(w.db.q("SELECT company_name, contact_name, email_norm, status FROM employer_registrations"),
    [{ company_name: "O'Neill & Sons (Dublin) Ltd.", contact_name: "Siân O'Neill", email_norm: 'hr+jobs@oneill.example', status: 'pending' }]);
});
