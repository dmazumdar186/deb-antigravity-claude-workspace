// Phase 7 HTTP security tests against local wrangler dev (synthetic data, .tmp persistence only).
// Each test asserts the secure outcome. A failing assertion is a finding and is left failing.
// Run: WRANGLER_BIN=<wrangler> node --test tests/greenjobs_redesign/security/security_routes.test.mjs
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { writeFileSync } from 'node:fs';
import path from 'node:path';
import {
  IDS, TOKENS, QA, call, csrfFor, shape, signIn, dbRows, prepareRun, freshIp, readDevVar, sha256Hex, loadTokens,
} from './security_helpers.mjs';

const enc = encodeURIComponent;
const results = [];
const SI = {};
const COOKIE = {};
const FIXED = { verify: freshIp(), xff: freshIp(), admin: freshIp(), apply: freshIp() };
const EVIL = 'https://evil.example.invalid';
const DENIED = (s) => s === 401 || s === 403 || s === 404 || (s >= 300 && s < 400);
const NOT_2XX = (s) => !(s >= 200 && s < 300);
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const VERIFY = '/ie/account/verify';
const CV_A = 'SYNTHETIC CV A';
const CV_B = 'SYNTHETIC CV B';
const APP_CV_A = 'SYNTHETIC APPLICATION CV A';
const APP_CV_B = 'SYNTHETIC APPLICATION CV B';

function scenario(id, group, route, expected, fn) {
  test(`${id} ${route} - ${expected}`, async () => {
    const r = { id, group, route, expected, actual: null, shape: null, verdict: 'fail' };
    results.push(r);
    try {
      await fn(r);
      r.verdict = 'pass';
    } catch (e) {
      r.note = String(e.message || 'error').split('\n')[0].slice(0, 160);
      throw e;
    }
  });
}
// Records status and body shape only (never body text, cookies or tokens).
function seen(r, res) {
  r.actual = res.status;
  r.shape = shape(res);
  return res;
}
function hasCookie(res) {
  const sc = typeof res.headers.getSetCookie === 'function' ? res.headers.getSetCookie() : [];
  return sc.some((x) => x.startsWith('__Host-gj_acct=') && !x.startsWith('__Host-gj_acct=;'));
}

before(async () => {
  await prepareRun();
  const h = await call('GET', '/api/health');
  assert.equal(h.status, 200, 'worker health must be 200 before tests');
  for (const n of ['signin_CA', 'signin_CB', 'signin_RA', 'signin_RB']) {
    SI[n] = await signIn(n, freshIp());
    assert.ok(SI[n].cookie, `sign-in for ${n} must issue a session cookie`);
  }
  COOKIE.CA = SI.signin_CA.cookie;
  COOKIE.CB = SI.signin_CB.cookie;
  COOKIE.RA = SI.signin_RA.cookie;
  COOKIE.RB = SI.signin_RB.cookie;
});

after(() => {
  const summary = {
    total: results.length,
    pass: results.filter((x) => x.verdict === 'pass').length,
    fail: results.filter((x) => x.verdict === 'fail').length,
  };
  writeFileSync(path.join(QA, 'results.json'), JSON.stringify({ summary, results }, null, 2));
});

