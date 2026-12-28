// H31 / J1-SIGNIN-007: signing out of the staff console ends the session itself, not only the cookie. A copy of the
// token taken before sign-out is refused on both boards; a token issued by the next sign-in works.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { adminRequest, makeWorld } from './helpers.mjs';

const T0 = Date.parse('2026-11-07T10:00:00Z');
const S = Math.floor(T0 / 1000);

async function setup() {
  const w = await makeWorld({});
  w.clock.now = new Date(T0);
  return { w, fetch: async (method, path, o = {}) => w.handler.fetch(await adminRequest(method, path, o), w.env, {}) };
}
const at = (iat, email) => ({ claims: { iat, exp: iat + 86400, ...(email ? { email } : {}) } });

test('a token issued before sign-out is refused on both boards, a later one works', async () => {
  const { w, fetch } = await setup();
  const old = at(S - 60);
  assert.equal((await fetch('GET', '/api/admin/jobs', old)).status, 200);
  assert.equal((await fetch('POST', '/api/admin/sign-out', old)).status, 200);
  for (const host of ['greenjobs.ie', 'greenjobs.co.uk']) {
    const r = await fetch('GET', '/api/admin/jobs', { ...old, host });
    assert.equal(r.status, 401, host);
    assert.equal((await r.json()).error, 'signed_out');
  }
  assert.equal((await fetch('POST', '/api/admin/jobs', old)).status, 401, 'writes are refused too');
  assert.equal((await fetch('POST', '/api/admin/sign-out', old)).status, 401, 'a second press writes nothing');
  w.clock.now = new Date(T0 + 30000);
  assert.equal((await fetch('GET', '/api/admin/jobs', at(S + 20))).status, 200, 'the next sign-in works');
});

test('signing out ends only that person\'s sessions', async () => {
  const { w, fetch } = await setup();
  const others = String(w.env.STAFF_EMAILS).split(',').map((e) => e.trim().toLowerCase()).filter((e) => e && e !== 'keith@greenjobs.ie');
  assert.ok(others.length, 'the test world has a second staff member');
  await fetch('POST', '/api/admin/sign-out', at(S - 60));
  assert.equal((await fetch('GET', '/api/admin/jobs', at(S - 60, others[0]))).status, 200);
});

test('a console page opened with a signed-out session goes to the Access logout, and the answer page does too', async () => {
  const { fetch } = await setup();
  const out = await fetch('POST', '/api/admin/sign-out', at(S - 60));
  assert.match(await out.text(), /http-equiv="refresh" content="0;url=\/cdn-cgi\/access\/logout"/);
  assert.equal(out.headers.get('Cache-Control'), 'no-store');
  const page = await fetch('GET', '/admin/', at(S - 60));
  assert.equal(page.status, 303);
  assert.equal(page.headers.get('Location'), '/cdn-cgi/access/logout');
});

test('every staff console page carries one Sign out button; assets and data do not', async () => {
  const { fetch } = await setup();
  for (const p of ['/admin/', '/admin/review', '/admin/accounts', '/admin/companies', '/admin/entitlements']) {
    const r = await fetch('GET', p, at(S - 60));
    assert.equal(r.status, 200, p);
    assert.equal((await r.text()).split('action="/api/admin/sign-out"').length - 1, 1, p);
  }
  const js = await fetch('GET', '/admin/console.js', at(S - 60));
  assert.equal((await js.text()).includes('/api/admin/sign-out'), false);
});

test('another site cannot sign staff out; a browser form post without a referrer can', async () => {
  const { w, fetch } = await setup();
  assert.equal((await fetch('POST', '/api/admin/sign-out', { ...at(S - 60), origin: 'https://evil.example' })).status, 403);
  assert.equal((await fetch('POST', '/api/admin/sign-out', { ...at(S - 60), origin: 'null' })).status, 403);
  assert.equal((await fetch('GET', '/api/admin/jobs', at(S - 60))).status, 200, 'nothing was signed out');
  const req = await adminRequest('POST', '/api/admin/sign-out', { ...at(S - 60), origin: 'null' });
  req.headers.set('Sec-Fetch-Site', 'same-origin');
  assert.equal((await w.handler.fetch(req, w.env, {})).status, 200);
});

test('when the database cannot answer, staff access is refused, never granted', async () => {
  const { w } = await setup();
  const env = { ...w.env, DB: { ...w.env.DB, prepare: () => { throw new Error('d1_down'); } } };
  const r = await w.handler.fetch(await adminRequest('GET', '/admin/', at(S - 60)), env, {});
  assert.equal(r.status, 503);
});
