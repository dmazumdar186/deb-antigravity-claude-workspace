// Session cookie attributes and the protected account route, against local D1 and the real worker.
import { env, SELF } from 'cloudflare:test';
import { describe, expect, it } from 'vitest';
import { COOKIE, createSession, randomToken, sessionCookie } from '../src/accounts/core.js';

const RUN = randomToken(9);

describe('session cookie', () => {
  const cookie = sessionCookie('abcdefghijklmnopqrstuvwxyz0123', 2592000);
  const attrs = cookie.split(';').map((s) => s.trim());

  it('uses the __Host- prefixed name and Path=/', () => {
    expect(COOKIE).toBe('__Host-gj_acct');
    expect(attrs[0].startsWith('__Host-gj_acct=')).toBe(true);
    expect(attrs).toContain('Path=/');
  });

  it('is Secure, HttpOnly and SameSite=Lax', () => {
    expect(attrs).toContain('Secure');
    expect(attrs).toContain('HttpOnly');
    expect(attrs).toContain('SameSite=Lax');
  });
});

describe('protected route /ie/account/cv', () => {
  it('returns 401 unauthenticated without a session cookie', async () => {
    const res = await SELF.fetch('https://ie.greenjobs-platform.workers.dev/ie/account/cv');
    expect(res.status).toBe(401);
  });

  it('returns 401 for a well-formed but unknown session cookie', async () => {
    const res = await SELF.fetch('https://ie.greenjobs-platform.workers.dev/ie/account/cv', {
      headers: { Cookie: `${COOKIE}=${randomToken(32)}` },
    });
    expect(res.status).toBe(401);
  });

  it('returns 401 for a malformed session cookie value', async () => {
    const res = await SELF.fetch('https://ie.greenjobs-platform.workers.dev/ie/account/cv', {
      headers: { Cookie: `${COOKIE}=not a valid value!!` },
    });
    expect(res.status).toBe(401);
  });

  it('accepts a real session created in local D1 (not 401)', async () => {
    const aid = `acct:qa${RUN.toLowerCase().replace(/[^a-z0-9]/g, '')}`;
    const t = '2026-12-11T00:00:00.000Z';
    await env.DB.prepare(
      'INSERT INTO accounts (id, email_norm, status, origin, created_at, updated_at) VALUES (?1, ?2, ?3, ?4, ?5, ?5)',
    ).bind(aid, `qa.${RUN.toLowerCase().replace(/[^a-z0-9]/g, '')}@example.com`, 'active', 'signup', t).run();
    const { cookie } = await createSession(env, aid, 'ie', new Date(t));
    const pair = cookie.split(';')[0];
    const res = await SELF.fetch('https://ie.greenjobs-platform.workers.dev/ie/account/cv', { headers: { Cookie: pair } });
    expect(res.status).not.toBe(401);
  });
});
