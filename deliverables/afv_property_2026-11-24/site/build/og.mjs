// Renders the 1200x630 Open Graph image to assets/img/og.png. usage: node build/og.mjs
import { readFileSync } from 'node:fs';
import { join, dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const { chromium } = await import(pathToFileURL(resolve(ROOT, '..', 'qa', 'pw.mjs')).href);
const d = (f, t) => `data:${t};base64,` + readFileSync(join(ROOT, f)).toString('base64');
const html = `<!doctype html><html><body style="margin:0;width:1200px;height:630px;position:relative;overflow:hidden;background:#0A1634;font-family:Georgia,serif">
<img src="${d('assets/img/hero/hero-house.webp', 'image/webp')}" style="position:absolute;right:-180px;top:0;height:630px">
<div style="position:absolute;inset:0;background:linear-gradient(90deg,#0A1634 0%,rgba(10,22,52,.92) 42%,rgba(10,22,52,0) 75%)"></div>
<div style="position:absolute;left:72px;top:70px;width:620px">
<div style="background:#FBF8F2;display:inline-block;padding:14px 18px;border-radius:12px"><img src="${d('assets/img/brand/logo-h128.png', 'image/png')}" style="height:96px;display:block"></div>
<h1 style="color:#F7F3EA;font-size:64px;line-height:1.08;margin:36px 0 18px;font-weight:600">Better homes, better value.</h1>
<p style="color:#D49A3A;font-size:34px;margin:0">We make property simpler.</p>
<p style="color:#C9D0E0;font:500 22px Arial,sans-serif;margin:28px 0 0">East Suffolk, west London, the West Midlands and west Cumbria</p></div></body></html>`;
const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1200, height: 630 } });
await p.setContent(html, { waitUntil: 'load' }); await p.screenshot({ path: join(ROOT, 'assets/img/og.png') }); await b.close(); const { spawnSync } = await import('node:child_process'); spawnSync('python3', ['-c', "from PIL import Image; import os; Image.open('assets/img/og.png').convert('RGB').save('assets/img/og.jpg', quality=85, optimize=True); os.remove('assets/img/og.png')"], { cwd: ROOT, stdio: 'inherit' }); console.log('og.jpg written');
