// D1, R2 and Durable Object bindings, exercised against local miniflare state only.
// All fixtures are synthetic. Keys carry a per-run token because local state persists between runs.
import { env } from 'cloudflare:test';
import { describe, expect, it } from 'vitest';
import { cvStore, randomToken } from '../src/accounts/core.js';
import { sharedHit } from '../src/rate_counter.js';

const RUN = randomToken(9);

describe('D1 (local) with bound parameters', () => {
  it('writes a row with ?-bound values and reads it back by bound id', async () => {
    const id = `acct:qa${RUN.toLowerCase().replace(/[^a-z0-9]/g, '').padEnd(20, '0').slice(0, 20)}`;
    const email = `qa.${RUN.toLowerCase().replace(/[^a-z0-9]/g, '')}@example.com`;
    const t = '2026-12-11T00:00:00.000Z';
    const ins = await env.DB.prepare(
      'INSERT INTO accounts (id, email_norm, status, origin, created_at, updated_at) VALUES (?1, ?2, ?3, ?4, ?5, ?5)',
    ).bind(id, email, 'active', 'signup', t).run();
    expect(ins.success).toBe(true);

    const row = await env.DB.prepare('SELECT id, email_norm, status FROM accounts WHERE id = ?1').bind(id).first();
    expect(row).toEqual({ id, email_norm: email, status: 'active' });

    // A bound value that looks like SQL must be stored as data, not executed.
    const hostile = "x'); DROP TABLE accounts; --";
    await env.DB.prepare('UPDATE accounts SET headline = ?2 WHERE id = ?1').bind(id, hostile).run();
    const back = await env.DB.prepare('SELECT headline FROM accounts WHERE id = ?1').bind(id).first();
    expect(back.headline).toBe(hostile);
    const still = await env.DB.prepare('SELECT COUNT(*) AS n FROM accounts').first();
    expect(still.n).toBeGreaterThan(0);
  });
});

describe('R2 (local) CV objects through cvStore', () => {
  const aid = `acct:qa${RUN.toLowerCase().replace(/[^a-z0-9]/g, '')}`;
  const key = `accounts/${aid.replace(/[^a-z0-9:-]/gi, '')}/cv/v1-${RUN}.pdf`;
  const bytes = new TextEncoder().encode('synthetic-cv-fixture-not-a-real-cv');

  it('put, get and list a synthetic CV object under the account key layout', async () => {
    const store = cvStore(env);
    expect(store.kind).toBe('r2');
    await store.put(key, bytes, { contentType: 'application/pdf', sha256: 'f'.repeat(64) });

    const got = await store.get(key);
    expect(new TextDecoder().decode(got)).toBe('synthetic-cv-fixture-not-a-real-cv');

    const listed = await env.CVS.list({ prefix: `accounts/${aid.replace(/[^a-z0-9:-]/gi, '')}/cv/` });
    expect(listed.objects.map((o) => o.key)).toContain(key);

    const head = await env.CVS.head(key);
    expect(head.httpMetadata.contentType).toBe('application/pdf');
    expect(head.customMetadata.sha256).toBe('f'.repeat(64));
  });

  it('returns null for a key that was never written', async () => {
    expect(await cvStore(env).get(`accounts/none-${RUN}/cv/missing.pdf`)).toBeNull();
  });
});

describe('RateCounter Durable Object (local)', () => {
  // Wire protocol: POST https://rate-counter/hit {bucket:int, limit:int, windowSec:int} -> {n, allowed}.
  // Each run uses a fresh scope/key so persisted counters from earlier runs cannot leak in.
  const stubFor = (key) => env.RATE_COUNTER.get(env.RATE_COUNTER.idFromName(`qa:${key}`));
  const hit = async (key, limit) => {
    const res = await stubFor(key).fetch('https://rate-counter/hit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ bucket: 1, limit, windowSec: 60 }),
    });
    expect(res.status).toBe(200);
    return res.json();
  };

  it('increments the count per hit and reports allowed until the limit is exceeded', async () => {
    const key = `counter-${RUN}`;
    expect(await hit(key, 2)).toEqual({ n: 1, allowed: true });
    expect(await hit(key, 2)).toEqual({ n: 2, allowed: true });
    expect(await hit(key, 2)).toEqual({ n: 3, allowed: false });
  });

  it('sharedHit reports the boolean verdict from the same Durable Object', async () => {
    const key = `shared-${RUN}`;
    const args = { scope: 'qa', key, bucket: 2, limit: 1, windowSec: 60 };
    expect(await sharedHit(env.RATE_COUNTER, args)).toBe(true);
    expect(await sharedHit(env.RATE_COUNTER, args)).toBe(false);
  });

  it('rejects a non-integer bucket with 400 rather than counting it', async () => {
    const res = await stubFor(`bad-${RUN}`).fetch('https://rate-counter/hit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ bucket: 'login', limit: 2, windowSec: 60 }),
    });
    expect(res.status).toBe(400);
  });
});
