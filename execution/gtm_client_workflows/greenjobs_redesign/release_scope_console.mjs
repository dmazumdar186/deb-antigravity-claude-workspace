// GreenJobs release-scope gate: console errors per page in a real browser (driven by release_scope_gate.py).
// description: reads {urls, access_hosts} on stdin; loads each URL in Playwright Chromium (GET only, no clicks) and
//   prints one JSON line {pages: {url: [console error / page error text]}}.
// inputs: stdin JSON; GJ_RSG_ACCESS env (JSON Access headers) is added ONLY to requests whose host is in access_hosts,
//   via a route, so it never reaches a third-party host; it is never printed.
// outputs: stdout one JSON line; exit 0 when it ran, 2 when Chromium or the spec could not start.
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
let pw = null;
for (const m of ['playwright', '/opt/node22/lib/node_modules/playwright']) {
  try { pw = require(m); break; } catch { /* next location */ }
}
const out = (o, code = 0) => { process.stdout.write(JSON.stringify(o) + '\n'); process.exit(code); };
let input = '';
for await (const c of process.stdin) input += c;
let spec;
try { spec = JSON.parse(input); } catch { out({ error: 'bad spec' }, 2); }
if (!pw) out({ error: 'playwright not installed' }, 2);
let access = {};
try { access = JSON.parse(process.env.GJ_RSG_ACCESS || '{}'); } catch { access = {}; }
const hosts = new Set(spec.access_hosts || []);
let browser;
try { browser = await pw.chromium.launch(); } catch (e) { out({ error: `chromium did not start: ${String(e.message).slice(0, 80)}` }, 2); }
const pages = {};
for (const url of spec.urls || []) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  if (Object.keys(access).length) {
    await ctx.route('**/*', (route) => {
      const req = route.request();
      if (hosts.has(new URL(req.url()).hostname)) return route.continue({ headers: { ...req.headers(), ...access } });
      return route.continue();
    });
  }
  const page = await ctx.newPage();
  const errs = [];
  page.on('console', (m) => { if (m.type() === 'error') errs.push(m.text().slice(0, 200)); });
  page.on('pageerror', (e) => errs.push(`pageerror: ${String(e.message).slice(0, 200)}`));
  try {
    await page.goto(url, { waitUntil: 'load', timeout: 45000 });
    await page.waitForTimeout(1000);
  } catch (e) {
    errs.push(`navigation: ${String(e.message).split('\n')[0].slice(0, 120)}`);
  }
  pages[url] = errs;
  await ctx.close();
}
await browser.close();
out({ pages });
