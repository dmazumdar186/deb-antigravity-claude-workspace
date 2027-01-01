// Shared harness for the priority browser journeys (operator brief, 11 Dec 2026).
// One process = one isolated world: makeWorld() (the real Worker code, SQLite with schema + migrations, a RECORDING
// mail transport, no network) served to a real Chromium through a local Node proxy. The proxy only rewrites the
// public host and Origin so the Worker's own origin checks run exactly as on production hostnames; nothing reaches
// production D1, production R2, Resend or any employer site.
//
//   ie  -> http://127.0.0.1:<port>   (Worker host greenjobs.ie, site ie)
//   uk  -> http://localhost:<port>   (Worker host greenjobs.co.uk, site uk)
//
// Static pages (landing, assets, scripts) come from build_site.py run on the fixture; Worker paths (board, account,
// employer, admin, api) go to the Worker. Magic-link tokens are read from the recording transport, never from Resend.

import { spawnSync } from 'node:child_process';
import { createReadStream, existsSync, mkdirSync, mkdtempSync, rmSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { extname, join, normalize, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { adminRequest, makeWorld, onWorldClock, REPO, seedJob, signToken, NOW } from '../../platform/helpers.mjs';

export { adminRequest, makeWorld, seedJob, signToken, NOW, REPO };

const HERE = fileURLToPath(new URL('.', import.meta.url));
export const JOURNEYS = resolve(HERE, '..');
const SRC = join(REPO, 'deliverables', 'greenjobs_redesign_2026-09-22', 'src');
const BUILD = join(REPO, 'execution', 'gtm_client_workflows', 'greenjobs_redesign', 'build_site.py');
const WORKER_PATH = /^\/(ie|uk)\/(account|jobs|employer)(\/|$)|^\/(api|admin)(\/|$)/;
const CANON = { ie: 'greenjobs.ie', uk: 'greenjobs.co.uk' };
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json', '.svg': 'image/svg+xml', '.webp': 'image/webp', '.woff2': 'font/woff2', '.png': 'image/png', '.jpg': 'image/jpeg' };
const SIGNING_KEY = 'test-account-signing-key-0123456789abcdef';

// ---- browser -------------------------------------------------------------------------------------------------------
const require = createRequire(import.meta.url);
let browserP = null;
// Journey 05 was killed by the 120 s file limit three times on CI (last: run 52588764451) without a word about where it
// stood. Playwright's own launch limit is 180 s, longer than that, so a stuck Chromium start could never report itself.
// Now a launch gets 30 s and one retry, and a file still running after HANG_NOTE_MS prints its last browser steps.
// The note only prints: no test limit, assertion or result changes.
const LAUNCH_MS = 30_000;
const HANG_NOTE_MS = Number(process.env.GJ_HANG_NOTE_MS) || 90_000;
const trace = [];
const started = Date.now();
export function note(line) {
  trace.push(`${((Date.now() - started) / 1000).toFixed(1)}s ${String(line).replace(/\s+/g, ' ').slice(0, 200)}`);
  if (trace.length > 25) trace.shift();
}
const pwLogger = { isEnabled: (name) => name === 'api', log: (name, severity, message) => note(message) };
setTimeout(() => {
  process.stderr.write(`[journey harness] still running after ${HANG_NOTE_MS / 1000} s; last steps:\n  ${trace.join('\n  ') || '(none)'}\n`);
}, HANG_NOTE_MS).unref();

/** One launch, tried twice: only the browser start is repeated, never a check. `launch` is a parameter for its own test. */
export async function launchBrowser(launch, { ms = LAUNCH_MS } = {}) {
  for (let attempt = 1; ; attempt += 1) {
    note(`chromium launch, attempt ${attempt}`);
    try {
      const b = await launch({ args: ['--no-sandbox', '--disable-gpu'], timeout: ms, logger: pwLogger });
      note('chromium launched');
      return b;
    } catch (e) {
      note('chromium launch failed: ' + String(e));
      if (attempt === 2) throw e;
      process.stderr.write(`[journey harness] Chromium did not start, trying once more: ${String(e).slice(0, 160)}\n`);
    }
  }
}

/** Resolves { browser, reason }. reason explains a BLOCKED run (no Playwright module, or Chromium did not launch). */
export function chromium() {
  browserP ||= (async () => {
    let pw = null;
    for (const mod of ['playwright', '/opt/node-tools/node_modules/playwright', '/opt/node22/lib/node_modules/playwright']) {
      try { pw = require(mod); break; } catch { /* next candidate */ }
    }
    if (!pw) return { browser: null, reason: 'BLOCKED: playwright module not found in the resolvable paths' };
    try {
      const browser = await launchBrowser((o) => pw.chromium.launch(o));
      for (const open of ['newContext', 'newPage']) {
        const real = browser[open].bind(browser);
        browser[open] = async (o) => onWorldClock(await real(o));
      }
      return { browser, reason: '' };
    } catch (e) {
      return { browser: null, reason: 'BLOCKED: Chromium did not launch: ' + String(e).slice(0, 160) };
    }
  })();
  return browserP;
}

// ---- static site ---------------------------------------------------------------------------------------------------
const staticBuilds = new Map();
/**
 * build_site.py on the fixture, once per process and per mode. Throws loudly: a failed build is a failed gate, not a skip.
 * liveApi: true builds with --live-api (data-live-api="1"), so the sign-up forms and the board's JS call /api/* on the
 * board's own host, as production does (the Worker answers those routes there). Default builds stay as before.
 */
export function staticSite({ liveApi = false } = {}) {
  const key = liveApi ? 'live' : 'plain';
  if (!staticBuilds.has(key)) {
    // build_site.py only writes inside deliverables/ or .tmp/ (uncommitted scratch), so the build goes under .tmp/.
    const scratchRoot = join(REPO, '.tmp');
    mkdirSync(scratchRoot, { recursive: true });
    const dir = mkdtempSync(join(scratchRoot, 'gj_journey_'));
    const out = join(dir, 'site');
    const args = [BUILD, '--src', SRC, '--out', out, '--edition', 'both', '--data-fixture', join(SRC, 'data', '_fixture.json')];
    if (liveApi) args.push('--live-api');
    note('build_site.py starts');
    const r = spawnSync('python3', args, { encoding: 'utf8', timeout: 60_000 });
    note(`build_site.py ended, status ${r.status}`);
    if (r.error) throw new Error('build_site.py did not finish: ' + String(r.error).slice(0, 200));
    if (r.status !== 0) throw new Error('build_site.py failed: ' + (r.stdout + r.stderr).slice(-400));
    process.on('exit', () => { try { rmSync(dir, { recursive: true, force: true }); } catch { /* best effort */ } });
    staticBuilds.set(key, out);
  }
  return staticBuilds.get(key);
}

// ---- world + proxy -------------------------------------------------------------------------------------------------
/**
 * Start one isolated world and its proxy. `seed(w)` inserts jobs/employers directly (as an import would).
 * `staff: true` attaches a staff Access JWT to /admin and /api/admin requests (the browser never holds one).
 */
export async function startSite({ env = {}, seed = () => {}, staff = false, liveApi = false } = {}) {
  const site = staticSite({ liveApi });
  const w = await makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: SIGNING_KEY, EMPLOYER_POSTING_ENABLED: '1',
    ACCESS_SERVICE_TOKEN_IDS: 'svc-smoke.access', RATE_SIGNIN_PER_10MIN: '50', RATE_ADMIN_PER_MIN: '600',
    // CVs live in R2 (binding CVS in the test world), as in production. core.js:200 refuses uploads when this is unset.
    ACCOUNT_CV_STORE: 'r2',
    // Application CVs: production sets CV_STORAGE="r2" (platform_worker wrangler.toml:67), so the apply route keeps a copy
    // in CVS. Without it the route falls back to 'attach' (routes/apply.js:32) and no cv_key is recorded.
    CV_STORAGE: 'r2',
    // Live-mode switches so the product calls its mailer (the only way mail reaches the recorder). The recorder is the
    // injected transport (makeWorld mailTransport), so every payload is captured in-process and nothing is dispatched.
    // The key is a placeholder that is never sent anywhere: the recorder ignores it.
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', MAIL_PROVIDER: 'resend', RESEND_API_KEY: 'recorder-only-placeholder',
    ...env,
  });
  seed(w);
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://local');
    if (WORKER_PATH.test(url.pathname)) {
      const what = `${req.method} ${url.pathname}`; // path only: a query can hold a sign-in token
      note(`request ${what}`);
      res.on('finish', () => note(`answered ${what} ${res.statusCode}`));
    }
    if (!WORKER_PATH.test(url.pathname)) return serveStatic(site, url, res);
    try {
      const chunks = [];
      for await (const c of req) chunks.push(c);
      const siteKey = req.headers.host?.startsWith('localhost') ? 'uk' : 'ie';
      const headers = new Headers();
      for (const [k, v] of Object.entries(req.headers)) {
        if (typeof v === 'string' && !['host', 'connection', 'content-length', 'accept-encoding', 'origin', 'referer'].includes(k)) headers.set(k, v);
      }
      headers.set('CF-Connecting-IP', '203.0.113.77');
      if (req.headers.origin) headers.set('Origin', `https://${CANON[siteKey]}`);
      if (staff && /^\/(admin|api\/admin)(\/|$)/.test(url.pathname)) {
        headers.set('Cf-Access-Jwt-Assertion', await signToken({}, { nowMs: w.clock.now.getTime() }));
      }
      const body = ['GET', 'HEAD'].includes(req.method) ? undefined : Buffer.concat(chunks);
      const out = await w.fetch(new Request(`https://${CANON[siteKey]}${req.url}`, { method: req.method, headers, body }));
      const h = {};
      for (const [k, v] of out.headers) if (!['set-cookie', 'content-encoding', 'content-length', 'transfer-encoding'].includes(k)) h[k] = v;
      const cookies = out.headers.getSetCookie?.() || [];
      if (cookies.length) h['set-cookie'] = cookies;
      res.writeHead(out.status, h);
      res.end(Buffer.from(await out.arrayBuffer()));
    } catch (e) {
      res.writeHead(599, { 'content-type': 'text/plain' });
      res.end('proxy error: ' + String(e).slice(0, 200));
    }
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const port = server.address().port;
  return {
    w,
    ie: `http://127.0.0.1:${port}`,
    uk: `http://localhost:${port}`,
    origin: (siteKey) => (siteKey === 'uk' ? `http://localhost:${port}` : `http://127.0.0.1:${port}`),
    // closeAllConnections: server.close() alone waits forever on a connection the browser opened ahead and never used,
    // so a failed journey hung the whole CI job for 24 minutes (run 52459121029, 29 Dec 2026).
    close: () => new Promise((r) => { server.close(r); server.closeAllConnections(); }),
  };
}

