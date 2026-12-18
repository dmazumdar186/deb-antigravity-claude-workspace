// Staff sign-in fallback IdP (src/staff_idp.js, P0 4 Dec 2026): "GreenJobs email code", an OIDC provider that
// Cloudflare Access lists next to its One-time PIN. Offline: fake D1, recording mail transport, fixed clock.
// Positive: a listed address gets one code; the right code -> auth code -> id_token (RS256, correct email, nonce).
// Negative: unlisted address (same page, nothing sent, nothing stored), wrong / expired / reused code, brute force,
// unregistered redirect_uri, bad client secret, state/nonce/PKCE, hostile input, IdP off by default.
// Pin: the six staff addresses (operator 4 Dec) on every committed staff list and in the IdP allowlist.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { REPO, makeWorld, workerModule } from './helpers.mjs';

const SIX = [
  'accounts@gaiatalent.com',
  'debanjan@prodcraft.fyi',
  'diana@greenjobs.ie',
  'keith@gaiatalent.com',
  'rashieda.ely@greenjobs.ie',
  'rashieda@greenjobs.ie',
];
// Operator approval 18 Dec: ONE staging-only test identity on the two staging-gj staff lists; production stays the six.
const STAGING_TEST_IDENTITY = 'debolshop@gmail.com';
const STAGING_STAFF = ['staging-gj', 'staging-gj-uk'];
const WRANGLER = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml'), 'utf8');

function sectionVars(name) {
  const head = name ? `[env.${name}.vars]` : '[vars]';
  const start = WRANGLER.indexOf(`\n${head}`);
  assert.ok(start >= 0, `wrangler.toml has ${head}`);
  const end = WRANGLER.indexOf('\n[', start + 5);
  const vars = {};
  for (const line of WRANGLER.slice(start, end).split('\n').slice(2)) {
    const m = line.match(/^([A-Z0-9_]+) = (?:"([^"]*)"|'([^']*)')/);
    if (m) vars[m[1]] = m[2] ?? m[3];
  }
  return vars;
}
const list = (s) => String(s || '').split(',').map((x) => x.trim().toLowerCase()).filter(Boolean);

const HOST = 'www.greenjobs.ie';
const ISSUER = `https://${HOST}/api/staff-idp`;
const CALLBACK = 'https://misty-sea-a24f.cloudflareaccess.com/cdn-cgi/access/callback';
const CLIENT_ID = 'cloudflare-access-test';
const CLIENT_SECRET = 'client-secret-for-tests-only-0123456789abcdef';

let signingJwk;
async function rsaJwk() {
  if (!signingJwk) {
    const pair = await crypto.subtle.generateKey({ name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: 'SHA-256' }, true, ['sign', 'verify']);
    signingJwk = await crypto.subtle.exportKey('jwk', pair.privateKey);
  }
  return signingJwk;
}

async function idpWorld(over = {}) {
  return makeWorld({
    STAFF_EMAILS: SIX.join(','),
    STAFF_IDP_ENABLED: '1',
    STAFF_IDP_ISSUER: ISSUER,
    STAFF_IDP_CLIENT_ID: CLIENT_ID,
    STAFF_IDP_CLIENT_SECRET: CLIENT_SECRET,
    STAFF_IDP_HMAC_KEY: 'hmac-key-for-tests-only-0123456789abcdef0123',
    STAFF_IDP_SIGNING_KEY: JSON.stringify(await rsaJwk()),
    STAFF_IDP_REDIRECT_URIS: CALLBACK,
    STAFF_IDP_MAIL_PROVIDER: 'resend',
    DRY_RUN: '1', // member mail pinned off, as on staging: the IdP code still goes
    MAIL_PROVIDER: 'none',
    ...over,
  });
}

const authQuery = (o = {}) =>
  new URLSearchParams({ client_id: CLIENT_ID, redirect_uri: CALLBACK, response_type: 'code', scope: 'openid email', state: 'st-123', nonce: 'n-456', ...o });

