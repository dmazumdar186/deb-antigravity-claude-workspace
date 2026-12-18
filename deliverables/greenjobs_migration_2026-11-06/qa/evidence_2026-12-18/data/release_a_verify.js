// Release A rendered verification (A1-A6) against GreenJobs staging. Read-only, anonymous.
// Usage: node release_a_verify.js [baseIE] [baseUK] > out.json
const { chromium } = require('playwright');
const fs = require('fs');
const AXE = fs.readFileSync(__dirname + '/axe/node_modules/axe-core/axe.min.js', 'utf8');
const BASE = { ie: process.argv[2] || 'https://greenjobs-gj-stg-ie.pages.dev/ie/', uk: process.argv[3] || 'https://greenjobs-gj-stg-uk.pages.dev/uk/' };
const A3 = 'B Corp Certification is a globally recognised benchmark';
const A3END = 'accountability and transparency.';
const A4 = 'The specialist recruitment network dedicated to the environmental, sustainability and renewable energy sectors since 2008.';
const BOARDS = ['conservationjobs', 'ecologyjobs', 'environmentaljobs', 'renewableenergyjobs', 'solarjobs', 'wastejobs', 'waterjobs', 'windjobs'];
const FWD = { conservationjobs: 'Ecology%2C%20nature%20recovery%20%26%20biodiversity', ecologyjobs: 'Ecology%2C%20nature%20recovery%20%26%20biodiversity', environmentaljobs: 'Environmental%20science%20%26%20consulting', renewableenergyjobs: 'Renewable%20energy%20%26%20storage', solarjobs: 'Solar%20energy', wastejobs: 'Waste%20%26%20circular%20economy', waterjobs: 'Water%20%26%20flood', windjobs: 'Wind%20energy' };

// Runs in page: typography + layout measurement of the visible surface (optionally scoped).
function measure(scopeSel) {
  const scope = scopeSel ? document.querySelector(scopeSel) : document.body;
  if (!scope) return { missing: scopeSel };
  const vis = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity !== 0; };
  const rem = el => +(parseFloat(getComputedStyle(el).fontSize) / 16).toFixed(3);
  const tag = el => el.tagName.toLowerCase() + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : '');
  const groups = {
    nav: '.hdr .nav a, .menu .nav a, nav a',
    button: 'button, .btn, [role=button], input[type=submit]',
    h1: 'h1', h2: 'h2', h3: 'h3',
    label: 'label:not(.vh)',
    option: '[role=option]',
    input: 'input:not([type=hidden]), select, textarea'
  };
  const out = { groups: {}, small: {}, clipped: [], overflowX: document.documentElement.scrollWidth - window.innerWidth };
  for (const [g, sel] of Object.entries(groups)) {
    const m = {};
    scope.querySelectorAll(sel).forEach(el => { if (!vis(el)) return; const k = rem(el); (m[k] = m[k] || { n: 0, eg: [] }).n++; if (m[k].eg.length < 2) m[k].eg.push(tag(el) + ' "' + (el.textContent || el.value || '').trim().slice(0, 30) + '"'); });
    out.groups[g] = m;
  }
  const walker = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  while (walker.nextNode()) {
    const t = walker.currentNode; if (!t.textContent.trim()) continue;
    const el = t.parentElement; if (!el || seen.has(el) || !vis(el)) continue; seen.add(el);
    const k = rem(el);
    if (k < 1) { (out.small[k] = out.small[k] || { n: 0, eg: [] }).n++; if (out.small[k].eg.length < 3) out.small[k].eg.push(tag(el) + ' "' + t.textContent.trim().slice(0, 25) + '"'); }
    const s = getComputedStyle(el);
    if ((s.overflow + s.overflowX + s.textOverflow).match(/hidden|clip|ellipsis/) && el.scrollWidth > el.clientWidth + 1 && out.clipped.length < 8) out.clipped.push(tag(el) + ' "' + el.textContent.trim().slice(0, 30) + '" ' + el.scrollWidth + '>' + el.clientWidth);
    const r = el.getBoundingClientRect();
    if (r.right > window.innerWidth + 1 && s.position !== 'fixed' && out.clipped.length < 8 && !el.closest('[aria-hidden=true],.menu,dialog:not([open])')) out.clipped.push('offscreen ' + tag(el) + ' right=' + Math.round(r.right));
  }
  return out;
}

