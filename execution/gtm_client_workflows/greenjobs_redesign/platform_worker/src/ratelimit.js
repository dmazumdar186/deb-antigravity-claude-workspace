// Rate limiting. Fallback chain:
//   1. Workers Rate Limiting binding (env.APPLY_LIMITER.limit({key})) when bound, as a burst guard
//      (the binding's period is 10 or 60 s, so it cannot express a 10-minute window by itself);
//   2. the fixed window (RATE_*_PER_10MIN / RATE_ADMIN_PER_MIN) in the shared RATE_COUNTER Durable Object
//      (src/rate_counter.js): exact across every isolate and colo. Bound in staging, staging-uk and production
//      (QA 2026-11-22 Q-RL); deploy/release.py check-config refuses an env without it;
//   3. else KV binding RATE when bound (eventually consistent: approximate);
//   4. else an in-isolate Map (best effort, per instance: tests and local dev only).
// A shared-counter outage degrades to 4 (logged once per isolate), never to a blocked application.
// Keys never carry raw PII: callers pass hashed emails / IPs.

import { COUNTER_WAIT_MS, sharedHit } from './rate_counter.js';
import { TimeLimit, within } from './within.js';

export function createRateLimiter() {
  const mem = new Map();
  let warned = false;
  return async function allow(env, { scope, key, limit, windowSec, nowMs, binding }) {
    let localLimit = limit;
    if (binding && typeof binding.limit === 'function') {
      try {
        const r = await within(binding.limit({ key: `${scope}:${key}` }), COUNTER_WAIT_MS, 'rate limiter');
        if (r && r.success === false) return false;
      } catch {
        // A limiter outage must not block applications; the window below still applies.
      }
    }
    const bucket = Math.floor(nowMs / (windowSec * 1000));
    if (env.RATE_COUNTER) {
      try {
        const ok = await sharedHit(env.RATE_COUNTER, { scope, key, bucket, limit, windowSec });
        if (ok !== null) return ok;
      } catch (e) {
        // A counter can be slow because this very key floods it: that must not buy a full extra allowance per isolate.
        if (e instanceof TimeLimit) localLimit = Math.ceil(limit / 4);
        if (!warned) console.error('ratelimit: shared counter unavailable, per-isolate fallback', e && e.message ? e.message : 'error');
        warned = true;
      }
    }
    const k = `rate:${scope}:${key}:${bucket}`;
    if (env.RATE && typeof env.RATE.get === 'function') {
      const n = Number((await env.RATE.get(k)) || 0) + 1;
      await env.RATE.put(k, String(n), { expirationTtl: Math.max(60, windowSec * 2) });
      return n <= localLimit;
    }
    const n = (mem.get(k) || 0) + 1;
    mem.set(k, n);
    if (mem.size > 5000) mem.clear();
    return n <= localLimit;
  };
}
