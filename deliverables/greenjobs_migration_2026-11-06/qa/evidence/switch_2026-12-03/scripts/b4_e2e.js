// B4 staging e2e (staging-gj only). node b4_e2e.js > results.json
let pw; for (const m of ['playwright', '/opt/node22/lib/node_modules/playwright']) { try { pw = require(m); break; } catch {} }
const fs = require('fs');
const OUT = __dirname + '/b4_shots';
fs.mkdirSync(OUT, { recursive: true });
const BOARDS = { ie: 'https://greenjobs-gj-stg-ie.pages.dev', uk: 'https://greenjobs-gj-stg-uk.pages.dev' };
const WORKERS = { ie: 'https://greenjobs-platform-staging.greenjobs.workers.dev', uk: 'https://greenjobs-platform-staging-uk.greenjobs.workers.dev' };
const ONLY = process.argv[2] ? process.argv[2].split(',') : null;
const TS = Date.now().toString(36);
const rows = [];
const short = (s, n = 160) => String(s || '').replace(/\s+/g, ' ').trim().slice(0, n);
const rec = (sec, cas, expected, ok, actual, ev) => { rows.push({ sec, cas, expected, ok: ok === null ? 'NOT RUN' : ok ? 'PASS' : 'FAIL', actual: short(actual, 300), ev: ev || '' }); };
const CONSENT = { name: 'gj-consent', value: '{"essential":true,"analytics":false,"marketing":false}' };
const PDF = '%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n';
let browser;
async function ctxPage() {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await ctx.addInitScript((c) => { try { localStorage.setItem(c.name, c.value); } catch {} }, CONSENT);
  return { ctx, page: await ctx.newPage() };
}
const shot = async (page, name) => { const p = `${OUT}/${name}.png`; await page.screenshot({ path: p, fullPage: false }).catch(() => {}); return `b4_shots/${name}.png`; };
const want = (n) => !ONLY || ONLY.includes(n);

async function signup(site, kind) {
  const { ctx, page } = await ctxPage();
  try {
    const posts = [];
    page.on('response', async (r) => { const q = r.request(); if (q.method() === 'POST' && /\/api\/(alerts|newsletter)$/.test(new URL(r.url()).pathname)) posts.push({ url: r.url(), status: r.status(), origin: (await q.allHeaders()).origin || '-' }); });
    await page.goto(`${BOARDS[site]}/${site}/${kind === 'newsletter' ? '?popup=subscribe' : ''}`, { waitUntil: 'load' });
    await page.waitForTimeout(1500);
    let form = page.locator(`form[data-signup="${kind}"]`).filter({ visible: true }).first();
    if (!(await form.count())) {
      // newsletter lives in a dialog: open it from its trigger
      const trig = page.locator('[data-ev="newsletter_open"], [aria-controls*="news"], button:has-text("newsletter"), a:has-text("Newsletter")').first();
      if (await trig.count()) await trig.click().catch(() => {});
      form = page.locator(`form[data-signup="${kind}"]`).filter({ visible: true }).first();
    }
    if (!(await form.count())) return { ok: false, detail: 'no visible form' };
    const email = `b4-e2e-${kind}-${site}-${TS}@example.com`;
    await form.locator('input[type="email"]').fill(email);
    const sel = form.locator('select[name="sector"]');
    if (await sel.count()) await sel.selectOption({ index: 1 });
    const boxes = form.locator('input[type="checkbox"]');
    for (let i = 0; i < await boxes.count(); i++) if (await boxes.nth(i).isVisible()) await boxes.nth(i).check();
    await page.waitForTimeout(3500);
    await form.locator('[type="submit"]').click();
    await page.waitForTimeout(4000);
    const status = short(await form.locator('[data-signup-status]').textContent().catch(() => ''));
    const ev = await shot(page, `A_${kind}_signup_${site}`);
    const p = posts[0];
    return { ok: !!p && p.status === 202, detail: `POST ${p ? `${new URL(p.url).host}${new URL(p.url).pathname} -> ${p.status}, Origin ${p.origin}` : 'none'}; status "${status}"`, ev };
  } finally { await ctx.close(); }
}