async function axe(page, include) {
  await page.addScriptTag({ content: AXE });
  return page.evaluate(async inc => {
    const r = await axe.run(inc ? { include: [inc] } : document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa'] }, resultTypes: ['violations'] });
    return r.violations.map(v => ({ id: v.id, impact: v.impact, n: v.nodes.length, eg: v.nodes.slice(0, 3).map(n => n.target.join(' ') + (n.any[0] && n.any[0].data && n.any[0].data.contrastRatio ? ' cr=' + n.any[0].data.contrastRatio + ' fg=' + n.any[0].data.fgColor + ' bg=' + n.any[0].data.bgColor + ' fs=' + n.any[0].data.fontSize : '')) }));
  }, include || null);
}

async function keyboard(page, n) {
  await page.evaluate(() => { document.activeElement && document.activeElement.blur(); window.scrollTo(0, 0); });
  const seq = [];
  for (let i = 0; i < n; i++) {
    await page.keyboard.press('Tab');
    seq.push(await page.evaluate(() => {
      const el = document.activeElement; if (!el || el === document.body) return null;
      const s = getComputedStyle(el), r = el.getBoundingClientRect();
      const ring = (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || (s.boxShadow && s.boxShadow !== 'none');
      return { el: el.tagName.toLowerCase() + ' "' + (el.getAttribute('aria-label') || el.textContent || '').trim().slice(0, 25) + '"', ring, fv: el.matches(':focus-visible'), inView: r.width > 0 && r.bottom > 0 && r.top < window.innerHeight };
    }));
  }
  return { tabs: n, noRing: seq.filter(x => x && !x.ring).map(x => x.el), hidden: seq.filter(x => x && !x.inView).map(x => x.el), seq: seq.map(x => x && x.el) };
}

async function setTheme(page, theme) {
  await page.evaluate(t => document.documentElement.setAttribute('data-theme', t), theme);
  return page.evaluate(() => document.documentElement.getAttribute('data-theme'));
}

async function brand(page) {
  return page.evaluate(([a3, a3e, a4]) => {
    const txt = document.body.innerText;
    const li = [...document.querySelectorAll('a[href*="linkedin.com"]')].map(a => a.href);
    const bc = [...document.querySelectorAll('a[href*="bcorporation"]')].map(a => { const img = a.querySelector('img,svg'); const r = (img || a).getBoundingClientRect(); const f = a.closest('footer,.ftr'); const fr = f && f.getBoundingClientRect(); return { href: a.href, title: a.getAttribute('title') || (img && img.getAttribute('title')), alt: img && img.getAttribute('alt'), w: Math.round(r.width), h: Math.round(r.height), x: Math.round(r.left), y: Math.round(r.top + window.scrollY), inFooter: !!f, footerRight: fr ? Math.round(fr.right - r.right) : null, footerTopOffset: fr ? Math.round(r.top - fr.top) : null, target: a.target, rel: a.rel }; });
    const a3n = txt.split(a3).length - 1, a3full = new RegExp(a3.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '[^]*?' + a3e.replace(/\./g, '\\.')).test(txt);
    return { linkedin: [...new Set(li)], bcorp: bc, a3Count: a3n, a3Full: a3full, a4Count: txt.split(a4).length - 1 };
  }, [A3, A3END, A4]);
}

(async () => {
  const browser = await chromium.launch();
  const R = { when: new Date().toISOString(), base: BASE, runs: [], a5: {} };
  for (const ed of ['ie', 'uk']) for (const vw of [1440, 390]) for (const theme of ['light', 'dark']) {
    const ctx = await browser.newContext({ viewport: { width: vw, height: vw > 500 ? 900 : 844 }, deviceScaleFactor: 1, bypassCSP: true, colorScheme: theme, isMobile: vw < 500, hasTouch: vw < 500 });
    const page = await ctx.newPage();
    const errs = []; page.on('pageerror', e => errs.push(String(e).slice(0, 120)));
    const run = { ed, vw, theme, pages: {} };
    // home + typeahead
    let resp = await page.goto(BASE[ed] + 'index.html', { waitUntil: 'networkidle' });
    run.sha = await page.evaluate(() => (document.querySelector('[data-sha]') || {}).getAttribute ? document.querySelector('[data-sha]').getAttribute('data-sha') : null);
    run.themeAttr = await setTheme(page, theme);
    run.pages.home = { status: resp.status(), brand: await brand(page), m: await page.evaluate(measure), axe: await axe(page), kb: await keyboard(page, 14) };
    const q = page.locator('input[name="q"]').first();
    if (await q.count()) {
      await q.scrollIntoViewIfNeeded(); await q.click(); await q.fill(''); await q.type('eco', { delay: 40 }); await page.waitForTimeout(400);
      const ta = await page.evaluate(() => { const o = [...document.querySelectorAll('[data-ta] [role=option]')].filter(e => e.getBoundingClientRect().height > 0); return { n: o.length, rows: o.slice(0, 7).map(e => { const s = getComputedStyle(e), b = e.querySelector('b'), sm = e.querySelector('small'), k = e.querySelector('.ta__k'); const px = x => x ? +(parseFloat(getComputedStyle(x).fontSize) / 16).toFixed(3) : null; return { opt: px(e), text: px(b), sub: px(sm), kind: px(k), h: Math.round(e.getBoundingClientRect().height), clip: e.scrollWidth > e.clientWidth + 1 }; }) }; });
      await page.keyboard.press('ArrowDown');
      ta.kbActive = await page.evaluate(() => document.activeElement.getAttribute('aria-activedescendant') || (document.activeElement.getAttribute('role') === 'option' ? document.activeElement.id : null));
      ta.axe = await axe(page, '[data-ta]');
      run.pages.home.typeahead = ta;
      await page.keyboard.press('Escape');
    }
    // jobs + Quick match (#fit) + palette
    resp = await page.goto(BASE[ed] + 'jobs/index.html', { waitUntil: 'networkidle' });
    await setTheme(page, theme);
    run.pages.jobs = { status: resp.status(), m: await page.evaluate(measure), axe: await axe(page), kb: await keyboard(page, 14) };
    run.pages.jobs.fit = await page.evaluate(measure, '#fit');
    run.pages.jobs.fitAxe = await axe(page, '#fit');
    const po = page.locator('[data-palette-open]').first();
    if (await po.count() && await po.isVisible()) {
      await po.click(); await page.keyboard.type('wind', { delay: 30 }); await page.waitForTimeout(300);
      run.pages.jobs.palette = { m: await page.evaluate(measure, 'dialog.pal'), axe: await axe(page, 'dialog.pal') };
      await page.keyboard.press('Escape');
    } else run.pages.jobs.palette = 'opener not visible';
    const jobHref = await page.evaluate(() => { const a = [...document.querySelectorAll('a[href]')].find(a => /\/jobs?\/[^/?#]+\/?(index\.html)?$/.test(a.getAttribute('href')) && !/jobs\/index\.html$/.test(a.getAttribute('href'))); return a && a.href; });
    if (jobHref) {
      resp = await page.goto(jobHref, { waitUntil: 'networkidle' });
      await setTheme(page, theme);
      run.pages.job = { url: jobHref.replace(/^https:\/\/[^/]+/, ''), status: resp.status(), m: await page.evaluate(measure), axe: await axe(page), kb: await keyboard(page, 14) };
    } else run.pages.job = 'no job link found';
    run.pageErrors = errs;
    R.runs.push(run);
    await ctx.close();
  }
  // A5: UK board selection vs production-style forward; IE control.
  for (const vw of [1440, 390]) {
    for (const ed of ['uk', 'ie']) {
      const res = {};
      for (const b of BOARDS) {
        for (const mode of ['board', 'sector']) {
          const ctx = await browser.newContext({ viewport: { width: vw, height: 900 }, deviceScaleFactor: 1 });
          const page = await ctx.newPage();
          const url = BASE[ed] + 'jobs/index.html?' + (mode === 'board' ? 'board=' + b : 'sector=' + FWD[b]);
          const r = await page.goto(url, { waitUntil: 'networkidle' });
          const lg = await page.evaluate(() => { const img = document.querySelector('.hdr .logo img'); if (!img) return null; const rc = img.getBoundingClientRect(); return { src: (img.currentSrc || img.src).replace(/^.*\/assets\//, 'assets/'), board: img.getAttribute('data-board'), alt: img.alt, w: Math.round(rc.width), h: Math.round(rc.height), ok: img.complete && img.naturalWidth > 0 }; });
          let persists = null;
          if (mode === 'board') { await page.goto(BASE[ed] + 'index.html', { waitUntil: 'networkidle' }); persists = await page.evaluate(() => { const i = document.querySelector('.hdr .logo img'); return i && i.getAttribute('data-board'); }); }
          res[b + ':' + mode] = { status: r.status(), ...lg, persists };
          await ctx.close();
        }
      }
      R.a5[ed + '@' + vw] = res;
    }
  }
  await browser.close();
  process.stdout.write(JSON.stringify(R));
})().catch(e => { console.error(e); process.exit(1); });
