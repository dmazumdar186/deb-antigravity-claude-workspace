// staging-gj (staging in GreenJobs' own Cloudflare account, 2026-11-30). Until 2 Dec Access was not enabled there and
// every ACCESS_* var was empty. Since 2 Dec (environments.json access = "board_otp") a staging-only One-time-PIN Access
// app sits on the pages.dev board hosts' /admin and /api/admin, nothing sits in front of the workers.dev hosts, and the
// Worker carries that app's team domain + AUD and the operator as the only staff. This proves the Worker, run with
// exactly the committed vars, still refuses every admin request that did not come through that app as the operator:
// no JWT -> 401, a JWT with another issuer / AUD / key -> 401, a service token -> 403, a non-staff email -> 403; and
// that a JWT that DID (right issuer + AUD + staff email) is accepted (positive control).
// Since 6 Dec (access = "board_service_token") the same app also admits ONE staging smoke service token: the Worker lists
// its client id in ACCESS_SERVICE_TOKEN_IDS and lets it reach only SERVICE_SCOPES (staff-only routes stay 403); the
// smoke sign-in hook is on for IE and (since 10 Dec) UK (debugHookOn also needs the dry-run pins). Another account's token stays 403.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { REPO, makeWorld, adminRequest, validJobBody } from './helpers.mjs';

const GJ_TEAM = 'misty-sea-a24f.cloudflareaccess.com';
const GJ_AUD = '7b57bd9b8c076b5474874b7537358ae3709092314b9947c97c543012c8fe5e55';
const GJ_SMOKE_TOKEN = '77fce93529c875b10d5f39cbc79dcaa9.access';

const WRANGLER = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml'), 'utf8');

function sectionVars(name) {
  const start = WRANGLER.indexOf(`[env.${name}.vars]`);
  assert.ok(start >= 0, `wrangler.toml has [env.${name}.vars]`);
  const end = WRANGLER.indexOf('\n[', start + 5);
  const vars = {};
  for (const line of WRANGLER.slice(start, end).split('\n').slice(1)) {
    const m = line.match(/^([A-Z0-9_]+) = (?:"([^"]*)"|'([^']*)')/);
    if (m) vars[m[1]] = m[2] ?? m[3];
  }
  return vars;
}