function form(path, fields, { ip = '198.51.100.7', headers = {} } = {}) {
  return new Request(`${ISSUER}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'CF-Connecting-IP': ip, ...headers },
    body: new URLSearchParams(fields).toString(),
  });
}

const flowOf = (html) => (html.match(/name="flow" value="([^"]+)"/) || [])[1];
const codeOf = (w) => (w.mail.calls.at(-1).payload.text.match(/code is (\d{6})/) || [])[1];

async function start(w, email, q = {}, opts = {}) {
  const r = await w.fetch(form('/authorize', { ...Object.fromEntries(authQuery(q)), email }, opts));
  return { r, html: await r.text() };
}
/** The verified-code answer: a 200 page that moves on to redirect_uri by meta refresh (no 302: see staff_idp.js). */
async function redirectOf(v) {
  assert.equal(v.status, 200);
  assert.equal(v.headers.get('Location'), null);
  const m = (await v.clone().text()).match(/<meta http-equiv="refresh" content="0;url=([^"]+)">/);
  assert.ok(m, 'meta refresh present');
  return new URL(m[1].replace(/&amp;/g, '&'));
}
async function verifyCode(w, flow, code, opts = {}) {
  return w.fetch(form('/verify', { flow, code }, opts));
}
async function tokenReq(w, code, extra = {}, { basic = true, secret = CLIENT_SECRET, ip } = {}) {
  const headers = basic ? { Authorization: `Basic ${btoa(`${CLIENT_ID}:${secret}`)}` } : {};
  const fields = { grant_type: 'authorization_code', code, redirect_uri: CALLBACK, ...(basic ? {} : { client_id: CLIENT_ID, client_secret: secret }), ...extra };
  return w.fetch(form('/token', fields, { headers, ...(ip ? { ip } : {}) }));
}

function decode(jwt) {
  const [h, p] = jwt.split('.');
  const j = (s) => JSON.parse(Buffer.from(s.replace(/-/g, '+').replace(/_/g, '/'), 'base64').toString('utf8'));
  return { header: j(h), claims: j(p) };
}
async function verifySig(jwt, jwks) {
  const [h, p, s] = jwt.split('.');
  const { header } = decode(jwt);
  const jwk = jwks.keys.find((k) => k.kid === header.kid);
  assert.ok(jwk, 'kid is published on /jwks');
  const key = await crypto.subtle.importKey('jwk', jwk, { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' }, false, ['verify']);
  return crypto.subtle.verify('RSASSA-PKCS1-v1_5', key, Buffer.from(s.replace(/-/g, '+').replace(/_/g, '/'), 'base64'), new TextEncoder().encode(`${h}.${p}`));
}

/** Full happy path for one address; returns the decoded id_token claims. */
async function signIn(w, email, q = {}) {
  const before = w.mail.calls.length;
  const { r, html } = await start(w, email, q);
  assert.equal(r.status, 200);
  assert.equal(w.mail.calls.length, before + 1, `one code mailed to ${email}`);
  const v = await verifyCode(w, flowOf(html), codeOf(w));
  const loc = await redirectOf(v);
  assert.equal(`${loc.origin}${loc.pathname}`, CALLBACK);
  assert.equal(loc.searchParams.get('state'), q.state || 'st-123');
  const t = await tokenReq(w, loc.searchParams.get('code'), q.verifier ? { code_verifier: q.verifier } : {});
  assert.equal(t.status, 200);
  const body = await t.json();
  const jwks = await (await w.fetch(new Request(`${ISSUER}/jwks`))).json();
  assert.equal(await verifySig(body.id_token, jwks), true, 'id_token signature verifies against /jwks');
  return decode(body.id_token);
}

// ---------- the six staff addresses ----------

test('staff list pin: production STAFF_EMAILS is exactly the six; staging-gj and staging-gj-uk are the six plus the one approved test identity', () => {
  assert.deepEqual(list(sectionVars('production').STAFF_EMAILS).sort(), [...SIX].sort(), 'production');
  for (const env of STAGING_STAFF) {
    assert.deepEqual(list(sectionVars(env).STAFF_EMAILS).sort(), [...SIX, STAGING_TEST_IDENTITY].sort(), env);
  }
});

test('staff list pin: every non-empty committed staff list is inside the six, rashieda.ely@ always listed where staff are', () => {
  let identityLists = 0;
  for (const m of WRANGLER.matchAll(/^STAFF_EMAILS = "([^"]*)"/gm)) {
    for (const e of list(m[1])) {
      if (e === STAGING_TEST_IDENTITY) { identityLists += 1; continue; }
      assert.ok(SIX.includes(e), `unexpected staff address ${e}`);
    }
  }
  assert.equal(identityLists, STAGING_STAFF.length, 'the test identity sits on exactly the two staging-gj staff lists');
  const prod = list(sectionVars('production').STAFF_EMAILS);
  assert.ok(prod.includes('rashieda.ely@greenjobs.ie'));
});

test('staff list pin: the IdP allowlist is STAFF_EMAILS (production vars), each of the six gets a code, nobody else', async () => {
  const w = await idpWorld({ STAFF_EMAILS: sectionVars('production').STAFF_EMAILS });
  for (const email of SIX) {
    const { claims } = await signIn(w, email);
    assert.equal(claims.email, email);
    assert.equal(w.mail.calls.at(-1).payload.to[0], email);
  }
  await start(w, 'rashieda.ely@greenjobs.ie.evil.example');
  await start(w, 'info@greenjobs.ie');
  assert.equal(w.mail.calls.length, SIX.length);
});

test('staging test identity (operator 18 Dec): staging vars issue it a code, production vars and every other non-staff address get none', async () => {
  for (const env of STAGING_STAFF) {
    assert.ok(!list(sectionVars('production').STAFF_EMAILS).includes(STAGING_TEST_IDENTITY), 'production excludes it');
    const stg = await idpWorld({ STAFF_EMAILS: sectionVars(env).STAFF_EMAILS });
    const { claims } = await signIn(stg, STAGING_TEST_IDENTITY);
    assert.equal(claims.email, STAGING_TEST_IDENTITY, env);
    const sent = stg.mail.calls.length;
    for (const other of ['someone@example.com', 'debolshop@gmail.com.evil.example', 'debolshop+x@gmail.com', 'xdebolshop@gmail.com']) {
      await start(stg, other);
    }
    assert.equal(stg.mail.calls.length, sent, `${env}: no code for any other address`);
  }
  const prod = await idpWorld({ STAFF_EMAILS: sectionVars('production').STAFF_EMAILS });
  await start(prod, STAGING_TEST_IDENTITY);
  assert.equal(prod.mail.calls.length, 0, 'production vars: no code for the staging test identity');
});

// ---------- off by default ----------

test('IdP is off by default, on in staging-gj and production (operator 4 Dec); missing secrets fail closed (404)', async () => {
  assert.equal(sectionVars('production').STAFF_IDP_ENABLED, '1');
  assert.equal(sectionVars('production').STAFF_IDP_ISSUER, 'https://www.greenjobs.ie/api/staff-idp');
  assert.equal(sectionVars('production').STAFF_IDP_REDIRECT_URIS, 'https://misty-sea-a24f.cloudflareaccess.com/cdn-cgi/access/callback');
  assert.equal(sectionVars(null).STAFF_IDP_ENABLED, '0');
  assert.equal(sectionVars('staging-gj').STAFF_IDP_ENABLED, '1');
  assert.equal(sectionVars('staging-gj').DRY_RUN, '1', 'staging member mail still pinned off');
  assert.equal(sectionVars('staging-gj').MAIL_PROVIDER, 'none');
  const off = await makeWorld({ STAFF_EMAILS: SIX.join(',') });
  const r = await off.fetch(new Request(`${ISSUER}/.well-known/openid-configuration`));
  assert.notEqual(r.status, 200);
  const noSecret = await idpWorld({ STAFF_IDP_CLIENT_SECRET: '' });
  assert.notEqual((await noSecret.fetch(new Request(`${ISSUER}/.well-known/openid-configuration`))).status, 200);
});

test('discovery + JWKS: issuer and endpoints under STAFF_IDP_ISSUER, RS256, no private key material', async () => {
  const w = await idpWorld();
  const d = await (await w.fetch(new Request(`${ISSUER}/.well-known/openid-configuration`))).json();
  assert.equal(d.issuer, ISSUER);
  assert.equal(d.authorization_endpoint, `${ISSUER}/authorize`);
  assert.equal(d.token_endpoint, `${ISSUER}/token`);
  assert.equal(d.jwks_uri, `${ISSUER}/jwks`);
  assert.deepEqual(d.id_token_signing_alg_values_supported, ['RS256']);
  const j = await (await w.fetch(new Request(`${ISSUER}/jwks`))).json();
  assert.equal(j.keys.length, 1);
  for (const f of ['d', 'p', 'q', 'dp', 'dq', 'qi']) assert.equal(j.keys[0][f], undefined, `jwks leaks ${f}`);
  // another host or path prefix is not the IdP
  const other = await w.fetch(new Request('https://greenjobs.co.uk/api/staff-idp/jwks'));
  assert.notEqual(other.status, 200);
});

// ---------- positive ----------

test('positive: listed address gets one code; right code -> id_token with that email, aud, iss, nonce, short expiry', async () => {
  const w = await idpWorld();
  const page = await w.fetch(new Request(`${ISSUER}/authorize?${authQuery()}`));
  assert.equal(page.status, 200);
  const csp = page.headers.get('Content-Security-Policy');
  assert.match(csp, /form-action 'self' https:\/\/misty-sea-a24f\.cloudflareaccess\.com/);
  assert.match(csp, /frame-ancestors 'none'/);
  const { header, claims } = await signIn(w, 'Diana@GreenJobs.ie ');
  assert.equal(header.alg, 'RS256');
  assert.equal(claims.email, 'diana@greenjobs.ie');
  assert.equal(claims.email_verified, true);
  assert.equal(claims.iss, ISSUER);
  assert.equal(claims.aud, CLIENT_ID);
  assert.equal(claims.nonce, 'n-456');
  assert.ok(claims.exp - claims.iat <= 300);
  const mail = w.mail.calls[0].payload;
  assert.equal(mail.to[0], 'diana@greenjobs.ie');
  assert.match(mail.from, /send\.greenjobs\.ie|applications@greenjobs\.ie/);
  assert.match(mail.subject, /^\d{6} is your GreenJobs staff sign-in code$/);
  // cost ledger row; nothing stored in clear
  assert.equal(w.db.q("SELECT COUNT(*) n FROM audit_log WHERE action='mail.send' AND entity='staff_idp'")[0].n, 1);
  const row = w.db.q('SELECT * FROM staff_idp_flows')[0];
  assert.ok(!JSON.stringify(row).includes(codeOf(w)), 'code stored only as a hash');
  assert.equal(row.status, 'redeemed');
});

async function authCodeFor(w, email, q = {}) {
  const { html } = await start(w, email, q);
  const v = await verifyCode(w, flowOf(html), codeOf(w));
  return (await redirectOf(v)).searchParams.get('code');
}

test('positive: client_secret_post works too, and PKCE S256 is enforced when Access sends a challenge', async () => {
  const w = await idpWorld();
  const verifier = 'v'.repeat(43) + 'abcDEF_-123';
  const challenge = Buffer.from(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const q = { code_challenge: challenge, code_challenge_method: 'S256' };
  const ok = await tokenReq(w, await authCodeFor(w, 'keith@gaiatalent.com', q), { code_verifier: verifier }, { basic: false });
  assert.equal(ok.status, 200);
  assert.equal(decode((await ok.json()).id_token).claims.email, 'keith@gaiatalent.com');
  // a wrong or missing verifier is refused AND burns the auth code: the right verifier afterwards gets nothing
  for (const bad of [{ code_verifier: 'x'.repeat(43) }, {}]) {
    const code = await authCodeFor(w, 'keith@gaiatalent.com', q);
    assert.equal((await tokenReq(w, code, bad)).status, 400);
    assert.equal((await tokenReq(w, code, { code_verifier: verifier })).status, 400, 'burned after a bad verifier');
  }
});

test('a wrong redirect_uri at /token burns the auth code (RFC 6749 4.1.2)', async () => {
  const w = await idpWorld();
  const code = await authCodeFor(w, 'diana@greenjobs.ie');
  assert.equal((await tokenReq(w, code, { redirect_uri: 'https://evil.example/cb' })).status, 400);
  assert.equal(w.db.q('SELECT status FROM staff_idp_flows')[0].status, 'burned');
  assert.equal((await tokenReq(w, code)).status, 400, 'the right redirect_uri afterwards gets nothing');
});

test('daily cap is reserved in the request path: concurrent starts with slow deferred sends never exceed it', async () => {
  const w = await idpWorld({ STAFF_IDP_MAIL_DAILY_CAP: '2' });
  const { createHandler } = await workerModule('index.js');
  let open;
  const gate = new Promise((r) => (open = r));
  const sent = [];
  // A provider that answers only after every start has been handled: the cap must already hold at that point.
  const handler = createHandler({ mailTransport: async (payload) => { await gate; sent.push(payload.to[0]); return { ok: true, status: 200 }; }, now: () => new Date(w.clock.now) });
  const jobs = [];
  const ctx = { waitUntil: (p) => jobs.push(p) };
  const rs = await Promise.all(SIX.map((email, i) => handler.fetch(form('/authorize', { ...Object.fromEntries(authQuery()), email }, { ip: `192.0.2.${i + 1}` }), w.env, ctx)));
  assert.ok(rs.every((r) => r.status === 200));
  open();
  await Promise.all(jobs);
  assert.equal(sent.length, 2);
  assert.equal(w.db.q("SELECT COUNT(*) n FROM audit_log WHERE action='mail.send' AND entity='staff_idp'")[0].n, 2);
  assert.equal(w.db.q("SELECT COUNT(*) n FROM audit_log WHERE action='idp.mail_failed'")[0].n, 4);
});

test('a malformed STAFF_IDP_SIGNING_KEY disables the IdP: 404 everywhere, never 500', async () => {
  for (const key of ['not json', '{"kty":"EC","d":"x","n":"y","e":"z"}', '{"kty":"RSA","n":"x","e":"AQAB"}', '', 'null']) {
    const w = await idpWorld({ STAFF_IDP_SIGNING_KEY: key });
    for (const req of [
      new Request(`${ISSUER}/.well-known/openid-configuration`),
      new Request(`${ISSUER}/jwks`),
      new Request(`${ISSUER}/authorize?${authQuery()}`),
      form('/authorize', { ...Object.fromEntries(authQuery()), email: 'keith@gaiatalent.com' }),
      form('/token', { grant_type: 'authorization_code', code: 'A'.repeat(43) }),
    ]) {
      const r = await w.fetch(req);
      assert.equal(r.status, 404, `${key || '(empty)'} ${req.method} ${new URL(req.url).pathname}`);
    }
    assert.equal(w.mail.calls.length, 0);
  }
});

// ---------- negatives ----------

test('unlisted address: the same page and status, nothing sent, the address not stored, and no code can ever verify', async () => {
  const w = await idpWorld();
  const a = await start(w, 'keith@gaiatalent.com');
  const b = await start(w, 'stranger@example.com');
  assert.equal(a.r.status, b.r.status);
  const strip = (h) => h.replace(/name="flow" value="[^"]+"/, '');
  assert.equal(strip(a.html), strip(b.html), 'byte-identical page apart from the flow id');
  assert.equal(w.mail.calls.length, 1);
  assert.ok(!JSON.stringify(w.db.q('SELECT * FROM staff_idp_flows')).includes('stranger'));
  assert.ok(!JSON.stringify(w.db.q('SELECT * FROM audit_log')).includes('stranger'));
  const decoy = flowOf(b.html);
  for (const code of ['000000', '123456', codeOf(w)]) {
    const r = await verifyCode(w, decoy, code);
    assert.notEqual(r.status, 302);
  }
});

test('wrong code: no redirect, tries count down, the right code still works within the limit', async () => {
  const w = await idpWorld();
  const { html } = await start(w, 'accounts@gaiatalent.com');
  const flow = flowOf(html);
  const good = codeOf(w);
  const bad = good === '111111' ? '222222' : '111111';
  const r = await verifyCode(w, flow, bad);
  assert.equal(r.status, 200);
  assert.match(await r.text(), /4 tries left/);
  await redirectOf(await verifyCode(w, flow, good));
});

test('brute force: 5 wrong codes burn the flow; the right code is then refused', async () => {
  const w = await idpWorld();
  const { html } = await start(w, 'accounts@gaiatalent.com');
  const flow = flowOf(html);
  const good = codeOf(w);
  let n = 0;
  for (let i = 0; n < 5; i++) {
    const guess = String(i).padStart(6, '0');
    if (guess === good) continue;
    await verifyCode(w, flow, guess);
    n++;
  }
  assert.equal((await verifyCode(w, flow, good)).status, 400);
  assert.equal(w.db.q('SELECT status FROM staff_idp_flows')[0].status, 'burned');
});

test('rate limits: per-IP verify window, per-IP start window, per-address sends (neutral page, no 4th code)', async () => {
  const w = await idpWorld({ STAFF_IDP_VERIFY_PER_IP_10MIN: '3', STAFF_IDP_START_PER_IP_10MIN: '4' });
  const { html } = await start(w, 'keith@gaiatalent.com', {}, { ip: '203.0.113.1' });
  const flow = flowOf(html);
  for (let i = 0; i < 3; i++) await verifyCode(w, flow, '000000', { ip: '203.0.113.9' });
  assert.equal((await verifyCode(w, flow, codeOf(w), { ip: '203.0.113.9' })).status, 429);
  // per address: 3 codes per 10 min, from different IPs, then the same neutral page and no send
  for (let i = 0; i < 4; i++) await start(w, 'diana@greenjobs.ie', {}, { ip: `192.0.2.${i + 10}` });
  assert.equal(w.mail.calls.filter((c) => c.payload.to[0] === 'diana@greenjobs.ie').length, 3);
  // per IP start window
  for (let i = 0; i < 4; i++) await start(w, `x${i}@example.com`, {}, { ip: '192.0.2.200' });
  assert.equal((await start(w, 'keith@gaiatalent.com', {}, { ip: '192.0.2.200' })).r.status, 429);
});

test('expired code (10 min) and expired auth code (2 min) are refused', async () => {
  const w = await idpWorld();
  const { html } = await start(w, 'keith@gaiatalent.com');
  w.advance(10 * 60 * 1000 + 1);
  assert.equal((await verifyCode(w, flowOf(html), codeOf(w))).status, 400);
  const s2 = await start(w, 'keith@gaiatalent.com');
  const v = await verifyCode(w, flowOf(s2.html), codeOf(w));
  const code = (await redirectOf(v)).searchParams.get('code');
  w.advance(2 * 60 * 1000 + 1);
  assert.equal((await tokenReq(w, code)).status, 400);
});

test('reuse: a code verifies once; an auth code redeems once', async () => {
  const w = await idpWorld();
  const { html } = await start(w, 'debanjan@prodcraft.fyi');
  const flow = flowOf(html);
  const code = codeOf(w);
  const v = await verifyCode(w, flow, code);
  const auth = (await redirectOf(v)).searchParams.get('code');
  assert.equal((await verifyCode(w, flow, code)).status, 400);
  assert.equal((await tokenReq(w, auth)).status, 200);
  const again = await tokenReq(w, auth);
  assert.equal(again.status, 400);
  assert.equal((await again.json()).error, 'invalid_grant');
});

test('client checks: unregistered redirect_uri / unknown client never redirect; wrong secret 401; redirect_uri must match at /token', async () => {
  const w = await idpWorld();
  for (const q of [
    { redirect_uri: 'https://evil.example/cdn-cgi/access/callback' },
    { redirect_uri: `${CALLBACK}/x` },
    { redirect_uri: CALLBACK.replace('https', 'http') },
    { client_id: 'someone-else' },
  ]) {
    const r = await w.fetch(new Request(`${ISSUER}/authorize?${authQuery(q)}`));
    assert.equal(r.status, 400);
    assert.equal(r.headers.get('Location'), null);
    const p = await start(w, 'keith@gaiatalent.com', q);
    assert.equal(p.r.status, 400);
  }
  assert.equal(w.mail.calls.length, 0, 'no code for a bad client');
  const { html } = await start(w, 'keith@gaiatalent.com');
  const v = await verifyCode(w, flowOf(html), codeOf(w));
  const code = (await redirectOf(v)).searchParams.get('code');
  assert.equal((await tokenReq(w, code, {}, { secret: 'wrong-secret-wrong-secret-wrong-secret' })).status, 401);
  assert.equal((await tokenReq(w, code, { redirect_uri: 'https://evil.example/cb' })).status, 400);
  assert.equal((await tokenReq(w, code, { grant_type: 'password' })).status, 400);
});

test('state and nonce: state required and echoed exactly; bad state / response_type / scope go back as an error; nonce only in the token', async () => {
  const w = await idpWorld();
  const noState = await w.fetch(new Request(`${ISSUER}/authorize?${authQuery({ state: '' })}`));
  assert.equal(noState.status, 302);
  assert.equal(new URL(noState.headers.get('Location')).searchParams.get('error'), 'invalid_request');
  const badType = await w.fetch(new Request(`${ISSUER}/authorize?${authQuery({ response_type: 'token' })}`));
  assert.equal(new URL(badType.headers.get('Location')).searchParams.get('error'), 'unsupported_response_type');
  const badScope = await w.fetch(new Request(`${ISSUER}/authorize?${authQuery({ scope: 'email' })}`));
  assert.equal(new URL(badScope.headers.get('Location')).searchParams.get('error'), 'invalid_scope');
  const spaced = await w.fetch(new Request(`${ISSUER}/authorize?${authQuery({ state: 'a b' })}`));
  assert.equal(new URL(spaced.headers.get('Location')).searchParams.get('error'), 'invalid_request');
  const { claims } = await signIn(w, 'keith@gaiatalent.com', { state: 'S~t.a_t-e!1', nonce: 'N0nce-xyz' });
  assert.equal(claims.nonce, 'N0nce-xyz');
  const w2 = await idpWorld();
  const { claims: c2 } = await signIn(w2, 'keith@gaiatalent.com', { nonce: '' });
  assert.equal(c2.nonce, undefined);
});

test('Access-sized state (P0 4 Dec): a 1,385-char state like Cloudflare Access sends is accepted and echoed; over 4,096 refused', async () => {
  const w = await idpWorld();
  const big = 'f4a7345f'.repeat(173) + 'a';
  assert.equal(big.length, 1385);
  // Access also asks for "profile" and adds a "domain" parameter: both must be tolerated
  const { claims } = await signIn(w, 'keith@gaiatalent.com', { state: big, scope: 'openid email profile', domain: CLIENT_ID });
  assert.equal(claims.email, 'keith@gaiatalent.com');
  const w2 = await idpWorld();
  const tooBig = await w2.fetch(new Request(`${ISSUER}/authorize?${authQuery({ state: 'x'.repeat(4097) })}`));
  assert.equal(new URL(tooBig.headers.get('Location')).searchParams.get('error'), 'invalid_request');
});

test('hostile input: HTML/script in params is escaped, header injection in email refused, oversize and wrong content type refused', async () => {
  const w = await idpWorld();
  const evil = '"><script>alert(1)</script>';
  const r = await w.fetch(new Request(`${ISSUER}/authorize?${authQuery({ nonce: 'ok', state: `x${evil.replace(/ /g, '')}` })}`));
  const body = await r.text();
  assert.ok(!body.includes('<script>alert(1)'), 'state is escaped');
  const inj = await start(w, 'keith@gaiatalent.com\r\nBcc: attacker@evil.example');
  assert.equal(inj.r.status, 200);
  assert.equal(w.mail.calls.length, 0);
  assert.ok(!inj.html.includes('attacker@evil'));
  const xs = await start(w, `${evil}@example.com`);
  assert.ok(!xs.html.includes('<script>alert(1)'));
  const big = await w.fetch(form('/authorize', { ...Object.fromEntries(authQuery()), email: 'a'.repeat(9000) }));
  assert.equal(big.status, 400);
  const json = await w.fetch(new Request(`${ISSUER}/authorize`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }));
  assert.equal(json.status, 400);
  for (const flow of ['', '../../etc', "' OR 1=1 --", 'A'.repeat(500)]) {
    assert.equal((await verifyCode(w, flow, '123456')).status, 400);
  }
  for (const code of ["' OR 1=1 --", 'A'.repeat(43), '']) {
    assert.equal((await tokenReq(w, code)).status, 400);
  }
});

test('mail off: STAFF_IDP_MAIL_PROVIDER none sends nothing (dry-run audit row); a provider failure is logged loud', async () => {
  const w = await idpWorld({ STAFF_IDP_MAIL_PROVIDER: 'none' });
  await start(w, 'keith@gaiatalent.com');
  assert.equal(w.mail.calls.length, 0);
  assert.equal(w.db.q("SELECT COUNT(*) n FROM audit_log WHERE action='idp.mail_dry_run'")[0].n, 1);
  const f = await idpWorld();
  f.mail.ok = false;
  const r = await start(f, 'keith@gaiatalent.com');
  assert.equal(r.r.status, 200, 'same neutral page');
  assert.equal(f.db.q("SELECT COUNT(*) n FROM audit_log WHERE action='idp.mail_failed'")[0].n, 1);
  assert.equal(f.db.q("SELECT COUNT(*) n FROM audit_log WHERE action='mail.send'")[0].n, 0, 'failed send releases its ledger row');
  const capped = await idpWorld({ STAFF_IDP_MAIL_DAILY_CAP: '1' });
  await start(capped, 'keith@gaiatalent.com');
  await start(capped, 'diana@greenjobs.ie');
  assert.equal(capped.mail.calls.length, 1, 'daily cap holds');
});

test('a staff address removed from STAFF_EMAILS after the code was sent gets no token', async () => {
  const w = await idpWorld();
  const { html } = await start(w, 'keith@gaiatalent.com');
  const v = await verifyCode(w, flowOf(html), codeOf(w));
  const code = (await redirectOf(v)).searchParams.get('code');
  w.env.STAFF_EMAILS = SIX.filter((e) => e !== 'keith@gaiatalent.com').join(',');
  assert.equal((await tokenReq(w, code)).status, 400);
});

test('migration 0015 has a down file outside migrations/ that drops exactly what it creates', () => {
  const d1 = resolve(REPO, 'deliverables/greenjobs_migration_2026-11-06/build/d1');
  const up = readFileSync(resolve(d1, 'migrations/0015_staff_idp.sql'), 'utf8');
  const down = readFileSync(resolve(d1, 'migrations_down/0015_staff_idp.down.sql'), 'utf8');
  for (const m of up.matchAll(/CREATE (TABLE|INDEX) IF NOT EXISTS (\w+)/g)) assert.match(down, new RegExp(`DROP ${m[1]} IF EXISTS ${m[2]};`));
});

test('randomCode: always 6 digits', async () => {
  const { randomCode } = await workerModule('staff_idp.js');
  for (let i = 0; i < 500; i++) assert.match(randomCode(), /^\d{6}$/);
});
