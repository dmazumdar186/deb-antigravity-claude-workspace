// A3 + A6 (28 Dec 2026), in REAL Chromium at 390 and 1280 px, over the static build (fixture data) of both boards:
//   A3  job descriptions keep one paragraph gap round every block: next to a bold line that sits directly in the
//       description, and round blocks a feed wrapped in another element (live adverts use <b><p>..</p></b>). Bold
//       inside a sentence stays in the sentence, list items keep their own tighter gap.
//   A6  the footer carries the two approved sentences with their labels, on static, Worker-rendered and 404 pages.
// The gap is measured between LINE BOXES (what a reader sees), not from computed margins.
// GJ_A3_CSS=<file> serves another source stylesheet, to prove the A3 tests fail on the old one.
// Skips (never passes silently) when Chromium is not installed.

import { after, before, test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { extname, join, normalize } from 'node:path';
import { REPO, workerModule } from './helpers.mjs';

const { gonePage } = await workerModule('render/pages.js');
const { sanitiseHtml } = await workerModule('render/sanitise.js');
const require = createRequire(import.meta.url);
let pw = null;
for (const mod of ['playwright', '/opt/node-tools/node_modules/playwright', '/opt/node22/lib/node_modules/playwright']) {
  try { pw = require(mod); break; } catch { /* next */ }
}
let browser = null;
if (pw) {
  try { browser = await pw.chromium.launch(); } catch { browser = null; }
}
const SKIP = browser ? false : 'Playwright Chromium not available';

const SRC = join(REPO, 'deliverables', 'greenjobs_redesign_2026-09-22', 'src');
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json', '.svg': 'image/svg+xml', '.webp': 'image/webp', '.woff2': 'font/woff2', '.png': 'image/png' };
const WIDTHS = [390, 1280];
const NETWORK = 'The GreenJobs Network of Websites: The specialist recruitment network dedicated to the environmental, sustainability and renewable energy sectors since 2008.';
const BCORP = 'B Corp Certification: B Corp Certification is a globally recognised benchmark for businesses that meet independently verified standards of social and environmental performance, accountability and transparency.';

let scratch = null;
let server = null;
let base = '';
const job = {};
const extJob = {}; // first fixture job per board with the side Apply button (F18); opened without scripts, which
// remove the button once the fixture's closing date has passed

before(async () => {
  if (SKIP) return;
  scratch = mkdtempSync(join(existsSync(join(REPO, '.tmp')) ? join(REPO, '.tmp') : tmpdir(), 'gj_a3_a6_'));
  const site = join(scratch, 'site');
  const b = spawnSync('python3', [join(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/build_site.py'), '--src', SRC, '--out', site, '--edition', 'both', '--data-fixture', join(SRC, 'data', '_fixture.json')], { encoding: 'utf8' });
  assert.equal(b.status, 0, b.stdout + b.stderr);
  for (const ed of ['ie', 'uk']) job[ed] = `/${ed}/jobs/${readdirSync(join(site, ed, 'jobs')).find((d) => existsSync(join(site, ed, 'jobs', d, 'index.html')))}/index.html`;
  for (const ed of ['ie', 'uk']) {
    const d = readdirSync(join(site, ed, 'jobs')).find((x) => {
      const f = join(site, ed, 'jobs', x, 'index.html');
      return existsSync(f) && /class="job__aside[\s\S]*?data-apply[\s\S]*?tag__t[\s\S]*?<\/aside>/.test(readFileSync(f, 'utf8'));
    });
    extJob[ed] = d && `/${ed}/jobs/${d}/index.html`;
  }
  const worker = Object.fromEntries(['ie', 'uk'].map((ed) => [`/worker-${ed}`, gonePage({ site: ed, today: '2026-12-28', status: 404, title: 'Gone', nJobs: 3 })]));
  server = createServer((req, res) => {
    const path = decodeURIComponent(new URL(req.url, 'http://x').pathname);
    if (worker[path]) { res.writeHead(200, { 'Content-Type': TYPES['.html'] }); res.end(worker[path]); return; }
    const file = join(site, normalize(path));
    if (!file.startsWith(site) || !existsSync(file) || !statSync(file).isFile()) { res.writeHead(404); res.end(); return; }
    const css = path === '/css/styles.css' && process.env.GJ_A3_CSS;
    res.writeHead(200, { 'Content-Type': TYPES[extname(file)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
    res.end(readFileSync(css || file));
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(async () => {
  await browser?.close();
  if (server) await new Promise((r) => server.close(r));
  if (scratch) rmSync(scratch, { recursive: true, force: true });
});

async function open(path, width, javaScriptEnabled = true) {
  const page = await browser.newPage({ viewport: { width, height: 900 }, javaScriptEnabled });
  await page.route((u) => u.origin !== base, (r) => r.abort());
  await page.goto(base + path, { waitUntil: 'load' });
  return page;
}

/** Put `html` in the job page's description; returns em (one body line of text) and gap(a, b), the blank space in px
 *  between the line holding marker a and the line holding marker b (0 = touching, negative = the same line). */
async function describe(page, html) {
  const boxes = await page.evaluate((h) => {
    const box = document.querySelector('.prose');
    box.innerHTML = h;
    const lines = {};
    const walk = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      for (const m of n.data.matchAll(/[A-Z]\d+/g)) {
        const r = document.createRange();
        r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length);
        const c = r.getBoundingClientRect();
        const half = parseFloat(getComputedStyle(n.parentElement).lineHeight) / 2;
        lines[m[0]] = { top: (c.top + c.bottom) / 2 - half, bottom: (c.top + c.bottom) / 2 + half };
      }
    }
    const first = lines[Object.keys(lines)[0]];
    return { lines, em: parseFloat(getComputedStyle(box).fontSize), lead: first.top - box.getBoundingClientRect().top, clientW: document.documentElement.clientWidth, scrollW: document.documentElement.scrollWidth };
  }, html);
  assert.ok(boxes.scrollW <= boxes.clientW, 'no sideways scroll');
  return { em: boxes.em, lead: boxes.lead, gap: (a, b) => boxes.lines[b].top - boxes.lines[a].bottom };
}
const near = (got, want, what) => assert.ok(Math.abs(got - want) <= 1.5, `${what}: ${got.toFixed(1)} px, want ${want.toFixed(1)} px`);

function a3(name, html, check) {
  for (const ed of ['ie', 'uk']) for (const width of WIDTHS) {
    test(`A3 ${name} (${ed}, ${width}px)`, { skip: SKIP }, async () => {
      const page = await open(job[ed], width);
      try { check(await describe(page, html)); } finally { await page.close(); }
    });
  }
}

a3('bold line directly in the description', '<p>P1</p>\n<b>B2</b>\n<p>P3</p>\n<ul><li>L4</li></ul>\n<strong>B5</strong>\n<ul><li>L6</li></ul>\n<h3>H7</h3>\n<b>B8</b>\n<p>P9</p>', ({ em, gap }) => {
  near(gap('P1', 'B2'), em, 'paragraph to bold line');
  near(gap('B2', 'P3'), em, 'bold line to paragraph');
  near(gap('L4', 'B5'), em, 'list to bold line');
  near(gap('B5', 'L6'), em, 'bold line to list');
  near(gap('H7', 'B8'), em, 'heading to bold line');
  near(gap('B8', 'P9'), em, 'bold line to paragraph');
});

a3('blocks wrapped in bold, as live adverts have them', '<p>P1</p>\n<b><p>W2</p></b>\n<p>P3</p>\n<ul><li>L4</li></ul>\n<b><p>W5</p>\n<p>W6</p></b>\n<ul><li>L7</li></ul>\n<b><h3>H8</h3>\n<p>W9</p></b>\n<p>P10</p>\ntext T11\n<b><p>W12</p></b>', ({ em, gap }) => {
  for (const [a, b] of [['P1', 'W2'], ['W2', 'P3'], ['L4', 'W5'], ['W5', 'W6'], ['W6', 'L7'], ['H8', 'W9'], ['W9', 'P10'], ['P10', 'T11'], ['T11', 'W12']]) near(gap(a, b), em, `${a} to ${b}`);
  assert.ok(gap('L7', 'H8') > em * 1.3, 'a wrapped heading still gets the larger heading gap');
});

for (const tag of ['div', 'span', 'blockquote']) {
  a3(`whole description inside one <${tag}>`, `<${tag}><p>P1</p><p>P2</p><h3>H3</h3><p>P4</p><ul><li>L5</li><li>L6</li></ul><p>P7</p><b>B8</b><p>P9</p></${tag}>`, ({ em, lead, gap }) => {
    near(lead, 0, 'starts level with the top');
    for (const [a, b] of [['P1', 'P2'], ['H3', 'P4'], ['P4', 'L5'], ['L6', 'P7'], ['P7', 'B8'], ['B8', 'P9']]) near(gap(a, b), em, `${a} to ${b}`);
    assert.ok(gap('P2', 'H3') > em * 1.3, 'heading keeps the larger gap above');
  });
}

a3('paragraphs, headings and lists', '<p>P1</p><p>P2</p><h3>H3</h3><p>P4</p><ul><li>L5</li><li>L6</li><li><p>L7</p></li></ul><p>P8</p><ol><li>L9</li></ol><h4>H10</h4><ul><li>L11</li></ul>', ({ em, lead, gap }) => {
  near(lead, 0, 'starts level with the top');
  for (const [a, b] of [['P1', 'P2'], ['H3', 'P4'], ['P4', 'L5'], ['L7', 'P8'], ['P8', 'L9'], ['H10', 'L11']]) near(gap(a, b), em, `${a} to ${b}`);
  for (const [a, b] of [['P2', 'H3'], ['L9', 'H10']]) near(gap(a, b), 1.6 * 1.2 * 16, `${a} to ${b}`);
  for (const [a, b] of [['L5', 'L6'], ['L6', 'L7']]) near(gap(a, b), 0.35 * em, `list items ${a} to ${b}`);
});

a3('bold inside a sentence stays in the sentence', '<p>P1 <b>B2</b> P3</p>\nT4 <b>B5</b> T6 <strong>B7</strong>, T8\n<p><strong>B9</strong> P10</p>', ({ em, gap }) => {
  for (const [a, b] of [['P1', 'B2'], ['B2', 'P3'], ['T4', 'B5'], ['B5', 'T6'], ['T6', 'B7'], ['B7', 'T8'], ['B9', 'P10']]) assert.ok(gap(a, b) < -10, `${a} and ${b} share one line`);
  near(gap('P3', 'T4'), em, 'paragraph to bare sentence');
  near(gap('T8', 'B9'), em, 'bare sentence to paragraph');
});

a3('markup as the Worker sanitiser emits it', sanitiseHtml('<div style="margin:0"><p>P1</p><b><p>W2</p></b><p>P3</p><h2>H4</h2><b>B5</b><p>P6</p></div>'), ({ em, gap }) => {
  for (const [a, b] of [['P1', 'W2'], ['W2', 'P3'], ['H4', 'B5'], ['B5', 'P6']]) near(gap(a, b), em, `${a} to ${b}`);
});

for (const width of WIDTHS) {
  for (const ed of ['ie', 'uk']) {
    for (const [kind, path] of [['static home', () => `/${ed}/index.html`], ['static job', () => job[ed]], ['Worker page', () => `/worker-${ed}`]]) {
      test(`A6 footer labels: ${kind} (${ed}, ${width}px)`, { skip: SKIP }, async () => {
        const page = await open(path(), width);
        try {
          const f = await page.evaluate(() => {
            const foot = document.querySelector('footer');
            const seen = [...foot.querySelectorAll('p')].filter((p) => p.checkVisibility()).map((p) => ({ text: p.innerText.replace(/\s+/g, ' ').trim(), right: p.getBoundingClientRect().right }));
            return { seen, w: document.documentElement.clientWidth };
          });
          const net = f.seen.filter((p) => p.text.startsWith(NETWORK));
          const bc = f.seen.filter((p) => p.text === BCORP);
          assert.equal(net.length, 1, `network sentence once: ${JSON.stringify(f.seen)}`);
          assert.equal(bc.length, 1, `B Corp sentence once: ${JSON.stringify(f.seen)}`);
          assert.ok(net[0].right <= f.w && bc[0].right <= f.w, 'inside the viewport');
        } finally { await page.close(); }
      });
    }
  }
  test(`A6 footer label: shared 404 page (${width}px)`, { skip: SKIP }, async () => {
    const page = await open('/404.html', width);
    try { assert.ok((await page.locator('footer').innerText()).replace(/\s+/g, ' ').includes(NETWORK)); } finally { await page.close(); }
  });
}

// F18: "Apply on <long host>" on an external-link job stays inside the green button beside the description. The host is one
// unbreakable word, so the label must be allowed to break anywhere (class tag__t). The last case is the control: without
// the class the same label does run out, so the check can fail.
const LONG = 'Apply on careers-balfourbeatty.icims.recruitment-portal.example.com';
const overflow = (page, strip) => page.evaluate(({ LONG, strip }) => {
  const a = document.querySelector('.job__aside a[data-apply]');
  const label = a.querySelector('.tag__t');
  label.textContent = LONG;
  if (strip) label.removeAttribute('class');
  const g = document.createRange(); g.selectNodeContents(a);
  const t = g.getBoundingClientRect(); const q = a.getBoundingClientRect();
  return Math.max(q.left - t.left, t.right - q.right, q.top - t.top, t.bottom - q.bottom);
}, { LONG, strip });

for (const ed of ['ie', 'uk']) for (const width of [320, 390, 1280]) {
  test(`F18 ${ed} ${width}px: a long "Apply on" label stays inside its button`, { skip: SKIP }, async () => {
    assert.ok(extJob[ed], 'the fixture has a job with the side Apply button');
    const page = await open(extJob[ed], width, false);
    try {
      const out = await overflow(page, false);
      assert.ok(out <= 0, `label runs ${out} px out of the button`);
    } finally { await page.close(); }
  });
}
test('F18 control: without the wrapping class the same label runs out', { skip: SKIP }, async () => {
  const page = await open(extJob.uk, 1280, false);
  try { assert.ok(await overflow(page, true) > 1); } finally { await page.close(); }
});
