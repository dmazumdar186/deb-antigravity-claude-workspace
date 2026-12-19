// GreenJobs staff sign-in proof on STAGING (qa/STAFF_SIGNIN_FALLBACK.md §7). Drives a real browser through Cloudflare
// Access to /admin/ by one route and writes text evidence (no codes, no cookies' values) to --out.
//
// description: Real staff sign-in on staging-gj via "GreenJobs email code" (mode idp), Access One-time PIN (mode pin),
//   or an unlisted address (mode negative: stops at the neutral page). The 6-digit code is typed by the operator/agent
//   into --code-file (polled up to 9 minutes; the file is deleted once read). Mode idp also replays the same code and
//   records that it is refused. Sends mail only by asking the sign-in page to, and only to --email.
// inputs: --email ADDR --mode idp|pin|negative --out DIR --code-file PATH [--url URL] [--issuer URL] [--allow-staff]
//   [--session-out FILE]: once /admin is reached, writes ONLY the board host's CF_Authorization cookie value to FILE
//   (mode 0600, one line, never logged) for matrix_signin.py GJ_MATRIX_STAFF_SESSION_FILE / _NONSTAFF_SESSION_FILE.
//   Without --allow-staff the only staff address accepted is debanjan@prodcraft.fyi (operator), so no other staff
//   inbox ever gets a code from this script.
// outputs: DIR/signin_<mode>.json (steps with page text, HTTP statuses, timings), DIR/<mode>_*.png screenshots;
//   exit 0 ok, 1 failure, 2 no code within 9 minutes.
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';

const require = createRequire(import.meta.url);
let chromium;
try { ({ chromium } = require('playwright')); } catch { ({ chromium } = require('/opt/node22/lib/node_modules/playwright')); }

const args = Object.fromEntries(process.argv.slice(2).reduce((a, v, i, all) => {
  if (v.startsWith('--')) a.push([v.slice(2), all[i + 1] && !all[i + 1].startsWith('--') ? all[i + 1] : true]);
  return a;
}, []));
const STAFF = ['accounts@gaiatalent.com', 'debanjan@prodcraft.fyi', 'diana@greenjobs.ie', 'keith@gaiatalent.com',
  'rashieda.ely@greenjobs.ie', 'rashieda@greenjobs.ie'];
const email = String(args.email || '').toLowerCase();
const mode = args.mode;
const out = args.out;
const codeFile = args['code-file'];
const URL0 = args.url || 'https://greenjobs-gj-stg-ie.pages.dev/admin/';
const atAdmin = (u) => { try { const x = new URL(u); return x.host === new URL(URL0).host && x.pathname.startsWith('/admin'); } catch { return false; } };
const ISSUER = args.issuer || 'https://greenjobs-platform-staging.greenjobs.workers.dev/api/staff-idp';   // production: --issuer https://www.greenjobs.ie/api/staff-idp
if (!email || !out || !['idp', 'pin', 'negative'].includes(mode) || (mode !== 'negative' && !codeFile)) {
  console.error('usage: --email ADDR --mode idp|pin|negative --out DIR --code-file PATH'); process.exit(1);
}
if (STAFF.includes(email) && email !== 'debanjan@prodcraft.fyi' && !args['allow-staff']) {
  console.error('refusing: only debanjan@prodcraft.fyi without --allow-staff'); process.exit(1);
}
if (mode === 'negative' && STAFF.includes(email)) { console.error('negative mode needs an unlisted address'); process.exit(1); }
fs.mkdirSync(out, { recursive: true });

const ev = { email, mode, url: URL0, started: new Date().toISOString(), steps: [] };
const save = () => fs.writeFileSync(path.join(out, `signin_${mode}.json`), JSON.stringify(ev, null, 2));
const log = (k, v) => { ev.steps.push({ k, at: new Date().toISOString(), ...v }); save(); console.log(k, JSON.stringify(v).slice(0, 400)); };
const text = async (p) => (await p.innerText('body').catch(() => '')).replace(/\s+/g, ' ').slice(0, 1200);
const shot = (p, n) => p.screenshot({ path: path.join(out, `${mode}_${n}.png`) }).catch(() => {});

