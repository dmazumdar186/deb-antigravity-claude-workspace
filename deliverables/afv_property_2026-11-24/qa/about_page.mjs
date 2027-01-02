// About page behaviour: ten sections, live links, map <-> list highlight, no sideways scroll; and a fixture build proving the parts that are
// hidden until AFV supplies them (testimonial carousel, founder portrait) work, and that the build refuses unsafe content.
// usage (from site/, after npm run build): node ../qa/about_page.mjs [--shots <dir>]
import { cpSync, mkdtempSync, readFileSync, writeFileSync, rmSync, existsSync, mkdirSync, symlinkSync, statSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join, dirname, extname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
const SITE = join(dirname(fileURLToPath(import.meta.url)), '..', 'site');
let chromium; try { ({ chromium } = createRequire(join(SITE, 'x.js'))('playwright')); await (await chromium.launch()).close(); } catch { ({ chromium } = createRequire('/opt/node22/lib/node_modules/x.js')('playwright')); }
const shots = process.argv.includes('--shots') ? process.argv[process.argv.indexOf('--shots') + 1] : null; if (shots) mkdirSync(shots, { recursive: true });
let fail = 0; const check = (n, ok, d = '') => { if (!ok) fail++; console.log(`${ok ? 'PASS' : 'FAIL'} ${n}${ok ? '' : ' ' + d}`); };
const TYPES = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.webp': 'image/webp', '.woff2': 'font/woff2', '.svg': 'image/svg+xml' };
const serve = (root) => new Promise((ok) => { const s = createServer((q, r) => { const u = q.url.split('?')[0]; const f = [u, u + '.html', join(u, 'index.html')].map((x) => join(root, x)).find((x) => existsSync(x) && statSync(x).isFile()); if (!f) { r.writeHead(404); return r.end(); } r.writeHead(200, { 'content-type': TYPES[extname(f)] || 'application/octet-stream' }); r.end(readFileSync(f)); }).listen(0, () => ok([s, `http://127.0.0.1:${s.address().port}`])); });

// fixture copy: real site plus three made-up testimonials and a stand-in portrait (never published)
const tmp = mkdtempSync(join(tmpdir(), 'afv-about-'));
cpSync(SITE, tmp, { recursive: true, filter: (p) => !/\/(node_modules|public|\.wrangler)(\/|$)/.test(p.slice(SITE.length)) });
if (existsSync(join(SITE, 'node_modules'))) symlinkSync(join(SITE, 'node_modules'), join(tmp, 'node_modules'));
const J = (f) => JSON.parse(readFileSync(join(tmp, 'content', f), 'utf8')), W = (f, d) => writeFileSync(join(tmp, 'content', f), JSON.stringify(d));
const build = () => spawnSync('node', ['build/build.mjs'], { cwd: tmp, encoding: 'utf8' });
const base = J('about.json'), T = (i, x = {}) => ({ quote: `Fixture quote ${i}. `.repeat(8 * i), name: `Fixture ${i}`, relationship: 'Former colleague', type: 'personal', consent_date: '2026-12-29', source: 'fixture', ...x });
const refuses = (name, mut, re) => { const a = structuredClone(base); const t = mut(a); W('about.json', a); W('testimonials.json', { items: t || [] }); const r = build(); check(`build refuses ${name}`, r.status !== 0 && re.test(r.stderr), `${r.status} ${r.stderr.slice(0, 200)}`); };
refuses('a card link to a page that does not exist', (a) => { a.audiences.items[0].href = '/nope'; }, /does not exist/);
refuses('a link to a missing section', (a) => { a.markets.items[1].href = '/areas#nope'; }, /no such section/);
refuses('an enquiry category the form does not offer', (a) => { a.audiences.items[4].href = '/contact?category=nope'; }, /unknown enquiry category/);
refuses('a market that is not an English county', (a) => { a.markets.items[0].county = 'Narnia'; }, /not a county/);
refuses('a missing photo', (a) => { a.story.img = 'nope'; }, /not in assets/);
refuses('a testimonial with no consent date', () => [T(1, { consent_date: '' })], /no consent_date/);
const fx = structuredClone(base); fx.founder.photo = 'gen/about.webp'; fx.markets.items.push({ county: 'Norfolk' }); fx.audiences.items[1].href = '';
W('about.json', fx); W('testimonials.json', { items: [T(1, { photo: 'gen/about.webp' }), T(2), T(3)] });
const fr = build(); check('fixture build passes (testimonials, portrait, a new market, a card with no page yet)', fr.status === 0, fr.stderr.slice(0, 300));

const b = await chromium.launch(); const [s1, real] = await serve(join(SITE, 'public')), [s2, fix] = await serve(join(tmp, 'public'));
const open = async (base, vp, touch) => { const c = await b.newContext({ viewport: vp, hasTouch: !!touch, isMobile: !!touch }); const p = await c.newPage(); p.errs = []; p.on('pageerror', (e) => p.errs.push(e.message)); await p.route((u) => !u.href.startsWith(base), (r) => r.abort()); await p.goto(base + '/about?track=0', { waitUntil: 'load' }); await p.evaluate(async () => { for (let y = 0; y < document.body.scrollHeight; y += 400) { scrollTo(0, y); await new Promise((r) => setTimeout(r, 40)); } scrollTo(0, 0); }); await p.waitForTimeout(500); return p; };
for (const [tag, base] of [['real', real], ['fixture', fix]]) for (const [w, h] of [[1440, 900], [1024, 768], [820, 1180], [390, 844], [320, 640]]) {
  const p = await open(base, { width: w, height: h }, w < 900);
  const m = await p.evaluate(() => ({ over: document.documentElement.scrollWidth - innerWidth, secs: document.querySelectorAll('main > section').length, h1: document.querySelectorAll('h1').length, bad: [...document.images].filter((i) => i.complete && !i.naturalWidth).length }));
  check(`${tag} ${w}: no sideways scroll, one h1, ${tag === 'real' ? 9 : 10} sections, no broken photo, no script error`, m.over <= 0 && m.h1 === 1 && m.secs === (tag === 'real' ? 9 : 10) && !m.bad && !p.errs.length, JSON.stringify({ ...m, e: p.errs }));
  if (shots) { const H = await p.evaluate(() => document.body.scrollHeight); let i = 0; await p.addStyleTag({ content: '.hdr,[data-mbar],.mbar{position:static!important;visibility:hidden!important}' }); if (tag === 'real' || w === 1440 || w === 390) for (let y = 0; y < H; y += h * (w < 500 ? 2 : 1.4)) { const hh = Math.min(h * (w < 500 ? 2 : 1.4), H - y); await p.screenshot({ path: join(shots, `${tag}-${w}-${String(i++).padStart(2, '0')}.png`), fullPage: true, clip: { x: 0, y, width: w, height: hh } }); } }
  if (tag === 'real' && w > 800) { const c = await p.evaluate(() => { const L = (q) => [...document.querySelectorAll(q)].map((e) => e.getBoundingClientRect().left); return { x: [...L('.phero--about ~ .sec .head > p'), ...L('.mission > div:nth-child(2)'), ...L('.stage:nth-child(odd) .stage__txt'), ...L('.stages__end p'), ...L('.vals > :nth-child(2)'), ...L('.mk > :nth-child(2)')], off: [...document.querySelectorAll('.stage')].map((e) => { const a = e.querySelector('.stage__txt').getBoundingClientRect(), b = e.querySelector('.stage__ph').getBoundingClientRect(); return Math.abs(a.top - b.top - (b.bottom - a.bottom)); }) }; });
    check(`real ${w}: right-hand columns share one left edge, stage text is centred on its photo (<=12px)`, c.x.length > 8 && Math.max(...c.x) - Math.min(...c.x) <= 12 && Math.max(...c.off) <= 12, JSON.stringify(c)); }
  await p.context().close();
}
{ const p = await open(real, { width: 1440, height: 900 });
  const links = await p.$$eval('.who a, .mk__list a, .final a', (e) => e.map((a) => a.getAttribute('href')));
  for (const l of new Set(links)) check(`link ${l} answers 200`, (await (await fetch(real + l)).status) === 200);
  check('seven cards, all linked', (await p.$$('.who > li')).length === 7 && (await p.$$('.who a.who__card')).length === 7);
  check('nav: About us is first', await p.$eval('.nav a', (a) => a.getAttribute('href') === '/about' && a.textContent.trim() === 'About us'));
  await p.locator('[data-county="cumbria"]').scrollIntoViewIfNeeded(); await p.hover('[data-county="cumbria"]');
  const h = await p.evaluate(() => ({ t: document.querySelector('[data-market-tip]').textContent, v: !document.querySelector('[data-market-tip]').hidden, l: document.querySelector('.mk__list .is-on')?.textContent }));
  check('map: hovering a county names it and marks it in the list', h.v && h.t === 'Cumbria' && h.l === 'Cumbria', JSON.stringify(h));
  if (shots) await p.screenshot({ path: join(shots, 'map-hover.png') });
  await p.focus('[data-market="somerset"]'); await p.keyboard.press('Enter'); await p.mouse.move(5, 5);
  check('map: keyboard on the list highlights the county and keeps it', await p.evaluate(() => document.querySelector('[data-county="somerset"]').classList.contains('is-on') && document.querySelector('[data-market="somerset"]').getAttribute('aria-pressed') === 'true'));
  await p.context().close(); }
{ const p = await open(real, { width: 390, height: 844 }, true); await p.locator('[data-county="suffolk"]').scrollIntoViewIfNeeded(); await p.tap('[data-county="suffolk"]');
  check('map: a tap on a phone highlights and names the county', await p.evaluate(() => document.querySelector('[data-county="suffolk"]').classList.contains('is-on') && !document.querySelector('[data-market-tip]').hidden)); await p.context().close(); }
for (const cat of ['estate-agent', 'professional', 'investing', 'contractor']) { const p = await b.newPage(); await p.route((u) => !u.href.startsWith(real), (r) => r.abort()); await p.goto(`${real}/contact?category=${cat}&track=0`); check(`contact form opens on "${cat}"`, await p.$eval('select[name=category]', (s, c) => s.value === c, cat)); await p.close(); }
{ const p = await open(fix, { width: 1440, height: 900 }); await p.locator('[data-carousel]').scrollIntoViewIfNeeded();
  const st = () => p.evaluate(() => { const d = [...document.querySelectorAll('.tst__dot')].map((x) => x.getAttribute('aria-current')); const a = [...document.querySelectorAll('.tst__arrow')]; return d.join() + '|' + a.map((x) => x.disabled).join(); });
  check('carousel: starts on the first of three', (await st()) === 'true,false,false|true,false', await st());
  await p.click('.tst__arrow:not(.tst__arrow--prev)'); await p.waitForTimeout(900); check('carousel: next moves on one', (await st()) === 'false,true,false|false,false', await st());
  await p.click('.tst__dot >> nth=2'); await p.waitForTimeout(900); check('carousel: a dot jumps, next stops at the end', (await st()) === 'false,false,true|false,true', await st());
  check('a card with no page yet has no link; a new market draws its county', (await p.$$('.who a.who__card')).length === 6 && !!(await p.$('[data-county="norfolk"]')));
  await p.context().close(); }
await b.close(); s1.close(); s2.close(); rmSync(tmp, { recursive: true });
console.log(fail ? `FAIL: ${fail}` : 'ALL PASS'); process.exit(fail ? 1 : 0);
