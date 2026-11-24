// Capture the scroll-scrubbed photoreal hero with copy visible: node qa/hero_frames.mjs <base> <outdir>
// desktop 1440x900 and iPhone 13 at scale 1, hero progress 0 / 0.25 / 0.5 / 0.75 / 1.0. Fails on page errors,
// on more than one visible statement, or on a canvas that never shows a frame.
import { chromium, devices, LAUNCH_OPTS } from './pw.mjs';
import { mkdirSync } from 'node:fs';
const [base = 'http://127.0.0.1:8788', out = 'qa/screens/hero_photo'] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const PS = [0, 0.25, 0.5, 0.75, 1];
const b = await chromium.launch(LAUNCH_OPTS);
const views = [['desktop', { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 }], ['iphone13', { ...devices['iPhone 13'], deviceScaleFactor: 1 }]];
let fails = 0;
for (const [name, opt] of views) {
  const ctx = await b.newContext(opt); const page = await ctx.newPage(); const errs = [];
  page.on('pageerror', (e) => errs.push(e.message)); page.on('console', (m) => { if (m.type() === 'error' && !/cloudflareinsights|ERR_FAILED/.test(m.text())) errs.push(m.text()); });
  await page.goto(`${base}/?track=0`, { waitUntil: 'load' });
  const live = await page.waitForFunction(() => document.querySelector('[data-hero]').classList.contains('is-live'), null, { timeout: 30000 }).then(() => true).catch(() => false);
  await page.waitForFunction(() => window.__afvHero && window.__afvHero.info().loaded === window.__afvHero.info().frames, null, { timeout: 60000 }).catch(() => {});
  for (const p of PS) {
    await page.evaluate((p) => { const h = document.querySelector('[data-hero]'); const top = h.getBoundingClientRect().top + scrollY; window.scrollTo(0, top + p * (h.offsetHeight - innerHeight)); }, p);
    await page.waitForTimeout(900);
    const info = await page.evaluate(() => ({ ...(window.__afvHero && window.__afvHero.info()), beatsVisible: [...document.querySelectorAll('[data-beat]')].filter((e) => getComputedStyle(e).visibility === 'visible' && +getComputedStyle(e).opacity > 0.01).length }));
    await page.screenshot({ path: `${out}/${name}_p${p}.png` });
    const ok = live && info.beatsVisible === 1 && info.drawn >= 0;
    if (!ok) fails++;
    console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} p=${p} ${JSON.stringify(info)}`);
  }
  if (errs.length) { fails++; console.log(`FAIL ${name} errors: ${errs.slice(0, 3).join(' | ')}`); }
  await ctx.close();
}
await b.close();
console.log(fails ? `FAIL ${fails}` : 'PASS hero frames');
process.exit(fails ? 1 : 0);
