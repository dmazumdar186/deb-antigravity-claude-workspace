// GreenJobs H5: one staff form in real Chromium on the staging board (called by h5_staging_cases.py, never on its own).
// description: "create" fills the Create company form with a logo file and submits it once; "job" fills the job form and
//   double-clicks Save. Refuses any host that is not a staging board, for the page and for every request it makes.
// inputs: stdin JSON {task: create|job, board, cookie: Playwright cookie entry, company + logo_b64 | job}
// outputs: stdout one JSON line {result, logo} (the messages the page shows) or {error}; exit 0, 2 = could not start
import { createRequire } from 'node:module';

const HOSTS = new Set(['https://greenjobs-gj-stg-ie.pages.dev', 'https://greenjobs-gj-stg-uk.pages.dev']);
const require = createRequire(import.meta.url);
const out = (o, code = 0) => { process.stdout.write(JSON.stringify(o) + '\n'); process.exit(code); };
const short = (e) => String((e && e.message) || e).replace(/\s+/g, ' ').slice(0, 160);

let input = '';
for await (const c of process.stdin) input += c;
const spec = JSON.parse(input);
if (!HOSTS.has(spec.board)) out({ error: 'refused: not a staging board' }, 2);
let pw = null;
for (const m of ['playwright', '/opt/node22/lib/node_modules/playwright']) {
  try { pw = require(m); break; } catch { /* next location */ }
}
if (!pw) out({ error: 'playwright not installed' }, 2);

const text = (page, sel) => page.locator(sel).textContent().then((t) => (t || '').trim());
/** The text of `sel` once it is there and no longer a "Working"/"Saving" line. */
async function settled(page, sel, ms = 45000) {
  const end = Date.now() + ms;
  for (;;) {
    const t = await text(page, sel);
    if ((t && !/^(working|saving)/i.test(t)) || Date.now() > end) return t;
    await page.waitForTimeout(200);
  }
}

async function create(page) {
  await page.goto(spec.board + '/admin/accounts', { waitUntil: 'load', timeout: 45000 });
  for (const [k, v] of Object.entries(spec.company)) await page.fill(`#create-company [name=${k}]`, String(v));
  await page.setInputFiles('#create-company input[name=logo]', { name: 'logo.png', mimeType: 'image/png', buffer: Buffer.from(spec.logo_b64, 'base64') });
  await page.click('#create-company button[type=submit]');
  const result = await settled(page, '#company-result');
  return { result, logo: await settled(page, '#company-logo-result', 15000) };
}

async function job(page) {
  const j = spec.job;
  await page.goto(spec.board + '/admin/', { waitUntil: 'load', timeout: 45000 });
  for (const k of ['title', 'employer', 'location', 'summary', 'apply_email']) await page.fill(`#job-form [name=${k}]`, j[k]);
  await page.selectOption('#job-form [name=sector1]', j.sectors[0]);
  await page.click('#desc-editor');
  await page.keyboard.type(j.description);
  await page.dblclick('#job-form button[type=submit]');
  const result = await settled(page, '#msg');
  await page.waitForTimeout(1500); // a second save, if the page allowed one, has arrived by now
  return { result };
}

let browser;
try { browser = await pw.chromium.launch(); } catch (e) { out({ error: 'chromium did not start: ' + short(e) }, 2); }
try {
  const ctx = await browser.newContext();
  await ctx.addCookies([spec.cookie]);
  const page = await ctx.newPage();
  await page.route('**/*', (r) => (HOSTS.has(new URL(r.request().url()).origin) || r.request().url().startsWith('data:') ? r.continue() : r.abort()));
  page.on('dialog', (d) => d.dismiss().catch(() => {}));
  const answer = await (spec.task === 'job' ? job(page) : create(page));
  await browser.close();
  out(answer);
} catch (e) {
  await browser.close().catch(() => {});
  out({ error: short(e) });
}
