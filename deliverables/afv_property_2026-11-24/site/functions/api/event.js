import { json, clean, ipHash, logEvent } from '../../lib/common.js';
const ALLOWED = new Set(['page_view']); // form_complete and callback_request are logged server-side
export async function onRequestPost({ request, env }) {
  let b; try { b = JSON.parse((await request.text()).slice(0, 1000) || '{}'); } catch { return json({ ok: false }, 400); }
  const name = clean(b.name, 40), page = clean(b.page, 120).replace(/[?#].*$/, '');
  if (!ALLOWED.has(name) || !page.startsWith('/')) return json({ ok: false }, 422);
  // light rate limit: at most 120 page views per connection per 10 minutes, counted in memory per isolate
  const key = await ipHash(request, env); const now = Date.now();
  const g = globalThis.__afvRate || (globalThis.__afvRate = new Map());
  const r = g.get(key) || { n: 0, t: now }; if (now - r.t > 600000) { r.n = 0; r.t = now; } r.n++; g.set(key, r);
  if (g.size > 5000) g.clear();
  if (r.n > 120) return json({ ok: false }, 429);
  await logEvent(env, name, page);
  return json({ ok: true });
}
export const onRequest = () => json({ ok: false, error: 'Method not allowed' }, 405);
