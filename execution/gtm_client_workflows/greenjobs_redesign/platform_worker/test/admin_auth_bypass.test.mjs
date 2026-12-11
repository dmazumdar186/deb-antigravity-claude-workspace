// Staff and admin route matrix, CSRF, cookie tampering, verify rate limit and legacy password schemes.
// Every caller class uses its own CF-Connecting-IP so the per-IP admin limiter (60/min) does not decide the result.
// The staff JWKS is served by a fetch stub for the synthetic team domain in vitest.config.mjs; no network call.
import { env, SELF } from 'cloudflare:test';
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { COOKIE, createSession, randomToken } from '../src/accounts/core.js';
import { hashModern, verifyCredential } from '../src/accounts/passwords.js';

const TEAM = 'staff-test.example.invalid';
const ISS = `https://${TEAM}`;
const AUD = 'staff-test-aud-0001';
const STAFF = 'staff.test@example.invalid';
const EMPLOYER = 'employer.test@example.invalid';
const JWKS_URL = `https://${TEAM}/cdn-cgi/access/certs`;
const KID = 'staff-test-kid-0001';
const BASE = 'https://ie.greenjobs-platform.workers.dev';
const UUID = '1f2e3d4c-5b6a-4789-8abc-0123456789ab';
const RUN = randomToken(9).toLowerCase().replace(/[^a-z0-9]/g, '');

const enc = new TextEncoder();
const realFetch = globalThis.fetch;

function b64url(bytes) {
  let s = '';
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
const b64urlJson = (o) => b64url(enc.encode(JSON.stringify(o)));
const nowS = () => Math.floor(Date.now() / 1000);
const claims = (over = {}) => ({ iss: ISS, aud: AUD, email: STAFF, iat: nowS(), nbf: nowS() - 5, exp: nowS() + 600, ...over });

async function genKey() {
  return crypto.subtle.generateKey(
    { name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: 'SHA-256' },
    true,
    ['sign', 'verify'],
  );
}

async function signJwt(payload, privateKey) {
  const h = b64urlJson({ alg: 'RS256', kid: KID, typ: 'JWT' });
  const p = b64urlJson(payload);
  const sig = new Uint8Array(await crypto.subtle.sign('RSASSA-PKCS1-v1_5', privateKey, enc.encode(`${h}.${p}`)));
  return `${h}.${p}.${b64url(sig)}`;
}

let good; // the key the team JWKS publishes
let rogue; // a key the JWKS does not publish
let candidateCookie;
const tokens = {};

beforeAll(async () => {
  good = await genKey();
  rogue = await genKey();
  const publicJwk = { ...(await crypto.subtle.exportKey('jwk', good.publicKey)), kid: KID, alg: 'RS256', use: 'sig' };
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const url = typeof input === 'string' ? input : input.url;
    if (url === JWKS_URL) return new Response(JSON.stringify({ keys: [publicJwk] }), { headers: { 'content-type': 'application/json' } });
    throw new TypeError(`network disabled in admin_auth_bypass test: ${url}`);
  });

  tokens.staff = await signJwt(claims(), good.privateKey);
  tokens.employer = await signJwt(claims({ email: EMPLOYER }), good.privateKey);
  tokens.expired = await signJwt(claims({ exp: nowS() - 3600, nbf: nowS() - 7200 }), good.privateKey);
  tokens.forged = await signJwt(claims(), rogue.privateKey);
  tokens.service = await signJwt({ iss: ISS, aud: AUD, common_name: 'svc-test-0001', iat: nowS(), nbf: nowS() - 5, exp: nowS() + 600 }, good.privateKey);

  const aid = `acct:bypass${RUN}`;
  const t = '2026-12-11T00:00:00.000Z';
  await env.DB.prepare(
    'INSERT INTO accounts (id, email_norm, status, origin, created_at, updated_at) VALUES (?1, ?2, ?3, ?4, ?5, ?5)',
  ).bind(aid, `bypass.${RUN}@example.com`, 'active', 'signup', t).run();
  const { cookie } = await createSession(env, aid, 'ie', new Date(t));
  candidateCookie = cookie.split(';')[0];
});

afterAll(() => {
  vi.restoreAllMocks();
  globalThis.fetch = realFetch;
});

// One caller class per IP. `expect` is the refusal status for a non-staff caller; staff has no refusal.
const CALLERS = [
  { name: 'anonymous', ip: '203.0.113.10', headers: {}, expect: 401, code: 'unauthenticated' },
  { name: 'candidate', ip: '203.0.113.11', cookie: true, expect: 401, code: 'unauthenticated' },
  { name: 'employer', ip: '203.0.113.12', token: 'employer', expect: 403, code: 'forbidden' },
  { name: 'expired', ip: '203.0.113.13', token: 'expired', expect: 401, code: 'unauthenticated' },
  { name: 'forged', ip: '203.0.113.14', token: 'forged', expect: 401, code: 'unauthenticated' },
  { name: 'service', ip: '203.0.113.15', token: 'service', expect: 403, code: 'forbidden' },
  { name: 'staff', ip: '203.0.113.16', token: 'staff', staff: true },
];

