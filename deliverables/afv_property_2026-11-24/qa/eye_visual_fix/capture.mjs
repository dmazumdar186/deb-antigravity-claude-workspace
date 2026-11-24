// Before/after captures for the visual fix round (scale 1): node qa/eye_visual_fix/capture.mjs <base> <prefix> [only-regex]
// Writes qa/eye_visual_fix/<prefix>__<name>.png. Element shots crop to the fixed item; hero shots scrub the pinned scene.
import { chromium, devices, GL_ARGS, LAUNCH_OPTS } from '../pw.mjs';
import { mkdirSync } from 'node:fs';
const [base = 'http://127.0.0.1:8788', prefix = 'after', only = ''] = process.argv.slice(2);
const OUT = new URL('.', import.meta.url).pathname; mkdirSync(OUT, { recursive: true });
const V = {
  l1440: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 },
  l1024: { viewport: { width: 1024, height: 768 }, deviceScaleFactor: 1 },
  t820: { viewport: { width: 820, height: 1180 }, deviceScaleFactor: 1 },
  iphone: { ...devices['iPhone 13'], deviceScaleFactor: 1 },
  pixel: { ...devices['Pixel 7'], deviceScaleFactor: 1 }
};
// [name, viewport, path, how] how: {hero:p} | {el:selector} | {top:true} | {bottom:true} | {heroEnd:true}
const SHOTS = [
  ['hero-0.3_l1440', 'l1440', '/', { hero: 0.3 }],
  ['hero-0_l1440', 'l1440', '/', { hero: 0 }],
  ['hero-0.15_l1440', 'l1440', '/', { hero: 0.15 }],
  ['hero-0_l1024', 'l1024', '/', { hero: 0 }],
  ['hero-0_iphone', 'iphone', '/', { hero: 0 }],
  ['hero-0.3_iphone', 'iphone', '/', { hero: 0.3 }],
  ['hero-0.55_iphone', 'iphone', '/', { hero: 0.55 }],
  ['hero-exit_iphone', 'iphone', '/', { heroEnd: true }],
  ['hero-reduced_l1024', 'l1024', '/', { top: true, reduced: true }],
  ['hero-reduced-scroll_l1024', 'l1024', '/', { scrollY: 420, reduced: true }],
  ['help-grid_l1440', 'l1440', '/', { el: '#help' }],
  ['help-grid_t820', 't820', '/', { el: '#help' }],
  ['help-grid_iphone', 'iphone', '/', { el: '#help' }],
  ['cta-footer_l1440', 'l1440', '/', { el: '.final', plus: 160 }],
  ['cta-footer_iphone', 'iphone', '/about', { el: '.final', plus: 160 }],
  ['pdf-card_l1440', 'l1440', '/facing-repossession', { el: '.helpbox .dl' , pad: 24 }],
  ['hs2-area_l1440', 'l1440', '/areas/hs2-interchange', { top: true }],
  ['404_l1440', 'l1440', '/this-page-does-not-exist', { top: true }],
  ['contact_l1440', 'l1440', '/contact', { top: true, scrollY: 300 }],
  ['about-founder_l1440', 'l1440', '/about', { el: '.page-main > section:nth-of-type(3)' }],
  ['about-founder_iphone', 'iphone', '/about', { el: '.page-main > section:nth-of-type(3)' }],
  ['lp-header_pixel', 'pixel', '/sell-a-home', { top: true }],
  ['lp-header_l1440', 'l1440', '/sell-a-home', { top: true }],
  ['sell-your-home-header_pixel', 'pixel', '/sell-your-home', { top: true }],
  ['consent_l1024', 'l1024', '/sell-a-home', { el: '.check', pad: 16 }],
  ['consent_pixel', 'pixel', '/contact', { el: '.check', pad: 16 }],
  ['privacy_pixel', 'pixel', '/privacy', { top: true }],
  ['complaints_l1440', 'l1440', '/complaints', { top: true }],
  ['areas_l1024', 'l1024', '/areas', { el: '.page-main > section:nth-of-type(2)' }],
  ['blog_l1024', 'l1024', '/blog', { top: true }]
];
const re = only ? new RegExp(only) : null;
const b = await chromium.launch({ args: GL_ARGS, ...LAUNCH_OPTS });
for (const [name, vk, path, how] of SHOTS) {
  if (re && !re.test(name)) continue;
  const ctx = await b.newContext({ ...V[vk], reducedMotion: how.reduced ? 'reduce' : 'no-preference', bypassCSP: true });
  const page = await ctx.newPage(); const file = `${OUT}${prefix}__${name}.png`;
  try {
    await page.goto(base + path, { waitUntil: 'load' });
    await page.evaluate(() => document.fonts.ready);
    if ('hero' in how || how.heroEnd) {
      await page.waitForFunction(() => window.__afvHeroReady === true, null, { timeout: 120000 }).catch(() => {});
      await page.waitForTimeout(600);
      await page.evaluate((p) => { const h = document.querySelector('[data-hero]'); const top = h.getBoundingClientRect().top + scrollY; window.scrollTo(0, p === 'end' ? top + h.offsetHeight - innerHeight * 0.35 : top + p * (h.offsetHeight - innerHeight)); }, how.heroEnd ? 'end' : how.hero);
      await page.waitForTimeout(1500);
      await page.screenshot({ path: file });
    } else if (how.el) {
      // crops: reveal animations finished, fixed header and phone bar out of the way (they would float mid-crop)
      await page.addStyleTag({ content: '.reveal{opacity:1!important;transform:none!important}.hdr,.mbar{visibility:hidden!important}' });
      const loc = page.locator(how.el).first();
      await loc.scrollIntoViewIfNeeded(); await page.waitForTimeout(700);
      const bb = await loc.boundingBox(); const pad = how.pad || 0;
      const sy = await page.evaluate(() => scrollY);
      await page.screenshot({ path: file, fullPage: true, clip: { x: Math.max(0, bb.x - pad), y: Math.max(0, bb.y + sy - pad), width: Math.min(bb.width + 2 * pad, V[vk].viewport.width), height: bb.height + 2 * pad + (how.plus || 0) } });
    } else {
      if (how.scrollY) { await page.evaluate((y) => window.scrollTo(0, y), how.scrollY); }
      await page.waitForTimeout(700);
      await page.screenshot({ path: file });
    }
    console.log('ok', name);
  } catch (e) { console.log('FAIL', name, e.message.split('\n')[0]); }
  await ctx.close();
}
await b.close();
