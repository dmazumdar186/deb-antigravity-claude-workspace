// Shared rate-limit counter (QA 2026-11-22 Q-RL / SEC-RL-1, SEC-RL-2): one Durable Object instance per
// (scope, key), so every Cloudflare isolate and colo that handles a request for the same IP / address talks to the
// SAME single-threaded object and the count is exact. The in-isolate Map it replaces let one address apply 7 times
// against a limit of 5.
//
// Wire protocol (fetch, not RPC, so the class needs no `cloudflare:workers` import and runs under node --test):
//   POST https://rate-counter/hit  {bucket, limit, windowSec}  ->  {n, allowed}
// `bucket` is the fixed-window index (floor(nowMs / windowMs)); a new bucket resets the count. The object stores
// {bucket, n} in its storage (survives eviction inside a window) and sets an alarm two windows out that deletes it,
// so idle keys cost nothing. Keys are already hashed by the callers (no raw IP or email reaches the object).
//
// wrangler.toml binds it as RATE_COUNTER in every env ([[env.<env>.durable_objects.bindings]] + a
// new_sqlite_classes migration); deploy/release.py check-config fails an env that lacks either.

const MAX_LIMIT = 100000;
const MAX_WINDOW_SEC = 86400;

import { within } from './within.js';

export const COUNTER_WAIT_MS = 3000; // slowest recorded answer on 28 Dec: 110 ms

export class RateCounter {
  constructor(state) {
    this.state = state;
    this.cur = null; // {bucket, n}; loaded from storage on first hit
  }

  async fetch(request) {
    if (request.method !== 'POST') return new Response('method_not_allowed', { status: 405 });
    let b;
    try {
      b = await request.json();
    } catch {
      return new Response('bad_request', { status: 400 });
    }
    const bucket = Number(b && b.bucket);
    const limit = Number(b && b.limit);
    const windowSec = Number(b && b.windowSec);
    if (!Number.isSafeInteger(bucket) || bucket < 0 || !Number.isInteger(limit) || limit < 0 || limit > MAX_LIMIT
      || !Number.isInteger(windowSec) || windowSec < 1 || windowSec > MAX_WINDOW_SEC) {
      return new Response('bad_request', { status: 400 });
    }
    const out = await this.hit(bucket, limit, windowSec);
    return new Response(JSON.stringify(out), { headers: { 'Content-Type': 'application/json' } });
  }

  /** Count one hit in `bucket`; a DO runs one event at a time, so read-modify-write here is atomic. */
  async hit(bucket, limit, windowSec) {
    const st = this.state && this.state.storage;
    if (this.cur === null && st) this.cur = (await st.get('c')) || null;
    if (!this.cur || this.cur.bucket !== bucket) this.cur = { bucket, n: 0 };
    this.cur.n += 1;
    if (st) {
      await st.put('c', this.cur);
      if (this.cur.n === 1 && typeof st.setAlarm === 'function') await st.setAlarm(Date.now() + windowSec * 2000);
    }
    return { n: this.cur.n, allowed: this.cur.n <= limit };
  }

  async alarm() {
    this.cur = null;
    if (this.state && this.state.storage) await this.state.storage.deleteAll();
  }
}

/** Ask the shared counter. Returns true/false, or null when the binding is absent or failed (caller falls back). */
export async function sharedHit(ns, { scope, key, bucket, limit, windowSec }) {
  if (!ns || typeof ns.idFromName !== 'function' || typeof ns.get !== 'function') return null;
  const stub = ns.get(ns.idFromName(`${scope}:${key}`));
  // Limited (within.js): a counter that never answers must not hold the page; the caller then counts per isolate.
  return within((async () => {
    const res = await stub.fetch('https://rate-counter/hit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ bucket, limit, windowSec }),
    });
    if (!res.ok) throw new Error(`rate_counter_${res.status}`);
    const j = await res.json();
    return Boolean(j && j.allowed);
  })(), COUNTER_WAIT_MS, 'rate counter');
}
