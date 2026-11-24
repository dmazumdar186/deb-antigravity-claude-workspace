// Render hero stills from the live scene: node qa/render_hero.mjs <base-url> <outdir> [p1,p2,...] [WxH]
import { chromium, GL_ARGS } from './pw.mjs';
import { mkdirSync } from 'node:fs';
const [base = 'http://127.0.0.1:8788', out = 'qa/hero', ps = '0,0.15,0.3,0.5,0.62,0.8,1', size = '1600x1000'] = process.argv.slice(2);
const [W, H] = size.split('x').map(Number);
mkdirSync(out, { recursive: true });
const b = await chromium.launch({ args: GL_ARGS });
const ctx = await b.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
for (const p of ps.split(',')) {
  const page = await ctx.newPage(); const errs = [];
  page.on('pageerror', (e) => errs.push(e.message)); page.on('console', (m) => { if (m.type() === 'error') errs.push(m.text()); });
  await page.goto(`${base}/?still=${p}`, { waitUntil: 'load' });
  try { await page.waitForFunction(() => window.__afvHeroReady === true, null, { timeout: 90000 }); } catch { console.log('timeout', p, errs.join(' | ').slice(0, 400)); await page.close(); continue; }
  await page.evaluate(() => document.querySelectorAll('.hero__copy,.hero__rail,.hero__shade,.hdr,.hero__poster').forEach((e) => { e.style.display = 'none'; }));
  await page.waitForTimeout(300);
  const info = await page.evaluate(() => window.__afvHero && window.__afvHero.info());
  await page.locator('canvas.hero__canvas').screenshot({ path: `${out}/p${p}${W < 800 ? '-m' : ''}.png` });
  console.log('p', p, JSON.stringify(info), errs.length ? 'ERR ' + errs[0].slice(0, 200) : '');
  await page.close();
}
await b.close();
