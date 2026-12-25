// Release B, item B1 (23 Dec 2026): the console job description editor end to end in real Chromium for the two steps
// the GRE-5 browser suite does not drive: PASTE (rich HTML as Word / Google Docs put it on the clipboard, and plain
// text) and REOPEN (save, reload the console, Edit the same job, Save again with no change). Each case also reads the
// saved description back from the public job page. Local mock of /api/admin/jobs for the console; the real Worker
// (makeWorld) for the public page. No network, no database. Skips when Playwright Chromium is not installed.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { consoleHtml, consoleAsset } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/console.js';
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

// Clipboard HTML shaped like a Word / Google Docs copy: styles, classes, spans, a script, an onclick and a javascript: link.
const WORD_HTML = '<meta charset="utf-8"><b style="font-weight:normal" id="docs-internal-guid-1">'
  + '<p class="MsoNormal" style="margin:0;font-family:Calibri"><span style="font-size:11pt">About the <b>wind</b> role</span></p>'
  + '<ul style="margin-top:0"><li style="list-style-type:disc"><span>Site surveys</span></li><li><span>Grid studies</span></li></ul>'
  + '<p><span onclick="alert(1)">Apply <a href="javascript:alert(1)">here</a> or <a href="https://example.com/jobs" style="color:red">online</a></span></p>'
  + '<script>window.__pasted_script_ran = 1</script></b>';

