// GreenJobs STAGING (staging-gj) real-browser posting journey (J1-POST-001 class), 9 Dec 2026, P0 before the promote.
// Acts like a client posting a job in the staff console and proves the 9 Dec complaints fixed on staging:
//   (1) caret stays after Bold, (2) undo/redo, (3) no raw HTML codes in the editor, (4) paragraphs/spacing/bold/list
//   survive on the PUBLIC job page of BOTH boards, (5) Edit from low in the table brings the form into view, and
//   F29 (Diana): a job cross-posted to IE+UK with Salary currency EUR shows EUR on the UK page too.
//   3f-3l / 4g-4k: real keyboard shortcuts (Ctrl+B/I/U, Ctrl+A/Z, Ctrl+C/X/V, Ctrl+Shift+V, Shift+Enter,
//   Ctrl+Backspace, Shift+Home, Tab) and what each leaves on the public page. INFO rows are observations, never failures.
//
// Usage (Claude cloud session; needs CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID, names only, values never printed):
//   node tests/greenjobs_redesign/staging/editor_journey_staging.mjs
// Exit 0 = every step PASS; 1 = a step FAILED; 2 = missing env / Playwright; 3 = a cloud_release.sh run is live
// (rotating its token mid-release breaks that release's smoke); 5 = token rotate/acceptance failed.
//
// Auth (same as cloud_release.sh + smoke.py): uses GREENJOBS_SMOKE_ACCESS_CLIENT_ID/_SECRET; only with the opt-in
// GREENJOBS_ALLOW_STAGING_TOKEN_ROTATE=<id> (15 Dec) does it rotate the STAGING-ONLY Access service token 89e14512-... and keeps the
// new pair in this process's memory only (never printed, logged, written or exported). The pair is attached ONLY to
// requests for /api/admin/* on the two staging-gj board hosts (where staging Access sits; access=board_service_token).
// The Worker serves the console HTML (/admin/) to STAFF identities only (index.js SERVICE_SCOPES: a service token may
// list, create, read and close jobs, nothing else), so the browser loads the console page, console.js and console.css
// from THIS checkout's platform_worker build (consoleHtml/consoleAsset, the code the release deploys) at the staging
// /admin/ URL, and every API call it makes goes to the real staging Worker. Public job pages are fetched as a visitor.
// Production is never touched: only the hosts below are contacted.
// Cleanup always runs (finally): every job this run created, and any leftover "QA journey test - delete" job, is closed.
import { createRequire } from 'node:module';
import { execFileSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { consoleHtml, consoleAsset } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/console.js';

const BOARDS = { ie: 'https://greenjobs-gj-stg-ie.pages.dev', uk: 'https://greenjobs-gj-stg-uk.pages.dev' };
const WORKERS = ['greenjobs-platform-staging.greenjobs.workers.dev', 'greenjobs-platform-staging-uk.greenjobs.workers.dev'];
const STAGING_HOSTS = new Set([...Object.values(BOARDS).map((u) => new URL(u).hostname), ...WORKERS]);
const STG_TOKEN_ID = '89e14512-6005-4bfa-8f6e-3b243db08595'; // staging-gj ONLY (cloud_release.sh STG_TOKEN_ID)
const PREFIX = 'QA journey test - delete';
const RUN = new Date().toISOString().replace(/[-:]/g, '').slice(0, 15) + 'Z';
const TITLE = `${PREFIX} ${RUN}`;
const T0 = Date.now();

const results = [];
// ok: true/false = PASS/FAIL, null = SKIP, 'info' = INFO (an observation row: recorded, never a failure)
const rec = (step, ok, detail = '') => { results.push({ step, ok: ok === null || ok === 'info' ? ok : Boolean(ok), detail: String(detail).slice(0, 200) }); return ok === 'info' ? true : Boolean(ok); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function report() {
  const w = Math.max(...results.map((r) => r.step.length), 4);
  console.log(`\nGreenJobs staging-gj posting journey, run ${RUN}, ${((Date.now() - T0) / 1000).toFixed(0)}s`);
  console.log('STEP'.padEnd(w) + '  RESULT  DETAIL');
  for (const r of results) console.log(r.step.padEnd(w) + '  ' + (r.ok === null ? 'SKIP' : r.ok === 'info' ? 'INFO' : r.ok ? 'PASS' : 'FAIL').padEnd(6) + '  ' + r.detail);
  const fails = results.filter((r) => r.ok === false).length;
  console.log(`${results.filter((r) => r.ok === true).length} PASS, ${fails} FAIL, ${results.filter((r) => r.ok === 'info').length} INFO, ${results.filter((r) => r.ok === null).length} SKIP`);
  return fails;
}

// ---- 0. refuse while a release runs; rotate the staging-only token (memory only)
function releaseRunning() {
  try { return execFileSync('pgrep', ['-f', 'cloud_release.sh'], { encoding: 'utf8' }).trim().split('\n').filter(Boolean).length > 0; } catch { return false; }
}
if (releaseRunning()) { console.error('refusing: a cloud_release.sh run is in progress; rotating the staging token now would break its smoke. Re-run after it ends.'); process.exit(3); }
for (const n of ['CLOUDFLARE_API_TOKEN', 'CLOUDFLARE_ACCOUNT_ID']) if (!process.env[n]) { console.error(`refusing: ${n} is not set`); process.exit(2); }
const require = createRequire(import.meta.url);
let pw = null;
for (const m of ['playwright', '/opt/node-tools/node_modules/playwright', '/opt/node22/lib/node_modules/playwright']) { try { pw = require(m); break; } catch { /* next */ } }
if (!pw) { console.error('refusing: Playwright not installed'); process.exit(2); }

async function rotate() {
  const url = `https://api.cloudflare.com/client/v4/accounts/${process.env.CLOUDFLARE_ACCOUNT_ID}/access/service_tokens/${STG_TOKEN_ID}/rotate`;
  for (const wait of [30, 60, 120, 0]) {
    let body = null;
    try {
      const r = await fetch(url, { method: 'POST', headers: { Authorization: `Bearer ${process.env.CLOUDFLARE_API_TOKEN}` } });
      body = await r.json().catch(() => null);
    } catch { body = null; }
    const codes = (body && body.errors || []).map((e) => e.code);
    if (body && body.result && body.result.client_secret) return { id: body.result.client_id, secret: body.result.client_secret };
    if (body && !codes.includes(971)) return { error: `rotate refused (codes ${codes.join(',') || 'none'})` };
    if (wait) { console.log(`Cloudflare throttle/network error on rotate; retrying in ${wait}s`); await sleep(wait * 1000); }
  }
  return { error: 'rotate kept failing (971/network)' };
}
// 15 Dec (operator): a per-run rotate also invalidated the pair stored in the GitHub staging-gj environment (about 50
// rotations in 7 days). Use the pair from the environment; rotate only on an explicit opt-in naming this token id.
const envPair = process.env.GREENJOBS_SMOKE_ACCESS_CLIENT_ID && process.env.GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET;
if (!envPair && process.env.GREENJOBS_ALLOW_STAGING_TOKEN_ROTATE !== STG_TOKEN_ID) {
  console.error('refusing: set GREENJOBS_SMOKE_ACCESS_CLIENT_ID/_SECRET (no rotation by default; opt in with GREENJOBS_ALLOW_STAGING_TOKEN_ROTATE=<token id>)');
  process.exit(2);
}
const tok = envPair ? { id: process.env.GREENJOBS_SMOKE_ACCESS_CLIENT_ID, secret: process.env.GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET } : await rotate();
if (tok.error) { console.error('refusing: staging-gj service token ' + tok.error); process.exit(5); }
const accessHeaders = () => ({ 'CF-Access-Client-Id': tok.id, 'CF-Access-Client-Secret': tok.secret });
async function adminFetch(site, method, path, body) {
  const base = BOARDS[site];
  const h = { ...accessHeaders(), Origin: base, Accept: 'application/json' };
  if (method !== 'GET') { h['Content-Type'] = 'application/json'; h['Idempotency-Key'] = randomUUID(); }
  try {
    const r = await fetch(base + path, { method, headers: h, body: body ? JSON.stringify(body) : undefined, redirect: 'manual' });
    return { status: r.status, data: await r.json().catch(() => ({})) };
  } catch (e) { return { status: 0, data: { error: e.cause?.code || 'network' } }; }
}
{ // a fresh token takes a few seconds to reach Access (cloud_release.sh waits up to 12 x 8 s)
  let a = 0, b = 0;
  for (let i = 0; i < 12; i++) {
    a = (await adminFetch('ie', 'GET', '/api/admin/jobs?limit=1')).status; b = (await adminFetch('uk', 'GET', '/api/admin/jobs?limit=1')).status;
    if (a === 200 && b === 200) break; await sleep(8000);
  }
  if (!rec('0 token accepted (IE/UK admin 200)', a === 200 && b === 200, `IE ${a}, UK ${b}`)) { report(); process.exit(5); }
}

const created = new Set(); // job ids this run created (one per board)
async function closeLeftovers() { // idempotent re-runs: close anything an earlier run left behind
  let n = 0;
  for (const site of ['ie', 'uk']) {
    const r = await adminFetch(site, 'GET', `/api/admin/jobs?limit=50&offset=0&q=${encodeURIComponent(PREFIX)}&status=`);
    for (const j of (r.data.jobs || [])) {
      if (String(j.title || '').startsWith(PREFIX) && j.status !== 'closed' && !created.has(j.id)) {
        const c = await adminFetch(site, 'POST', `/api/admin/jobs/${encodeURIComponent(j.id)}/close`); if (c.status === 200) n++;
      }
    }
  }
  return n;
}
rec('0 leftover QA jobs closed before start', true, `${await closeLeftovers()} closed`);

const browser = await pw.chromium.launch();
const errors = [];
try {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  await ctx.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: BOARDS.ie }); // Ctrl+C/X/V and the rich-paste setup
  // the access pair rides ONLY on /api/admin/* to the staging board hosts; the console shell comes from this build
  const shell = {
    html: await (await consoleHtml('ie', 'qa-journey@staging.invalid')).text(),
    js: await consoleAsset('console.js').text(), css: await consoleAsset('console.css').text(),
  };
  await ctx.route('**/*', async (route) => {
    const u = new URL(route.request().url());
    if (!STAGING_HOSTS.has(u.hostname)) return u.protocol === 'data:' ? route.continue() : route.abort(); // nothing else is contacted
    if (u.origin === BOARDS.ie && (u.pathname === '/admin/' || u.pathname === '/admin')) return route.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: shell.html });
    if (u.origin === BOARDS.ie && u.pathname === '/admin/console.js') return route.fulfill({ status: 200, contentType: 'text/javascript', body: shell.js });
    if (u.origin === BOARDS.ie && u.pathname === '/admin/console.css') return route.fulfill({ status: 200, contentType: 'text/css', body: shell.css });
    if (u.origin in { [BOARDS.ie]: 1, [BOARDS.uk]: 1 } && u.pathname.startsWith('/api/admin/')) return route.continue({ headers: { ...route.request().headers(), ...accessHeaders() } });
    return route.continue();
  });
  const page = await ctx.newPage();
  page.on('pageerror', (e) => errors.push(String(e).slice(0, 120)));
  page.on('dialog', (d) => d.accept());
  const mod = process.platform === 'darwin' ? 'Meta' : 'Control';
  const boxText = () => page.$eval('#desc-editor', (e) => e.innerText);
  const boxHtml = () => page.$eval('#desc-editor', (e) => e.innerHTML);

  // ---- 2. console, new job on both boards, EUR, salary from/to
  await page.goto(BOARDS.ie + '/admin/');
  const listed = await page.waitForSelector('#jobs tr', { timeout: 30000 }).then(() => true).catch(() => false);
  rec('2a console loads the real staging jobs list', listed, listed ? `${await page.$$eval('#jobs tr', (r) => r.length)} rows` : 'no rows in 30s: ' + await page.textContent('#msg').catch(() => ''));
  await page.click('#new-job');
  await page.check('input[name="site_ie"]'); await page.check('input[name="site_uk"]');
  await page.fill('input[name="title"]', TITLE);
  await page.fill('input[name="employer"]', 'QA Journey Test Ltd');
  await page.fill('input[name="location"]', 'Dublin');
  await page.evaluate(() => { const s = document.querySelector('select[name="sector1"]'); const o = Array.from(s.options).find((x) => x.value); if (o) s.value = o.value; });
  await page.fill('input[name="sal_min"]', '45000'); await page.fill('input[name="sal_max"]', '55000');
  const hasCur = (await page.$('select[name="currency"]')) !== null;
  if (hasCur) await page.selectOption('select[name="currency"]', 'EUR');
  rec('2b Salary currency select present, EUR chosen (F29)', hasCur && (await page.$eval('select[name="currency"]', (s) => s.value)) === 'EUR', hasCur ? 'EUR' : 'no currency select on the form');
  await page.selectOption('select[name="apply_mode"]', 'link'); // no applications or inbox mail from a QA job
  await page.fill('input[name="apply_url"]', 'https://example.com/apply');

  // ---- 3. the description editor, as a person
  await page.click('#desc-editor');
  await page.keyboard.type('We need solar engineers in Dublin. The team builds wind farms.');
  const r0 = await page.evaluate(() => { // where "solar" sits on screen, so a real double-click selects it
    const ed = document.getElementById('desc-editor'); const n = document.createTreeWalker(ed, NodeFilter.SHOW_TEXT).nextNode();
    const i = n.data.indexOf('solar'); const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + 5); const b = r.getBoundingClientRect();
    return { x: b.left + b.width / 2, y: b.top + b.height / 2 };
  });
  await page.mouse.dblclick(r0.x, r0.y);
  const sel = await page.evaluate(() => String(window.getSelection()).trim());
  await page.click('#desc-tools button[data-fmt="b"]');
  const bolded = /<(b|strong)>solar<\/(b|strong)>/.test(await boxHtml());
  const before = await page.evaluate(() => { const r = window.getSelection().getRangeAt(0); const p = document.createRange(); p.selectNodeContents(document.getElementById('desc-editor')); p.setEnd(r.endContainer, r.endOffset); return p.toString(); });
  rec('3a double-click selects a middle word; Bold makes it bold', sel === 'solar' && bolded, `selected ${JSON.stringify(sel)}, bold ${bolded}`);
  await page.keyboard.press('ArrowRight');
  await page.keyboard.type(' PV');
  const t1 = await boxText();
  rec('3b caret stays at the word after Bold (complaint 1)', before === 'We need solar' && t1.startsWith('We need solar PV engineers in Dublin.'), `caret before ${JSON.stringify(before)}; text ${JSON.stringify(t1.slice(0, 40))}`);
  await page.keyboard.press(mod + '+z'); const tu = await boxText();
  await page.keyboard.press(mod + '+y'); const tr = await boxText();
  rec('3c Ctrl+Z undoes, Ctrl+Y redoes (complaint 2)', !tu.includes('solar PV') && tu.startsWith('We need solar engineers') && tr === t1, `undo ${JSON.stringify(tu.slice(0, 30))}; redo same as before: ${tr === t1}`);
  await page.keyboard.press(mod + '+End');
  await page.keyboard.press('Enter');
  await page.keyboard.type('You will lead site surveys across Ireland and the UK.');
  await page.keyboard.press('Enter');
  await page.click('#desc-tools button[data-fmt="ul"]');
  await page.keyboard.type('Grid studies'); await page.keyboard.press('Enter'); await page.keyboard.type('Planning reports');
  const t2 = await boxText(); const h2 = await boxHtml();
  rec('3d new paragraph + 2-item list built in the editor', /<ul><li>Grid studies<\/li><li>Planning reports<\/li><\/ul>/.test(h2) && t2.includes('You will lead'), `${(h2.match(/<li>/g) || []).length} li`);
  rec('3e no raw "<" or "&lt;" visible in the editor (complaint 3)', !t2.includes('<') && !t2.includes('&lt;') && !t2.includes('&amp;'), `${t2.length} chars visible`);

  // ---- 3f-3n. real keyboard shortcuts (Playwright keyboard.press, as a person types them). Each word is selected by a
  // real double-click; public-page proof of B / I / U / Ctrl+Shift+V / Shift+Enter is in 4g-4k below.
  const wordAt = (w) => page.evaluate((word) => { // on-screen centre of the first text occurrence of `word` in the box
    const ed = document.getElementById('desc-editor'); const tw = document.createTreeWalker(ed, NodeFilter.SHOW_TEXT);
    for (let n = tw.nextNode(); n; n = tw.nextNode()) {
      const i = n.data.indexOf(word); if (i < 0) continue;
      n.parentElement.scrollIntoView({ block: 'center' });
      const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + word.length); const b = r.getBoundingClientRect();
      return { x: b.left + b.width / 2, y: b.top + b.height / 2 };
    }
    return null;
  }, w);
  const pickWord = async (w) => { const p = await wordAt(w); if (!p) return ''; await page.mouse.dblclick(p.x, p.y); return page.evaluate(() => String(window.getSelection()).trim()); };
  const blockOf = (w) => page.evaluate((word) => { // outerHTML of the innermost p/li/div holding `word` (the box can nest blocks)
    const hits = Array.from(document.querySelectorAll('#desc-editor p, #desc-editor li, #desc-editor div')).filter((e) => e.textContent.includes(word));
    return hits.length ? hits[hits.length - 1].outerHTML : ''; // document order: the last hit is the deepest
  }, w);
  const P3 = 'Shortcuts: alpha bravo charlie delta echo foxtrot golf.';
  await page.keyboard.press('Enter'); await page.keyboard.press('Enter'); // empty list item + Enter = out of the list
  await page.keyboard.type(P3);
  const s1 = await pickWord('alpha'); await page.keyboard.press('Control+b');
  const kb1 = await blockOf('alpha');
  const kbB = /<(b|strong)>alpha<\/(b|strong)>/.test(kb1);
  const s2 = await pickWord('bravo'); await page.keyboard.press('Control+i');
  const kbI = /<(i|em)>bravo<\/(i|em)>/.test(await blockOf('bravo'));
  const s3 = await pickWord('charlie'); await page.keyboard.press('Control+u');
  const kbU = await page.evaluate(() => Array.from(document.querySelectorAll('#desc-editor u')).map((e) => e.textContent));
  rec('3f Ctrl+B / Ctrl+I / Ctrl+U on a double-clicked word (editor)', s1 === 'alpha' && s2 === 'bravo' && s3 === 'charlie' && kbB && kbI, `selected ${s1}/${s2}/${s3}; editor <b>alpha ${kbB}, <i>bravo ${kbI}, <u> ${JSON.stringify(kbU)}`);

  // Ctrl+A then typing replaces everything; Ctrl+Z restores it
  const hA = await boxHtml();
  await page.keyboard.press('Control+a'); await page.keyboard.type('Replaced');
  const tA = await boxText();
  let undos = 0, hZ = '';
  for (; undos < 3; undos++) { hZ = await boxHtml(); if (hZ === hA) break; await page.keyboard.press('Control+z'); }
  hZ = await boxHtml();
  rec('3g Ctrl+A + typing replaces all text; Ctrl+Z restores', tA.trim() === 'Replaced' && hZ === hA, `after typing ${JSON.stringify(tA.trim().slice(0, 20))}; restored ${hZ === hA} after ${undos} Ctrl+Z`);

  // Ctrl+C / Ctrl+X / Ctrl+V round-trip a word inside the editor (paste goes through the allow-list paste handler)
  const sc = await pickWord('delta'); await page.keyboard.press('Control+c');
  await page.keyboard.press('End'); await page.keyboard.type(' '); await page.keyboard.press('Control+v');
  const sx = await pickWord('echo'); await page.keyboard.press('Control+x');
  const tX = (await page.evaluate(() => { const b = Array.from(document.querySelectorAll('#desc-editor > *')).find((c) => c.textContent.includes('foxtrot')); return b ? b.textContent : ''; })).replace(/\s+/g, ' ');
  await page.keyboard.press('End'); await page.keyboard.type(' '); await page.keyboard.press('Control+v');
  const tV = (await page.evaluate(() => { const b = Array.from(document.querySelectorAll('#desc-editor > *')).find((c) => c.textContent.includes('foxtrot')); return b ? b.textContent : ''; })).replace(/\s+/g, ' ').trim();
  const nOf = (t, w) => t.split(w).length - 1;
  rec('3h Ctrl+C / Ctrl+X / Ctrl+V round-trip a word in the editor', sc === 'delta' && sx === 'echo' && !tX.includes('echo') && nOf(tV, 'delta') === 2 && nOf(tV, 'echo') === 1 && tV.endsWith('delta echo'), `after cut ${JSON.stringify(tX.slice(-40))}; after pastes ${JSON.stringify(tV.slice(-40))}`);

  // Ctrl+Shift+V (paste as plain text) of rich HTML put on the clipboard: no formatting kept
  const wrote = await page.evaluate(async () => {
    try {
      const html = '<p><b>RichBold</b> <i>RichItal</i> <a href="https://example.com/x">RichLink</a></p>';
      await navigator.clipboard.write([new ClipboardItem({ 'text/html': new Blob([html], { type: 'text/html' }), 'text/plain': new Blob(['RichBold RichItal RichLink'], { type: 'text/plain' }) })]);
      return 'ok';
    } catch (e) { return String(e).slice(0, 60); }
  });
  await page.keyboard.type(' '); await page.keyboard.press('Control+Shift+v');
  const hP = await blockOf('foxtrot');
  const richTagged = /<(b|strong|i|em|a)\b[^>]*>\s*Rich/.test(hP);
  rec('3i Ctrl+Shift+V pastes rich HTML as plain text (editor)', wrote === 'ok' && hP.includes('RichBold RichItal RichLink') && !richTagged, `clipboard write ${wrote}; editor ${JSON.stringify(hP.slice(hP.indexOf('Rich') - 10, hP.indexOf('Rich') + 50))}`);

  // Shift+Enter: a line break inside one paragraph
  await page.keyboard.press('Enter'); await page.keyboard.type('Line one'); await page.keyboard.press('Shift+Enter'); await page.keyboard.type('Line two');
  const hBr = await blockOf('Line one');
  rec('3j Shift+Enter breaks the line inside the paragraph (editor)', /^<p>Line one<br>Line two/.test(hBr), JSON.stringify(hBr.slice(0, 60)));

  // Ctrl+Backspace deletes the word before the caret; Shift+Home selects to the start of the line
  await page.keyboard.type(' zulu'); await page.keyboard.press('Control+Backspace');
  const tBs = await page.evaluate(() => { const b = Array.from(document.querySelectorAll('#desc-editor > *')).find((c) => c.textContent.includes('Line one')); return b ? b.innerText : ''; });
  await page.keyboard.press('Shift+Home'); const sHome = await page.evaluate(() => String(window.getSelection()));
  await page.keyboard.press('End');
  if (/\s$/.test(tBs)) await page.keyboard.press('Backspace'); // the space Ctrl+Backspace leaves behind
  rec('3k Ctrl+Backspace deletes a word; Shift+Home selects the line', !tBs.includes('zulu') && sHome.trim() === 'Line two', `after Ctrl+Backspace ${JSON.stringify(tBs.replace(/\n/g, '|'))}; Shift+Home selected ${JSON.stringify(sHome)}`);

  // Tab: does focus leave the editor (or does it insert a tab)? An observation, never a failure
  const tTab0 = await boxText();
  await page.keyboard.press('Tab');
  const tab = await page.evaluate(() => { const a = document.activeElement; return { inEditor: a && a.id === 'desc-editor', el: a ? (a.id ? '#' + a.id : a.tagName.toLowerCase() + (a.getAttribute('name') ? `[name=${a.getAttribute('name')}]` : a.getAttribute('data-fmt') ? `[data-fmt=${a.getAttribute('data-fmt')}]` : '') + (a.textContent ? ` "${a.textContent.trim().slice(0, 20)}"` : '')) : 'none' }; });
  const tTab1 = await boxText();
  rec('3l Tab in the editor: focus moves? (INFO)', 'info', `focus ${tab.inEditor ? 'STAYS in the editor' : 'LEAVES the editor'} -> ${tab.el}; text changed ${tTab0 !== tTab1}${tTab1.includes('\t') ? ' (tab char inserted)' : ''}`);

  // ---- save (POST /api/admin/jobs to staging)
  const respP = page.waitForResponse((r) => r.url().endsWith('/api/admin/jobs') && r.request().method() === 'POST', { timeout: 30000 }).catch(() => null);
  await page.click('#job-form button[type="submit"]');
  const resp = await respP;
  const saved = resp ? await resp.json().catch(() => ({})) : {};
  for (const id of saved.ids || (saved.id ? [saved.id] : [])) created.add(id);
  const urls = saved.urls || [];
  let postedDesc = ''; try { postedDesc = String((resp && resp.request().postDataJSON() || {}).description || ''); } catch { postedDesc = ''; }
  const around = (h, w, n = 40) => { const i = h.indexOf(w); return i < 0 ? '(absent)' : h.slice(Math.max(0, i - n), i + w.length + n); };
  rec('4a Save creates the job on IE + UK', resp && resp.status() < 300 && created.size === 2 && urls.length === 2, `HTTP ${resp ? resp.status() : 'none'}, ids ${[...created].join(' ')}; msg ${JSON.stringify((await page.textContent('#msg')).slice(0, 60))}`);

  // ---- 4. the public job page on both boards, as a visitor
  const pub = await ctx.newPage();
  for (const url of urls) {
    const site = new URL(url).pathname.split('/')[1];
    let st = 0, waited = 0, lastRender = '-', served = '';
    for (; waited <= 180; waited += 10) {
      const r = await pub.goto(`${url}?qa=${RUN}-${waited}`).catch(() => null); st = r ? r.status() : 0;
      lastRender = r ? (r.headers()['x-gj-render'] || '-') : '-';
      served = r ? await r.text().catch(() => '') : ''; // the Worker's HTML, before the board's main.js runs
      if (st === 200 && await pub.$('.prose[data-source="employer"]')) break; await sleep(10000);
    }
    if (!rec(`4b[${site}] public job page renders`, st === 200, `HTTP ${st} after ~${waited}s (${new URL(url).pathname})`)) continue;
    const m = await pub.$eval('.prose[data-source="employer"]', (d) => {
      const ps = Array.from(d.querySelectorAll('p')).filter((p) => p.textContent.trim());
      let gap = null, lh = null;
      if (ps.length >= 2) {
        const a = ps[0].getBoundingClientRect(), b = ps[1].getBoundingClientRect(), cs = getComputedStyle(ps[0]);
        lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.2; gap = b.top - a.bottom; // > 0: a visible blank band between paragraphs
      }
      const bold = Array.from(d.querySelectorAll('strong,b')).map((e) => e.textContent.trim());
      const lis = Array.from(d.querySelectorAll('ul > li')).map((e) => e.textContent.trim());
      return { ps: ps.length, gap, lh, bold, lis, raw: /<\/?(p|b|strong|ul|li)>|&lt;|&amp;/.test(d.innerText) };
    });
    rec(`4c[${site}] >=2 paragraphs, visible gap between them (complaint 4)`, m.ps >= 2 && m.gap !== null && m.gap > 0, `${m.ps} <p>, gap ${m.gap === null ? '-' : m.gap.toFixed(1)}px, line-height ${m.lh === null ? '-' : m.lh.toFixed(1)}px`);
    rec(`4d[${site}] bold word in <strong>/<b>`, m.bold.some((t) => t.startsWith('solar')), `bold: ${JSON.stringify(m.bold).slice(0, 60)}`);
    rec(`4e[${site}] list as <ul><li> x2, no raw codes`, m.lis.length >= 2 && m.lis.includes('Grid studies') && !m.raw, `${m.lis.length} li, raw codes ${m.raw}`);
    // The board's /js/main.js shortens the sticky bar to the short salary after load (source:
    // deliverables/greenjobs_redesign_2026-09-22/src/js/main.js:376 strips " (advertised in X, about Y)"); the Worker's
    // HTML (render/lib.js salaryLabel via pages.js:159) carries the conversion, and the header chip keeps it (.tag--fx).
    const sal = await pub.$eval('.job__sticky-sal', (e) => e.textContent.trim()).catch(() => '');
    const servedSal = ((served.match(/<span class="job__sticky-sal">([^<]*)<\/span>/) || [])[1] || '').replace(/&amp;/g, '&').trim();
    const fxChip = await pub.$eval('.job__meta .tag--fx', (e) => e.getAttribute('title') || e.textContent.trim()).catch(() => '');
    const at = new URL(pub.url()); const canon = await pub.$eval('link[rel="canonical"]', (l) => l.href).catch(() => '');
    const where = `${at.host}${at.pathname}, canonical ${canon ? new URL(canon).host + new URL(canon).pathname : '-'}, render ${lastRender}`;
    if (site === 'uk') { // the UK edition (GBP) renders the page: the € figure stays, and lib.js salaryLabel may add a £ equivalent
      const ukEd = at.origin === BOARDS.uk && at.pathname.startsWith('/uk/jobs/') && canon.startsWith(BOARDS.uk + '/uk/jobs/');
      rec('4f[uk] salary shows € on the UK edition page (F29)', ukEd && sal.includes('€45k–55k') && servedSal.includes('€45k–55k'), `sticky shown ${JSON.stringify(sal)} (£ ${sal.includes('£') ? 'YES' : 'no'}); served ${JSON.stringify(servedSal)} (£ ${servedSal.includes('£') ? 'YES' : 'no'}); chip ${JSON.stringify(fxChip)}; UK edition ${ukEd}`);
      rec('4f2[uk] page is the UK edition render', 'info', where);
    } else rec(`4f[${site}] salary shows € (F29)`, sal.includes('€45k–55k') && !sal.includes('£') && !servedSal.includes('£'), `sticky shown ${JSON.stringify(sal)}; served ${JSON.stringify(servedSal)} (${where})`);

    // keyboard-shortcut results as published (3f-3k)
    const k = await pub.$eval('.prose[data-source="employer"]', (d) => {
      const txt = (sel) => Array.from(d.querySelectorAll(sel)).map((e) => e.textContent.trim());
      const blk = Array.from(d.querySelectorAll('p,li')).find((e) => e.textContent.includes('Line one'));
      const rich = Array.from(d.querySelectorAll('b,strong,i,em,a,u')).filter((e) => /Rich/.test(e.textContent)).map((e) => e.tagName.toLowerCase());
      return { b: txt('b,strong'), i: txt('i,em'), u: txt('u'), text: d.textContent.replace(/\s+/g, ' '), rich, br: blk ? blk.innerHTML.slice(0, 80) : '' };
    });
    rec(`4g[${site}] Ctrl+B word is bold on the public page`, k.b.includes('alpha'), `bold ${JSON.stringify(k.b)}; saved ${JSON.stringify(around(postedDesc, 'alpha', 12))}`);
    rec(`4h[${site}] Ctrl+I word is <i>/<em> on the public page`, k.i.includes('bravo'), `italic ${JSON.stringify(k.i)}; saved ${JSON.stringify(around(postedDesc, 'bravo', 12))}`);
    rec(`4i[${site}] Ctrl+U: editor vs public page (INFO)`, 'info', `editor <u> ${JSON.stringify(kbU)}; saved ${JSON.stringify(around(postedDesc, 'charlie', 12))}; public <u> ${JSON.stringify(k.u)}, "charlie" shown ${k.text.includes('charlie')}`);
    rec(`4j[${site}] Ctrl+Shift+V rich paste published as plain text`, k.text.includes('RichBold RichItal RichLink') && k.rich.length === 0, `formatted Rich* elements ${JSON.stringify(k.rich)}; saved ${JSON.stringify(around(postedDesc, 'RichBold', 15))}`);
    rec(`4k[${site}] Shift+Enter line break survives save`, /Line one\s*<br>\s*Line two/.test(k.br), `public block ${JSON.stringify(k.br)}; saved ${JSON.stringify(around(postedDesc, 'Line one', 20))}`);
  }
  await pub.close();

  // ---- 5. Edit from low in the jobs table brings the form into view (complaint 5)
  await page.waitForSelector(`#jobs tr:has-text("${TITLE}")`, { timeout: 15000 }).catch(() => null);
  const formTop = () => page.$eval('#job-form', (f) => f.getBoundingClientRect().top);
  const inView = async () => { const t = await formTop(); const h = await page.evaluate(() => innerHeight); return { ok: t >= -1 && t < h, t }; };
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  const pre1 = await formTop();
  const last = page.locator('#jobs tr').last();
  await last.locator('button:has-text("Edit")').click();
  const v1 = await inView();
  rec('5a Edit on the bottom row of the table: form top in viewport', pre1 < 0 && v1.ok, `form top before ${pre1.toFixed(0)}, after ${v1.t.toFixed(0)}`);
  await page.click('#new-job');
  const row = page.locator(`#jobs tr:has-text("${TITLE}")`).first();
  if (await row.count()) {
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    await row.evaluate((tr) => tr.scrollIntoView({ block: 'end' })); // a person scrolls until the row shows at the bottom
    const pre2 = await formTop();
    await row.locator('button:has-text("Edit")').click();
    const v2 = await inView();
    const loaded = (await page.inputValue('input[name="title"]')) === TITLE;
    rec('5b Edit on the test job (scrolled to it): form top in viewport, job loaded', v2.ok && loaded, `form top before ${pre2.toFixed(0)}, after ${v2.t.toFixed(0)}; loaded ${loaded}`);
    await page.click('#new-job');
  } else rec('5b Edit on the test job', false, 'test job row not in the console list');
  rec('5c no page errors in the console', errors.length === 0, errors.join(' | ') || 'none');
} catch (e) {
  rec('journey aborted', false, String(e && e.message || e).split('\n')[0]);
} finally {
  // ---- 6. cleanup always: close every job this run created (both boards) and any leftover QA job
  let ok = 0;
  for (const id of created) {
    const site = id.split(':')[0];
    const c = await adminFetch(site in BOARDS ? site : 'ie', 'POST', `/api/admin/jobs/${encodeURIComponent(id)}/close`);
    if (c.status === 200 && c.data.status === 'closed') ok++;
  }
  let gone = 0; // a closed job's public page answers 410 (smoke closed_job_status) on its board
  for (const id of created) {
    const [site, src, ref] = id.split(':');
    const r = await fetch(`${BOARDS[site]}/${site}/jobs/${src}-${ref}/?qa=${RUN}-closed`, { redirect: 'manual' }).catch(() => null);
    if (r && r.status === 410) gone++;
  }
  const extra = await closeLeftovers();
  rec('6 cleanup: test jobs closed on both boards', ok === created.size && gone === created.size, `${ok}/${created.size} closed, ${gone}/${created.size} public pages 410 (+${extra} leftovers)`);
  await browser.close().catch(() => {});
}
process.exit(report() ? 1 : 0);
