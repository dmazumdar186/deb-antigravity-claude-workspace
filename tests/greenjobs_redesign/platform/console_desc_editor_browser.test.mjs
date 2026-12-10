// GRE-5 (9 Dec 2026): the console job description editor in real Chromium. The client reported that the caret jumps
// after a format, undo does nothing, raw HTML codes show in the box and spacing is lost. This drives the real page
// (consoleHtml + console.js + console.css) against a local mock of /api/admin/jobs: no network, no database.
// Skips (one skipped test) when Playwright or its Chromium is not installed.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { consoleHtml, consoleAsset } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/console.js';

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
after(async () => { if (browser) await browser.close(); });

// Stored descriptions as they exist in the database: legacy HTML with raw newlines, odd spacing and entities, and plain text.
const TRICKY = '<p>Lead the <b>solar</b> team &amp; grow it.</p>\n<ul>\n<li>Site surveys</li>\n<li>Grid  studies</li>\n</ul>\n<div>We build &nbsp;wind farms.</div>\n<p>5 &lt; 6</p>';
const PLAIN = 'Line one\nline two\n\n\nSecond   paragraph & more <not a tag>';
// Legacy import capped at 20,000 chars: the stored markup ends inside an unclosed tag (162 prod rows, 9 Dec corpus run).
const TRUNCATED = '<p>Intro <b>bold</b></p>\n<ul style="color:red; tail text & more';

function job(id, description) {
  return {
    id, version: 3, title: 'Solar lead ' + id, employer: 'Acme Energy', location: 'Cork', status: 'live',
    closing: '2027-01-31', description, summary: '', apply_mode: 'email', apply_email: 'hr@example.ie', apply_url: '',
    sectors: [], region: '', url: 'https://example.invalid/j/' + id, sites: ['ie'],
  };
}

