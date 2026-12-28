// Live editor check, read-only: every non-GET request is aborted, nothing is saved.
const { chromium } = require('playwright'); const fs = require('fs');
(async () => {
  const tok = fs.readFileSync(process.argv[2], 'utf8').trim();
  const vp = process.argv[3] === 'mobile' ? { width: 390, height: 844 } : { width: 1366, height: 900 };
  const b = await chromium.launch(); const ctx = await b.newContext({ viewport: vp });
  await ctx.addCookies([{ name: 'CF_Authorization', value: tok, domain: 'www.greenjobs.ie', path: '/', secure: true, httpOnly: true }]);
  const p = await ctx.newPage(); let blocked = 0;
  await p.route('**/*', r => { if (r.request().method() !== 'GET') { blocked++; return r.abort(); } return r.continue(); });
  const out = {};
  await p.goto('https://www.greenjobs.ie/admin/', { waitUntil: 'networkidle', timeout: 60000 });
  out.title_ok = !/sign in|access/i.test(await p.title());
  const edit = p.locator('button', { hasText: /^Edit$/ }); await edit.first().waitFor({ timeout: 30000 });
  out.edit_buttons = await edit.count();
  // pick the first job whose stored description has markup or entities, else the first
  await edit.nth(Number(process.env.IDX||0)).click(); await p.waitForTimeout(800);
  const ed = p.locator('#desc-editor');
  const txt0 = await ed.innerText(); const stored = await p.locator('#desc').inputValue();
  out.loaded_chars = txt0.length; out.stored_chars = stored.length;
  out.raw_codes_visible = /<\/?(p|br|ul|ol|li|strong|b|em|i|a)\b|&(amp|nbsp|lt|gt|#\d+);/i.test(txt0);
  out.paragraph_blocks = await ed.locator('p,li,div,h1,h2,h3,h4').count();
  // caret: put it after char 5 of the first block, type 2 bursts, they must sit together at that spot
  await ed.click();
  out.start_in = await ed.evaluate(e => { const b = e.querySelector('p') || e; const w = document.createTreeWalker(b, NodeFilter.SHOW_TEXT); let t = w.nextNode(); while (t && t.data.length < 6) t = w.nextNode(); const r = document.createRange(); r.setStart(t, 5); r.collapse(true); const s = getSelection(); s.removeAllRanges(); s.addRange(r); out0 = e.innerText.indexOf(t.data); return [b.tagName, out0]; });
  await p.keyboard.type('QQ7', { delay: 60 }); await p.waitForTimeout(500); await p.keyboard.type('ZZ8', { delay: 60 });
  const t1 = await ed.innerText();
  out.caret_stays = Math.abs(t1.indexOf('QQ7ZZ8') - (out.start_in[1] + 5)) <= 2; out.caret_at = t1.indexOf('QQ7ZZ8');
  // spacing: Enter makes a new paragraph, double space kept in stored value
  await p.keyboard.press('Enter'); await p.keyboard.type('a  b'); await p.waitForTimeout(400);
  const st2 = await p.locator('#desc').inputValue(); const blocks2 = await ed.locator('p,li,div,h1,h2,h3,h4').count();
  out.enter_adds_block = blocks2 > out.paragraph_blocks;
  out.double_space_kept = /a(&nbsp;| |\u00a0){2}b/.test(st2) || /a(\u00a0| ){2}b/.test(await ed.innerText());
  // bold via toolbar keeps typing position
  await p.keyboard.down('Shift'); for (let i = 0; i < 4; i++) await p.keyboard.press('ArrowLeft'); await p.keyboard.up('Shift');
  await p.keyboard.press('Control+b'); out.bold_made = (await ed.locator('b,strong').filter({ hasText: /a\s+b/ }).count()) > 0;
  // undo: repeated Ctrl+Z removes everything typed
  for (let i = 0; i < 30; i++) await p.keyboard.press('Control+z');
  await p.waitForTimeout(400); const t3 = await ed.innerText();
  out.undo_restores = t3.replace(/\s+/g, ' ').trim() === txt0.replace(/\s+/g, ' ').trim();
  out.undo_left_typed = /QQ7|ZZ8/.test(t3);
  out.non_get_requests_blocked = blocked; out.viewport = vp.width;
  console.log(JSON.stringify(out)); await b.close();
})().catch(e => { console.log('ERR ' + String(e.message).slice(0, 300)); process.exit(1); });