function headersFor(caller, extra = {}) {
  const h = { 'CF-Connecting-IP': caller.ip, ...extra };
  if (caller.token) h['Cf-Access-Jwt-Assertion'] = tokens[caller.token];
  if (caller.cookie) h.Cookie = candidateCookie;
  return h;
}

// Staff-only and shared admin GET routes (inventory rows 34 to 46, plus the console assets).
const GET_ROUTES = [
  '/admin/', '/admin/review', '/admin/review.js', '/admin/accounts', '/admin/accounts.js', '/admin/companies',
  '/admin/companies.js', '/admin/entitlements', '/admin/entitlements.js', '/admin/newsletter',
  '/api/admin/jobs', '/api/admin/employers', '/api/admin/employer-logos', '/api/admin/review',
  '/api/admin/accounts', '/api/admin/companies', '/api/admin/registrations', '/api/admin/signups.csv',
  '/api/admin/entitlements', '/api/admin/list-measures', '/api/admin/newsletters',
];

// Admin writes (inventory rows 36 to 45). The refusal must come from authentication, before CSRF and the body.
const WRITE_ROUTES = [
  ['POST', '/api/admin/jobs'],
  ['PUT', '/api/admin/jobs/synthetic-1'],
  ['POST', '/api/admin/accounts/add-colleague'],
  ['POST', '/api/admin/accounts/create-company'],
  ['POST', '/api/admin/accounts/smoke-link'],
  ['POST', '/api/admin/review/synthetic-1/approve'],
  ['POST', '/api/admin/registrations/synthetic-1/approve'],
  ['POST', '/api/admin/employers/synthetic-1/logo'],
  ['POST', '/api/admin/companies/ie:gj:synthetic1/disable'],
  ['PUT', '/api/admin/entitlements/synthetic-1'],
  ['POST', '/api/admin/newsletters'],
];

describe('admin GET matrix: every caller class against every staff-only route', () => {
  for (const caller of CALLERS) {
    describe(`caller: ${caller.name}`, () => {
      for (const path of GET_ROUTES) {
        it(`GET ${path}`, async () => {
          const res = await SELF.fetch(`${BASE}${path}`, { headers: headersFor(caller) });
          if (caller.staff) {
            // Staff reaches the route through the real verifier: never an auth refusal or an unavailable answer.
            expect([401, 403, 503]).not.toContain(res.status);
            return;
          }
          expect(res.status).toBe(caller.expect);
          expect(res.headers.get('content-type') || '').not.toMatch(/csv|javascript|html/);
          const body = await res.json();
          expect(body.error).toBe(caller.code);
        });
      }
    });
  }
});

describe('admin write matrix: non-staff callers are refused by authentication before CSRF or the body', () => {
  const csrfHeaders = { Origin: BASE, 'Content-Type': 'application/json', 'Idempotency-Key': UUID };
  for (const caller of CALLERS.filter((c) => !c.staff)) {
    for (const [method, path] of WRITE_ROUTES) {
      it(`${caller.name} ${method} ${path}`, async () => {
        const res = await SELF.fetch(`${BASE}${path}`, { method, headers: headersFor(caller, csrfHeaders), body: '{}' });
        expect(res.status).toBe(caller.expect);
        const body = await res.json();
        expect(body.error).toBe(caller.code);
      });
    }
  }
});

describe('CSRF on admin writes (staff token, so authentication passes and the CSRF gate is what decides)', () => {
  const staff = CALLERS.find((c) => c.staff);
  const post = (headers) => SELF.fetch(`${BASE}/api/admin/jobs`, { method: 'POST', headers: headersFor(staff, headers), body: '{}' });

  it('refuses a cross-site Origin with 403 csrf', async () => {
    const res = await post({ Origin: 'https://evil.example.invalid', 'Content-Type': 'application/json', 'Idempotency-Key': UUID });
    expect(res.status).toBe(403);
    expect((await res.json()).error).toBe('csrf');
  });

  it('refuses a missing Origin with 403 csrf', async () => {
    const res = await post({ 'Content-Type': 'application/json', 'Idempotency-Key': UUID });
    expect(res.status).toBe(403);
    expect((await res.json()).error).toBe('csrf');
  });

  it('refuses a same-origin text/plain body with 415 (no form-encoded cross-site write)', async () => {
    const res = await post({ Origin: BASE, 'Content-Type': 'text/plain', 'Idempotency-Key': UUID });
    expect(res.status).toBe(415);
  });

  it('refuses a same-origin JSON write with no Idempotency-Key with 400', async () => {
    const res = await post({ Origin: BASE, 'Content-Type': 'application/json' });
    expect(res.status).toBe(400);
  });
});

