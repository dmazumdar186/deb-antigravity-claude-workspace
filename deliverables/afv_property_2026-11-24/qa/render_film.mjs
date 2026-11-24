// Render the 16 s brand film from the live hero scene (no AI video, no people):
// node qa/render_film.mjs <base-url> <framesdir>   then ffmpeg (see HANDOFF)
import { chromium, GL_ARGS } from './pw.mjs';
import { mkdirSync } from 'node:fs';
const [base = 'http://127.0.0.1:8788', out = 'frames'] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const FPS = 24, SECS = 16, N = FPS * SECS;
const b = await chromium.launch({ args: GL_ARGS });
const page = await (await b.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 })).newPage();
await page.goto(`${base}/?still=0`, { waitUntil: 'load' });
await page.waitForFunction(() => window.__afvHeroReady === true, null, { timeout: 90000 });
await page.evaluate(() => document.querySelectorAll('.hero__copy,.hero__rail,.hero__shade,.hdr,.hero__poster').forEach((e) => { e.style.display = 'none'; }));
const ease = (t) => t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
for (let i = 0; i < N; i++) {
  const t = i / (N - 1); const p = Math.min(1, ease(Math.min(1, t * 1.08)));
  await page.evaluate(([p, tt]) => { window.__afvT = 40 + tt; window.__afvHero.setProgress(p); }, [p, t * SECS]);
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  await page.locator('canvas.hero__canvas').screenshot({ path: `${out}/f${String(i).padStart(4, '0')}.png` });
  if (i % 48 === 0) console.log('frame', i, 'p', p.toFixed(3));
}
await b.close();
