// Release D (23 Dec 2026) presentation fixes, in REAL Chromium over the static build (build_site.py, fixture data):
//   H26  phone job page (390 and 360 px), external apply link with a long host: the sticky bar's label wraps inside
//        the viewport, the salary beside it keeps its own width, and the page reserves the bar's real height
//   H24  phone home page: no sector tile heading breaks in the middle of a word
//   H28  jobs map view: the list under the map holds as many roles as the heading counts (it stopped at 40)
//   UKS  sectors page: the rows under the chart carry the same counts as the chart (rows were build-time only)
// The server rewrites the embedded dataset where the fixture is too small to show a fault (60 roles in one county,
// a sector count that differs from the built rows). Skips (one skipped test) when Chromium is not installed.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { extname, join, normalize } from 'node:path';
import { REPO } from './helpers.mjs';

const require = createRequire(import.meta.url);
let pw = null;
for (const mod of ['playwright', '/opt/node-tools/node_modules/playwright', '/opt/node22/lib/node_modules/playwright']) {
  try { pw = require(mod); break; } catch { /* next */ }
}
let browser = null;
if (pw) {
  try { browser = await pw.chromium.launch({ args: ['--no-sandbox', '--disable-gpu'] }); } catch { browser = null; }
}
const SKIP = browser ? false : 'Playwright Chromium not available';

const SRC = join(REPO, 'deliverables', 'greenjobs_redesign_2026-09-22', 'src');
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json', '.svg': 'image/svg+xml', '.webp': 'image/webp', '.woff2': 'font/woff2', '.png': 'image/png', '.jpg': 'image/jpeg' };
const LONG_LABEL = 'Apply on jbaconsulting.current-vacancies.com';
const LONG_TILES = ['Environmental engineering', 'Sustainable infrastructure & transport', 'Built environment & energy efficiency', 'Ecology, nature recovery & biodiversity'];
const DATA_RE = /(<script[^>]*id="gj-data"[^>]*>)([\s\S]*?)(<\/script>)/;

// ?rd=... rewrites of the served page (the files on disk stay as built)
function rewrite(html, mode) {
  if (mode === 'label') return html.replace(/(<div class="job__sticky"[^>]*>.*?<a [^>]*>)[^<]*/, `$1${LONG_LABEL}`);
  const m = DATA_RE.exec(html);
  if (!m) return html;
  const d = JSON.parse(m[2]);
  if (mode === 'many') {
    const seed = d.jobs[0];
    d.jobs = Array.from({ length: 60 }, (_, i) => ({ ...seed, id: `rd${i}`, title: `Ecologist ${i}`, href: `rd${i}/index.html`, regions: ['Dublin'], location: 'Dublin', closing: '2099-01-01' }));
  }
  if (mode === 'counts') d.sectors = d.sectors.map((s, i) => ({ ...s, n: s.n > 0 ? s.n + 70 - i : 0 }));
  return html.replace(DATA_RE, (_, a, __, c) => a + JSON.stringify(d).replace(/</g, '\\u003c') + c);
}

let site = null;
let scratch = null;
let server = null;
let base = '';

