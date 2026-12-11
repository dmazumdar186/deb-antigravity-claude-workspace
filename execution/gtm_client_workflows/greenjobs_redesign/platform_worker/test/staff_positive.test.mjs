// Staff-positive path (F2): a valid Cloudflare Access JWT for a staff email reaches the staff-only admin
// routes through the real verifier. The RSA keypair is generated in-process for this file only (never stored).
// The JWKS document is served by a stub on the global fetch, for the synthetic team domain configured in
// vitest.config.mjs. Every other outbound URL throws, so the suite makes no network call.
import { SELF } from 'cloudflare:test';
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';

const TEAM = 'staff-test.example.invalid';
const ISS = `https://${TEAM}`;
const AUD = 'staff-test-aud-0001';
const STAFF = 'staff.test@example.invalid';
const JWKS_URL = `https://${TEAM}/cdn-cgi/access/certs`;
const KID = 'staff-test-kid-0001';
const BASE = 'https://ie.greenjobs-platform.workers.dev';
const ADMIN_GET = `${BASE}/api/admin/employer-logos`; // staff-only GET (auth.kind === 'staff')

const enc = new TextEncoder();
const realFetch = globalThis.fetch;

function b64url(bytes) {
  let s = '';
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
const b64urlJson = (o) => b64url(enc.encode(JSON.stringify(o)));

async function signJwt(payload, privateKey, header = {}) {
  const h = b64urlJson({ alg: 'RS256', kid: KID, typ: 'JWT', ...header });
  const p = b64urlJson(payload);
  const sig = new Uint8Array(await crypto.subtle.sign('RSASSA-PKCS1-v1_5', privateKey, enc.encode(`${h}.${p}`)));
  return `${h}.${p}.${b64url(sig)}`;
}

const nowS = () => Math.floor(Date.now() / 1000);
const claims = (over = {}) => ({ iss: ISS, aud: AUD, email: STAFF, iat: nowS(), nbf: nowS() - 5, exp: nowS() + 600, ...over });

let keys; // { privateKey, publicJwk }
let other; // second keypair, used only to produce a wrong-key signature
let jwksHits = 0;
const attempted = []; // every outbound URL the Worker asked for, in order

beforeAll(async () => {
  const pair = await crypto.subtle.generateKey(
    { name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: 'SHA-256' },
    true,
    ['sign', 'verify'],
  );
  const pub = await crypto.subtle.exportKey('jwk', pair.publicKey);
  keys = { privateKey: pair.privateKey, publicJwk: { ...pub, kid: KID, alg: 'RS256', use: 'sig' } };
  other = await crypto.subtle.generateKey(
    { name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: 'SHA-256' },
    true,
    ['sign', 'verify'],
  );

  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = typeof input === 'string' ? input : input.url;
    attempted.push(url);
    if (url === JWKS_URL) {
      jwksHits += 1;
      return new Response(JSON.stringify({ keys: [keys.publicJwk] }), { headers: { 'content-type': 'application/json' } });
    }
    throw new TypeError(`network disabled in staff_positive test: ${url}`);
  });
});

afterAll(() => {
  vi.restoreAllMocks();
  globalThis.fetch = realFetch;
});

const get = (token, url = ADMIN_GET) =>
  SELF.fetch(url, token === undefined ? {} : { headers: { 'Cf-Access-Jwt-Assertion': token } });

