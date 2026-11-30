// staging-gj (staging in GreenJobs' own Cloudflare account, 2026-11-30): Access is not enabled on that account yet,
// so wrangler.toml [env.staging-gj] / [env.staging-gj-uk] leave every ACCESS_* var empty. This proves the Worker,
// run with exactly those vars, keeps every admin surface fail-closed: no JWT -> 401, any JWT (even one signed by a
// key the Worker would otherwise trust) -> 503 auth_unavailable, the smoke sign-in hook unreachable. Never 2xx.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { REPO, makeWorld, adminRequest, validJobBody } from './helpers.mjs';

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

  test(`${section}: every Access var is empty and the smoke hook is off`, () => {
    for (const k of ['ACCESS_TEAM_DOMAIN', 'ACCESS_AUD', 'ACCESS_SERVICE_TOKEN_IDS', 'STAFF_EMAILS']) assert.equal(v[k], '', k);
    assert.equal(v.ACCOUNT_DEBUG_HOOK, '0');
    assert.equal(v.DRY_RUN, '1');
    assert.equal(v.MAIL_PROVIDER, 'none');
    assert.ok(host.endsWith('.greenjobs.workers.dev'), host);
  });

  test(`${section}: admin stays fail-closed without Access (positive)`, async () => {
    const pick = ['ACCESS_TEAM_DOMAIN', 'ACCESS_AUD', 'ACCESS_SERVICE_TOKEN_IDS', 'STAFF_EMAILS', 'ACCOUNT_DEBUG_HOOK', 'DRY_RUN', 'MAIL_PROVIDER', 'HOST_SITE_MAP'];
    const w = await makeWorld(Object.fromEntries(pick.map((k) => [k, v[k]])));
    const cases = [
      ['GET', '/admin/', { token: null }, 401],
      ['GET', '/api/admin/jobs', { token: null }, 401],
      ['POST', '/api/admin/jobs', { token: null, body: validJobBody() }, 401],
      ['POST', '/api/admin/accounts/smoke-link', { token: null, body: { email: 'smoke-account@example.com' } }, 401],
      // a well-formed JWT (signed by the test key, staff email): with no team domain / AUD it cannot verify
      ['GET', '/admin/', { claims: { email: 'debanjan@prodcraft.fyi' } }, 503],
      ['GET', '/api/admin/jobs', {}, 503],
      ['POST', '/api/admin/jobs', { body: validJobBody() }, 503],
      ['POST', '/api/admin/accounts/smoke-link', { claims: { email: undefined, common_name: 'b132c1aeefca481be2dbe0947cef5702.access' }, body: { email: 'smoke-account@example.com' } }, 503],
    ];
    for (const [method, path, o, want] of cases) {
      const r = await w.fetch(await adminRequest(method, path, { host, ...o }));
      assert.equal(r.status, want, `${method} ${path} -> ${r.status}`);
    }
    assert.equal(w.jwksFetches.length, 0, 'no JWKS fetch: nothing to verify against');
    assert.equal(w.mail.calls.length, 0);
  });
}
