// Section B: staff console Copy on staging-gj (Access session from access_state.json). Prints JSON rows.
let pw; for (const m of ['playwright', '/opt/node22/lib/node_modules/playwright']) { try { pw = require(m); break; } catch {} }
const fs = require('fs');
const { execFileSync } = require('child_process');
const D = __dirname;
const IE = 'https://greenjobs-gj-stg-ie.pages.dev', UK = 'https://greenjobs-gj-stg-uk.pages.dev';
const WK = { ie: 'https://greenjobs-platform-staging.greenjobs.workers.dev', uk: 'https://greenjobs-platform-staging-uk.greenjobs.workers.dev' };
const TS = new Date().toISOString().slice(0, 16).replace(/[-:T]/g, '');
const TITLE = `[B4 TEST] Copy gate ${TS}`;
const rows = [];
const short = (s, n = 300) => String(s ?? '').replace(/\s+/g, ' ').trim().slice(0, n);
const rec = (cas, expected, ok, actual, ev = '') => rows.push({ sec: 'B', cas, expected, ok: ok ? 'PASS' : 'FAIL', actual: short(actual), ev });
const d1 = (sql) => JSON.parse(execFileSync(D + '/d1.sh', [sql], { encoding: 'utf8' }));
const esc = (s) => s.replace(/'/g, "''");
const dbRows = () => d1(`SELECT * FROM jobs WHERE title = '${esc(TITLE)}' ORDER BY created_at, id`);
const day = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);
const pub = async (id) => { const s = id.split(':')[0]; const r = await fetch(`${WK[s]}/api/jobs/${encodeURIComponent(id)}`); return r.status; };
async function pollPub(id, want, ms = 360000) { const t0 = Date.now(); let s; while (Date.now() - t0 < ms) { s = await pub(id); if (s === want) return s; await new Promise((r) => setTimeout(r, 15000)); } return s; }
let page; let n = 0;
const shot = async (name) => { const p = `b4_shots/B_${String(++n).padStart(2, '0')}_${name}.png`; await page.screenshot({ path: D + '/' + p, fullPage: false }).catch(() => {}); return p; };
const formState = () => page.evaluate(() => { const f = document.getElementById('job-form').elements; return { heading: document.getElementById('form-title').textContent, job_id: f.job_id.value, version: f.version.value, closing: f.closing.value, closingRequired: f.closing.required, ie: f.site_ie.checked, uk: f.site_uk.checked, title: f.title.value, status: f.status.value, featured: f.featured.checked, msg: document.getElementById('msg').textContent }; });
const adminList = () => page.evaluate(async () => (await (await fetch('/api/admin/jobs?limit=200', { credentials: 'same-origin' })).json()).jobs);
async function rowAction(id, label, title = TITLE) {
  await page.fill('#search', title); await page.selectOption('#status-filter', '');
  const list = await adminList(); const j = list.find((x) => x.id === id); if (!j) throw new Error('row not in admin list: ' + id);
  // rows render in list order filtered by search: index among filtered rows
  const filtered = list.filter((x) => (x.title + ' ' + x.employer).toLowerCase().includes(title.toLowerCase()));
  const idx = filtered.findIndex((x) => x.id === id);
  await page.locator('#jobs tr').nth(idx).locator('button', { hasText: new RegExp('^' + label + '$') }).click();
}
const posts = [];
async function reload() { await page.goto(IE + '/admin/', { waitUntil: 'networkidle' }); await page.waitForTimeout(800); }