describe('F2: staff-positive path through the real Access verifier', () => {
  it('a valid staff JWT (iss, aud, unexpired, staff email) is accepted on a staff-only route', async () => {
    const token = await signJwt(claims(), keys.privateKey);
    const res = await get(token);
    expect(res.status).toBe(200);
    expect(res.headers.get('content-type') || '').toMatch(/json/);
    // Proof the verifier ran for real: exactly one JWKS fetch, to the team domain, and nothing else.
    expect(jwksHits).toBe(1);
    expect(attempted).toEqual([JWKS_URL]);
  });

  it('the JWKS came from the team domain only, and the cached key serves later staff requests without a refetch', async () => {
    // The first positive test above warmed the 10-minute JWKS cache: no new fetch, same accepted result.
    const before = jwksHits;
    const token = await signJwt(claims(), keys.privateKey);
    const res = await get(token, `${BASE}/api/admin/jobs`);
    expect(res.status).toBe(200);
    expect(jwksHits).toBe(before);
    expect(attempted).toEqual([JWKS_URL]);
  });

  it('staff email match is case-insensitive', async () => {
    const token = await signJwt(claims({ email: STAFF.toUpperCase() }), keys.privateKey);
    expect((await get(token)).status).toBe(200);
  });

  it('a valid signature for a non-staff email is refused with 403', async () => {
    const token = await signJwt(claims({ email: 'employer.test@example.invalid' }), keys.privateKey);
    expect((await get(token)).status).toBe(403);
  });

  it('an expired staff JWT is refused with 401', async () => {
    const token = await signJwt(claims({ exp: nowS() - 3600, nbf: nowS() - 7200 }), keys.privateKey);
    expect((await get(token)).status).toBe(401);
  });

  it('a wrong-audience staff JWT is refused with 401', async () => {
    const token = await signJwt(claims({ aud: 'some-other-application' }), keys.privateKey);
    expect((await get(token)).status).toBe(401);
  });

  it('a wrong-issuer staff JWT is refused with 401', async () => {
    const token = await signJwt(claims({ iss: 'https://attacker.example.invalid' }), keys.privateKey);
    expect((await get(token)).status).toBe(401);
  });

  it('a JWT signed by a key outside the JWKS is refused with 401', async () => {
    const token = await signJwt(claims(), other.privateKey);
    expect((await get(token)).status).toBe(401);
  });

  it('a payload altered after signing (email swapped to staff) is refused with 401', async () => {
    const good = await signJwt(claims({ email: 'employer.test@example.invalid' }), keys.privateKey);
    const [h, , s] = good.split('.');
    const forged = `${h}.${b64urlJson(claims({ email: STAFF }))}.${s}`;
    expect((await get(forged)).status).toBe(401);
  });

  it('an alg:none token with no signature is refused with 401', async () => {
    const none = `${b64urlJson({ alg: 'none', kid: KID, typ: 'JWT' })}.${b64urlJson(claims())}.`;
    expect((await get(none)).status).toBe(401);
  });

  it('an HS256 token keyed by the public JWK bytes is refused with 401 (algorithm confusion)', async () => {
    const h = b64urlJson({ alg: 'HS256', kid: KID, typ: 'JWT' });
    const p = b64urlJson(claims());
    const mac = await crypto.subtle.importKey('raw', enc.encode(JSON.stringify(keys.publicJwk)), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
    const s = b64url(new Uint8Array(await crypto.subtle.sign('HMAC', mac, enc.encode(`${h}.${p}`))));
    expect((await get(`${h}.${p}.${s}`)).status).toBe(401);
  });

  it('a staff JWT with a future nbf is refused with 401', async () => {
    const token = await signJwt(claims({ nbf: nowS() + 3600 }), keys.privateKey);
    expect((await get(token)).status).toBe(401);
  });

  it('a staff JWT with no email and no service identity is refused with 401', async () => {
    const token = await signJwt(claims({ email: undefined }), keys.privateKey);
    expect((await get(token)).status).toBe(401);
  });

  it('a malformed token (two segments) is refused with 401', async () => {
    expect((await get(`${b64urlJson({ alg: 'RS256', kid: KID })}.${b64urlJson(claims())}`)).status).toBe(401);
  });

  it('an oversized token (over 8192 characters) is refused with 401 before any key lookup', async () => {
    const huge = `${'a'.repeat(9000)}.b.c`;
    expect((await get(huge)).status).toBe(401);
  });

  it('a request with no Access header is refused with 401 on the staff-only route', async () => {
    expect((await get(undefined)).status).toBe(401);
  });
});