async function tokenPage(site, path, token, wantStatus, wantText, name) {
  const { ctx, page } = await ctxPage();
  try {
    const r = await page.goto(`${BOARDS[site]}${path}?t=${encodeURIComponent(token)}`, { waitUntil: 'load' });
    const body = short(await page.locator('body').innerText(), 200);
    const rp = r.headers()['referrer-policy'] || '-';
    const ev = await shot(page, name);
    return { ok: r.status() === wantStatus && new RegExp(wantText).test(body) && rp === 'same-origin', detail: `HTTP ${r.status()}, Referrer-Policy ${rp}, body "${short(body, 90)}"`, ev, page, ctx };
  } catch (e) { await ctx.close(); throw e; }
}

// From a real list-mail page (B4 Referrer-Policy), a same-origin form POST: Chromium must send the real Origin, so the
// Worker answers on the token (400 not valid), never 403 origin_not_allowed.
async function pagePost(site, getPath, postPath, name) {
  const t = await tokenPage(site, getPath, 'AAAAAAAA.BBBBBBBB', 400, 'not valid', name + '_get');
  const { page, ctx } = t;
  try {
    let resp = null;
    page.on('response', (r) => { if (r.request().method() === 'POST') resp = { status: r.status(), origin: r.request().headers().origin || '-' }; });
    await Promise.all([
      page.waitForNavigation({ waitUntil: 'load' }).catch(() => {}),
      page.evaluate((pp) => { const f = document.createElement('form'); f.method = 'POST'; f.action = pp; const i = document.createElement('input'); i.name = 't'; i.value = 'AAAAAAAA.BBBBBBBB'; f.appendChild(i); document.body.appendChild(f); f.submit(); }, postPath),
    ]);
    await page.waitForTimeout(500);
    const body = short(await page.locator('body').innerText(), 120);
    const ev = await shot(page, name + '_post');
    const ok = !!resp && resp.status !== 403 && resp.origin === BOARDS[site] && !/origin_not_allowed/.test(body);
    return { ok, detail: `page Referrer-Policy same-origin; form POST ${postPath} -> ${resp ? resp.status : 'none'}, Origin ${resp ? resp.origin : '-'}; body "${short(body, 80)}"`, ev };
  } finally { await ctx.close(); }
}

// A form POST from a no-referrer, opaque-origin document (data: URL) -> Origin: null -> must stay 403.
async function nullOriginPost(site, postPath, name) {
  const { ctx, page } = await ctxPage();
  try {
    const html = `<html><head><meta name="referrer" content="no-referrer"></head><body><form method="POST" action="${BOARDS[site]}${postPath}"><input name="t" value="AAAAAAAA.BBBBBBBB"></form><script>document.forms[0].submit()</script></body></html>`;
    let resp = null;
    page.on('response', (r) => { if (r.request().method() === 'POST') resp = { status: r.status(), origin: r.request().headers().origin || '-' }; });
    await page.goto('data:text/html,' + encodeURIComponent(html)).catch(() => {});
    await page.waitForTimeout(4000);
    const body = short(await page.locator('body').innerText().catch(() => ''), 120);
    const ev = await shot(page, name);
    return { ok: !!resp && resp.status === 403 && resp.origin === 'null', detail: `POST from data: page -> ${resp ? resp.status : 'none'}, Origin ${resp ? resp.origin : '-'}; body "${short(body, 80)}"`, ev };
  } finally { await ctx.close(); }
}

async function findApplyJob(site) {
  const r = await fetch(`${BOARDS[site]}/${site}/data/jobs.json`); const j = (await r.json()).jobs;
  const { ctx, page } = await ctxPage();
  try {
    for (const job of j.filter((x) => /Test data/.test(x.title)).slice(0, 30)) {
      const url = `${BOARDS[site]}/${site}/jobs/${job.id}/`;
      const n = await page.goto(url, { waitUntil: 'domcontentloaded' });
      if (n && n.status() === 200 && (await page.locator('form[data-apply-form]').count()) === 1) return { url, job };
    }
  } finally { await ctx.close(); }
  return null;
}