async function startServer() {
  const html = await consoleHtml('ie', 'staff@example.ie').text();
  const js = await consoleAsset('console.js').text();
  const css = await consoleAsset('console.css').text();
  const jobs = [job('ie:1', TRICKY), job('ie:2', PLAIN), job('ie:3', TRUNCATED)];
  const puts = [];
  const posts = [];
  const server = createServer((req, res) => {
    let body = '';
    req.on('data', (c) => { body += c; });
    req.on('end', () => {
      const url = new URL(req.url, 'http://x');
      const send = (status, type, text) => { res.writeHead(status, { 'Content-Type': type }); res.end(text); };
      if (url.pathname === '/admin/' || url.pathname === '/admin') return send(200, 'text/html; charset=utf-8', html);
      if (url.pathname === '/admin/console.js') return send(200, 'text/javascript', js);
      if (url.pathname === '/admin/console.css') return send(200, 'text/css', css);
      if (req.method === 'GET' && url.pathname === '/api/admin/jobs') return send(200, 'application/json', JSON.stringify({ jobs, total: jobs.length, next_offset: null }));
      if (req.method === 'PUT' && url.pathname.startsWith('/api/admin/jobs/')) { puts.push(JSON.parse(body)); return send(200, 'application/json', '{"ok":true}'); }
      if (req.method === 'POST' && url.pathname === '/api/admin/jobs') { posts.push(JSON.parse(body)); return send(200, 'application/json', '{"ok":true}'); }
      return send(200, 'application/json', '{}');
    });
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  return { server, base: 'http://127.0.0.1:' + server.address().port, puts, posts };
}

const boxText = (page) => page.$eval('#desc-editor', (e) => e.innerText);
const boxHtml = (page) => page.$eval('#desc-editor', (e) => e.innerHTML);
// the caret as (text of its node, offset), and the text just before it
const caret = (page) => page.evaluate(() => {
  const s = window.getSelection(); const r = s.getRangeAt(0);
  const pre = document.createRange(); pre.selectNodeContents(document.getElementById('desc-editor')); pre.setEnd(r.endContainer, r.endOffset);
  return { collapsed: r.collapsed, before: pre.toString() };
});

async function makeValid(page) {
  // the sector list comes from the taxonomy; any value will do for these tests
  await page.evaluate(() => {
    const s = document.querySelector('select[name="sector1"]');
    if (!s.value) { const o = Array.from(s.options).find((x) => x.value); if (o) s.value = o.value; }
  });
}

test('GRE-5 description editor in real Chromium: caret, undo/redo, no raw codes, untouched round-trip', { skip: SKIP }, async (t) => {
  const { server, base, puts, posts } = await startServer();
  t.after(() => server.close());
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('dialog', (d) => d.accept('https://example.com/apply'));
  await page.goto(base + '/admin/');
  await page.waitForSelector('#jobs tr');
  const mod = process.platform === 'darwin' ? 'Meta' : 'Control';

  await t.test('caret stays after bolding a middle word, and typing continues there', async () => {
    await page.click('#new-job');
    await page.click('#desc-editor');
    await page.keyboard.type('We need solar engineers');
    // select "solar" (characters 8..13 of the only text node)
    await page.evaluate(() => {
      const ed = document.getElementById('desc-editor');
      const walker = document.createTreeWalker(ed, NodeFilter.SHOW_TEXT); const n = walker.nextNode();
      const r = document.createRange(); r.setStart(n, 8); r.setEnd(n, 13);
      const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
    });
    await page.click('#desc-tools button[data-fmt="b"]');
    assert.match(await boxHtml(page), /<b>solar<\/b>/, 'the middle word is bold');
    const c = await caret(page);
    assert.equal(c.before, 'We need solar', 'the selection is still on the bold word, not at the end of the box');
    await page.keyboard.press('ArrowRight');
    await page.keyboard.type('X');
    assert.equal(await boxText(page), 'We need solarX engineers', 'the next key lands right after the bold word');
    assert.ok(!(await boxText(page)).includes('<'), 'no raw markup visible');
  });

  await t.test('Ctrl+Z and Ctrl+Y (and the Undo / Redo buttons) walk the native history', async () => {
    await page.keyboard.press(mod + '+z'); // undo "X"
    assert.equal(await boxText(page), 'We need solar engineers');
    await page.keyboard.press(mod + '+z'); // undo the bold
    assert.doesNotMatch(await boxHtml(page), /<b>/, 'bold undone');
    assert.equal(await boxText(page), 'We need solar engineers');
    await page.click('#desc-tools button[data-fmt="redo"]');
    assert.match(await boxHtml(page), /<b>solar<\/b>/, 'Redo button re-applies the bold');
    await page.click('#desc-tools button[data-fmt="undo"]');
    assert.doesNotMatch(await boxHtml(page), /<b>/, 'Undo button removes it again');
    await page.keyboard.press(mod + '+y');
    assert.match(await boxHtml(page), /<b>solar<\/b>/, 'Ctrl+Y redoes');
  });

  await t.test('Enter / Shift+Enter keep paragraphs and line breaks; a list stays a list; saved markup is the allow-list', async () => {
    await page.click('#desc-editor');
    await page.keyboard.press(mod + '+End');
    await page.keyboard.press('Enter');
    await page.keyboard.type('Second   para');
    await page.keyboard.press('Shift+Enter');
    await page.keyboard.type('same para');
    await page.keyboard.press('Enter');
    await page.click('#desc-tools button[data-fmt="ul"]');
    await page.keyboard.type('Item one');
    await page.keyboard.press('Enter');
    await page.keyboard.type('Item two');
    const text = await boxText(page);
    assert.ok(!text.includes('<') && !text.includes('&'), 'no raw codes in the box: ' + JSON.stringify(text));
    await page.fill('input[name="title"]', 'Solar engineer');
    await page.fill('input[name="employer"]', 'Acme Energy');
    await page.fill('input[name="location"]', 'Cork');
    await makeValid(page);
    const n = posts.length;
    await page.click('#job-form button[type="submit"]');
    await page.waitForFunction((k) => document.getElementById('msg').textContent.length > 0 && k >= 0, n);
    await page.waitForTimeout(100);
    assert.equal(posts.length, n + 1, 'saved: ' + await page.textContent('#msg'));
    const d = posts[n].description;
    // Chrome keeps typed runs of spaces as alternating &nbsp; / space, so they survive on the board too
    assert.match(d, /^<p>We need <b>solar<\/b> engineers<\/p>\n<p>Second&nbsp; &nbsp;para<br>same para<\/p>\n<ul><li>Item one<\/li><li>Item two<\/li><\/ul>$/, d);
  });

  for (const id of ['ie:1', 'ie:2']) {
    await t.test('Edit ' + id + ' then Save with no edits stores the description byte-identical', async () => {
      await page.click(`#jobs tr:has-text("Solar lead ${id}") button:has-text("Edit")`);
      const text = await boxText(page);
      assert.ok(!text.includes('<p>') && !text.includes('<b>') && !text.includes('&amp;') && !text.includes('&nbsp;'), 'no raw codes: ' + JSON.stringify(text));
      if (id === 'ie:2') assert.ok(text.includes('<not a tag>'), 'a literal "<" typed as text stays visible text');
      await makeValid(page);
      const n = puts.length;
      await page.click('#job-form button[type="submit"]');
      await page.waitForFunction(() => /Saved|Not saved/.test(document.getElementById('msg').textContent));
      assert.equal(puts.length, n + 1, 'saved: ' + await page.textContent('#msg'));
      assert.equal(puts[n].description, id === 'ie:1' ? TRICKY : PLAIN);
    });
  }

  await t.test('stored markup cut off inside a tag: the dangling text stays visible and an edited Save keeps it', async () => {
    await page.click('#jobs tr:has-text("Solar lead ie:3") button:has-text("Edit")');
    assert.ok((await boxText(page)).includes('tail text & more'), 'the fragment the board shows is in the box');
    await page.click('#desc-editor');
    await page.keyboard.press(mod + '+End');
    await page.keyboard.type(' Zq');
    await makeValid(page);
    const n = puts.length;
    await page.click('#job-form button[type="submit"]');
    await page.waitForFunction(() => /Saved|Not saved/.test(document.getElementById('msg').textContent));
    assert.equal(puts.length, n + 1, 'saved: ' + await page.textContent('#msg'));
    assert.match(puts[n].description, /&lt;ul style="color:red; tail text &amp; more Zq<\/p>$/, puts[n].description);
  });

  await t.test('loading another job then Ctrl+Z never brings back the previous job text', async () => {
    await page.click('#new-job');
    await page.click('#desc-editor');
    await page.keyboard.type('Draft for another job');
    await page.click('#jobs tr:has-text("Solar lead ie:2") button:has-text("Edit")');
    const loaded = await boxText(page);
    await page.click('#desc-editor');
    await page.keyboard.press(mod + '+z');
    await page.keyboard.press(mod + '+z');
    const after = await boxText(page);
    assert.ok(!after.includes('Draft for another job'), 'stale undo leaked the other draft: ' + JSON.stringify(after));
    assert.equal(after, loaded, 'nothing to undo yet: the loaded job is unchanged');
  });

  // F31 (Kirsty, 9 Dec: "When I click edit, I have to scroll back up"): Edit and Copy bring the form into view.
  for (const btn of ['Edit', 'Copy']) {
    await t.test(btn + ' from the bottom of the jobs table scrolls the form into view', async () => {
      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
      const before = await page.$eval('#job-form', (f) => f.getBoundingClientRect().top);
      assert.ok(before < 0, 'precondition: the form starts above the viewport (top ' + before + ')');
      await page.click(`#jobs tr:has-text("Solar lead ie:1") button:has-text("${btn}")`);
      const top = await page.$eval('#job-form', (f) => f.getBoundingClientRect().top);
      const h = await page.evaluate(() => window.innerHeight);
      assert.ok(top >= -1 && top < h / 2, 'form top in the upper half of the viewport after ' + btn + ': ' + top);
    });
  }

  assert.deepEqual(errors, [], 'no page errors');
  await ctx.close();
});
