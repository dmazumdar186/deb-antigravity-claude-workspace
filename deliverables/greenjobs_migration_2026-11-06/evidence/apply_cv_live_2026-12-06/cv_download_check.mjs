// Second employer sign-in: CV download headers for the test application (file n=0 per the files list).
import pw from '/opt/node22/lib/node_modules/playwright/index.js'; const { chromium } = pw; import fs from 'fs';
const [out] = process.argv.slice(2); const D = '/tmp/claude-0/s/097048707507/scratchpad/apply/';
const APP = 'uk:apply:98c859b1-dda5-4d68-9b12-544595cbacd7'; const R = { started: new Date().toISOString() };
const b = await chromium.launch({ args: ['--no-sandbox'] }); const p = await (await b.newContext()).newPage();
try {
  await p.goto('https://www.greenjobs.co.uk/uk/account/', { waitUntil: 'load' });
  const f = p.locator('form[action$="/account/sign-in"]'); await f.locator('input[name="email"]').fill('debanjan@prodcraft.fyi');
  await Promise.all([p.waitForLoadState('load'), f.locator('[type="submit"]').click()]); fs.writeFileSync(D + 'link.ready', '1');
  let link; for (let i = 0; i < 200 && !link; i++) { if (fs.existsSync(D + 'link.txt')) { link = fs.readFileSync(D + 'link.txt', 'utf8').trim(); fs.unlinkSync(D + 'link.txt'); } else await p.waitForTimeout(1500); }
  await p.goto(link, { waitUntil: 'load' });
  const fin = p.locator('main form button[type="submit"], main form input[type="submit"]').filter({ hasText: /sign in/i }).first();
  if (await fin.count()) await Promise.all([p.waitForNavigation({ waitUntil: 'load' }), fin.click()]);
  R.download = await p.evaluate(async (a) => { const r = await fetch(`/api/employer/applications/${encodeURIComponent(a)}/files/0`, { credentials: 'include' }); const buf = await r.arrayBuffer(); return { status: r.status, ct: r.headers.get('content-type'), cd: r.headers.get('content-disposition'), bytes: buf.byteLength }; }, APP);
  R.pass = R.download.status === 200;
} catch (e) { R.error = String(e.message).slice(0, 300); R.pass = false; }
finally { R.finished = new Date().toISOString(); fs.writeFileSync(out, JSON.stringify(R, null, 2)); await b.close(); }
