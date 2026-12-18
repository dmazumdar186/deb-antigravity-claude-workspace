import pw from '/opt/node22/lib/node_modules/playwright/index.js'; const { chromium } = pw;
import fs from 'fs';
const [mode, host, out] = process.argv.slice(2);
const EMAIL = 'debanjan@prodcraft.fyi';
const D = '/tmp/claude-0/s/097048707507/scratchpad/run/';
const R = { mode, host, email: EMAIL, started: new Date().toISOString(), steps: [] };
const step = (k, o = {}) => { R.steps.push({ k, at: new Date().toISOString(), ...o }); fs.writeFileSync(out, JSON.stringify(R, null, 2)); };
const waitIn = async (name) => { const f = D + name; for (let i = 0; i < 400; i++) { if (fs.existsSync(f)) { const v = fs.readFileSync(f, 'utf8').trim(); fs.unlinkSync(f); return v; } await new Promise(r => setTimeout(r, 1500)); } throw new Error('timeout waiting ' + name); };
const short = (s, n = 300) => s.replace(/\s+/g, ' ').trim().slice(0, n);
const b = await chromium.launch({ args: ['--no-sandbox'] });
const ctx = await b.newContext(); const page = await ctx.newPage();
try {
  if (mode === 'staff') {
    const nav = await page.goto(`https://${host}/admin/`, { waitUntil: 'load', timeout: 60000 });
    step('access_login', { status: nav.status(), host: new URL(page.url()).host, text: short(await page.locator('body').innerText(), 200) });
    const btn = page.locator('a,button').filter({ hasText: /OIDC|email code/i }).first();
    await Promise.all([page.waitForURL(/staff-idp/, { timeout: 30000 }), btn.click()]);
    step('idp_form', { url: page.url().split('?')[0] });
    await page.locator('input[type="email"],input[name="email"]').first().fill(EMAIL);
    await Promise.all([page.waitForLoadState('load'), page.locator('button[type="submit"],input[type="submit"]').first().click()]);
    await page.waitForTimeout(800);
    step('code_page', { text: short(await page.locator('body').innerText(), 160), requested_at: new Date().toISOString() });
    fs.writeFileSync(D + mode + '_' + host + '.ready', R.steps.at(-1).at);
    const code = await waitIn(`code_${host}.txt`);
    step('code_received', { note: 'code typed (not recorded)' });
    await page.locator('input[name="code"],input[inputmode="numeric"],input[type="text"]').first().fill(code);
    const navs = [];
    page.on('response', r => { if (r.request().isNavigationRequest()) navs.push(`${r.status()} ${new URL(r.url()).host}${new URL(r.url()).pathname}`); });
    await page.locator('button[type="submit"],input[type="submit"]').first().click();
    await page.waitForURL(u => new URL(u).host === host && new URL(u).pathname.startsWith('/admin'), { timeout: 45000 });
    await page.waitForLoadState('load'); await page.waitForTimeout(2500);
    const body = await page.locator('body').innerText();
    step('admin', { url: page.url(), navigations: navs, signed_in_as_email: body.includes(EMAIL) });
    const api = await page.evaluate(async () => { const r = await fetch('/api/admin/jobs', { credentials: 'include' }); return r.status; });
    step('api_admin_jobs', { status: api });
    R.pass = body.includes(EMAIL) && api === 200;
  } else {
    const site = host.endsWith('.ie') ? 'ie' : 'uk';
    if (!process.env.LINK_ONLY) {
    const nav = await page.goto(`https://${host}/${site}/account/`, { waitUntil: 'load', timeout: 60000 });
    step('account_page', { status: nav.status() });
    const form = page.locator('form[action$="/account/sign-in"]');
    await form.locator('input[name="email"]').fill(EMAIL);
    await Promise.all([page.waitForLoadState('load'), form.locator('[type="submit"]').click()]);
    await page.waitForTimeout(800);
    step('link_requested', { url: page.url().split('?')[0], text: short(await page.locator('body').innerText(), 200), requested_at: new Date().toISOString() });
    fs.writeFileSync(D + mode + '_' + host + '.ready', R.steps.at(-1).at); }
    const link = await waitIn(`link_${host}.txt`);
    const ln = await page.goto(link, { waitUntil: 'load', timeout: 60000 });
    const fin = page.locator('main form button[type="submit"], main form input[type="submit"]').filter({ hasText: /sign in/i }).first();
    if (await fin.count()) { const [resp] = await Promise.all([page.waitForNavigation({ waitUntil: 'load', timeout: 45000 }), fin.click()]); step('finish_button', { status: resp ? resp.status() : 0, landed: page.url().split('?')[0] }); }
    step('link_opened', { status: ln.status(), landed: page.url().split('?')[0], text: short(await page.locator('body').innerText(), 200) });
    const jobs = await page.evaluate(async () => { const r = await fetch('/api/employer/jobs', { credentials: 'include' }); let j = null; try { j = await r.json(); } catch {} return { status: r.status, j }; });
    const list = Array.isArray(jobs.j) ? jobs.j : (jobs.j && (jobs.j.jobs || jobs.j.results || jobs.j.items)) || [];
    step('api_employer_jobs', { status: jobs.status, n_jobs: list.length, keys: jobs.j && !Array.isArray(jobs.j) ? Object.keys(jobs.j) : null });
    const dash = await page.goto(`https://${host}/${site}/account/`, { waitUntil: 'load', timeout: 60000 }).catch(e => null);
    step('employer_dashboard', { status: dash ? dash.status() : 0, url: page.url().split('?')[0], text: short(await page.locator('body').innerText(), 200) });
    if (list.length) {
      const id = list[0].id;
      const ap = await page.evaluate(async (id) => { const r = await fetch(`/api/employer/jobs/${encodeURIComponent(id)}/applications`, { credentials: 'include' }); let j = null; try { j = await r.json(); } catch {} const a = Array.isArray(j) ? j : (j && (j.applications || j.results || j.items)) || []; return { status: r.status, n: a.length }; }, id);
      step('api_employer_applications', { job_id: id, status: ap.status, n_applications: ap.n });
      R.pass = ln.status() < 400 && jobs.status === 200 && ap.status === 200;
    } else R.pass = false;
  }
} catch (e) { step('error', { message: short(String(e.message), 300) }); R.pass = false; }
finally { R.finished = new Date().toISOString(); fs.writeFileSync(out, JSON.stringify(R, null, 2)); await b.close(); }