for (const section of ['staging-gj', 'staging-gj-uk']) {
  const v = sectionVars(section);
  const host = Object.keys(JSON.parse(v.HOST_SITE_MAP))[0];
  const ours = { aud: [GJ_AUD], iss: `https://${GJ_TEAM}`, email: 'debanjan@prodcraft.fyi' };

  test(`${section}: board_service_token vars (team, AUD, the six staff, the smoke token; hook on for both)`, () => {
    assert.equal(v.ACCESS_TEAM_DOMAIN, GJ_TEAM);
    assert.equal(v.ACCESS_AUD, GJ_AUD);
    assert.equal(v.STAFF_EMAILS, 'accounts@gaiatalent.com,debanjan@prodcraft.fyi,diana@greenjobs.ie,keith@gaiatalent.com,rashieda.ely@greenjobs.ie,rashieda@greenjobs.ie,debolshop@gmail.com'); // operator 4 Dec: the six staff; operator 18 Dec: plus ONE staging-only test identity
    assert.equal(v.ACCESS_SERVICE_TOKEN_IDS, GJ_SMOKE_TOKEN);
    assert.equal(v.ACCOUNT_DEBUG_HOOK, '1'); // 10 Dec: on for both staging-gj sections (matrix sign-in cases run on IE + UK)
    assert.equal(v.DRY_RUN, '1');
    assert.equal(v.MAIL_PROVIDER, 'none');
    assert.ok(host.endsWith('.greenjobs.workers.dev'), host);
  });

  test(`${section}: admin refuses everything that did not pass the staging Access app as the operator`, async () => {
    const pick = ['ACCESS_TEAM_DOMAIN', 'ACCESS_AUD', 'ACCESS_SERVICE_TOKEN_IDS', 'STAFF_EMAILS', 'ACCOUNT_DEBUG_HOOK', 'DRY_RUN', 'MAIL_PROVIDER', 'HOST_SITE_MAP'];
    const w = await makeWorld(Object.fromEntries(pick.map((k) => [k, v[k]])));
    const cases = [
      ['GET', '/admin/', { token: null }, 401],
      ['GET', '/api/admin/jobs', { token: null }, 401],
      ['POST', '/api/admin/jobs', { token: null, body: validJobBody() }, 401],
      ['POST', '/api/admin/accounts/smoke-link', { token: null, body: { email: 'smoke-account@example.com' } }, 401],
      // the smoke's forged-JWT probe and any token minted for another team / app
      ['GET', '/api/admin/jobs', { token: 'eyJhbGciOiJSUzI1NiJ9.eyJlbWFpbCI6InNtb2tlQGV4YW1wbGUuY29tIn0.AAAA' }, 401],
      ['GET', '/admin/', { claims: { email: 'debanjan@prodcraft.fyi' } }, 401],
      ['GET', '/api/admin/jobs', { claims: { ...ours, aud: ['e630c371c5e0297c346b3ff7356616b93cffe135722a1669e2befd3bf9f2b6e5'] } }, 401],
      ['GET', '/api/admin/jobs', { claims: ours, signOpts: { wrongKey: true } }, 401],
      ['POST', '/api/admin/jobs', { claims: { ...ours, iss: 'https://prodcraft.cloudflareaccess.com' }, body: validJobBody() }, 401],
      ['GET', '/api/admin/jobs', { claims: { ...ours, email: 'someone@example.com' } }, 403],
      // operator 18 Dec: only the exact approved test identity is added; lookalikes stay non-staff
      ['GET', '/api/admin/jobs', { claims: { ...ours, email: 'debolshop@gmail.com.evil.example' } }, 403],
      ['GET', '/api/admin/jobs', { claims: { ...ours, email: 'debolshop+x@gmail.com' } }, 403],
      ['POST', '/api/admin/accounts/smoke-link', { claims: { ...ours, email: undefined, common_name: 'b132c1aeefca481be2dbe0947cef5702.access' }, body: { email: 'smoke-account@example.com' } }, 403],
    ];
    for (const [method, path, o, want] of cases) {
      const r = await w.fetch(await adminRequest(method, path, { host, ...o }));
      assert.equal(r.status, want, `${method} ${path} -> ${r.status}`);
    }
    const ok = await w.fetch(await adminRequest('GET', '/api/admin/jobs', { host, claims: ours }));
    assert.equal(ok.status, 200, 'the operator through the staging Access app is accepted');
    const testId = await w.fetch(await adminRequest('GET', '/api/admin/jobs', { host, claims: { ...ours, email: 'debolshop@gmail.com' } }));
    assert.equal(testId.status, 200, 'the approved staging test identity through the staging Access app is accepted');
    const svc = { ...ours, email: undefined, common_name: GJ_SMOKE_TOKEN };
    const list = await w.fetch(await adminRequest('GET', '/api/admin/jobs', { host, claims: svc }));
    assert.equal(list.status, 200, 'the staging smoke service token reads the console list (SERVICE_SCOPES)');
    const staffOnly = await w.fetch(await adminRequest('GET', '/admin/', { host, claims: svc }));
    assert.equal(staffOnly.status, 403, 'the smoke service token never reaches the staff console');
    assert.ok(w.jwksFetches.every((h) => String(h).includes(GJ_TEAM)), 'JWKS only from the GreenJobs team');
    assert.equal(w.mail.calls.length, 0);
  });
}

// Operator 18 Dec: the staging-only test identity must never reach production admin. Run the Worker with exactly the
// committed production access vars: a valid production-app JWT for the test identity is 403; a staff member is 200.
test('production: the staging test identity is not staff (403) even with a valid production Access JWT; a staff member is 200', async () => {
  const p = sectionVars('production');
  assert.ok(!p.STAFF_EMAILS.split(',').includes('debolshop@gmail.com'));
  const pick = ['ACCESS_TEAM_DOMAIN', 'ACCESS_AUD', 'ACCESS_SERVICE_TOKEN_IDS', 'STAFF_EMAILS', 'HOST_SITE_MAP'];
  const w = await makeWorld(Object.fromEntries(pick.map((k) => [k, p[k]])));
  const host = Object.keys(JSON.parse(p.HOST_SITE_MAP))[0];
  const prodClaims = { aud: [p.ACCESS_AUD], iss: `https://${p.ACCESS_TEAM_DOMAIN}` };
  const denied = await w.fetch(await adminRequest('GET', '/api/admin/jobs', { host, claims: { ...prodClaims, email: 'debolshop@gmail.com' } }));
  assert.equal(denied.status, 403);
  const staff = await w.fetch(await adminRequest('GET', '/api/admin/jobs', { host, claims: { ...prodClaims, email: 'debanjan@prodcraft.fyi' } }));
  assert.equal(staff.status, 200, 'positive control');
  assert.equal(w.mail.calls.length, 0);
});
