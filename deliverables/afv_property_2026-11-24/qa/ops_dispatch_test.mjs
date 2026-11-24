#!/usr/bin/env node
// Unit test for afv-ops time dispatch + once-per-period markers, on an in-memory SQLite shim of the D1 API (node:sqlite).
// usage: node qa/ops_dispatch_test.mjs   (uptime probes hit SITE_URL; Telegram is not configured, so nothing is sent)
import { DatabaseSync } from 'node:sqlite';
import { readFileSync, readdirSync } from 'node:fs';
const SITE = new URL('../site/', import.meta.url).pathname;
const db = new DatabaseSync(':memory:');
for (const f of readdirSync(SITE + 'migrations').sort()) db.exec(readFileSync(SITE + 'migrations/' + f, 'utf8'));
const stmt = (sql, args = []) => ({
  bind: (...a) => stmt(sql, a),
  run: async () => { const r = db.prepare(sql).run(...args); return { meta: { changes: Number(r.changes), last_row_id: Number(r.lastInsertRowid) } }; },
  first: async () => db.prepare(sql).get(...args) ?? null
});
const env = { DB: { prepare: (s) => stmt(s), batch: async (list) => Promise.all(list.map((x) => x.run())) }, SITE_URL: process.env.SITE_URL || 'https://afv-property-services.pages.dev', RETENTION_DAYS: '365' };
const { dispatch } = await import(SITE + 'ops/src/index.js');
let fails = 0; const ok = (n, c) => { console.log(`${c ? 'PASS' : 'FAIL'}  ${n}`); if (!c) fails++; };
const keys = async (t) => Object.keys(await dispatch(env, new Date(t))).filter((k) => k !== 'at');
ok('03:00 Sun: uptime + daily', (await keys('2026-11-29T03:00:00Z')).join() === 'uptime,daily');
ok('03:00 Sun again: daily not repeated', (await keys('2026-11-29T03:00:30Z')).join() === 'uptime');
ok('03:15: uptime only', (await keys('2026-11-29T03:15:00Z')).join() === 'uptime');
ok('10:00: uptime only', (await keys('2026-11-29T10:00:00Z')).join() === 'uptime');
ok('Mon 08:00: uptime + weekly', (await keys('2026-11-30T08:00:00Z')).join() === 'uptime,weekly');
ok('Mon 08:00 again: weekly not repeated', (await keys('2026-11-30T08:05:00Z')).join() === 'uptime');
ok('Tue 08:00: no weekly', (await keys('2026-12-01T08:00:00Z')).join() === 'uptime');
ok('next day 03:00: daily runs again', (await keys('2026-11-30T03:00:00Z')).join() === 'uptime,daily');
ok('ops_runs holds 3 markers', db.prepare('SELECT COUNT(job) AS n FROM ops_runs').get().n === 3);
process.exit(fails ? 1 : 0);