async function apply(site, target) {
  const { ctx, page } = await ctxPage();
  try {
    const posts = [];
    page.on('response', async (r) => { if (r.request().method() === 'POST' && new URL(r.url()).pathname === '/api/apply') posts.push({ url: r.url(), status: r.status(), body: await r.text().catch(() => '') }); });
    const t0 = Date.now();
    await page.goto(target.url, { waitUntil: 'load' });
    await page.fill('#ap-name', 'B4 Staging E2E');
    await page.fill('#ap-email', `b4-e2e-apply-${site}-${TS}@example.com`);
    await page.fill('#ap-cover', 'B4 staging release-gate test (DRY_RUN: nothing is sent).');
    await page.setInputFiles('#ap-cv', { name: 'b4-cv.pdf', mimeType: 'application/pdf', buffer: Buffer.from(PDF) });
    await page.check('#ap-consent');
    const w = 4500 - (Date.now() - t0); if (w > 0) await page.waitForTimeout(w);
    await page.click('form[data-apply-form] [type="submit"]');
    await page.waitForFunction(() => { const s = document.querySelector('form[data-apply-form] [data-apply-status]'); return s && s.textContent && !/^Sending/.test(s.textContent); }, null, { timeout: 30000 }).catch(() => {});
    const st = short(await page.locator('form[data-apply-form] [data-apply-status]').textContent());
    const ev = await shot(page, `C_apply_${site}`);
    const p = posts[0]; let body = {}; try { body = JSON.parse(p.body); } catch {}
    return { ok: !!p && [200, 201].includes(p.status) && /^Application received/.test(st), detail: `job ${target.job.id}; POST ${p ? `${new URL(p.url).host} -> ${p.status} delivery=${body.delivery || body.status || '-'}` : 'none'}; status "${st}"`, ev };
  } finally { await ctx.close(); }
}

async function sectorFilter(site) {
  const { ctx, page } = await ctxPage();
  try {
    await page.goto(`${BOARDS[site]}/${site}/jobs/`, { waitUntil: 'load' });
    await page.waitForTimeout(1500);
    const countText = async () => short(await page.locator('[data-count], [data-results-count], .results__count, [aria-live]').first().innerText().catch(() => ''), 80);
    const cards = async () => page.locator('a[href*="/jobs/"][href$="index.html"], a[href*="jobs/"][data-job], [data-job-card], article').count();
    const before = await cards(); const cb = await countText();
    const opt = await page.$$eval('#f-sector option', (os) => os.map((o) => o.value).filter(Boolean));
    const sector = opt.find((o) => /Ecology/.test(o)) || opt[0];
    await page.selectOption('#f-sector', sector);
    await page.waitForTimeout(2000);
    const after = await cards(); const ca = await countText();
    const ev = await shot(page, `C_filter_${site}`);
    const texts = await page.$$eval('article', (as) => as.slice(0, 10).map((a) => a.innerText));
    const allMatch = texts.length > 0 && texts.every((t) => t.includes(sector.split(',')[0]) || t.toLowerCase().includes(sector.split(' ')[0].toLowerCase().replace(',', '')));
    return { ok: after > 0 && after < before, detail: `sector "${sector}": cards ${before} -> ${after}; count "${cb}" -> "${ca}"; url ${page.url().replace(BOARDS[site], '')}; first10 mention sector: ${allMatch}`, ev };
  } finally { await ctx.close(); }
}

async function nav(site, path, test, name) {
  const { ctx, page } = await ctxPage();
  try {
    const r = await page.goto(BOARDS[site] + path, { waitUntil: 'load' }).catch((e) => ({ err: e }));
    const chain = []; let q = r && r.request ? r.request() : null;
    while (q) { const rs = await q.response(); chain.unshift(`${rs ? rs.status() : '?'} ${q.url().replace(BOARDS[site], '').slice(0, 70)}`); q = q.redirectedFrom(); }
    const ev = await shot(page, name);
    const final = page.url();
    const res = test({ chain, final, status: r && r.status ? r.status() : 0, body: short(await page.locator('h1').first().innerText().catch(() => ''), 200) });
    return { ok: res.ok, detail: `${chain.join(' -> ').slice(0, 220)}; final ${final.slice(0, 90)}; h1 "${short(await page.locator('h1').first().innerText().catch(() => ''), 60)}"${res.note ? '; ' + res.note : ''}`, ev };
  } finally { await ctx.close(); }
}