function serveStatic(site, url, res) {
  let p = normalize(decodeURIComponent(url.pathname));
  if (p.endsWith('/')) p += 'index.html';
  const f = join(site, p);
  if (!f.startsWith(site) || !existsSync(f) || !statSync(f).isFile()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { 'Content-Type': TYPES[extname(f)] || 'application/octet-stream' });
  createReadStream(f).pipe(res);
}

// ---- helpers the journeys share ------------------------------------------------------------------------------------
/** Newest mail whose body contains `needle`; returns the path + query of the link inside it (never Resend). */
export function mailLink(w, needle) {
  for (let i = w.mail.calls.length - 1; i >= 0; i--) {
    const p = w.mail.calls[i].payload;
    const text = [p.text, p.html].filter(Boolean).join('\n');
    const re = new RegExp('https?://[^\\s"<>]+' + needle.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&') + '[^\\s"<>]*');
    const m = text.match(re);
    if (m) {
      const u = new URL(m[0]);
      return u.pathname + u.search;
    }
  }
  throw new Error(`no recorded mail contains a link with "${needle}"`);
}

/** Mail the recording transport captured for one address (lower-cased match on payload.to). */
export function mailTo(w, email) {
  return w.mail.calls.filter((c) => [c.payload.to].flat().map((x) => String(x).toLowerCase()).includes(email.toLowerCase()));
}

/** One row from the world's D1, or null. Values are read straight from SQLite, never from the page. */
export function row(w, sql, ...params) {
  return w.db.q(sql, ...params)[0] ?? null;
}

export function count(w, sql, ...params) {
  return row(w, sql, ...params)?.n ?? 0;
}

/**
 * The time a person needs to fill in a form. The world's clock stands still, so without this every form is sent 0 s after
 * it was opened, which the sign-up bot check rightly turns away (minimum 2 to 3 s). Call it just before the submit click.
 */
export function typingTime(s, ms = 10_000) {
  s.w.advance(ms);
}

/**
 * Submits a form and waits until the NEXT page has loaded. page.waitForLoadState('load') is not that wait: the page on
 * screen is already loaded, so it returns at once and the test runs on while the browser is still changing pages.
 * Journey 05 then closed the page in the middle of the change and Chromium never answered (staging run 52718872236;
 * closing mid-change stalls about 500 ms locally, closing after the load 19 ms at most).
 */
export async function submitAndLoad(page, submit) {
  await Promise.all([page.waitForEvent('load'), submit()]);
}

/** Register a candidate through the real pages, then confirm the registration link from the recording transport. */
export async function registerCandidate(page, s, site, { email, name = 'Synthetic Candidate' }) {
  await page.goto(`${s.origin(site)}/${site}/account/register`);
  await page.fill('form[action$="/account/register"] [name=email]', email);
  await page.fill('form[action$="/account/register"] [name=name]', name);
  await page.check('form[action$="/account/register"] [name=privacy]');
  typingTime(s);
  await submitAndLoad(page, () => page.click('form[action$="/account/register"] button[type=submit]'));
  await page.goto(s.origin(site) + mailLink(s.w, '/account/register/verify?t='));
  await submitAndLoad(page, () => page.click('form[action$="/account/register/verify"] button[type=submit]'));
}

/** Sign in through /{site}/account/, then the verify button on the link from the recording transport. */
export async function signIn(page, s, site, email) {
  await page.goto(`${s.origin(site)}/${site}/account/`);
  await page.fill('#ac-email', email);
  typingTime(s);
  await submitAndLoad(page, () => page.click('form[action$="/account/sign-in"] button[type=submit]'));
  await page.goto(s.origin(site) + mailLink(s.w, '/account/verify?t='));
  await submitAndLoad(page, () => page.click('form[action$="/account/verify"] button[type=submit]'));
}

/** A job_facets row (the canonical sector/region/type the board filters on). Imports and the console write it; seedJob does not. */
export function seedFacets(w, jobId, { sectors = [], regions = [], job_type = null, loc_class = 'ie' } = {}) {
  // Required columns with no default (0002_job_facets.sql): taxonomy_version (1 = platform_worker/src/taxonomy.json),
  // set_by (one of console|import|feed) and updated_at.
  w.db.sqlite.prepare(`INSERT INTO job_facets (job_id, sectors_json, regions_json, job_type, loc_class, taxonomy_version, set_by, updated_at)
    VALUES (?1, ?2, ?3, ?4, ?5, 1, 'import', ?6)`)
    .run(jobId, JSON.stringify(sectors), JSON.stringify(regions), job_type, loc_class, '2026-11-07T10:00:00Z');
}

/**
 * Register a SYNTHETIC company through the real register-company page, confirm its link from the recording transport,
 * then approve it as staff with `credits` job credits (POST /api/admin/registrations/:id/approve). No live registration,
 * no real credit purchase: the approval is the staff route, driven in-process. The page stays signed in as the company.
 * Returns { employerId, approval: { status, body } }.
 */
export async function registerApprovedCompany(page, s, { email, company = 'Synthetic Wind Ltd', credits = 0, site = 'ie' }) {
  await page.goto(`${s.origin(site)}/${site}/account/register-company`);
  await page.fill('#rc-company', company);
  await page.fill('#rc-contact', 'Synthetic Contact');
  await page.fill('#rc-email', email);
  await page.fill('#rc-phone', '+353 1 000 0000');
  await page.selectOption('#rc-sites', site);
  await page.check('form[action$="/account/register-company"] [name=privacy]');
  typingTime(s);
  await submitAndLoad(page, () => page.click('form[action$="/account/register-company"] button[type=submit]'));
  await page.goto(s.origin(site) + mailLink(s.w, '/account/register/verify?t='));
  await submitAndLoad(page, () => page.click('form[action$="/account/register/verify"] button[type=submit]'));
  const reg = row(s.w, 'SELECT employer_id FROM employer_registrations WHERE email_norm = ?', email);
  if (!reg) throw new Error('no employer_registrations row after the verify step');
  // credits === null: stop after verify (the company is pending); the caller approves it.
  const approval = credits === null ? null : await approveCompany(s, reg.employer_id, credits);
  return { employerId: reg.employer_id, approval };
}

/** Staff approval through the admin route (the only approval path). Returns { status, body }. */
export async function approveCompany(s, employerId, credits) {
  const res = await s.w.fetch(await adminRequest('POST', `/api/admin/registrations/${employerId}/approve`, { body: { job_credits: credits } }));
  return { status: res.status, body: await res.json() };
}

/** The path of a public job URL returned by the Worker. The Worker returns an absolute canonical URL when CANONICAL_ORIGIN_<SITE> is set, and a relative path when it is empty (helpers.mjs baseEnv); both map onto the test origin. */
export function pathOf(url) {
  const u = new URL(url, 'https://greenjobs.ie');
  return u.pathname + u.search;
}

/**
 * A same-browser API call made inside the page, so the session cookie travels exactly as a browser sends it.
 * Playwright's Node-side page.request does not send the Secure session cookie over http://127.0.0.1, so it
 * would test a signed-out visitor. Returns { status, body } (body is parsed JSON, or null).
 */
export async function inPage(page, method, path, { body, headers = {} } = {}) {
  return page.evaluate(async ({ method, path, body, headers }) => {
    const init = { method, headers: { ...headers }, credentials: 'same-origin' };
    if (body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(body); }
    const r = await fetch(path, init);
    return { status: r.status, body: await r.json().catch(() => null) };
  }, { method, path, body, headers });
}

export const DATE_PAST = '2026-10-01T23:59:59Z';
export const SYNTHETIC_PDF = new TextEncoder().encode('%PDF-1.4\n% synthetic test CV, no personal data\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF');