async function setup() {
  scratch = mkdtempSync(join(existsSync(join(REPO, '.tmp')) ? join(REPO, '.tmp') : tmpdir(), 'gj_rel_d_'));
  site = join(scratch, 'site');
  const b = spawnSync('python3', [join(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/build_site.py'), '--src', SRC, '--out', site, '--edition', 'both', '--data-fixture', join(SRC, 'data', '_fixture.json')], { encoding: 'utf8' });
  assert.equal(b.status, 0, b.stdout + b.stderr);
  server = createServer((req, res) => {
    const url = new URL(req.url, base);
    let p = normalize(decodeURIComponent(url.pathname)).replace(/^([/\\])+/, '');
    let file = join(site, p);
    if (!file.startsWith(site)) { res.writeHead(403); res.end(); return; }
    if (existsSync(file) && statSync(file).isDirectory()) file = join(file, 'index.html');
    if (!existsSync(file)) { res.writeHead(404); res.end(); return; }
    let body = readFileSync(file);
    const mode = url.searchParams.get('rd');
    if (mode && extname(file) === '.html') body = Buffer.from(rewrite(body.toString('utf8'), mode));
    res.writeHead(200, { 'Content-Type': TYPES[extname(file)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
    res.end(body);
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
}

async function phone(width) {
  const ctx = await browser.newContext({ viewport: { width, height: 780 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const page = await ctx.newPage();
  return { ctx, page };
}
const noBanner = () => { const c = document.querySelector('.cookie'); if (c) c.remove(); document.documentElement.removeAttribute('data-cookie-open'); };

test('Release D presentation fixes in Chromium', { skip: SKIP, timeout: 240000 }, async (t) => {
  await setup();
  t.after(async () => {
    await browser.close();
    await new Promise((r) => server.close(r));
    rmSync(scratch, { recursive: true, force: true });
  });

  await t.test('H26: a long external apply label wraps and the salary stays readable at 390 and 360 px', async () => {
    const job = readdirSync(join(site, 'uk', 'jobs')).find((d) => /^\d+$/.test(d) && readFileSync(join(site, 'uk', 'jobs', d, 'index.html'), 'utf8').includes('>Apply on '));
    assert.ok(job, 'the fixture build has a UK job page with an external apply link');
    for (const w of [390, 360]) {
      const { ctx, page } = await phone(w);
      await page.goto(`${base}/uk/jobs/${job}/index.html?rd=label`, { waitUntil: 'load' });
      await page.evaluate(noBanner);
      for (const y of [0, 300, 600, 900, 1400, 2000]) { // a position where the page's own Apply is out of view
        await page.evaluate((top) => window.scrollTo(0, top), y);
        await page.waitForTimeout(450);
        if (!(await page.evaluate(() => document.querySelector('.job__sticky').classList.contains('is-off')))) break;
      }
      const m = await page.evaluate(() => {
        const bar = document.querySelector('.job__sticky'), a = bar.querySelector('a.btn'), sal = bar.querySelector('.job__sticky-sal');
        const rg = document.createRange(); rg.selectNodeContents(sal);
        const text = rg.getBoundingClientRect(), b = a.getBoundingClientRect(), s = sal.getBoundingClientRect(), br = bar.getBoundingClientRect();
        return { vw: document.documentElement.clientWidth, sw: document.documentElement.scrollWidth, label: a.textContent, btn: [b.left, b.right, b.top, b.bottom], sal: [s.left, s.right], text: [text.left, text.right, text.width], bar: [br.top, br.bottom, bar.offsetHeight], off: bar.classList.contains('is-off'), pad: parseFloat(getComputedStyle(document.querySelector('main')).paddingBottom) };
      });
      const where = `@${w}: ${JSON.stringify(m)}`;
      assert.ok(m.label.includes('jbaconsulting.current-vacancies.com'), `the long label is on the page ${where}`);
      assert.equal(m.off, false, `the sticky bar is showing ${where}`);
      assert.ok(m.sw <= m.vw, `no horizontal overflow ${where}`);
      assert.ok(m.btn[0] >= 0 && m.btn[1] <= m.vw, `the apply button sits inside the viewport ${where}`);
      assert.ok(m.text[2] > 20 && m.text[1] <= m.btn[0] + 0.5, `the salary text is not under the apply button ${where}`);
      assert.ok(m.btn[2] >= m.bar[0] && m.btn[3] <= m.bar[1], `the wrapped button stays inside the bar ${where}`);
      assert.ok(m.pad >= m.bar[2], `the page reserves the bar's real height (${m.pad}px for a ${m.bar[2]}px bar) ${where}`);
      await ctx.close();
    }
  });

  await t.test('H24: no sector tile heading on the phone home page breaks inside a word', async () => {
    for (const ed of ['ie', 'uk']) {
      for (const w of [390, 360]) {
        const { ctx, page } = await phone(w);
        await page.goto(`${base}/${ed}/index.html`, { waitUntil: 'load' });
        const bad = await page.evaluate((names) => {
          const tiles = [...document.querySelectorAll('.sect:not(.sect--lead) h3')].filter((h) => h.getBoundingClientRect().width > 0);
          tiles.forEach((h, i) => { h.textContent = names[i % names.length]; }); // the live boards' longest names
          const out = [];
          tiles.forEach((h) => {
            const n = h.firstChild, re = /\S+/g; let x;
            while ((x = re.exec(n.textContent))) {
              const rg = document.createRange(); rg.setStart(n, x.index); rg.setEnd(n, x.index + x[0].length);
              const lines = new Set([...rg.getClientRects()].map((r) => Math.round(r.top)));
              if (lines.size > 1) out.push(`${x[0]} (${Math.round(h.getBoundingClientRect().width)}px tile heading)`);
            }
            if (h.scrollWidth > h.clientWidth + 1) out.push(`${h.textContent} overflows its tile by ${h.scrollWidth - h.clientWidth}px`);
          });
          return { n: tiles.length, out };
        }, LONG_TILES);
        assert.ok(bad.n >= 2, `${ed} @${w}: the home page has sector tiles (${bad.n})`);
        assert.deepEqual(bad.out, [], `${ed} @${w}: words split or overflowing in sector tiles`);
        await ctx.close();
      }
    }
  });

  await t.test('H28: the map view lists every role its heading counts', async () => {
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    await page.goto(`${base}/ie/jobs/index.html?rd=many&view=map`, { waitUntil: 'load' });
    await page.waitForSelector('[data-map-list] .row');
    const all = await page.evaluate(() => ({ rows: document.querySelectorAll('[data-map-list] .row').length, head: document.querySelector('[data-map-list] p').textContent }));
    assert.equal(all.rows, 60, `60 roles are on the map and 60 are listed (${all.head})`);
    await page.evaluate(() => document.querySelector('.gmap__r[data-region="Dublin"]').dispatchEvent(new MouseEvent('click', { bubbles: true })));
    const one = await page.evaluate(() => ({ rows: document.querySelectorAll('[data-map-list] .row').length, head: document.querySelector('[data-map-list] p').textContent }));
    assert.match(one.head, /Dublin\s*·\s*60 roles/, `the Dublin heading counts 60 roles (${one.head})`);
    assert.equal(one.rows, 60, `the Dublin list holds the 60 roles its heading counts (${one.head})`);
    await page.close();
  });

  await t.test('UK sectors page: the rows under the chart carry the chart\'s counts', async () => {
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    await page.goto(`${base}/uk/sectors/index.html?rd=counts`, { waitUntil: 'load' });
    await page.waitForSelector('[data-treemap] .tmkey button');
    const got = await page.evaluate(() => ({
      chart: [...document.querySelectorAll('[data-treemap] .tmkey button')].map((b) => [b.getAttribute('data-key'), b.querySelector('b').textContent]).sort(),
      rows: [...document.querySelectorAll('.seclist [data-secrow]')].map((r) => [r.getAttribute('data-secrow'), r.querySelector('.num').textContent, r.getAttribute('href')]).sort(),
      lede: (document.querySelector('[data-nsec]') || {}).textContent,
    }));
    assert.ok(got.chart.length >= 2 && Number(got.chart[0][1]) > 50, `the chart shows the rewritten counts (${JSON.stringify(got.chart)})`);
    assert.deepEqual(got.rows.map((r) => r.slice(0, 2)), got.chart, 'rows and chart agree, sector by sector');
    assert.equal(got.lede, String(got.chart.length), 'the "N sectors" figure counts the same sectors');
    for (const r of got.rows) assert.equal(r[2], `../jobs/index.html?sector=${encodeURIComponent(r[0])}`, `row link for ${r[0]}`);
  });
});