async function signIn(site) {
  const { ctx, page } = await ctxPage();
  try {
    const posts = [];
    page.on('response', (r) => { if (r.request().method() === 'POST' && /\/account\/sign-in$/.test(new URL(r.url()).pathname)) posts.push({ status: r.status(), origin: r.request().headers().origin || '-' }); });
    const n = await page.goto(`${BOARDS[site]}/${site}/account/`, { waitUntil: 'load' });
    const form = page.locator(`form[action$="/account/sign-in"]`);
    await form.locator('input[name="email"]').fill(`b4-e2e-candidate-${site}@example.com`);
    await Promise.all([page.waitForLoadState('load'), form.locator('[type="submit"]').click()]);
    await page.waitForTimeout(800);
    const body = short(await page.locator('main').innerText().catch(() => page.locator('body').innerText()), 4000);
    const ev = await shot(page, `C_signin_${site}`);
    const p = posts[0];
    return { ok: !!p && p.status !== 403 && p.origin !== 'null' && /emailed it a sign-in link/.test(body), detail: `page RP ${n.headers()['referrer-policy']}; POST -> ${p ? `${p.status}, Origin ${p.origin}` : 'none'}; "${short(body.match(/If that address[^.]*\./)?.[0] || body, 100)}"`, ev };
  } finally { await ctx.close(); }
}

async function verifyBad(site) {
  const { ctx, page } = await ctxPage();
  try {
    const posts = [];
    page.on('response', (r) => { if (r.request().method() === 'POST') posts.push({ status: r.status(), origin: r.request().headers().origin || '-' }); });
    const n = await page.goto(`${BOARDS[site]}/${site}/account/verify?t=AAAAAAAA.BBBBBBBB`, { waitUntil: 'load' });
    const btn = page.locator('form [type="submit"]').filter({ hasText: /sign in/i }).first();
    if (await btn.count()) await Promise.all([page.waitForLoadState('load'), btn.click()]);
    await page.waitForTimeout(800);
    const body = short(await page.locator('main').innerText().catch(() => page.locator('body').innerText()), 4000);
    const ev = await shot(page, `C_verify_bad_${site}`);
    const p = posts[0];
    return { ok: !!p && p.status === 400 && /not valid, has expired or was already used/.test(body), detail: `GET ${n.status()}; POST -> ${p ? `${p.status}, Origin ${p.origin}` : 'none'}; "${short(body.match(/That sign-in link[^.]*\./)?.[0] || body, 100)}"`, ev };
  } finally { await ctx.close(); }
}

