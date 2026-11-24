// Capture-only: node tests/afv/capture_extra.mjs. Never submits forms.
import fs from 'fs'; import { createRequire } from 'module';
const { chromium } = createRequire(import.meta.url)('/opt/node22/lib/node_modules/playwright');
const plan = JSON.parse(fs.readFileSync(new URL('./human_eye_plan.json', import.meta.url)));
fs.mkdirSync(plan.out, { recursive: true });
const br = await chromium.launch({ executablePath: process.env.PW_CHROMIUM || '/opt/pw-browsers/chromium' });
const log = []; const f0 = (pg, vp, reduced, st) => `${plan.out}/${vp.name + (reduced ? '-reduced' : '')}__${pg.slug}__${st.replace(/ /g, '-')}` + (st === 'default' || st.startsWith('form') ? '__full.png' : '-top.png');
const settle = async p => { await p.evaluate(async () => { const h = document.documentElement.scrollHeight; for (let y = 0; y < h; y += 400) { scrollTo(0, y); await new Promise(r => setTimeout(r, 80)); } scrollTo(0, 0); document.querySelectorAll('img[loading=lazy]').forEach(i => i.loading = 'eager'); await document.fonts.ready; await Promise.all([...document.images].map(i => i.complete ? 0 : new Promise(r => { i.onload = i.onerror = r; }))); }); await p.waitForTimeout(300); };
for (const vp of plan.viewports.filter(v => !process.env.VP || v.name === process.env.VP)) for (const reduced of [false, true]) {
  const pages = plan.pages.filter(pg => !reduced || pg.reduced);
  const ctx = await br.newContext({ viewport: { width: vp.w, height: vp.h }, deviceScaleFactor: 1, isMobile: !!vp.mobile, hasTouch: !!vp.mobile, userAgent: vp.ua, reducedMotion: reduced ? 'reduce' : 'no-preference' });
  for (const pg of pages) {
    if (pg.states.every(st => fs.existsSync(f0(pg, vp, reduced, st)))) continue; const p = await ctx.newPage(); const vn = vp.name + (reduced ? '-reduced' : '');
    const f = (st, full) => `${plan.out}/${vn}__${pg.slug}__${st.replace(/ /g, '-')}${full ? '__full' : ''}.png`;
    try {
      const r = await p.goto(plan.base + pg.path, { waitUntil: 'load', timeout: 60000 });
      log.push(`${vn} ${pg.path} HTTP ${r.status()}`);
      await p.waitForLoadState('networkidle', { timeout: 8000 }).catch(() => {});
      await p.evaluate(() => document.querySelector('[data-cookie-accept]')?.click());
      await settle(p);
      for (const st of pg.states) {
        if (st === 'default') { await p.screenshot({ path: f(st).replace('.png', '-top.png') }); await p.screenshot({ path: f(st, true), fullPage: true }); }
        else if (st.startsWith('hero scroll')) {
          const fr = parseFloat(st.split(' ')[2]); const hh = await p.evaluate(() => { const h = document.querySelector('.hero,[class*=hero],header+section,main section'); return h ? h.offsetHeight : innerHeight; });
          await p.evaluate(y => scrollTo(0, y), Math.round(fr * hh)); await p.waitForTimeout(500); await p.screenshot({ path: f(st).replace('.png', '-top.png') });
        } else if (st === 'form step 1 filled') {
          const form = p.locator('form').first(); if (!await form.count()) { log.push(`${vn} ${pg.path} no form`); continue; }
          await form.scrollIntoViewIfNeeded();
          for (const [sel, v] of [['input[name*=name i],input[id*=name i]', 'Jane Example'], ['input[type=email]', 'jane@example.com'], ['textarea', 'Hello, I would like some information about your service.']]) { const e = form.locator(sel).first(); if (await e.count() && await e.isVisible()) await e.fill(v); }
          await p.waitForTimeout(300); await p.screenshot({ path: f(st).replace('.png', '-top.png') }); await p.screenshot({ path: f(st, true), fullPage: true });
        } else if (st === 'category selector open') {
          const s = p.locator('select, [role=combobox], [aria-haspopup], summary, button:has-text("categor")').first();
          if (await s.count()) { await s.scrollIntoViewIfNeeded(); await s.click().catch(() => {}); await p.waitForTimeout(400); }
          await p.screenshot({ path: f(st).replace('.png', '-top.png') });
        }
      }
    } catch (e) { log.push(`${vn} ${pg.path} FAIL ${e.message.split('\n')[0]}`); }
    await p.close();
  }
  await ctx.close();
}
await br.close(); fs.writeFileSync(plan.out + '/capture_log_' + (process.env.VP || 'all') + '.txt', log.join('\n')); console.log(log.filter(l => /FAIL|HTTP [45]|no form/.test(l)).join('\n'));
