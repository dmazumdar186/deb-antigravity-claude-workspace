import { json } from '../../lib/common.js';
// Liveness for the afv-ops monitor: pings D1, returns no data.
export async function onRequestGet({ env }) {
  try {
    const r = await env.DB.prepare('SELECT 1 AS ok').first();
    return json({ ok: r && r.ok === 1, db: 'ok' });
  } catch (e) {
    console.error('health: db error', e && e.message);
    return json({ ok: false, db: 'error' }, 503);
  }
}
export const onRequest = () => json({ ok: false, error: 'Method not allowed' }, 405);
