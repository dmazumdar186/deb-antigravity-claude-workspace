// Capture scroll-scrubbed hero frames with copy visible: node qa/hero_frames.mjs <base> <outdir>
import { chromium, devices, GL_ARGS } from './pw.mjs';
import { mkdirSync } from 'node:fs';
const [base = 'http://127.0.0.1:8788', out = 'qa/screens/hero_r2'] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const PS = [0, 0.15, 0.3, 0.55, 0.75, 0.95];
const b = await chromium.launch({ args: GL_ARGS });
const views = [['desktop', { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 }], ['iphone13', { ...devices['iPhone 13'], deviceScaleFactor: 1 }]];
let totalErr = 0, bandFails = 0;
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
    const buf = await page.screenshot({ path: `${out}/${name}_p${p}.png` });
    // band check: under the nav, no flat grey strip (R~G~B, flat across x and down 8px, not navy/ivory) wider than 30% of the frame
    const band = await page.evaluate(async ({ b64, y0 }) => {
      const img = new Image(); img.src = 'data:image/png;base64,' + b64; await img.decode();
      const c = document.createElement('canvas'); c.width = img.width; c.height = img.height; const g = c.getContext('2d'); g.drawImage(img, 0, 0);
      let worst = 0;
      for (let y = y0; y < 122; y += 2) { const d = g.getImageData(0, y, c.width, 1).data, e = g.getImageData(0, y + 8, c.width, 1).data; let run = 0, best = 0;
        for (let x = 0; x < c.width - 4; x++) { const i = x * 4, r = d[i], gg = d[i + 1], bb = d[i + 2]; const flat = Math.abs(r - gg) < 6 && Math.abs(gg - bb) < 8 && r > 140 && r < 236 && Math.abs(r - d[i + 16]) < 3 && Math.abs(r - e[i]) < 3; run = flat ? run + 1 : 0; if (run > best) best = run; }
        worst = Math.max(worst, best / c.width); }
      return worst;
    }, { b64: buf.toString('base64'), y0: name === 'desktop' ? 72 : 64 });
    if (band > 0.3) { bandFails++; console.log('BAND_FAIL', name, p, band.toFixed(3)); }
    console.log(name, p, 'band', band.toFixed(3), JSON.stringify(info));
  }
  console.log(name, 'console errors:', errs.length, errs.slice(0, 3).join(' | ').slice(0, 500)); totalErr += errs.length;
  await ctx.close();
}
for (const [name, opt] of views) { const ctx = await b.newContext({ ...opt, reducedMotion: 'reduce' }); const page = await ctx.newPage(); await page.goto(`${base}/`, { waitUntil: 'load' }); await page.waitForTimeout(800); await page.screenshot({ path: `${out}/${name}_reduced.png` }); console.log(name, 'reduced poster', await page.evaluate(() => document.querySelector('.hero__poster').currentSrc)); await ctx.close(); }
await b.close();
console.log('TOTAL_ERRORS', totalErr, 'BAND_FAILS', bandFails);
if (totalErr || bandFails) process.exitCode = 1;