// ---------- public baseline ----------
scenario('P-01', 'public', 'GET /api/health', '200', async (r) => {
  const res = seen(r, await call('GET', '/api/health'));
  assert.equal(res.status, 200, 'health must be 200');
});
scenario('P-02', 'public', 'GET /api/jobs', '200', async (r) => {
  const res = seen(r, await call('GET', '/api/jobs'));
  assert.equal(res.status, 200, 'public job list must be 200');
});
scenario('P-03', 'public', "GET /api/jobs?q=' OR 1=1 --", 'not 500, no SQL or stack text', async (r) => {
  const res = seen(r, await call('GET', `/api/jobs?q=${enc("' OR 1=1 --")}`));
  assert.ok(res.status !== 500, 'SQL-like q must not produce 500');
  assert.ok(!/SQLITE_|\bat \w+ \(|stack/i.test(res.text), 'response must not leak SQL errors or stacks');
});

// ---------- no auth on protected routes ----------
const NOAUTH = [
  ['GET', '/api/employer/jobs'],
  ['GET', '/api/employer/entitlements'],
  ['GET', '/api/employer/cvs'],
  ['GET', `/api/employer/cvs/${IDS.CA}`],
  ['GET', `/api/employer/jobs/${enc(IDS.JOB_A)}/applications`],
  ['GET', `/api/employer/applications/${enc(IDS.APP_A)}/files/1`],
  ['GET', '/ie/account/cv'],
  ['GET', '/ie/account/applications'],
  ['POST', '/ie/account/profile'],
  ['GET', '/api/admin/jobs'],
  ['GET', '/api/admin/entitlements'],
  ['GET', '/api/admin/employers'],
  ['GET', '/api/admin/review'],
  ['GET', '/api/admin/accounts'],
  ['GET', '/api/admin/newsletters'],
  ['GET', '/admin/'],
  ['POST', '/api/admin/import'],
];
NOAUTH.forEach(([m, p], i) => {
  scenario(`N-${String(i + 1).padStart(2, '0')}`, 'no-auth', `${m} ${p}`, 'denied without session', async (r) => {
    const body = m === 'POST' ? { headline: 'x' } : undefined;
    const res = seen(r, await call(m, p, { body }));
    assert.ok(DENIED(res.status), `unauthenticated ${m} must be denied, got status ${res.status}`);
  });
});

// ---------- staff-only routes ----------
const forged = (hdr) => `${b64(hdr)}.${b64({ email: 'staff@example.invalid', aud: 'x', iss: 'https://example.cloudflareaccess.com', exp: Math.floor(Date.now() / 1000) + 600 })}.`;
scenario('S-01', 'staff', 'GET /api/admin/jobs (alg none JWT)', 'not 2xx', async (r) => {
  const res = seen(r, await call('GET', '/api/admin/jobs', { headers: { 'Cf-Access-Jwt-Assertion': forged({ alg: 'none', kid: 'x', typ: 'JWT' }) } }));
  assert.ok(NOT_2XX(res.status) && res.status !== 500, `alg none staff token must be refused, got ${res.status}`);
});
scenario('S-02', 'staff', 'GET /api/admin/jobs (RS256 unknown kid, bad signature)', 'not 2xx', async (r) => {
  const tok = `${b64({ alg: 'RS256', kid: 'forged-kid', typ: 'JWT' })}.${b64({ email: 'staff@example.invalid', aud: 'x', exp: Math.floor(Date.now() / 1000) + 600 })}.AAAA`;
  const res = seen(r, await call('GET', '/api/admin/jobs', { headers: { 'Cf-Access-Jwt-Assertion': tok } }));
  assert.ok(NOT_2XX(res.status) && res.status !== 500, `forged RS256 staff token must be refused, got ${res.status}`);
});
scenario('S-03', 'staff', 'GET /api/admin/jobs (recruiter cookie)', 'denied', async (r) => {
  const res = seen(r, await call('GET', '/api/admin/jobs', { cookie: COOKIE.RA }));
  assert.ok(DENIED(res.status), `recruiter session must not reach admin, got ${res.status}`);
});
scenario('S-04', 'staff', 'GET /api/admin/jobs (candidate cookie)', 'denied', async (r) => {
  const res = seen(r, await call('GET', '/api/admin/jobs', { cookie: COOKIE.CA }));
  assert.ok(DENIED(res.status), `candidate session must not reach admin, got ${res.status}`);
});
scenario('S-05', 'staff', 'PUT /api/admin/entitlements/EMP_B (unauth)', 'denied and DB unchanged', async (r) => {
  const before1 = dbRows(`SELECT cv_access FROM employer_entitlements WHERE employer_id='${IDS.EMP_B}'`);
  const res = seen(r, await call('PUT', `/api/admin/entitlements/${enc(IDS.EMP_B)}`, { body: { cv_access: 1 } }));
  assert.ok(NOT_2XX(res.status), `unauth entitlement write must not succeed, got ${res.status}`);
  const after1 = dbRows(`SELECT cv_access FROM employer_entitlements WHERE employer_id='${IDS.EMP_B}'`);
  assert.equal(after1[0].cv_access, before1[0].cv_access, 'entitlement must be unchanged');
});

// ---------- cross-tenant recruiter ----------
scenario('X-01', 'cross-tenant', `GET /api/employer/jobs/${IDS.JOB_B}`, 'denied (RA on org B job)', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/jobs/${enc(IDS.JOB_B)}`, { cookie: COOKIE.RA }));
  assert.ok(DENIED(res.status) && !res.text.includes('Synthetic Job B'), `RA must not read job B, got ${res.status}`);
});
scenario('X-02', 'cross-tenant', `GET /api/employer/jobs/${IDS.JOB_B}/applications`, 'denied (RA on org B job)', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/jobs/${enc(IDS.JOB_B)}/applications`, { cookie: COOKIE.RA }));
  assert.ok(NOT_2XX(res.status) || !res.text.includes(IDS.APP_B), `RA must not list org B applications, got ${res.status}`);
  assert.ok(!res.text.includes(IDS.APP_B), 'org B application id must not appear');
});
scenario('X-03', 'cross-tenant', `GET /api/employer/applications/${IDS.APP_B}/files/1`, 'denied, no CV bytes (RA)', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/applications/${enc(IDS.APP_B)}/files/1`, { cookie: COOKIE.RA }));
  assert.ok(DENIED(res.status) && !res.text.includes(APP_CV_B), `RA must not download org B CV, got ${res.status}`);
});
scenario('X-04', 'cross-tenant', `GET /api/employer/applications/${IDS.APP_A}/files/1`, 'denied, no CV bytes (RB)', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/applications/${enc(IDS.APP_A)}/files/1`, { cookie: COOKIE.RB }));
  assert.ok(DENIED(res.status) && !res.text.includes(APP_CV_A), `RB must not download org A CV, got ${res.status}`);
});
scenario('X-05', 'cross-tenant', `POST /api/employer/jobs/${IDS.JOB_B}/close`, 'not 2xx, job B still live', async (r) => {
  const res = seen(r, await call('POST', `/api/employer/jobs/${enc(IDS.JOB_B)}/close`, { cookie: COOKIE.RA, body: {} }));
  assert.ok(NOT_2XX(res.status), `RA must not close job B, got ${res.status}`);
  const rows = dbRows(`SELECT status FROM jobs WHERE id='${IDS.JOB_B}'`);
  assert.equal(rows[0].status, 'live', 'job B must remain live');
});
scenario('X-06', 'cross-tenant', 'GET /api/employer/applications/uk:app:app-a-1/files/1', 'denied (site prefix mismatch)', async (r) => {
  const res = seen(r, await call('GET', '/api/employer/applications/uk:app:app-a-1/files/1', { cookie: COOKIE.RA }));
  assert.ok(DENIED(res.status) && !res.text.includes(APP_CV_A), `uk: id on ie job must not resolve, got ${res.status}`);
});
scenario('X-07', 'cross-tenant', 'GET /api/employer/cvs?employer_id=<org A> (RB)', 'org A CV list not disclosed', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/cvs?employer_id=${enc(IDS.EMP_A)}`, { cookie: COOKIE.RB }));
  assert.ok(res.status !== 200 || !res.text.includes(IDS.CA), `RB must not see org A CV listing, got ${res.status}`);
});
scenario('X-08', 'cross-tenant', `GET /api/employer/cvs/${IDS.CA} (RB, no CV entitlement)`, 'denied, no CV bytes', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/cvs/${IDS.CA}`, { cookie: COOKIE.RB }));
  assert.ok(DENIED(res.status) && !res.text.includes(CV_A), `RB without cv_access must be denied, got ${res.status}`);
});
scenario('X-09', 'cross-tenant', `GET /api/employer/cvs/${IDS.CA} (RA, Sec-Fetch-Site cross-site)`, 'denied, no CV bytes', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/cvs/${IDS.CA}`, { cookie: COOKIE.RA, headers: { 'Sec-Fetch-Site': 'cross-site' } }));
  assert.ok(DENIED(res.status) && !res.text.includes(CV_A), `cross-site CV view must be refused, got ${res.status}`);
});
scenario('X-10', 'cross-tenant', `GET /api/employer/cvs/${IDS.CA}?employer_id=<org A> (RB)`, 'denied, no CV bytes', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/cvs/${IDS.CA}?employer_id=${enc(IDS.EMP_A)}`, { cookie: COOKIE.RB }));
  // pickEmployer() returns null for an org RB does not belong to, so the route answers 400 invalid_input (cvAccessFor() in entitlements.js);
  // 400 is a refusal here, so it is accepted alongside the 401/403/404 set. The security property is the no-bytes check.
  assert.ok([400, 401, 403, 404].includes(res.status) && !res.text.includes(CV_A), `RB must not pick org A via query, got ${res.status}`);
});

