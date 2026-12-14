// GRE-5 (9 Dec 2026): the console job description editor in real Chromium. The client reported that the caret jumps
// after a format, undo does nothing, raw HTML codes show in the box and spacing is lost. This drives the real page
// (consoleHtml + console.js + console.css) against a local mock of /api/admin/jobs: no network, no database.
// Skips (one skipped test) when Playwright or its Chromium is not installed.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { consoleHtml, consoleAsset } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/console.js';
import { EDITOR_MARK } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/sanitise.js';
import { adminRequest, makeWorld, validJobBody, workerModule } from './helpers.mjs';

const { regionChoices } = await workerModule('facets.js');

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
// CRLF line ends (53,729 of 73,236 prod rows, 9 Dec corpus run): a textarea's value turns them into LF, so an unedited
// Save once stored a different description.
const CRLF = '<p>Lead the team.</p>\r\n<ul>\r\n<li>Surveys</li>\r\n</ul>\r\nPlain tail\r\nline two';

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
  const jobs = [job('ie:1', TRICKY), job('ie:2', PLAIN), job('ie:3', TRUNCATED), job('ie:4', CRLF)];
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

// Editor v2: what the editor saved, posted through the real Worker and read back from the public job page; returns the
// page HTML and the JobPosting JSON-LD description (the third-party copy). An edited Save stores EDITOR_MARK + markup.
let world = null;
let posted = 0;
async function publicView(description) {
  world = world || await makeWorld();
  posted += 1;
  const r = await world.fetch(await adminRequest('POST', '/api/admin/jobs', {
    body: validJobBody({ title: 'Editor v2 case ' + posted, description: EDITOR_MARK + description, region: regionChoices('ie')[0], workplace: 'office' }),
  }));
  assert.equal(r.status, 201, 'the board accepts the saved description (status ' + r.status + ')');
  const body = await r.json();
  const res = await world.fetch(new Request('https://greenjobs.ie' + new URL(body.urls[0], 'https://greenjobs.ie').pathname));
  assert.equal(res.status, 200);
  const html = await res.text();
  const ld = [...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)]
    .map((m) => JSON.parse(m[1])).find((o) => o && o['@type'] === 'JobPosting');
  assert.ok(ld && typeof ld.description === 'string', 'the page carries JobPosting JSON-LD with a description');
  return { html, ld: ld.description };
}
// no list anywhere inside a paragraph or a heading (the GRE-5 list bug)
const NESTED_LIST = /<(p|h[1-6])\b[^>]*>(?:(?!<\/\1>)[\s\S])*?<(ul|ol)\b/i;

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
    assert.ok(posts[n].description.startsWith(EDITOR_MARK), 'an edited Save carries the editor mark');
    const d = posts[n].description.slice(EDITOR_MARK.length);
    // Chrome keeps typed runs of spaces as alternating &nbsp; / space, so they survive on the board too
    assert.match(d, /^<p>We need <b>solar<\/b> engineers<\/p>\n<p>Second&nbsp; &nbsp;para<br>same para<\/p>\n<ul><li>Item one<\/li><li>Item two<\/li><\/ul>$/, d);
  });

  for (const id of ['ie:1', 'ie:2', 'ie:4']) {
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
      assert.equal(puts[n].description, { 'ie:1': TRICKY, 'ie:2': PLAIN, 'ie:4': CRLF }[id]);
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
    assert.ok(puts[n].description.startsWith(EDITOR_MARK), 'an edited Save carries the editor mark');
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

  // ---- Editor v2 (9 Dec 2026): one case per item; each checks the box, the saved description and the public page ----
  async function freshBox() {
    await page.click('#new-job');
    await page.click('#desc-editor');
  }
  async function saveNew() {
    await page.fill('input[name="title"]', 'Solar engineer');
    await page.fill('input[name="employer"]', 'Acme Energy');
    await page.fill('input[name="location"]', 'Cork');
    await makeValid(page);
    await page.evaluate(() => { document.getElementById('msg').textContent = ''; });
    const n = posts.length;
    await page.click('#job-form button[type="submit"]');
    await page.waitForFunction(() => document.getElementById('msg').textContent.length > 0);
    assert.equal(posts.length, n + 1, 'saved: ' + await page.textContent('#msg'));
    const saved = posts[n].description;
    assert.ok(saved.startsWith(EDITOR_MARK), 'an edited Save carries the editor mark');
    return saved.slice(EDITOR_MARK.length);
  }
  const selectText = (from, to) => page.evaluate(([a, b]) => { // select characters a..b of the box's visible text
    const ed = document.getElementById('desc-editor');
    const w = document.createTreeWalker(ed, NodeFilter.SHOW_TEXT);
    const r = document.createRange();
    let at = 0; let startSet = false;
    for (let n = w.nextNode(); n; n = w.nextNode()) {
      const len = n.nodeValue.length;
      if (!startSet && a < at + len) { r.setStart(n, a - at); startSet = true; }
      if (b <= at + len) { r.setEnd(n, b - at); break; }
      at += len;
    }
    const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
  }, [from, to]);
  const pressed = (k) => page.$eval(`#desc-tools button[data-fmt="${k}"]`, (b) => b.getAttribute('aria-pressed'));

  await t.test('v2 item 1: underline (Ctrl+U) is kept in the box, the saved HTML and the public page; JSON-LD drops it', async () => {
    await freshBox();
    await page.keyboard.type('Please read this guide');
    await selectText(12, 16); // "this"
    await page.keyboard.press(mod + '+u');
    assert.match(await boxHtml(page), /^(<p>)?Please read <u>this<\/u> guide(<\/p>)?$/, 'box: the word is underlined');
    const d = await saveNew();
    assert.equal(d, '<p>Please read <u>this</u> guide</p>', 'saved HTML keeps <u>');
    const v = await publicView(d);
    assert.match(v.html, /<p>Please read <u>this<\/u> guide<\/p>/, 'public page keeps <u>');
    assert.equal(v.ld, '<p>Please read this guide</p>', 'JSON-LD: underline stripped to plain text');
  });

  await t.test('v2 item 2: Heading makes an <h3>, toggles back to a paragraph; public keeps h3, JSON-LD gets a bold paragraph', async () => {
    await freshBox();
    await page.keyboard.type('About the team');
    await page.click('#desc-tools button[data-fmt="h"]');
    assert.match(await boxHtml(page), /^<h3>About the team<\/h3>$/, 'box: the line is a heading');
    assert.equal(await pressed('h'), 'true', 'Heading shows pressed in a heading');
    await page.keyboard.press('End');
    await page.keyboard.press('Enter');
    await page.keyboard.type('We build onshore wind farms across Munster and Leinster.');
    assert.equal(await pressed('h'), 'false', 'Enter after a heading starts a normal paragraph');
    await page.keyboard.press('Enter');
    await page.keyboard.type('Not a heading after all');
    await page.click('#desc-tools button[data-fmt="h"]');
    assert.match(await boxHtml(page), /<h3>Not a heading after all<\/h3>$/);
    await page.click('#desc-tools button[data-fmt="h"]');
    assert.equal(await boxHtml(page), '<h3>About the team</h3><p>We build onshore wind farms across Munster and Leinster.</p><p>Not a heading after all</p>', 'box: the second click turns it back into a paragraph');
    assert.equal(await pressed('h'), 'false');
    const d = await saveNew();
    assert.equal(d, '<h3>About the team</h3>\n<p>We build onshore wind farms across Munster and Leinster.</p>\n<p>Not a heading after all</p>');
    const v = await publicView(d);
    assert.match(v.html, /<h3>About the team<\/h3>/, 'public page keeps the h3');
    assert.match(v.ld, /^<p><strong>About the team<\/strong><\/p>/, 'JSON-LD: the heading is a bold paragraph');
    assert.doesNotMatch(v.ld, /<h\d/i, 'JSON-LD: no heading tags');
  });

  await t.test('v2 item 3: Clear formatting removes bold, italic and underline from the selection only', async () => {
    await freshBox();
    await page.keyboard.type('Keep this plain please');
    await page.keyboard.press(mod + '+a');
    await page.click('#desc-tools button[data-fmt="b"]');
    await page.click('#desc-tools button[data-fmt="i"]');
    await page.keyboard.press(mod + '+u');
    assert.equal(await pressed('b'), 'true', 'Bold shows pressed on bold text');
    assert.equal(await pressed('i'), 'true', 'Italic shows pressed on italic text');
    await selectText(5, 15); // "this plain"
    await page.click('#desc-tools button[data-fmt="clear"]');
    const plainRun = await page.evaluate(() => {
      const ed = document.getElementById('desc-editor');
      const w = document.createTreeWalker(ed, NodeFilter.SHOW_TEXT);
      for (let n = w.nextNode(); n; n = w.nextNode()) if (n.nodeValue.includes('this plain')) {
        for (let p = n.parentNode; p && p !== ed; p = p.parentNode) if (/^(B|STRONG|I|EM|U|SPAN)$/.test(p.nodeName)) return p.nodeName;
        return 'none';
      }
      return 'missing';
    });
    assert.equal(plainRun, 'none', 'box: the cleared words have no formatting left');
    assert.equal(await boxText(page), 'Keep this plain please');
    assert.equal(await pressed('b'), 'false', 'Bold no longer pressed on the cleared words');
    const d = await saveNew();
    assert.match(d, /^<p>(?:<[biu]>){3}Keep (?:<\/[biu]>){3}this plain(?:<[biu]>){3} please(?:<\/[biu]>){3}<\/p>$/, 'saved: formatted, plain, formatted');
    for (const tg of ['b', 'i', 'u']) assert.equal((d.match(new RegExp('<' + tg + '>', 'g')) || []).length, 2, 'two <' + tg + '> runs');
    const v = await publicView(d);
    assert.ok(v.html.includes(d.replace(/^<p>|<\/p>$/g, '')), 'public page shows the same runs');
    assert.doesNotMatch(v.ld, /<u>/, 'JSON-LD: no underline');
  });

  await t.test('v2 item 4: emoji from the picker and typed natively survive byte-exact to the public page', async () => {
    await freshBox();
    await page.keyboard.type('Great team');
    await page.click('#desc-tools button[data-fmt="emoji"]');
    assert.equal(await page.$eval('#desc-emoji', (e) => e.hidden), false, 'picker open');
    assert.equal(await page.$eval('#desc-tools button[data-fmt="emoji"]', (b) => b.getAttribute('aria-expanded')), 'true');
    assert.equal(await page.evaluate(() => document.activeElement.getAttribute('aria-label')), 'Thumbs up', 'focus moves into the picker');
    assert.equal(await page.$$eval('#desc-emoji button', (bs) => bs.filter((b) => b.getAttribute('aria-label')).length), 16, '16 named emoji');
    await page.keyboard.press('Escape');
    assert.equal(await page.$eval('#desc-emoji', (e) => e.hidden), true, 'Escape closes the picker');
    assert.equal(await page.evaluate(() => document.activeElement.getAttribute('data-fmt')), 'emoji', 'focus returns to the Emoji button');
    await page.keyboard.press('Enter'); // reopen from the keyboard
    await page.keyboard.press('ArrowRight');
    await page.keyboard.press('Enter'); // the second emoji, inserted at the caret
    assert.equal(await page.$eval('#desc-emoji', (e) => e.hidden), true, 'picking closes the picker');
    await page.keyboard.type(' and ');
    await page.click('#desc-tools button[data-fmt="emoji"]');
    await page.click('#desc-emoji button[aria-label="Recycling symbol"]');
    await page.keyboard.type(' \u{1F469}‍\u{1F52C} \u{1F1EE}\u{1F1EA}'); // typed natively: a ZWJ sequence and a flag
    const want = 'Great team\u{1F600} and ♻️ \u{1F469}‍\u{1F52C} \u{1F1EE}\u{1F1EA}';
    assert.equal(await boxText(page), want, 'box: every emoji in place');
    const d = await saveNew();
    assert.equal(d.replace(/&nbsp;/g, ' '), '<p>' + want + '</p>', 'saved: the emoji characters themselves');
    assert.doesNotMatch(d, /&#/, 'no numeric entities');
    const v = await publicView(d);
    for (const e of ['\u{1F600}', '♻️', '\u{1F469}‍\u{1F52C}', '\u{1F1EE}\u{1F1EA}']) {
      assert.ok(v.html.includes(e), 'public page has the emoji byte-exact (' + [...e].map((c) => c.codePointAt(0).toString(16)).join('-') + ')');
      assert.ok(v.ld.includes(e), 'JSON-LD has the emoji');
    }
    assert.ok(v.html.replace(/&nbsp;/g, ' ').includes(want), 'public page: the whole line byte-exact');
  });

  await t.test('v2 item 5: a character count under the box (visible text, emoji count once); the limit is unchanged', async () => {
    await freshBox();
    const count = () => page.textContent('#desc-count');
    assert.equal(await count(), '0 characters');
    assert.match(await page.$eval('#desc-editor', (e) => e.getAttribute('aria-describedby')), /\bdesc-count\b/, 'the count describes the box');
    await page.keyboard.type('Solar \u{1F331}');
    assert.equal(await count(), '7 characters', 'an emoji counts as one character');
    await page.keyboard.press('Enter');
    await page.keyboard.type('ab');
    assert.equal(await count(), '9 characters', 'a paragraph break is not a visible character');
    const d = await saveNew();
    assert.equal(d, '<p>Solar \u{1F331}</p>\n<p>ab</p>', 'the count is never saved');
    const v = await publicView(d);
    assert.ok(v.html.includes('<p>Solar \u{1F331}</p>'), 'public page shows the text');
    assert.doesNotMatch(v.html, /\d characters/, 'the count is not on the public page');
    await page.click('#jobs tr:has-text("Solar lead ie:2") button:has-text("Edit")');
    assert.equal(await count(), '51 characters', 'a loaded job is counted (plain text, runs of spaces show as one)');
    await freshBox();
    await page.evaluate(() => document.execCommand('insertText', false, 'a'.repeat(20001)));
    assert.equal(await count(), '20,001 characters');
    await page.fill('input[name="title"]', 'Solar engineer');
    await page.fill('input[name="employer"]', 'Acme Energy');
    await page.fill('input[name="location"]', 'Cork');
    await makeValid(page);
    const n = posts.length;
    await page.click('#job-form button[type="submit"]');
    await page.waitForFunction(() => /Not saved/.test(document.getElementById('msg').textContent));
    assert.match(await page.textContent('#msg'), /over the 20,000 limit/, 'the 20,000 hard limit still refuses');
    assert.equal(posts.length, n, 'nothing posted');
  });

  await t.test('v2 item 6: the List button never nests a list (or the paragraphs after it) inside a paragraph', async () => {
    await freshBox();
    await page.keyboard.type('First para');
    await page.keyboard.press('Enter');
    await page.click('#desc-tools button[data-fmt="ul"]');
    assert.equal(await pressed('ul'), 'true', 'Bulleted list shows pressed in a list');
    await page.keyboard.type('Item one');
    await page.keyboard.press('Enter');
    await page.keyboard.type('Item two');
    await page.keyboard.press('Enter');
    await page.keyboard.press('Enter'); // out of the list
    await page.keyboard.type('After para');
    await page.keyboard.press('Enter');
    await page.keyboard.type('More text');
    await page.keyboard.press('Enter');
    await page.keyboard.type('Third');
    await page.keyboard.press(mod + '+Shift+Digit7'); // the numbered-list shortcut on a typed line, straight after typing ...
    await page.keyboard.press('Enter');
    await page.keyboard.type('Fourth'); // ... keeps the caret at the end of the line
    await selectText(26, 45); // "After para" + "More text": two existing paragraphs
    await page.click('#desc-tools button[data-fmt="ul"]');
    const nested = await page.$$eval('#desc-editor p ul, #desc-editor p ol, #desc-editor h3 ul, #desc-editor h3 ol, #desc-editor p p', (x) => x.length);
    assert.equal(nested, 0, 'box: no list (or paragraph) inside a paragraph or heading');
    assert.equal(await boxText(page).then((s) => s.replace(/\n+/g, '|')), 'First para|Item one|Item two|After para|More text|Third|Fourth');
    const d = await saveNew();
    // the two paragraphs right under a bulleted list join that list (as in Docs or Word); none is left inside a <p>
    assert.equal(d, '<p>First para</p>\n<ul><li>Item one</li><li>Item two</li><li>After para</li><li>More text</li></ul>\n<ol><li>Third</li><li>Fourth</li></ol>');
    assert.doesNotMatch(d, NESTED_LIST, 'saved: no list inside a paragraph');
    const v = await publicView(d);
    assert.match(v.html, /<ul>\s*<li>Item one<\/li>\s*<li>Item two<\/li>\s*<li>After para<\/li>\s*<li>More text<\/li>\s*<\/ul>/);
    assert.match(v.html, /<ol>\s*<li>Third<\/li>\s*<li>Fourth<\/li>\s*<\/ol>/);
    assert.doesNotMatch(v.html, NESTED_LIST, 'public page: no list inside a paragraph');
  });

  await t.test('v2 item 7: every button is a labelled, focusable button with its shortcut in the title; toggles carry aria-pressed', async () => {
    const info = await page.$$eval('#desc-tools button', (bs) => bs.map((b) => ({
      k: b.getAttribute('data-fmt'), label: b.getAttribute('aria-label'), title: b.title, tab: b.tabIndex, pressed: b.getAttribute('aria-pressed'),
    })));
    assert.deepEqual(info.map((b) => b.k), ['b', 'i', 'h', 'ul', 'ol', 'a', 'clear', 'emoji', 'undo', 'redo']);
    for (const b of info) {
      assert.ok(b.label && b.tab === 0, b.k + ': labelled and in the tab order');
      assert.match(b.title, /\((Ctrl|also )[^)]+\)$/, b.k + ': the title shows the shortcut');
      assert.equal(b.pressed !== null, ['b', 'i', 'h', 'ul', 'ol'].includes(b.k), b.k + ': aria-pressed only on toggles');
    }
    await freshBox();
    await page.keyboard.type('Heading by keyboard');
    await page.keyboard.press(mod + '+Alt+Digit2');
    assert.equal(await boxHtml(page), '<h3>Heading by keyboard</h3>', 'Ctrl+Alt+2 makes a heading');
    await page.keyboard.press('Shift+Tab'); // from the box back into the toolbar
    assert.equal(await page.evaluate(() => document.activeElement.getAttribute('data-fmt')), 'redo', 'Shift+Tab from the box reaches the toolbar');
    await page.keyboard.press('Shift+Tab');
    assert.equal(await page.evaluate(() => document.activeElement.getAttribute('data-fmt')), 'undo');
    await page.keyboard.press('Enter'); // a toolbar button works from the keyboard: Undo turns the heading back
    assert.doesNotMatch(await boxHtml(page), /<h3>/, 'Undo from the keyboard undid the heading');
    assert.equal(await boxText(page), 'Heading by keyboard');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'desc-editor', 'a toolbar button hands focus back to the box');
    await page.keyboard.press('Shift+Tab');
    await page.keyboard.press('Enter'); // Redo, from the keyboard too
    assert.equal(await boxHtml(page), '<h3>Heading by keyboard</h3>', 'Redo from the keyboard brings the heading back');
  });

  await t.test('one Ctrl+Z undoes a whole List click (bold, type, List, undo: the box is back to before the List)', async () => {
    // corpus edit simulation, 9 Dec: List on a paragraph runs two native commands, and one Ctrl+Z undid only the second
    await page.click('#jobs tr:has-text("Solar lead ie:2") button:has-text("Edit")');
    const h0 = await boxHtml(page);
    await page.evaluate(() => {
      const ed = document.getElementById('desc-editor');
      const n = document.createTreeWalker(ed, NodeFilter.SHOW_TEXT).nextNode();
      const r = document.createRange(); r.setStart(n, 4); r.collapse(true);
      ed.focus(); const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
    });
    await page.click('#desc-tools button[data-fmt="b"]');
    await page.keyboard.type('Zq7');
    const h1 = await boxHtml(page);
    assert.match(h1, /<b>Zq7<\/b>/);
    await page.click('#desc-tools button[data-fmt="ul"]');
    const h2 = await boxHtml(page);
    assert.match(h2, /<ul><li>/, 'the line became a list');
    await page.keyboard.press(mod + '+z');
    assert.equal(await boxHtml(page), h1, 'one Ctrl+Z restores the box as it was before List');
    await page.keyboard.press(mod + '+y');
    assert.equal(await boxHtml(page), h2, 'one Ctrl+Y brings the list back');
    await page.click('#desc-tools button[data-fmt="undo"]');
    assert.equal(await boxHtml(page), h1, 'the Undo button also undoes the whole List click');
    await page.click('#desc-tools button[data-fmt="redo"]');
    assert.equal(await boxHtml(page), h2, 'the Redo button redoes it whole');
    await page.keyboard.press(mod + '+z');
    for (let k = 0; k < 8 && (await boxHtml(page)) !== h0; k++) await page.keyboard.press(mod + '+z');
    assert.equal(await boxHtml(page), h0, 'further Ctrl+Z walks back to the loaded job');
  });

  assert.deepEqual(errors, [], 'no page errors');
  await ctx.close();
});