(async () => {
  browser = await pw.chromium.launch();
  const R = async (sec, cas, expected, fn) => { try { const r = await fn(); rec(sec, cas, expected, r.ok, r.detail, r.ev); } catch (e) { rec(sec, cas, expected, false, 'error: ' + e.message, ''); } };
  for (const site of ['ie', 'uk']) {
    if (want('N')) await R('A', `newsletter sign-up on board page [${site}]`, 'POST /api/newsletter 202', () => signup(site, 'newsletter'));
    if (want('A')) {
      await R('A', `alert sign-up on board page [${site}]`, 'POST /api/alerts 202 from the board origin', () => signup(site, 'alerts'));
      await R('A', `newsletter sign-up on board page [${site}]`, 'POST /api/newsletter 202', () => signup(site, 'newsletter'));
      for (const [g, p, n] of [['/api/alerts/confirm', '/api/alerts/confirm', 'alert_confirm'], ['/api/newsletter/confirm', '/api/newsletter/confirm', 'nl_confirm']]) {
        await R('A', `${n}: bad token, page form POST in Chromium [${site}]`, 'GET 400 "not valid" + Referrer-Policy same-origin; POST carries real Origin -> 400, never 403', () => pagePost(site, g, p, `A_${n}_${site}`));
        await R('A', `${n}: POST with Origin null (opaque no-referrer page) [${site}]`, '403 origin_not_allowed', () => nullOriginPost(site, p, `A_${n}_null_${site}`));
      }
      for (const [p, n] of [['/api/alerts/unsubscribe', 'alert_unsub'], ['/api/newsletter/unsubscribe', 'nl_unsub']]) {
        await R('A', `${n}: bad token [${site}]`, '400 "not valid", Referrer-Policy same-origin', async () => { const t = await tokenPage(site, p, 'AAAAAAAA.BBBBBBBB', 400, 'not valid', `A_${n}_${site}`); await t.ctx.close(); return t; });
      }
      await R('A', `alert_confirm: malformed/hostile token [${site}]`, '400 clean page, no reflection', async () => { const t = await tokenPage(site, '/api/alerts/confirm', '<script>alert(1)</script>', 400, 'not valid', `A_alert_confirm_hostile_${site}`); const html = await t.page.content(); await t.ctx.close(); return { ok: t.ok && !html.includes('<script>alert'), detail: t.detail, ev: t.ev }; });
    }
    if (want('C') || want('R')) {
      const target = want('R') ? null : await findApplyJob(site);
      if (!want('R')) await R('C', `anonymous apply + PDF CV, on-page form [${site}]`, 'POST /api/apply 201, "Application received", delivery dry_run', async () => target ? apply(site, target) : { ok: false, detail: 'no [Test data] job with an on-page form in first 30' });
      if (!want('R')) await R('C', `sector filter on /${site}/jobs/ [${site}]`, 'results narrow to the sector, > 0', () => sectorFilter(site));
      const j = (await (await fetch(`${BOARDS[site]}/${site}/data/jobs.json`)).json()).jobs[0];
      await R('C', `job page /${site}/jobs/${j.id}/ [${site}]`, '200, title shown', () => nav(site, `/${site}/jobs/${j.id}/`, (x) => ({ ok: x.status === 200 && x.body.includes(j.title.replace('[Test data] ', '').slice(0, 20)) }), `C_jobpage_${site}`));
      await R('C', `/jobboard/admin/default.asp [${site}]`, '301 -> /admin/ (then Access login)', () => nav(site, '/jobboard/admin/default.asp', (x) => ({ ok: /^301 \/jobboard\/admin\/default\.asp/.test(x.chain[0]) && x.chain.some((c) => / \/admin\/$/.test(c)) && /cloudflareaccess\.com/.test(x.final) }), `C_redir_admin_${site}`));
      await R('C', `/jobboard/admin/ (B4 rule) [${site}]`, '301 -> /admin/', () => nav(site, '/jobboard/admin/', (x) => ({ ok: /^301 /.test(x.chain[0]) && x.chain.some((c) => / \/admin\/$/.test(c)) }), `C_redir_admin2_${site}`));
      await R('C', `/jobboard/cands/candLogin.asp [${site}]`, `301 -> /${site}/account/ 200`, () => nav(site, '/jobboard/cands/candLogin.asp', (x) => ({ ok: x.status === 200 && x.final === `${BOARDS[site]}/${site}/account/` }), `C_redir_cand_${site}`));
    }
    if (want('S')) {
      await R('C', `candidate sign-in link request [${site}]`, 'POST not 403, real Origin, "we have emailed it a sign-in link"', () => signIn(site));
      await R('C', `candidate verify with bad token [${site}]`, 'Sign in -> 400 "not valid..."', () => verifyBad(site));
    }
  }
  if (want('C') || want('R')) {
    for (const [site, old] of [['uk', '/jobs/11466765/principal-ecologist-associate-director-ecology-london.asp']]) {
      await R('C', `old job URL ${old} [${site}]`, '301 -> new page, 200', () => nav(site, old, (x) => ({ ok: x.status === 200 && /^301 /.test(x.chain[0]) }), `C_redir_oldjob_${site}`));
    }
  }
  await browser.close();
  process.stdout.write(JSON.stringify(rows, null, 1));
})();