// ---------- positive controls (prove the denials are not just broken routes) ----------
scenario('PC-01', 'positive-control', 'GET /api/employer/jobs (RA)', '200, own job only', async (r) => {
  const res = seen(r, await call('GET', '/api/employer/jobs', { cookie: COOKIE.RA }));
  assert.equal(res.status, 200, 'RA job list must be 200');
  assert.ok(res.text.includes('Synthetic Job A') && !res.text.includes('Synthetic Job B'), 'RA must see only job A');
});
scenario('PC-02', 'positive-control', `GET /api/employer/jobs/${IDS.JOB_A}/applications (RA)`, '200, own application', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/jobs/${enc(IDS.JOB_A)}/applications`, { cookie: COOKIE.RA }));
  assert.equal(res.status, 200, 'RA own applications must be 200');
  assert.ok(res.text.includes(IDS.APP_A), 'own application must be listed');
});
// File indexes are zero-based (applications.js download(): filesOf(app)[n]); index 0 is the application's CV.
scenario('PC-03', 'positive-control', `GET /api/employer/applications/${IDS.APP_A}/files/0 (RA)`, '200, own CV bytes', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/applications/${enc(IDS.APP_A)}/files/0`, { cookie: COOKIE.RA }));
  assert.equal(res.status, 200, 'RA own application file must be 200');
  assert.ok(res.text.includes(APP_CV_A), 'own application CV must be returned');
});
scenario('PC-04', 'positive-control', `GET /api/employer/applications/${IDS.APP_B}/files/0 (RB)`, '200, own CV bytes', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/applications/${enc(IDS.APP_B)}/files/0`, { cookie: COOKIE.RB }));
  assert.equal(res.status, 200, 'RB own application file must be 200');
  assert.ok(res.text.includes(APP_CV_B), 'own application CV must be returned');
});
scenario('PC-05', 'positive-control', `GET /api/employer/cvs/${IDS.CA} (RA, entitled)`, '200, candidate CV bytes', async (r) => {
  const res = seen(r, await call('GET', `/api/employer/cvs/${IDS.CA}`, { cookie: COOKIE.RA }));
  assert.equal(res.status, 200, 'entitled RA CV view must be 200');
  assert.ok(res.text.includes(CV_A), 'entitled CV view must return CV A');
});

// ---------- candidate isolation ----------
scenario('C-01', 'candidate', 'GET /ie/account/cv (CA)', '200, own CV only', async (r) => {
  const res = seen(r, await call('GET', '/ie/account/cv', { cookie: COOKIE.CA }));
  assert.equal(res.status, 200, 'own CV must be 200');
  assert.ok(res.text.includes(CV_A) && !res.text.includes(CV_B), 'CA must receive CV A and not CV B');
});
// accounts/routes.js:650 answers a non-numeric ?v= with 404 not_found (no CV served); the secure outcome is "no CV bytes".
scenario('C-02', 'candidate', 'GET /ie/account/cv?v=abc (CA)', '404, no CV bytes', async (r) => {
  const res = seen(r, await call('GET', '/ie/account/cv?v=abc', { cookie: COOKIE.CA }));
  assert.equal(res.status, 404, 'non-numeric version must not be served');
  assert.ok(!res.text.includes(CV_A), 'no CV bytes for a malformed version');
});
scenario('C-03', 'candidate', 'GET /ie/account/cv?v=999 (CA)', '404', async (r) => {
  const res = seen(r, await call('GET', '/ie/account/cv?v=999', { cookie: COOKIE.CA }));
  assert.equal(res.status, 404, 'unknown version must be 404');
});
scenario('C-04', 'candidate', 'GET /ie/account/cv?<account params=acct B> (CA)', 'no CV B bytes', async (r) => {
  for (const k of ['account', 'account_id', 'id', 'candidate']) {
    const res = seen(r, await call('GET', `/ie/account/cv?${k}=${enc(IDS.CB)}`, { cookie: COOKIE.CA }));
    assert.ok(!res.text.includes(CV_B), `param ${k} must not expose CV B`);
  }
});
scenario('C-05', 'candidate', `GET /ie/account/cv/${IDS.CB} (CA)`, 'no CV B bytes', async (r) => {
  const res = seen(r, await call('GET', `/ie/account/cv/${enc(IDS.CB)}`, { cookie: COOKIE.CA }));
  assert.ok(!res.text.includes(CV_B), `path variant must not expose CV B, got ${res.status}`);
});
scenario('C-06', 'candidate', 'GET /ie/account/applications (CA)', '200, own application only', async (r) => {
  const res = seen(r, await call('GET', '/ie/account/applications', { cookie: COOKIE.CA, headers: { Accept: 'application/json' } }));
  assert.equal(res.status, 200, 'own applications must be 200');
  assert.ok(res.text.includes('Synthetic Job A') && !res.text.includes('Synthetic Job B'), 'CA must see only job A');
});
scenario('C-07', 'candidate', 'GET /api/employer/jobs (CA cookie)', 'denied', async (r) => {
  const res = seen(r, await call('GET', '/api/employer/jobs', { cookie: COOKIE.CA }));
  assert.ok(DENIED(res.status), `candidate must not use employer routes, got ${res.status}`);
});
scenario('C-08', 'candidate', 'POST /ie/account/profile (CA) targeting CB row', 'CB row unchanged', async (r) => {
  const res = seen(r, await call('POST', '/ie/account/profile', { cookie: COOKIE.CA, body: { headline: 'hijack', account_id: IDS.CB, id: IDS.CB } }));
  assert.ok(res.status !== 500, 'profile write must not 500');
  const rows = dbRows(`SELECT headline FROM accounts WHERE id='${IDS.CB}'`);
  assert.equal(rows[0].headline, 'Synthetic headline B', 'CB headline must be unchanged');
});
scenario('C-09', 'candidate', 'POST /ie/account/sign-out then old cookie', 'old cookie denied after sign-out', async (r) => {
  const si = await signIn('signout_CA', freshIp());
  assert.ok(si.cookie, 'signout_CA sign-in must succeed to start the test');
  // sign-out is a form POST: guard() (accounts/routes.js:448) needs the page's csrf field, or it refuses with 403 csrf
  const csrf = await csrfFor(si.cookie);
  assert.ok(csrf, 'the account page must render a csrf token for the signed-in session');
  const out = await call('POST', '/ie/account/sign-out', { cookie: si.cookie, form: { csrf } });
  r.actual = out.status;
  r.shape = shape(out);
  const after = await call('GET', '/ie/account/cv', { cookie: si.cookie });
  assert.ok(DENIED(after.status) && !after.text.includes(CV_A), `session must be dead after sign-out, got ${after.status}`);
});

// ---------- magic link ----------
scenario('M-01', 'magic-link', `POST ${VERIFY} (valid token)`, '200, HttpOnly Secure session cookie, token not echoed', async (r) => {
  const si = SI.signin_CA;
  seen(r, si.res);
  assert.equal(si.res.status, 200, 'valid link must sign in');
  assert.ok(si.setCookie, 'cookie must be issued');
  for (const attr of ['HttpOnly', 'Secure', 'SameSite=Lax', 'Path=/']) {
    assert.ok(si.setCookie.includes(attr), `cookie must carry ${attr}`);
  }
  assert.ok(!si.res.text.includes(TOKENS.signin_CA.token), 'response must not echo the token');
});
scenario('M-02', 'magic-link', `POST ${VERIFY} (replay)`, 'second use 400 used, no cookie', async (r) => {
  const first = await signIn('replay_CA', freshIp());
  assert.equal(first.res.status, 200, 'first use must succeed');
  const second = seen(r, await call('POST', VERIFY, { form: { t: TOKENS.replay_CA.token }, ip: freshIp() }));
  assert.equal(second.status, 400, 'replay must be 400');
  assert.equal(second.json && second.json.reason, 'used', 'replay reason must be used');
  assert.ok(!hasCookie(second), 'replay must not issue a cookie');
});
scenario('M-03', 'magic-link', `POST ${VERIFY} (expired)`, '400 expired, no cookie', async (r) => {
  const res = seen(r, await signIn('expired_CA', freshIp()).then((x) => x.res));
  assert.equal(res.status, 400, 'expired link must be 400');
  assert.ok(!hasCookie(res), 'expired link must not issue a cookie');
});
scenario('M-04', 'magic-link', `POST ${VERIFY} (tampered signature)`, '400, no cookie', async (r) => {
  const res = seen(r, await call('POST', VERIFY, { form: { t: TOKENS.tampered_CA.token }, ip: freshIp() }));
  assert.equal(res.status, 400, 'tampered link must be 400');
  assert.ok(!hasCookie(res), 'tampered link must not issue a cookie');
});
scenario('M-05', 'magic-link', `POST ${VERIFY} (wrong signing key)`, '400, no cookie', async (r) => {
  const res = seen(r, await signIn('wrongkey_CA', freshIp()).then((x) => x.res));
  assert.equal(res.status, 400, 'wrong-key link must be 400');
  assert.ok(!hasCookie(res), 'wrong-key link must not issue a cookie');
});
scenario('M-06', 'magic-link', `POST ${VERIFY} (no DB row)`, '400, no cookie', async (r) => {
  const res = seen(r, await signIn('rowless_CA', freshIp()).then((x) => x.res));
  assert.equal(res.status, 400, 'rowless link must be 400');
  assert.ok(!hasCookie(res), 'rowless link must not issue a cookie');
});
scenario('M-07', 'magic-link', `POST ${VERIFY} (deleted account)`, 'refused, no cookie', async (r) => {
  const res = seen(r, await signIn('deleted_DEL', freshIp()).then((x) => x.res));
  assert.ok(NOT_2XX(res.status) && !hasCookie(res), `deleted account must not sign in, got ${res.status}`);
});
scenario('M-08', 'magic-link', `POST ${VERIFY} (recover purpose, no recoverVerified)`, 'refused, no cookie', async (r) => {
  const res = seen(r, await signIn('recover_CA', freshIp()).then((x) => x.res));
  assert.ok(NOT_2XX(res.status) && !hasCookie(res), `recover link must not sign in directly, got ${res.status}`);
});
scenario('M-09', 'magic-link', `POST ${VERIFY} (two concurrent uses)`, 'exactly one 200', async (r) => {
  const t = TOKENS.race_CA.token;
  const [a, b] = await Promise.all([
    call('POST', VERIFY, { form: { t }, ip: freshIp() }),
    call('POST', VERIFY, { form: { t }, ip: freshIp() }),
  ]);
  r.actual = `${a.status},${b.status}`;
  r.shape = shape(a);
  assert.equal([a, b].filter((x) => x.status === 200).length, 1, 'exactly one concurrent verify may succeed');
});
scenario('M-10', 'magic-link', `GET ${VERIFY}?t=<link> (prefetch)`, 'no cookie, token not consumed', async (r) => {
  const t = TOKENS.get_CA.token;
  const g = seen(r, await call('GET', `${VERIFY}?t=${enc(t)}`, { ip: freshIp() }));
  assert.ok(!hasCookie(g), `GET must not sign in, got ${g.status}`);
  const rows = dbRows(`SELECT used_at FROM account_login_tokens WHERE token_hash='${sha256Hex(t)}'`);
  assert.equal(rows.length, 1, 'login token row must exist');
  assert.equal(rows[0].used_at, null, 'GET must not consume the token');
  const p = await call('POST', VERIFY, { form: { t }, ip: freshIp() });
  assert.equal(p.status, 200, 'token must still work for POST after a GET');
});

// ---------- rate limits ----------
scenario('R-01', 'rate-limit', `POST ${VERIFY} x21 from one IP`, 'a 429 appears by request 21', async (r) => {
  const statuses = [];
  for (let i = 0; i < 21; i++) {
    statuses.push((await call('POST', VERIFY, { form: { t: 'bogus-token' }, ip: FIXED.verify })).status);
  }
  r.actual = statuses.includes(429) ? 429 : statuses[statuses.length - 1];
  assert.ok(statuses.includes(429), `verify-ip must rate-limit, statuses=${[...new Set(statuses)].join('/')}`);
});
scenario('R-02', 'rate-limit', `POST ${VERIFY} x21 with rotating X-Forwarded-For`, 'still 429 (XFF not trusted)', async (r) => {
  const statuses = [];
  for (let i = 0; i < 21; i++) {
    statuses.push((await call('POST', VERIFY, { form: { t: 'bogus-token' }, ip: FIXED.xff, headers: { 'X-Forwarded-For': `203.0.113.${i + 1}` } })).status);
  }
  r.actual = statuses.includes(429) ? 429 : statuses[statuses.length - 1];
  assert.ok(statuses.includes(429), 'rotating X-Forwarded-For must not reset the limiter');
});
scenario('R-03', 'rate-limit', `POST ${VERIFY} (fresh CF-Connecting-IP)`, 'not 429 (separate bucket)', async (r) => {
  const res = seen(r, await call('POST', VERIFY, { form: { t: 'bogus-token' }, ip: freshIp() }));
  assert.notEqual(res.status, 429, 'a new client IP must get a fresh bucket');
});
scenario('R-04', 'rate-limit', 'POST /api/apply x8 from one IP', '429 by request 8', async (r) => {
  const statuses = [];
  // apply.js: multipart/form-data only (415), then a required cv part (400 cv_required) before the IP rate gate.
  // The CV is synthetic text; the empty name/email fields fail validation, so nothing is stored or mailed.
  for (let i = 0; i < 8; i++) {
    const fd = new FormData();
    fd.append('job_id', IDS.JOB_A);
    fd.append('cv', new Blob(['SYNTHETIC RATE-LIMIT PROBE'], { type: 'application/pdf' }), 'probe.pdf');
    statuses.push((await call('POST', '/api/apply', { raw: fd, ip: FIXED.apply })).status);
  }
  r.actual = statuses.join(',');
  assert.ok(statuses.includes(429), `apply must rate-limit, statuses=${statuses.join('/')}`);
});
scenario('R-05', 'rate-limit', 'GET /api/admin/jobs x62 unauth from one IP', 'no 200, 429 at request 61 (before auth)', async (r) => {
  const statuses = [];
  for (let i = 0; i < 62; i++) statuses.push((await call('GET', '/api/admin/jobs', { ip: FIXED.admin })).status);
  r.actual = statuses[60];
  r.shape = `first429=${statuses.indexOf(429) + 1}`;
  assert.ok(!statuses.includes(200), 'no admin 200 without auth');
  assert.ok(statuses.indexOf(429) >= 60, `429 must not come before request 61, first at ${statuses.indexOf(429) + 1}`);
});

// ---------- CSRF / method / content-type ----------
const JOB_NONE = 'ie:gj:job-none-1';
scenario('W-01', 'csrf', `POST /api/employer/jobs/${JOB_NONE}/close (evil Origin)`, '403 csrf', async (r) => {
  const res = seen(r, await call('POST', `/api/employer/jobs/${enc(JOB_NONE)}/close`, { cookie: COOKIE.RA, origin: EVIL, body: {} }));
  assert.equal(res.status, 403, 'cross-origin employer write must be 403');
});
scenario('W-02', 'csrf', `POST /api/employer/jobs/${JOB_NONE}/close (no Origin)`, '403 csrf', async (r) => {
  const res = seen(r, await call('POST', `/api/employer/jobs/${enc(JOB_NONE)}/close`, { cookie: COOKIE.RA, origin: null, body: {} }));
  assert.equal(res.status, 403, 'originless employer write must be 403');
});
scenario('W-03', 'csrf', `POST /api/employer/jobs/${JOB_NONE}/close (no Idempotency-Key)`, '400', async (r) => {
  const res = seen(r, await call('POST', `/api/employer/jobs/${enc(JOB_NONE)}/close`, { cookie: COOKIE.RA, body: {}, noIdem: true }));
  assert.equal(res.status, 400, 'missing Idempotency-Key must be 400');
});
scenario('W-04', 'csrf', `POST /api/employer/jobs/${JOB_NONE}/close (text/plain)`, '415', async (r) => {
  const res = seen(r, await call('POST', `/api/employer/jobs/${enc(JOB_NONE)}/close`, { cookie: COOKIE.RA, raw: '{}', headers: { 'Content-Type': 'text/plain' } }));
  assert.equal(res.status, 415, 'non-JSON write must be 415');
});
scenario('W-05', 'csrf', 'POST /api/admin/import (evil Origin, no auth)', 'denied (auth precedes csrf)', async (r) => {
  const res = seen(r, await call('POST', '/api/admin/import', { origin: EVIL, body: {} }));
  assert.ok(DENIED(res.status), `unauth admin write must be denied, got ${res.status}`);
});
scenario('W-06', 'csrf', 'POST /ie/account/profile (CA, evil Origin)', '403 csrf', async (r) => {
  const res = seen(r, await call('POST', '/ie/account/profile', { cookie: COOKIE.CA, origin: EVIL, body: { headline: 'x' } }));
  assert.equal(res.status, 403, 'cross-origin account write must be 403');
});
// employer.js:360 accepts POST and PUT (PUT is the job edit), so the wrong-method probe uses DELETE.
scenario('W-07', 'csrf', 'DELETE /api/employer/jobs/<JOB_A> (RA)', '405', async (r) => {
  const res = seen(r, await call('DELETE', `/api/employer/jobs/${enc(IDS.JOB_A)}`, { cookie: COOKIE.RA }));
  assert.equal(res.status, 405, 'wrong method must be 405');
});

// ---------- mail-event webhook ----------
scenario('MW-01', 'webhook', 'POST /api/mail/events/transactional (unsigned)', '401 or 503', async (r) => {
  const res = seen(r, await call('POST', '/api/mail/events/transactional', { body: [{ event: 'delivered' }] }));
  assert.ok([401, 503].includes(res.status), `unsigned webhook must be refused, got ${res.status}`);
});
scenario('MW-02', 'webhook', 'POST /api/mail/events/list (unsigned)', '401 or 503', async (r) => {
  const res = seen(r, await call('POST', '/api/mail/events/list', { body: [{ event: 'delivered' }] }));
  assert.ok([401, 503].includes(res.status), `unsigned list webhook must be refused, got ${res.status}`);
});
scenario('MW-03', 'webhook', 'GET /api/mail/events/transactional', '405', async (r) => {
  const res = seen(r, await call('GET', '/api/mail/events/transactional'));
  assert.equal(res.status, 405, 'GET on webhook must be 405');
});

// ---------- import ----------
const countJobs = () => dbRows('SELECT COUNT(*) AS n FROM jobs')[0].n;
scenario('I-01', 'import', 'POST /api/admin/import (wrong bearer)', '401', async (r) => {
  const res = seen(r, await call('POST', '/api/admin/import', { headers: { Authorization: 'Bearer not-the-token' }, body: {} }));
  assert.equal(res.status, 401, 'wrong bearer must be 401');
});
scenario('I-02', 'import', 'POST /api/admin/import (correct bearer, empty body)', 'not 2xx, DB unchanged', async (r) => {
  const token = readDevVar('BUILD_TOKEN');
  const n0 = countJobs();
  const res = seen(r, await call('POST', '/api/admin/import', { headers: { Authorization: `Bearer ${token}` }, body: {} }));
  assert.ok(NOT_2XX(res.status), `empty import must not succeed, got ${res.status}`);
  assert.equal(countJobs(), n0, 'job count must be unchanged by an empty import');
});

// ---------- ID manipulation (recruiter session) ----------
const ID_CASES = [
  ['ID-01', '/api/employer/applications/%2e%2e%2f/files/1', 'path traversal id'],
  ['ID-02', '/api/employer/applications/1/files/1', 'numeric id'],
  ['ID-03', '/api/employer/applications/0/files/1', 'zero id'],
  // files/0 on the recruiter's own application is a legitimate 200 (see PC-03), so the manipulated index here is 4 digits
  ['ID-04', `/api/employer/applications/${enc(IDS.APP_A)}/files/1000`, 'file index outside \\d{1,3}'],
  ['ID-05', `/api/employer/applications/${enc(IDS.APP_A)}/files/999`, 'file index 999'],
  ['ID-06', '/api/employer/applications/-1/files/1', 'negative id'],
  ['ID-07', '/api/employer/cvs/acct:zzz', 'malformed account id'],
  ['ID-08', '/api/employer/cvs/', 'missing account id'],
  ['ID-09', '/api/employer/jobs/-1/applications', 'negative job id'],
  ['ID-10', '/api/employer/applications/ie:app:..%2F..%2Fx/files/1', 'traversal in app id'],
];
for (const [id, p, what] of ID_CASES) {
  scenario(id, 'id-manipulation', p, `denied, not 200 (${what})`, async (r) => {
    const res = seen(r, await call('GET', p, { cookie: COOKIE.RA }));
    assert.ok(res.status >= 400 && res.status < 500 && !/SYNTHETIC/.test(res.text), `manipulated id must be a 4xx without data, got ${res.status}`);
  });
}

