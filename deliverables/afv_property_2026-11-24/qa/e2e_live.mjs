// One live end-to-end enquiry + callback through the real form, then evidence from D1 (run once per deploy).
// usage: node qa/e2e_live.mjs https://afv-property-services.pages.dev   -> marks the row status='test'
import { chromium } from './pw.mjs';
import { execFileSync } from 'node:child_process';
const BASE = process.argv[2] || 'https://afv-property-services.pages.dev';
const W = process.env.WRANGLER || 'wrangler';
const d1 = (sql) => JSON.parse(execFileSync(W, ['d1', 'execute', 'afv-enquiries', '--remote', '--json', '--command', sql], { cwd: new URL('../site/', import.meta.url).pathname, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }))[0].results;
const email = `qa+live${Date.now()}@prodcraft.fyi`;
const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
const errs = []; p.on('pageerror', (e) => errs.push(e.message)); p.on('console', (m) => { if (m.type() === 'error') errs.push(m.text()); }); p.on('response', (r) => { if (r.url().includes('/api/')) console.error('api', r.status(), r.url()); });
const t0 = Date.now();
await p.goto(`${BASE}/sell-a-home?utm_source=qa&utm_medium=e2e&utm_campaign=live`, { waitUntil: 'load' });
await p.fill('#enquire-name', 'TEST — ProdCraft QA'); await p.fill('#enquire-email', email); await p.fill('#enquire-msg', 'Live end-to-end QA by ProdCraft. Please ignore.');
await p.click('form[data-step="1"] button[type=submit]');
await p.waitForSelector('form[data-step="2"]:not([hidden])', { timeout: 20000 }).catch(async (e) => { console.error('step1 msg:', await p.$eval('form[data-step="1"] .formmsg', (x) => x.textContent), errs); throw e; });
const t1 = Date.now();
await p.fill('#enquire-phone', '07700 900000'); await p.selectOption('#enquire-time', { index: 3 });
await p.click('form[data-step="2"] button[type=submit]');
await p.waitForSelector('[data-done]:not([hidden])', { timeout: 40000 });
const t2 = Date.now();
await b.close();
const row = d1(`SELECT id, created_at, page, category, name, utm_source, utm_medium, utm_campaign, status, length(ip_hash) AS iph FROM enquiries WHERE email = '${email}'`)[0];
const cb = d1(`SELECT enquiry_id, phone, best_time, created_at FROM callbacks WHERE enquiry_id = ${row.id}`)[0];
await new Promise((r) => setTimeout(r, 4000));
const ev = d1(`SELECT name, ts FROM events WHERE ts >= '${new Date(t0 - 5000).toISOString()}' AND name LIKE 'alert:%' OR (name IN ('form_complete','callback_request') AND ts >= '${new Date(t0 - 5000).toISOString()}') ORDER BY ts`);
d1(`UPDATE enquiries SET status = 'test' WHERE id = ${row.id}`);
const after = d1(`SELECT status FROM enquiries WHERE id = ${row.id}`)[0];
console.log(JSON.stringify({ step1_ms: t1 - t0, step2_ms: t2 - t1, enquiry: row, callback: cb, events: ev, status_after: after.status, page_errors: errs }, null, 1));