(async () => {
  const browser = await pw.chromium.launch();
  const ctx = await browser.newContext({ storageState: D + '/access_state.json', viewport: { width: 1280, height: 1000 } });
  page = await ctx.newPage();
  page.on('dialog', (d) => d.accept());
  page.on('request', (q) => { if (q.method() !== 'GET' && /\/api\/admin\/jobs/.test(q.url())) posts.push(q.method() + ' ' + new URL(q.url()).pathname); });
  const R = async (cas, expected, fn) => { try { const r = await fn(); rec(cas, expected, r.ok, r.detail, r.ev); return r; } catch (e) { rec(cas, expected, false, 'error: ' + e.message, await shot('error')); return { ok: false }; } };
  let orig = {}, origSnap = null, copyIds = [], closedCopyIds = [];
  try {
    await reload();
    await R('console signed in via Access OTP (ie, uk)', 'both consoles load as debanjan@prodcraft.fyi', async () => {
      const a = short(await page.locator('header').innerText());
      const p2 = await ctx.newPage(); await p2.goto(UK + '/admin/', { waitUntil: 'networkidle' }); const b = short(await p2.locator('header').innerText()); await p2.close();
      return { ok: /signed in as debanjan@prodcraft\.fyi/.test(a) && /Site uk/.test(b) && /signed in as/.test(b), detail: `ie "${a}"; uk "${b}"`, ev: await shot('console_ie') };
    });

    // B1 post TEST job, both boards
    await R('post TEST job ticked for both boards', 'Saved; ie:gj:<u> + uk:gj:<u> live in D1 and public API on both Workers', async () => {
      await page.click('#new-job');
      const f = page.locator('#job-form');
      await f.locator('[name=site_ie]').check(); await f.locator('[name=site_uk]').check();
      await f.locator('[name=title]').fill(TITLE);
      await f.locator('[name=employer]').fill('B4 Test Employer');
      await f.locator('[name=location]').fill('Dublin');
      await f.locator('[name=region_ie]').selectOption({ index: 1 }); await f.locator('[name=region_uk]').selectOption({ index: 1 });
      await f.locator('[name=sector1]').selectOption({ index: 1 });
      await f.locator('[name=summary]').fill('Release-gate test job. Not a real vacancy.');
      await f.locator('[name=description]').fill('B4 staging release-gate test job for the console Copy feature. Not a real vacancy; it is closed at the end of the test.');
      await f.locator('[name=closing]').fill(day(20));
      await f.locator('button[type=submit]').click();
      await page.waitForTimeout(3000);
      const msg = await page.locator('#msg').innerText();
      const rs = dbRows();
      orig = { ie: rs.find((r) => r.site === 'ie')?.id, uk: rs.find((r) => r.site === 'uk')?.id };
      const pi = orig.ie ? await pollPub(orig.ie, 200) : 0, pu = orig.uk ? await pollPub(orig.uk, 200) : 0;
      const ok = /^Saved/.test(msg) && rs.length === 2 && /^ie:gj:/.test(orig.ie || '') && orig.uk === orig.ie.replace(/^ie:/, 'uk:') && pi === 200 && pu === 200;
      return { ok, detail: `msg "${msg}"; D1 rows ${rs.map((r) => r.id + ' ' + r.status).join(', ')}; public ie ${pi}, uk ${pu}`, ev: await shot('posted') };
    });
    const snap = async () => { const l = await adminList(); return { admin: [l.find((x) => x.id === orig.ie), l.find((x) => x.id === orig.uk)], d1: d1(`SELECT * FROM jobs WHERE id IN ('${orig.ie}','${orig.uk}') ORDER BY id`) }; };
    origSnap = await snap();

    // B2 Copy -> heading, no id, closing empty, both boards ticked
    await R('Copy the TEST job', 'heading "New job (copied from ...)", job_id+version empty, closing empty+required, ie+uk ticked, status live', async () => {
      await rowAction(orig.ie, 'Copy');
      const s = await formState();
      const ok = s.heading === `New job (copied from "${TITLE}")` && !s.job_id && !s.version && !s.closing && s.closingRequired && s.ie && s.uk && s.title === TITLE && s.status === 'live';
      return { ok, detail: JSON.stringify(s), ev: await shot('copied') };
    });

    // B3 Save without closing: refused, nothing created
    await R('Save copy without closing date', 'refused in the browser, no POST, D1 still 2 rows', async () => {
      const before = posts.length;
      await page.locator('#job-form button[type=submit]').click();
      await page.waitForTimeout(2000);
      const vm = await page.evaluate(() => { const c = document.getElementById('job-form').elements.closing; return { valueMissing: c.validity.valueMissing, msg: c.validationMessage }; });
      const n2 = dbRows().length;
      return { ok: vm.valueMissing && posts.length === before && n2 === 2, detail: `native validation valueMissing=${vm.valueMissing} ("${vm.msg}"); admin writes sent ${posts.length - before}; D1 rows ${n2}`, ev: await shot('no_closing_native') };
    });
    await R('Save copy without closing, native validation bypassed (JS guard)', 'console says "Not saved: invalid_input (closing)...", no POST, D1 still 2', async () => {
      const before = posts.length;
      await page.evaluate(() => { const f = document.getElementById('job-form'); f.noValidate = true; });
      await page.locator('#job-form button[type=submit]').click();
      await page.waitForTimeout(2000);
      const msg = await page.locator('#msg').innerText();
      await page.evaluate(() => { document.getElementById('job-form').noValidate = false; });
      const n2 = dbRows().length;
      return { ok: /Not saved: invalid_input \(closing\)/.test(msg) && posts.length === before && n2 === 2, detail: `msg "${msg}"; admin writes ${posts.length - before}; D1 rows ${n2}`, ev: await shot('no_closing_js') };
    });

    // B4 set closing + Save -> new job both boards, original unchanged
    await R('Save copy with closing date', 'NEW ie+uk pair (new uuid) live on both Workers; original byte-identical (admin API + D1)', async () => {
      await page.locator('#job-form [name=closing]').fill(day(30));
      await page.locator('#job-form button[type=submit]').click();
      await page.waitForTimeout(3000);
      const msg = await page.locator('#msg').innerText();
      const rs = dbRows();
      copyIds = rs.map((r) => r.id).filter((id) => id !== orig.ie && id !== orig.uk);
      const ci = copyIds.find((x) => x.startsWith('ie:')), cu = copyIds.find((x) => x.startsWith('uk:'));
      const pi = ci ? await pollPub(ci, 200) : 0, pu = cu ? await pollPub(cu, 200) : 0;
      const after = await snap();
      const same = JSON.stringify(after) === JSON.stringify(origSnap);
      const cr = rs.filter((r) => copyIds.includes(r.id));
      const ok = /^Saved/.test(msg) && copyIds.length === 2 && ci && cu === ci.replace(/^ie:/, 'uk:') && pi === 200 && pu === 200 && same && cr.every((r) => r.closing_at && r.closing_at.startsWith(day(30)) && r.status === 'live');
      return { ok, detail: `msg "${msg}"; new ${copyIds.join(', ')} closing ${cr.map((r) => r.closing_at).join('/')}; public ie ${pi}, uk ${pu}; original admin+D1 identical before/after: ${same}`, ev: await shot('copy_saved') };
    });

    // B5 Copy then New job clears the form
    await R('Copy then New job', 'form reset: heading "Post a job", title/job_id/closing empty, closing not required, only own site ticked', async () => {
      await rowAction(orig.ie, 'Copy');
      await page.click('#new-job');
      const s = await formState();
      const ok = s.heading === 'Post a job' && !s.title && !s.job_id && !s.closing && !s.closingRequired && s.ie && !s.uk;
      return { ok, detail: JSON.stringify(s), ev: await shot('copy_then_new') };
    });

    // B6 regression: edit (twin follows), close, reopen
    await R('Edit original (regression)', 'heading "Edit job"; Save -> version+1 on ie and twin uk, summary updated on both', async () => {
      await rowAction(orig.ie, 'Edit');
      const s = await formState();
      await page.locator('#job-form [name=summary]').fill('Release-gate test job (edited). Not a real vacancy.');
      await page.locator('#job-form button[type=submit]').click();
      await page.waitForTimeout(3000);
      const msg = await page.locator('#msg').innerText();
      const rs = d1(`SELECT id, version, summary FROM jobs WHERE id IN ('${orig.ie}','${orig.uk}') ORDER BY id`);
      const ok = s.heading === 'Edit job' && s.job_id === orig.ie && /^Saved/.test(msg) && rs.every((r) => /\(edited\)/.test(r.summary));
      return { ok, detail: `heading "${s.heading}"; msg "${msg}"; ${rs.map((r) => `${r.id} v${r.version} "${short(r.summary, 50)}"`).join('; ')}`, ev: await shot('edited') };
    });
    await R('Close original (regression)', 'confirm -> "Closed."; ie+uk closed in D1; public 410 on both', async () => {
      await reload();
      await rowAction(orig.ie, 'Close');
      await page.waitForTimeout(2500);
      const msg = await page.locator('#msg').innerText();
      const rs = d1(`SELECT id, status FROM jobs WHERE id IN ('${orig.ie}','${orig.uk}')`);
      const pi = await pollPub(orig.ie, 410, 120000), pu = await pollPub(orig.uk, 410, 120000);
      return { ok: msg === 'Closed.' && rs.every((r) => r.status === 'closed') && pi === 410 && pu === 410, detail: `msg "${msg}"; ${rs.map((r) => r.id + ' ' + r.status).join(', ')}; public ie ${pi}, uk ${pu}`, ev: await shot('closed') };
    });
    await R('Copy a CLOSED job', 'form "New job (copied from ...)", status live, closing empty; Save with closing -> new live pair; closed original stays closed', async () => {
      await rowAction(orig.ie, 'Copy');
      const s = await formState();
      await page.locator('#job-form [name=closing]').fill(day(25));
      await page.locator('#job-form button[type=submit]').click();
      await page.waitForTimeout(3000);
      const msg = await page.locator('#msg').innerText();
      const rs = dbRows();
      closedCopyIds = rs.map((r) => r.id).filter((id) => ![orig.ie, orig.uk, ...copyIds].includes(id));
      const ci = closedCopyIds.find((x) => x.startsWith('ie:'));
      const pi = ci ? await pollPub(ci, 200) : 0;
      const o = rs.filter((r) => r.id === orig.ie || r.id === orig.uk).map((r) => r.status);
      const ok = s.heading.startsWith('New job (copied from') && s.status === 'live' && !s.closing && !s.job_id && s.ie && s.uk && /^Saved/.test(msg) && closedCopyIds.length === 2 && pi === 200 && o.every((x) => x === 'closed');
      return { ok, detail: `form ${JSON.stringify(s)}; msg "${msg}"; new ${closedCopyIds.join(', ')}; public ie ${pi}; original ${o.join('/')}`, ev: await shot('copy_closed') };
    });
    await R('Reopen original (regression)', '"Reopened."; ie+uk live; public 200', async () => {
      await reload();
      await rowAction(orig.ie, 'Reopen');
      await page.waitForTimeout(2500);
      const msg = await page.locator('#msg').innerText();
      const rs = d1(`SELECT id, status FROM jobs WHERE id IN ('${orig.ie}','${orig.uk}')`);
      const pi = await pollPub(orig.ie, 200, 120000), pu = await pollPub(orig.uk, 200, 120000);
      return { ok: msg === 'Reopened.' && rs.every((r) => r.status === 'live') && pi === 200 && pu === 200, detail: `msg "${msg}"; ${rs.map((r) => r.id + ' ' + r.status).join(', ')}; public ie ${pi}, uk ${pu}`, ev: await shot('reopened') };
    });
    await R('UK console lists the twin with Copy; Copy re-ticks both boards', 'uk console row for uk twin has Copy; form ie+uk ticked', async () => {
      await page.goto(UK + '/admin/', { waitUntil: 'networkidle' }); await page.waitForTimeout(800);
      await rowAction(orig.uk, 'Copy');
      const s = await formState();
      await page.click('#new-job');
      return { ok: s.heading.startsWith('New job (copied from') && s.ie && s.uk && !s.job_id, detail: JSON.stringify(s), ev: await shot('uk_copy') };
    });
  } finally {
    // cleanup: close every live TEST job (each pair closes with its twin)
    try {
      await reload();
      const live = dbRows().filter((r) => r.status !== 'closed' && r.site === 'ie');
      for (const r of live) { await rowAction(r.id, 'Close'); await page.waitForTimeout(2000); await reload(); }
      const left = dbRows();
      rec('cleanup: close every TEST job', 'all TEST rows closed (D1)', left.length > 0 && left.every((r) => r.status === 'closed'), left.map((r) => `${r.id} ${r.status}`).join(', '), await shot('cleanup'));
    } catch (e) { rec('cleanup: close every TEST job', 'all closed', false, 'error: ' + e.message); }
    await browser.close();
    fs.writeFileSync(D + '/resB.json', JSON.stringify(rows, null, 1));
    console.log('done', rows.length);
  }
})();