describe('candidate cookie tampering', () => {
  it('a session cookie with its last character changed is refused with 401', async () => {
    const v = candidateCookie.slice(candidateCookie.indexOf('=') + 1);
    const flipped = v.slice(0, -1) + (v.endsWith('A') ? 'B' : 'A');
    const res = await SELF.fetch(`${BASE}/ie/account/cv`, { headers: { 'CF-Connecting-IP': '203.0.113.20', Cookie: `${COOKIE}=${flipped}` } });
    expect(res.status).toBe(401);
  });

  it('the genuine candidate cookie is accepted on the candidate route (control for the tamper test)', async () => {
    const res = await SELF.fetch(`${BASE}/ie/account/`, { headers: { 'CF-Connecting-IP': '203.0.113.20', Cookie: candidateCookie } });
    expect(res.status).toBe(200);
  });

  it('a candidate cookie never grants admin access, even when valid', async () => {
    const res = await SELF.fetch(`${BASE}/api/admin/jobs`, { headers: { 'CF-Connecting-IP': '203.0.113.21', Cookie: candidateCookie } });
    expect(res.status).toBe(401);
  });
});

describe('verify endpoint rate limit (20 per 10 minutes per hashed IP; sends no mail)', () => {
  it('the 21st POST from one IP is refused with 429, and the first 20 are not rate-limited', async () => {
    const statuses = [];
    for (let i = 0; i < 21; i++) {
      const res = await SELF.fetch(`${BASE}/ie/account/verify`, {
        method: 'POST',
        headers: {
          'CF-Connecting-IP': '203.0.113.50',
          Origin: BASE,
          'Content-Type': 'application/x-www-form-urlencoded',
        },
        body: 't=not-a-real-token',
      });
      statuses.push(res.status);
    }
    expect(statuses.slice(0, 20).every((s) => s !== 429 && s < 500)).toBe(true);
    expect(statuses[20]).toBe(429);
  });
});

describe('legacy and modern password verification (verifyCredential)', () => {
  const sha256Hex = async (s) => [...new Uint8Array(await crypto.subtle.digest('SHA-256', enc.encode(s)))]
    .map((b) => b.toString(16).padStart(2, '0')).join('');

  it('a legacy sha256 row is NOT accepted when LEGACY_PASSWORD_SCHEMES is unset, even with the right password', async () => {
    const row = { scheme: 'sha256', hash: await sha256Hex('legacy-pw-1'), salt: '', iterations: 0 };
    expect(await verifyCredential({}, row, 'legacy-pw-1')).toBe(false);
  });

  it('a legacy sha256 row is NOT accepted when only other legacy schemes are allowed', async () => {
    const row = { scheme: 'sha256', hash: await sha256Hex('legacy-pw-1'), salt: '', iterations: 0 };
    expect(await verifyCredential({ LEGACY_PASSWORD_SCHEMES: 'md5,sha1' }, row, 'legacy-pw-1')).toBe(false);
  });

  it('a legacy sha256 row is accepted only when sha256 is listed, and only for the right password', async () => {
    const env2 = { LEGACY_PASSWORD_SCHEMES: 'sha256' };
    const row = { scheme: 'sha256', hash: await sha256Hex('legacy-pw-1'), salt: '', iterations: 0 };
    expect(await verifyCredential(env2, row, 'legacy-pw-1')).toBe(true);
    expect(await verifyCredential(env2, row, 'legacy-pw-2')).toBe(false);
  });

  it('an unknown scheme name is refused even when the row is otherwise well formed', async () => {
    const row = { scheme: 'plaintext', hash: 'legacy-pw-1', salt: '', iterations: 0 };
    expect(await verifyCredential({ LEGACY_PASSWORD_SCHEMES: 'plaintext' }, row, 'legacy-pw-1')).toBe(false);
  });

  it('an empty password is refused', async () => {
    const row = await hashModern('correct-horse-1');
    expect(await verifyCredential({}, row, '')).toBe(false);
  });

  it('the modern PBKDF2 row verifies the right password and refuses a wrong one', async () => {
    const row = await hashModern('correct-horse-1');
    expect(row.scheme).toBe('gj-pbkdf2-sha256');
    expect(await verifyCredential({}, row, 'correct-horse-1')).toBe(true);
    expect(await verifyCredential({}, row, 'correct-horse-2')).toBe(false);
  });
});
