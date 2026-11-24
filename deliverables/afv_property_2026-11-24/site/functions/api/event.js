import { json, clean, ipHash, ConfigError, configFail } from '../../lib/common.js';
// Cookieless counters. form_complete / callback_request are logged server-side by the form endpoints.
const ALLOWED = new Set(['page_view', 'form_start']);
// Write guard: page_view / form_start are aggregated per minute in event_counts, and each (minute, event) stops
// writing after EVENT_WRITES_PER_MIN increments (default 20 -> at most 28,800 writes/day each, inside the D1 free quota).
export async function onRequestPost({ request, env, waitUntil }) {
  let b; try { b = JSON.parse((await request.text()).slice(0, 1000) || '{}'); } catch { return json({ ok: false }, 400); }
  const name = clean(b.name, 40), page = clean(b.page, 120).replace(/[?#].*$/, ''), source = clean(b.source, 80).replace(/[^A-Za-z0-9._\-]/g, '');
  if (!ALLOWED.has(name) || !page.startsWith('/')) return json({ ok: false }, 422);
  try {
    // light per-connection limit, in memory per isolate: 120 events per 10 minutes
    const key = await ipHash(request, env); const now = Date.now();
    const g = globalThis.__afvRate || (globalThis.__afvRate = new Map());
    const r = g.get(key) || { n: 0, t: now }; if (now - r.t > 600000) { r.n = 0; r.t = now; } r.n++; g.set(key, r);
    if (g.size > 5000) g.clear();
    if (r.n > 120) return json({ ok: false }, 429);
    const minute = new Date().toISOString().slice(0, 16);
    const cap = Number(env.EVENT_WRITES_PER_MIN) || 20;
    const used = await env.DB.prepare('SELECT COALESCE(SUM(n), 0) AS n FROM event_counts WHERE minute = ? AND name = ?').bind(minute, name).first();
    if (used && used.n >= cap) return json({ ok: true, sampled: true }, 202);
    await env.DB.prepare(`INSERT INTO event_counts (minute, name, page, source, n) VALUES (?, ?, ?, ?, 1)
      ON CONFLICT(minute, name, page, source) DO UPDATE SET n = n + 1`).bind(minute, name, page, source).run();
    return json({ ok: true });
  } catch (e) {
    if (e instanceof ConfigError) { const c = configFail(env, e, waitUntil); return json({ ok: false }, c.status); }
    console.error('event write failed', e && e.message); // advisory: never break the page
    return json({ ok: false }, 503);
  }
}
export const onRequest = () => json({ ok: false, error: 'Method not allowed' }, 405);
