// staging-gj (staging in GreenJobs' own Cloudflare account, 2026-11-30). Until 2 Dec Access was not enabled there and
// every ACCESS_* var was empty. Since 2 Dec (environments.json access = "board_otp") a staging-only One-time-PIN Access
// app sits on the pages.dev board hosts' /admin and /api/admin, nothing sits in front of the workers.dev hosts, and the
// Worker carries that app's team domain + AUD and the operator as the only staff. This proves the Worker, run with
// exactly the committed vars, still refuses every admin request that did not come through that app as the operator:
// no JWT -> 401, a JWT with another issuer / AUD / key -> 401, a service token -> 403, a non-staff email -> 403; and
// that a JWT that DID (right issuer + AUD + staff email) is accepted (positive control). No service token, no hook.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { REPO, makeWorld, adminRequest, validJobBody } from './helpers.mjs';

const GJ_TEAM = 'misty-sea-a24f.cloudflareaccess.com';
const GJ_AUD = '7b57bd9b8c076b5474874b7537358ae3709092314b9947c97c543012c8fe5e55';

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

  test(`${section}: board_otp vars (team, AUD, the six staff), no service token, smoke hook off`, () => {
    assert.equal(v.ACCESS_TEAM_DOMAIN, GJ_TEAM);
    assert.equal(v.ACCESS_AUD, GJ_AUD);
    assert.equal(v.STAFF_EMAILS, 'accounts@gaiatalent.com,debanjan@prodcraft.fyi,diana@greenjobs.ie,keith@gaiatalent.com,rashieda.ely@greenjobs.ie,rashieda@greenjobs.ie'); // operator 4 Dec: the six staff addresses on every staff list
    assert.equal(v.ACCESS_SERVICE_TOKEN_IDS, '');
    assert.equal(v.ACCOUNT_DEBUG_HOOK, '0');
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
      ['POST', '/api/admin/accounts/smoke-link', { claims: { ...ours, email: undefined, common_name: 'b132c1aeefca481be2dbe0947cef5702.access' }, body: { email: 'smoke-account@example.com' } }, 403],
    ];
    for (const [method, path, o, want] of cases) {
      const r = await w.fetch(await adminRequest(method, path, { host, ...o }));
      assert.equal(r.status, want, `${method} ${path} -> ${r.status}`);
    }
    const ok = await w.fetch(await adminRequest('GET', '/api/admin/jobs', { host, claims: ours }));
    assert.equal(ok.status, 200, 'the operator through the staging Access app is accepted');
    assert.ok(w.jwksFetches.every((h) => String(h).includes(GJ_TEAM)), 'JWKS only from the GreenJobs team');
    assert.equal(w.mail.calls.length, 0);
  });
}
