#!/usr/bin/env node
// ONE live E2E (writes one enquiry + one callback; mark the row status='test' afterwards).
// usage: BASE_URL=https://<hash>.afvpropertyservices.pages.dev node qa/e2e_live_r2.mjs   (default: production)
// A preview deployment writes to its own database (afv-enquiries-preview); only a production run needs its row marked status=test.
import { chromium, LAUNCH_OPTS } from './pw.mjs';
import { writeFileSync } from 'node:fs';
const BASE = (process.env.BASE_URL || 'https://afvpropertyservices.pages.dev').replace(/\/$/, '');
if (!/^https?:\/\/[^/\s]+$/.test(BASE)) { console.error(`BASE_URL must be an origin like https://preview.afvpropertyservices.pages.dev (got ${BASE})`); process.exit(2); }
const b = await chromium.launch(LAUNCH_OPTS); const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, ignoreHTTPSErrors: true }); const p = await ctx.newPage();
const out = { when: new Date().toISOString(), base: BASE }; const t0 = Date.now();
let enq = null; p.on('response', async (r) => { if (r.url().endsWith('/api/enquiry')) { try { enq = await r.json(); } catch {} } });
await p.goto(`${BASE}/facing-repossession?utm_source=qa&utm_medium=e2e&utm_campaign=live-r2`, { waitUntil: 'load' });
await p.fill('#enquire-name', 'TEST — ProdCraft QA r2'); await p.fill('#enquire-email', 'debanjan+afvqa-r2@prodcraft.fyi'); await p.fill('#enquire-msg', 'Automated live QA r2 (repossession PRIORITY check). Please ignore.');
out.turnstile = await p.waitForFunction(() => { const i = document.querySelector('[name="cf-turnstile-response"]'); return i && i.value; }, null, { timeout: 45000 }).then(() => true).catch(() => false);
if (out.turnstile) {
  await p.click('form[data-step="1"] button[type=submit]');
  out.step1 = await p.waitForSelector('form[data-step="2"]:not([hidden])', { timeout: 20000 }).then(() => true).catch(() => false);
  out.step1_ms = Date.now() - t0; out.enquiry_id = enq && enq.id;
  if (out.step1) { await p.fill('#enquire-phone', '07700 900000'); await p.click('form[data-step="2"] button[type=submit]'); out.step2 = await p.waitForSelector('[data-done]:not([hidden])', { timeout: 40000 }).then(() => true).catch(() => false); }
  else out.msg = await p.$eval('form[data-step="1"] .formmsg', (x) => x.textContent);
}
await b.close(); console.log(JSON.stringify(out)); writeFileSync(new URL('./e2e_live_r2_result.json', import.meta.url), JSON.stringify(out, null, 1));