async function waitCode() {
  fs.writeFileSync(codeFile + '.waiting', new Date().toISOString());
  for (let i = 0; i < 540; i++) {
    if (fs.existsSync(codeFile)) {
      const c = fs.readFileSync(codeFile, 'utf8').trim(); fs.unlinkSync(codeFile); fs.rmSync(codeFile + '.waiting', { force: true });
      if (/^\d{6}$/.test(c)) return c;
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
  return null;
}

const b = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, args: ['--no-sandbox'] });
const ctx = await b.newContext();
const p = await ctx.newPage();
try {
  const r0 = await p.goto(URL0, { waitUntil: 'load' });
  const idps = await p.$$eval('[data-idp]', (els) => els.map((e) => e.getAttribute('data-idp')));
  log('access_login', { status: r0 && r0.status(), host: new URL(p.url()).host, idps });
  await shot(p, '1_access');
  let flow = null;
  if (mode === 'pin') {
    await p.locator('input[type=email], input[name=email]').first().fill(email);
    await Promise.all([p.waitForLoadState('load'), p.locator('button[type=submit], input[type=submit]').first().click()]);
    await p.waitForSelector('input[name=code], input[autocomplete=one-time-code], input[inputmode=numeric]', { timeout: 30000 });
    log('code_page', { host: new URL(p.url()).host, text: await text(p), requested_at: new Date().toISOString() });
  } else {
    await p.locator('[data-idp]', { hasText: 'GreenJobs email code' }).first().click();
    await p.waitForSelector('#email', { timeout: 30000 });
    log('idp_form', { url: p.url().split('?')[0], text: await text(p) });
    await p.fill('#email', email);
    await Promise.all([p.waitForLoadState('load'), p.click('button[type=submit]')]);
    await p.waitForSelector('#code', { timeout: 30000 });
    flow = await p.$eval('input[name=flow]', (e) => e.value);
    log('code_page', { url: p.url().split('?')[0], text: await text(p), requested_at: new Date().toISOString() });
  }
  await shot(p, '2_codepage');
  if (mode === 'negative') { await b.close(); process.exit(0); }
  const code = await waitCode();
  if (!code) { log('timeout', { note: 'no code within 9 minutes' }); await b.close(); process.exit(2); }
  log('code_received', { note: 'code typed (not recorded)' });
  const nav = [];
  p.on('response', (r) => { if (r.request().isNavigationRequest()) nav.push(`${r.status()} ${new URL(r.url()).host}${new URL(r.url()).pathname}`); });
  await p.locator('input[name=code], #code, input[autocomplete=one-time-code], input[inputmode=numeric]').first().fill(code);
  await p.locator('button[type=submit], input[type=submit]').first().click();
  // The verify POST redirects through Access (callback -> app): an intermediate navigation can be aborted
  // (net::ERR_ABORTED), so poll for the final /admin URL instead of waiting on one navigation (run 2, 4 Dec).
  for (let i = 0; i < 120 && !atAdmin(p.url()); i++) await p.waitForTimeout(500);
  if (!atAdmin(p.url())) throw new Error(`did not reach /admin (at ${p.url()})`);
  await p.waitForLoadState('networkidle').catch(() => {});
  await p.waitForTimeout(3000);
  log('admin', { url: p.url(), navigations: nav, text: await text(p), cookie_names: (await ctx.cookies()).map((c) => `${c.name}@${c.domain}`) });
  await shot(p, '3_admin');
  if (args['session-out']) {
    const host = new URL(URL0).hostname;
    const c = (await ctx.cookies()).find((k) => k.name === 'CF_Authorization' && k.domain.replace(/^\./, '') === host);
    if (!c) throw new Error('no CF_Authorization cookie for the board host');
    fs.writeFileSync(args['session-out'], c.value + '\n', { mode: 0o600 });
    fs.chmodSync(args['session-out'], 0o600);
    log('session_out', { written: true });
  }
  const api = await p.evaluate(async () => {
    const r = await fetch('/api/admin/jobs?limit=1', { credentials: 'include' }).catch(() => null);
    return r ? { status: r.status, body_start: (await r.text()).slice(0, 200) } : null;
  });
  log('api_admin_jobs', api || { status: null });
  const r2 = await ctx.request.get(URL0, { maxRedirects: 0 });
  log('admin_get_with_session', { status: r2.status() });
  if (mode === 'idp') {
    const rr = await ctx.request.post(ISSUER + '/verify', { form: { flow, code }, maxRedirects: 0 });
    log('reuse_code', { status: rr.status(), location: rr.headers().location || null,
      text: (await rr.text()).replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').slice(0, 300) });
  }
} catch (e) {
  log('error', { msg: String(e).slice(0, 500), url: p.url(), text: await text(p) });
  await shot(p, 'err');
  process.exitCode = 1;
}
await b.close();
