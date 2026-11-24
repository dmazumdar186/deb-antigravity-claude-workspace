// Capture scroll-scrubbed hero frames with copy visible: node qa/hero_frames.mjs <base> <outdir>
import { chromium, devices, GL_ARGS } from './pw.mjs';
import { mkdirSync } from 'node:fs';
const [base = 'http://127.0.0.1:8788', out = 'qa/screens/hero_r2'] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const PS = [0, 0.15, 0.3, 0.55, 0.75, 0.95];
const b = await chromium.launch({ args: GL_ARGS });
const views = [['desktop', { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 }], ['iphone13', { ...devices['iPhone 13'], deviceScaleFactor: 1 }]];
let totalErr = 0;
for (const [name, opt] of views) {
  const ctx = await b.newContext(opt); const page = await ctx.newPage(); const errs = [];
  page.on('pageerror', (e) => errs.push(e.message)); page.on('console', (m) => { if (m.type() === 'error' && !/cloudflareinsights|ERR_FAILED/.test(m.text())) errs.push(m.text()); });
  await page.goto(`${base}/?still=0`, { waitUntil: 'load' });
  await page.waitForTimeout(250);
  await page.screenshot({ path: `${out}/${name}_load.png` });
  await page.waitForFunction(() => window.__afvHeroReady === true, null, { timeout: 120000 });
  await page.waitForTimeout(900);
  for (const p of PS) {
    await page.evaluate((p) => { const h = document.querySelector('[data-hero]'); const top = h.getBoundingClientRect().top + scrollY; window.scrollTo(0, top + p * (h.offsetHeight - innerHeight)); }, p);
    await page.waitForTimeout(1400);
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
    const info = await page.evaluate(() => { const on = [...document.querySelectorAll('[data-beat]')].filter((e) => getComputedStyle(e).visibility === 'visible' && +getComputedStyle(e).opacity > 0.01).length; return { ...(window.__afvHero && window.__afvHero.info()), beatsVisible: on }; });
    await page.screenshot({ path: `${out}/${name}_p${p}.png` });
    console.log(name, p, JSON.stringify(info));
  }
  console.log(name, 'console errors:', errs.length, errs.slice(0, 3).join(' | ').slice(0, 500)); totalErr += errs.length;
  await ctx.close();
}
for (const [name, opt] of views) { const ctx = await b.newContext({ ...opt, reducedMotion: 'reduce' }); const page = await ctx.newPage(); await page.goto(`${base}/`, { waitUntil: 'load' }); await page.waitForTimeout(800); await page.screenshot({ path: `${out}/${name}_reduced.png` }); console.log(name, 'reduced poster', await page.evaluate(() => document.querySelector('.hero__poster').currentSrc)); await ctx.close(); }
await b.close();
console.log('TOTAL_ERRORS', totalErr);
