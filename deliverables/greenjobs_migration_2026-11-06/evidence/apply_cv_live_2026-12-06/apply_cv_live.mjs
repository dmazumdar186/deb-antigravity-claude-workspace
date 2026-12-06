// GreenJobs live apply-with-CV proof (6 Dec 2026). Employer sign-in link + nothing else handed in via scratch files.
import pw from '/opt/node22/lib/node_modules/playwright/index.js'; const { chromium } = pw;
import fs from 'fs'; import crypto from 'crypto';
const [out, cvPath] = process.argv.slice(2);
const HOST = 'www.greenjobs.co.uk', SITE = 'uk', JOB = 'uk:gj:35072729-2b1b-4526-b79c-ac826984ed2c';
const EMP = 'debanjan@prodcraft.fyi', CAND = process.env.CAND || 'debanjan+gjqa1206@prodcraft.fyi';
const D = '/tmp/claude-0/s/097048707507/scratchpad/apply/';
const R = { host: HOST, job: JOB, candidate: CAND, started: new Date().toISOString(), steps: [] };
const step = (k, o = {}) => { R.steps.push({ k, at: new Date().toISOString(), ...o }); fs.writeFileSync(out, JSON.stringify(R, null, 2)); };
const waitIn = async (n) => { const f = D + n; for (let i = 0; i < 400; i++) { if (fs.existsSync(f)) { const v = fs.readFileSync(f, 'utf8').trim(); fs.unlinkSync(f); return v; } await new Promise(r => setTimeout(r, 1500)); } throw new Error('timeout ' + n); };
const short = (s, n = 240) => String(s).replace(/\s+/g, ' ').trim().slice(0, n);
const api = (page, method, path, body) => page.evaluate(async ([m, p, b, k]) => {
  const o = { method: m, credentials: 'include', headers: {} };
  if (b !== null) { o.headers['Content-Type'] = 'application/json'; o.headers['Idempotency-Key'] = k; o.body = JSON.stringify(b); }
  const r = await fetch(p, o); const t = await r.text(); let j = null; try { j = JSON.parse(t); } catch {}
  return { status: r.status, j, ct: r.headers.get('content-type'), cd: r.headers.get('content-disposition'), len: r.headers.get('content-length') || t.length };
}, [method, path, body ?? null, crypto.randomUUID()]);
const b = await chromium.launch({ args: ['--no-sandbox'] });
const emp = await (await b.newContext()).newPage();
try {
  // A. employer sign-in (emailed link)
  await emp.goto(`https://${HOST}/${SITE}/account/`, { waitUntil: 'load', timeout: 60000 });
  const form = emp.locator('form[action$="/account/sign-in"]');
  await form.locator('input[name="email"]').fill(EMP);
  await Promise.all([emp.waitForLoadState('load'), form.locator('[type="submit"]').click()]);
  step('link_requested'); fs.writeFileSync(D + 'link.ready', '1');
  await emp.goto(await waitIn('link.txt'), { waitUntil: 'load', timeout: 60000 });
  const fin = emp.locator('main form button[type="submit"], main form input[type="submit"]').filter({ hasText: /sign in/i }).first();
  if (await fin.count()) await Promise.all([emp.waitForNavigation({ waitUntil: 'load', timeout: 45000 }), fin.click()]);
  const jobs = await api(emp, 'GET', '/api/employer/jobs');
  const list = Array.isArray(jobs.j) ? jobs.j : (jobs.j && (jobs.j.jobs || jobs.j.items)) || [];
  const mine = list.find(j => j.id === JOB);
  step('employer_signed_in', { jobs_status: jobs.status, n: list.length, job_found: !!mine, job_status: mine && mine.status, version: mine && mine.version, job_keys: mine ? Object.keys(mine) : null });
  // B. reopen through the product (employer edit: status live + new closing date, the passed date is refused otherwise)
  const close2 = new Date(Date.now() + 2 * 864e5).toISOString().slice(0, 10);
  const re = await api(emp, 'PUT', `/api/employer/jobs/${encodeURIComponent(JOB)}`, { version: mine.version, status: 'live', closing: close2 });
  step('reopen_put', { status: re.status, body: re.j, closing: close2 });
  if (re.status !== 200) throw new Error('reopen failed');
  const jurl = (re.j && (re.j.url || (re.j.urls || [])[0])) || mine.url || mine.public_url;
  // C. candidate in a fresh browser context
  const cand = await (await b.newContext()).newPage();
  const applyResp = [];
  cand.on('response', async r => { if (/\/api\/apply/.test(r.url()) && r.request().method() === 'POST') { let t = ''; try { t = await r.text(); } catch {} applyResp.push({ status: r.status(), body: short(t, 300), at: new Date().toISOString() }); } });
  const jp = await cand.goto(jurl, { waitUntil: 'load', timeout: 60000 });
  step('job_page', { url: cand.url(), status: jp.status(), has_form: await cand.locator('#ap-cv').count() });
  const fill = async () => { await cand.fill('#ap-name', 'GJ QA Tester'); await cand.fill('#ap-email', CAND); await cand.fill('#ap-cover', 'GreenJobs QA live test, please ignore.'); await cand.check('#ap-consent'); };
  await fill();
  const submit = cand.locator('form:has(#ap-cv) [type="submit"]').first();
  await submit.click(); await cand.waitForTimeout(1500);
  step('no_cv_browser', { cv_valueMissing: await cand.$eval('#ap-cv', e => e.validity.valueMissing), apply_posts: applyResp.length });
  await cand.$eval('#ap-cv', e => e.removeAttribute('required'));
  await submit.click(); await cand.waitForTimeout(4000);
  step('no_cv_server', { responses: applyResp.slice(), err_text: short(await cand.locator('#ap-cv-err').innerText().catch(() => '')) });
  const nBefore = applyResp.length;
  await cand.setInputFiles('#ap-cv', cvPath);
  const t0 = new Date().toISOString();
  await submit.click();
  for (let i = 0; i < 40 && applyResp.length === nBefore; i++) await cand.waitForTimeout(500);
  await cand.waitForTimeout(2000);
  step('with_cv_submit', { submitted_at: t0, responses: applyResp.slice(nBefore), page_text: short(await cand.locator('main').innerText(), 300) });
  fs.writeFileSync(D + 'applied.ready', t0);
  // D. employer dashboard: applications for the job + CV file headers
  const apps = await api(emp, 'GET', `/api/employer/jobs/${encodeURIComponent(JOB)}/applications`);
  const al = Array.isArray(apps.j) ? apps.j : (apps.j && (apps.j.applications || apps.j.items)) || [];
  const a = al.find(x => (x.applicant_email || x.email || '') === CAND) || null;
  step('employer_applications', { status: apps.status, n: al.length, found: !!a, app_id: a && a.id, keys: a ? Object.keys(a) : null, files: a && a.files });
  const dash = await emp.goto(`https://${HOST}/employer/applications/?job=${encodeURIComponent(JOB)}`, { waitUntil: 'load', timeout: 60000 }).catch(() => null);
  step('employer_applications_page', { status: dash && dash.status(), shows_candidate: (await emp.locator('body').innerText()).includes(CAND) });
  if (a) {
    const fpath = (a.files && a.files[0] && (a.files[0].url || a.files[0].href)) || `/api/employer/applications/${encodeURIComponent(a.id)}/files/1`;
    const f = await emp.evaluate(async (p) => { const r = await fetch(p, { credentials: 'include' }); const buf = await r.arrayBuffer(); return { status: r.status, ct: r.headers.get('content-type'), cd: r.headers.get('content-disposition'), bytes: buf.byteLength }; }, fpath);
    step('cv_download', { path: fpath, ...f });
  }
  // E. close again through the product (exact timestamps restored afterwards by one UPDATE, recorded in RESULTS.md)
  const cl = await api(emp, 'POST', `/api/employer/jobs/${encodeURIComponent(JOB)}/close`, {});
  step('close_post', { status: cl.status, body: cl.j });
  R.pass = true;
} catch (e) { step('error', { message: short(e.message, 300) }); R.pass = false; }
finally { R.finished = new Date().toISOString(); fs.writeFileSync(out, JSON.stringify(R, null, 2)); await b.close(); }
