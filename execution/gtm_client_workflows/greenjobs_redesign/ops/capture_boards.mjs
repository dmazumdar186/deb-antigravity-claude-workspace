// Full-page screenshots of the live test boards for the dated design sign-off (ops/design_snapshot.py).
// description: For each URL: 1440 light, 1440 dark and 390 light, full page, after load and a short settle.
// inputs: argv: out dir, then one or more https URLs
// outputs: <out>/<host>-<viewport>.png; non-zero exit when any capture fails
import { createRequire } from 'node:module';
import { join } from 'node:path';
const require = createRequire(import.meta.url);
let chromium;
try { ({ chromium } = require('playwright')); } catch { ({ chromium } = require('/opt/node22/lib/node_modules/playwright')); }
const [out, ...urls] = process.argv.slice(2);
if (!out || !urls.length) { console.error('usage: capture_boards.mjs OUT URL...'); process.exit(2); }
const VIEWS = [['1440', 1440, 900, false], ['1440-dark', 1440, 900, true], ['390', 390, 844, false]];
const browser = await chromium.launch({ args: ['--no-sandbox', '--disable-gpu'] });
let failures = 0;
for (const url of urls) {
  const host = new URL(url).host.replace(/[^a-z0-9.-]/gi, '_');
  for (const [tag, w, h, dark] of VIEWS) {
    const page = await browser.newPage({ viewport: { width: w, height: h }, colorScheme: dark ? 'dark' : 'light' });
    try {
      await page.goto(url, { waitUntil: 'load', timeout: 60000 });
      await page.waitForTimeout(1200);
      await page.screenshot({ path: join(out, `${host}-${tag}.png`), fullPage: true });
      console.log(`  ${host}-${tag}.png`);
    } catch (e) {
      failures++;
      console.error(`  ${host}-${tag}.png FAILED: ${String(e.message).split('\n')[0]}`);
    }
    await page.close();
  }
}
await browser.close();
process.exit(failures ? 1 : 0);