async function startServer() {
  const html = await consoleHtml('ie', 'staff@example.ie').text();
  const js = await consoleAsset('console.js').text();
  const css = await consoleAsset('console.css').text();
  const store = new Map(); // id -> job, as the database would hold it
  const jobs = () => [...store.values()];
  let next = 1;
  const server = createServer((req, res) => {
    let body = '';
    req.on('data', (c) => { body += c; });
    req.on('end', () => {
      const url = new URL(req.url, 'http://x');
      const send = (status, type, text) => { res.writeHead(status, { 'Content-Type': type }); res.end(text); };
      if (url.pathname === '/admin/' || url.pathname === '/admin') return send(200, 'text/html; charset=utf-8', html);
      if (url.pathname === '/admin/console.js') return send(200, 'text/javascript', js);
      if (url.pathname === '/admin/console.css') return send(200, 'text/css', css);
      if (req.method === 'GET' && url.pathname === '/api/admin/jobs') return send(200, 'application/json', JSON.stringify({ jobs: jobs(), total: store.size, next_offset: null }));
      if (req.method === 'POST' && url.pathname === '/api/admin/jobs') {
        const b = JSON.parse(body);
        const id = 'ie:' + next++;
        store.set(id, { ...b, id, version: 1, status: 'live', closing: b.closing || '2027-01-31', sites: ['ie'], url: 'https://example.invalid/j/' + id });
        return send(201, 'application/json', JSON.stringify({ ok: true, id }));
      }
      if (req.method === 'PUT' && url.pathname.startsWith('/api/admin/jobs/')) {
        const id = decodeURIComponent(url.pathname.split('/').pop());
        const b = JSON.parse(body);
        const old = store.get(id);
        store.set(id, { ...old, ...b, id, version: (old ? old.version : 0) + 1 });
        return send(200, 'application/json', '{"ok":true}');
      }
      return send(200, 'application/json', '{}');
    });
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  return { server, base: 'http://127.0.0.1:' + server.address().port, store };
}

let world = null;
let posted = 0;
async function publicHtml(description) {
  world = world || await makeWorld();
  posted += 1;
  const r = await world.fetch(await adminRequest('POST', '/api/admin/jobs', {
    body: validJobBody({ title: 'Release B1 case ' + posted, description, region: regionChoices('ie')[0], workplace: 'office' }),
  }));
  assert.equal(r.status, 201);
  const body = await r.json();
  const res = await world.fetch(new Request('https://greenjobs.ie' + new URL(body.urls[0], 'https://greenjobs.ie').pathname));
  assert.equal(res.status, 200);
  return res.text();
}

test('Release B1: paste from Word/Docs and plain text, save, reload, reopen, save again unchanged, public page', { skip: SKIP }, async (t) => {
  const { server, base, store } = await startServer();
  t.after(() => server.close());
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  await page.goto(base + '/admin/');
  await page.waitForSelector('#desc-editor');
  const mod = process.platform === 'darwin' ? 'Meta' : 'Control';
  const boxHtml = () => page.$eval('#desc-editor', (e) => e.innerHTML);
  const paste = (type, data) => page.evaluate(([ty, d]) => {
    const ed = document.getElementById('desc-editor');
    ed.focus();
    const dt = new DataTransfer();
    dt.setData(ty, d);
    if (ty === 'text/html') dt.setData('text/plain', 'fallback plain text');
    ed.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
  }, [type, data]);
  const fillRequired = async (title) => {
    await page.fill('input[name="title"]', title);
    await page.fill('input[name="employer"]', 'Acme Energy');
    await page.fill('input[name="location"]', 'Cork');
    await page.evaluate(() => {
      const s = document.querySelector('select[name="sector1"]');
      if (!s.value) { const o = Array.from(s.options).find((x) => x.value); if (o) s.value = o.value; }
    });
  };
  const save = async () => {
    await page.evaluate(() => { document.getElementById('msg').textContent = ''; });
    await page.click('#job-form button[type="submit"]');
    await page.waitForFunction(() => /Saved|Not saved|Created|saved/i.test(document.getElementById('msg').textContent));
    return page.textContent('#msg');
  };

  let saved = null;
  await t.test('rich paste keeps paragraphs, bold, list and the https link; drops styles, script, handlers, javascript:', async () => {
    await page.click('#new-job');
    await page.click('#desc-editor');
    await paste('text/html', WORD_HTML);
    const h = await boxHtml();
    assert.match(h, /<b>wind<\/b>/, h);
    assert.match(h, /<ul><li>Site surveys<\/li><li>Grid studies<\/li><\/ul>/, h);
    assert.match(h, /<a href="https:\/\/example\.com\/jobs">online<\/a>/, h);
    assert.doesNotMatch(h, /style=|class=|onclick|javascript:|<script|<span|<meta/i, h);
    assert.equal(await page.evaluate(() => window.__pasted_script_ran), undefined, 'pasted script never runs');
    assert.ok(!(await page.$eval('#desc-editor', (e) => e.innerText)).includes('<'), 'no raw codes in the box');
  });

  await t.test('one Ctrl+Z undoes the whole paste', async () => {
    await page.keyboard.press(mod + '+z');
    assert.equal((await page.$eval('#desc-editor', (e) => e.innerText)).trim(), '', 'paste undone in one step');
    await page.keyboard.press(mod + '+y');
    assert.match(await boxHtml(), /<b>wind<\/b>/, 'redo brings the paste back');
  });

  await t.test('plain-text paste goes in as text, never as markup', async () => {
    await page.click('#desc-editor');
    await page.keyboard.press(mod + '+End');
    await page.keyboard.press('Enter');
    await paste('text/plain', 'Salary 5 < 6 & <b>not bold</b>');
    const h = await boxHtml();
    assert.ok(h.includes('Salary 5 &lt; 6 &amp; &lt;b&gt;not bold&lt;/b&gt;'), h);
  });

  await t.test('Save stores allow-listed markup; the public page renders it', async () => {
    await fillRequired('Release B1 wind lead');
    const before = store.size;
    const msg = await save();
    assert.equal(store.size, before + 1, 'created: ' + msg);
    saved = [...store.values()].at(-1);
    const d = saved.description;
    assert.match(d, /<b>wind<\/b>/);
    assert.match(d, /<ul><li>Site surveys<\/li><li>Grid studies<\/li><\/ul>/);
    assert.match(d, /<a href="https:\/\/example\.com\/jobs">online<\/a>/);
    assert.match(d, /Salary 5 &lt; 6 &amp; &lt;b&gt;not bold&lt;\/b&gt;/);
    assert.doesNotMatch(d, /style=|class=|onclick|javascript:|<script|<span/i, d);
    const pub = await publicHtml(d);
    assert.match(pub, /<b>wind<\/b>/);
    assert.match(pub, /<li>Site surveys<\/li>/);
    assert.match(pub, /href="https:\/\/example\.com\/jobs"/);
    assert.doesNotMatch(pub, /javascript:alert|__pasted_script_ran|onclick="alert/);
  });

  await t.test('reload, reopen the saved job: same content, no raw codes; Save with no edits is byte-identical', async () => {
    await page.reload();
    await page.waitForSelector('#jobs tr');
    await page.click(`#jobs tr:has-text("Release B1 wind lead") button:has-text("Edit")`);
    const text = await page.$eval('#desc-editor', (e) => e.innerText);
    assert.ok(text.includes('wind') && text.includes('Site surveys') && text.includes('Salary 5 < 6 & <b>not bold</b>'), text);
    assert.ok(!/<p>|<b>wind|&amp;|&lt;/.test(text), 'no raw codes on reopen: ' + JSON.stringify(text));
    const before = saved.description;
    const v = saved.version;
    const msg = await save();
    const now = store.get(saved.id);
    assert.equal(now.version, v + 1, 'saved again: ' + msg);
    assert.equal(now.description, before, 'reopen + Save without edits keeps the description byte-identical');
  });

  await t.test('reopen, edit one word, save: only that word changes', async () => {
    await page.click(`#jobs tr:has-text("Release B1 wind lead") button:has-text("Edit")`);
    await page.click('#desc-editor');
    await page.keyboard.press(mod + '+End');
    await page.keyboard.type(' today');
    const before = store.get(saved.id).description;
    await save();
    const after_ = store.get(saved.id).description;
    assert.notEqual(after_, before);
    assert.equal(after_.replace(' today', ''), before, 'only the typed word was added');
  });

  assert.deepEqual(errors, [], 'no page errors');
  await ctx.close();
});
