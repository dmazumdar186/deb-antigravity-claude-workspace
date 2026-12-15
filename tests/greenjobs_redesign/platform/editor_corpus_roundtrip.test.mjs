// GRE-5 corpus gate (9 Dec 2026): run the console description editor (the real console page + console.js in Chromium)
// and the public description renderer over EVERY stored job description from a read-only export, so the new editor
// is proven not to break any client's job. No network, no database: the export is a local file or directory.
//
// Usage: EDITOR_CORPUS=/path/export(.json|dir of *.json) node --test tests/greenjobs_redesign/platform/editor_corpus_roundtrip.test.mjs
//    or: node tests/greenjobs_redesign/platform/editor_corpus_roundtrip.test.mjs /path/export
// Export rows: [{ id, site, status, description }, ...]. Optional: EDITOR_CORPUS_REPORT=/path/report.json (counts,
// ids and tag-structure-only samples; never description text), EDITOR_CORPUS_LIMIT=N, EDITOR_CORPUS_SEED=N.
// Without an export (CI) the same checks run over the checked-in SYNTHETIC corpus (generated shapes, no real data:
// tests/greenjobs_redesign/fixtures/synthetic_corpus/). With an export, BOTH runs happen: synthetic, then production.
// The synthetic run is named as such; it is never reported as the production run.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { consoleHtml, consoleAsset, serialiseEditor, storedToEditor } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/console.js';
import { descriptionHtml } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/sanitise.js';
import { renderDescription } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/validate.js';

const CORPUS = process.env.EDITOR_CORPUS || process.argv.slice(2).find((a) => !a.startsWith('-')) || '';
const REPORT = process.env.EDITOR_CORPUS_REPORT || '';
const LIMIT = Number(process.env.EDITOR_CORPUS_LIMIT || 0);
const SEED = Number(process.env.EDITOR_CORPUS_SEED || 20261209);
const CHM = 'gj-befa6515-1e03-4780-9c4c-70267266b981';
const WORKERS = Math.max(1, Math.min(8, Number(process.env.EDITOR_CORPUS_WORKERS || 4)));
const BATCH = 400;

const SYNTH_DIR = fileURLToPath(new URL('../fixtures/synthetic_corpus/', import.meta.url));
const SYNTH = join(SYNTH_DIR, 'editor_corpus.json');
// Known product defects the synthetic corpus exposes, per check: the synthetic run asserts the failing ids are EXACTLY
// these (a new failure fails; a fixed defect also fails until it is removed from the file). Never applied to an export.
const KNOWN = JSON.parse(readFileSync(join(SYNTH_DIR, 'known_defects.json'), 'utf8')).editor_corpus_roundtrip;

const require = createRequire(import.meta.url);
let pw = null;
let browser = null;
for (const mod of ['playwright', '/opt/node-tools/node_modules/playwright', '/opt/node22/lib/node_modules/playwright']) {
  try { pw = require(mod); break; } catch { /* next */ }
}
if (pw) {
  try { browser = await pw.chromium.launch({ args: ['--no-sandbox', '--disable-gpu'] }); } catch { browser = null; }
}
// No browser is a FAIL, never a skip: CI installs Chromium (greenjobs_ci.yml), and a skip here would hide the gate.
const NO_BROWSER = 'Playwright Chromium not available: install playwright + chromium (CI does, greenjobs_ci.yml)';
if (!browser) console.log('# editor_corpus_roundtrip: ' + NO_BROWSER);
if (!CORPUS) console.log('# editor_corpus_roundtrip: no export given (EDITOR_CORPUS unset): running the SYNTHETIC corpus only; the production corpus run needs EDITOR_CORPUS=/path/export.json');
after(async () => { if (browser) await browser.close(); });

function loadCorpus(p) {
  const files = statSync(p).isDirectory() ? readdirSync(p).filter((f) => f.endsWith('.json')).sort().map((f) => join(p, f)) : [p];
  const rows = [];
  for (const f of files) rows.push(...JSON.parse(readFileSync(f, 'utf8')));
  return LIMIT > 0 ? rows.slice(0, LIMIT) : rows;
}

/** Tag structure only: every text run becomes [N chars]; tags keep their name, attributes dropped. Never the text. */
export function redact(s) {
  return String(s).replace(/<\s*(\/?)\s*([a-zA-Z0-9]+)[^>]*>|([^<]+)/g, (m, slash, name, text) => (text !== undefined
    ? (text.trim() ? '[' + text.length + ' chars]' : text.replace(/\n/g, '\\n')) : '<' + slash + name.toLowerCase() + '>')).slice(0, 400);
}

function rng(seed) {
  let x = seed >>> 0 || 1;
  return () => { x ^= x << 13; x >>>= 0; x ^= x >> 17; x ^= x << 5; x >>>= 0; return x / 4294967296; };
}

const LOOKS_HTML = /<\/?(p|br|ul|ol|li|div|b|strong|em|i|u|h[1-6]|a|span|table|tr|td|blockquote)\b[^>]*>/i;
// code the client would read as markup in visible text
const RAW_CODE = /<\/?[a-zA-Z][a-zA-Z0-9]*(?:\s[^<>]*)?\/?>|&lt;|&gt;|&amp;|&nbsp;|&#\d+;?|&#x[0-9a-f]+;?/i;
const PUBLIC_CODE = /<br\s*\/?>|<\/?p>|<\/?b>|&lt;|&nbsp;/i;

function job(r, i) {
  return {
    id: r.site + ':' + r.id, version: 1, title: 'CJ' + i + 'Z job', employer: 'Corpus Employer', location: 'Cork', status: r.status === 'closed' ? 'closed' : 'live',
    closing: '2027-01-31', description: r.description, summary: '', apply_mode: 'email', apply_email: 'hr@example.ie', apply_url: '',
    sectors: [], region: '', url: 'https://example.invalid/j/' + i, sites: [r.site === 'uk' ? 'uk' : 'ie'],
  };
}

async function startServer() {
  const html = await consoleHtml('ie', 'staff@example.ie').text();
  const js = await consoleAsset('console.js').text();
  const css = await consoleAsset('console.css').text();
  const state = { jobs: [], puts: [] };
  const server = createServer((req, res) => {
    let body = '';
    req.on('data', (c) => { body += c; });
    req.on('end', () => {
      const url = new URL(req.url, 'http://x');
      const send = (status, type, text) => { res.writeHead(status, { 'Content-Type': type }); res.end(text); };
      if (url.pathname === '/admin/' || url.pathname === '/admin') return send(200, 'text/html; charset=utf-8', html);
      if (url.pathname === '/admin/console.js') return send(200, 'text/javascript', js);
      if (url.pathname === '/admin/console.css') return send(200, 'text/css', css);
      if (req.method === 'GET' && url.pathname === '/api/admin/jobs') return send(200, 'application/json', JSON.stringify({ jobs: state.jobs, total: state.jobs.length, next_offset: null }));
      if (req.method === 'PUT' && url.pathname.startsWith('/api/admin/jobs/')) { state.puts.push(JSON.parse(body)); return send(200, 'application/json', '{"ok":true}'); }
      return send(200, 'application/json', '{}');
    });
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  return { server, base: 'http://127.0.0.1:' + server.address().port, state };
}

// In the page: the exact loadEditor() sequence of console.js on the real #desc-editor box, then the checks.
function installProbe(src) {
  /* eslint-disable no-new-func */
  window.__name = (f) => f;
  // same names as the console.js closure (storedToEditor calls serialiseEditor by name)
  window.serialiseEditor = (0, eval)('(' + src.ser + ')');
  window.__ser = window.serialiseEditor;
  window.__s2e = (0, eval)('(' + src.s2e + ')');
  window.__parse = (h) => new DOMParser().parseFromString(String(h), 'text/html').body;
  const sink = document.createElement('div');
  sink.id = '__sink';
  sink.style.cssText = 'position:absolute;left:-20000px;top:0;width:900px';
  document.body.append(sink);
  window.__probe = (items) => {
    const ed = document.getElementById('desc-editor');
    const parse = window.__parse;
    const load = (stored) => ed.replaceChildren(...Array.from(parse(window.__s2e(stored, parse)).childNodes));
    const vis = (html) => { sink.innerHTML = html; const t = sink.innerText; sink.replaceChildren(); return t; };
    const lines = (t) => t.split('\n').map((l) => l.replace(/\s+/g, ' ').trim()).filter(Boolean);
    const out = [];
    for (const it of items) {
      load(it.d);
      const editorText = ed.innerText;
      const ser = window.__ser(ed);
      // second unedited pass over an edited save: must converge
      load(ser);
      const ser2 = window.__ser(ed);
      const pubText = vis(it.pub);
      const pubSerText = vis(it.pubSer || '');
      // reference line boundaries of the stored description, as a browser would lay out the employer's own markup
      let ref;
      if (it.html) {
        // A description cut mid-tag (the 20,000-char column limit, e.g. uk:strat:11512796) ends in an unterminated "<a href=..." a browser
        // swallows whole; sanitise.js shows that tail as text, so the reference must read it as text too or every seam in it looks "glued".
        let dh = it.d; const lt = dh.lastIndexOf('<');
        if (lt > dh.lastIndexOf('>') && /^<\/?[a-zA-Z]/.test(dh.slice(lt))) dh = dh.slice(0, lt) + '&lt;' + dh.slice(lt + 1);
        const doc = parse(dh);
        for (const n of doc.querySelectorAll('script,style,img,iframe,object,embed,video,audio,link,meta,svg,picture,source,form,input,textarea,select,button,details,marquee,frameset,frame')) n.remove();
        for (const n of doc.querySelectorAll('*')) for (const a of Array.from(n.attributes)) if (/^on/i.test(a.name) || a.name === 'style') n.removeAttribute(a.name);
        ref = lines(vis(doc.innerHTML));
      } else ref = lines(it.d.replace(/\r\n?/g, '\n'));
      const pubOneLine = pubText.replace(/[ \t ]+/g, ' ');
      const glued = [];
      for (let k = 0; k + 1 < ref.length && glued.length < 3; k++) {
        const a = ref[k]; const b = ref[k + 1];
        if (/[a-z,]$/.test(a) && /^[a-z]/.test(b)) continue; // a sentence wrapped across two blocks is one paragraph by design
        const tail = a.slice(-14); const head = b.slice(0, 14);
        if (tail.length < 4 || head.length < 4) continue;
        // The seam is glued only if the public page holds MORE occurrences of the joined phrase than the stored lines do:
        // a phrase the employer already wrote on one stored line (a repeated block, an inline 'A. B') is not a glue.
        const seam = (s) => pubOneLine.split(s).length - 1 - ref.reduce((n, l) => n + (l.split(s).length - 1), 0);
        if (seam(tail + ' ' + head) > 0 || seam(tail + head) > 0) glued.push(k);
      }
      // A line that starts with a bullet glyph is the same visible text as a real list item (sanitise.js bulletsToLists
      // turns it into <li>, whose browser marker replaces the glyph; innerText omits markers), so the glyph is not text.
      const norm = (t) => t.split('\n').map((l) => l.replace(/^(?:[\s\u00a0]*[*\u2022\u00b7\u25aa\u2013-][\s\u00a0]+)+/, '')).join(' ').replace(/(^|\s)[*\u2022\u00b7\u25aa\u2013-](?=\s|$)/g, ' ').replace(/[\s\u00a0]+/g, ' ').trim();
      const A = norm(pubText); const B = norm(pubSerText);
      let diff = '';
      if (A !== B) {
        let i = 0; while (i < A.length && A[i] === B[i]) i++;
        const cls = (ch) => (ch === undefined ? 'end' : /\s/.test(ch) ? 'space' : /[\u2022\u00b7\u25aa*\u2013-]/.test(ch) ? 'bullet' : /[A-Za-z]/.test(ch) ? 'letter' : /\d/.test(ch) ? 'digit' : 'punct:' + ch.codePointAt(0).toString(16));
        diff = cls(A[i]) + '>' + cls(B[i]);
      }
      out.push({ editorText, ser, ser2, pubText, glued, textKept: A === B, diff });
    }
    return out;
  };
}

function classifyRoundTrip(d, ser) {
  if (!LOOKS_HTML.test(d)) return 'plain_text_wrapped_in_markup';
  const strip = (s) => s.replace(/\s+/g, '');
  if (strip(d) === strip(ser)) return 'whitespace_only';
  if (/<(strong|em|div|span|h[1-6]|u|table|font)\b|<br\s*\/>|&#|&[a-z]+;/i.test(d)) return 'tag_or_entity_normalised';
  return 'other_html_rewrite';
}

/** Visible text to place a caret in (the edit simulation needs one): an empty or tags-only description has none. */
const HAS_TEXT = (d) => /[\p{L}\p{N}]{2}/u.test(String(d).replace(/<[^>]*>/g, ' '));

/** The failing ids of one check: production (known = null) must be empty; synthetic must equal the known list. */
function assertIds(name, ids, known, msg) {
  if (!known) return assert.equal(ids.length, 0, msg + ids.slice(0, 50).join(', '));
  const want = [...(known[name] || [])].sort();
  assert.deepEqual([...new Set(ids)].sort(), want, `${msg}(synthetic corpus: failing ids must equal known_defects.json ${name}) `);
}

async function runCorpus(t, label, rows, known) {
  assert.ok(browser, NO_BROWSER);
  const t0 = Date.now();
  const { server, base, state } = await startServer();
  t.after(() => server.close());
  const src = { ser: serialiseEditor.toString(), s2e: storedToEditor.toString() };
  const R = {
    total: rows.length, by_site_status: {}, roundtrip_fail: [], roundtrip_classes: {}, idempotent_fail: [], edited_save_text_changed: [], edited_save_diff_classes: {}, raw_code_tokens: {},
    raw_codes_fail: [], raw_codes_also_on_public_page: [], public_code_fail: [], public_glued_fail: [], samples: {}, unedited_save_ui: { checked: 0, fail: [] },
    edit_sim: [], page_errors: [],
  };
  const sample = (k, d) => { if (!R.samples[k]) R.samples[k] = redact(d); };
  // the hidden textarea's value setter normalises CR LF / CR to LF (HTML spec), so these change on an unedited Save
  R.stored_cr = [];
  for (const r of rows) { const k = r.site + '/' + r.status; R.by_site_status[k] = (R.by_site_status[k] || 0) + 1; if (/\r/.test(r.description)) R.stored_cr.push(r.id); }

  // 1-3: every row, WORKERS pages in parallel, BATCH rows per round trip into the page
  async function openPage(ctx) {
    const page = await ctx.newPage();
    page.on('pageerror', (e) => R.page_errors.push(String(e).slice(0, 200)));
    page.on('dialog', (dl) => dl.accept('https://example.com/apply'));
    await page.goto(base + '/admin/');
    await page.evaluate(installProbe, src);
    return page;
  }
  const ctx = await browser.newContext({ bypassCSP: true });
  const pages = await Promise.all(Array.from({ length: WORKERS }, () => openPage(ctx)));
  let next = 0;
  async function worker(page) {
    for (;;) {
      const start = next; next += BATCH;
      if (start >= rows.length) return;
      const slice = rows.slice(start, start + BATCH);
      const items = slice.map((r) => ({ d: r.description, html: LOOKS_HTML.test(r.description), pub: descriptionHtml(r.description, 'https://example.invalid/', renderDescription) }));
      const res = await page.evaluate((x) => window.__probe(x), items);
      // public render of the edited-save form, for the "an edited save keeps the visible text" comparison
      const items2 = slice.map((r, i) => ({ d: res[i].ser, html: true, pub: descriptionHtml(res[i].ser, 'https://example.invalid/', renderDescription), pubSer: items[i].pub }));
      const res2 = await page.evaluate((x) => window.__probe(x), items2);
      slice.forEach((r, i) => {
        const d = r.description; const o = res[i];
        if (o.ser !== d) {
          R.roundtrip_fail.push(r.id);
          const c = classifyRoundTrip(d, o.ser);
          R.roundtrip_classes[c] = (R.roundtrip_classes[c] || 0) + 1;
          sample('roundtrip:' + c, d); sample('roundtrip:' + c + ':editor_saves', o.ser);
        }
        if (o.ser2 !== o.ser) { R.idempotent_fail.push(r.id); sample('idempotent', d); }
        if (!res2[i].textKept) {
          R.edited_save_text_changed.push(r.id); sample('edited_save_text_changed:' + res2[i].diff, d);
          R.edited_save_diff_classes[res2[i].diff] = (R.edited_save_diff_classes[res2[i].diff] || 0) + 1;
        }
        if (RAW_CODE.test(o.editorText)) {
          // the same code in the public page text = the stored text itself holds it as literal text (data, not editor)
          const m = o.editorText.match(RAW_CODE)[0];
          const tokn = /^</.test(m) ? '<tag>' : m.toLowerCase().replace(/&#x?[0-9a-f]+;?/, '&#N;');
          R.raw_code_tokens[tokn] = (R.raw_code_tokens[tokn] || 0) + 1;
          if (o.pubText.includes(m)) { R.raw_codes_also_on_public_page.push(r.id); sample('raw_codes_source_literal', d); }
          else { R.raw_codes_fail.push(r.id); sample('raw_codes', d); }
        }
        if (PUBLIC_CODE.test(o.pubText)) { R.public_code_fail.push(r.id); sample('public_code', d); }
        if (o.glued.length) { R.public_glued_fail.push(r.id); sample('public_glued', d); }
      });
    }
  }
  await Promise.all(pages.map(worker));
  await Promise.all(pages.map((p) => p.close()));

  // 4: real UI on 20 random rows + the CHM job: Edit, caret mid-text, Bold, type 3 chars, Bulleted list, caret, Ctrl+Z;
  // then Save unedited on a fresh load and compare the PUT body byte for byte.
  const rand = rng(SEED);
  const picked = new Set();
  const chm = rows.findIndex((r) => r.id === CHM || r.id.endsWith(':' + CHM.replace(/^gj-/, 'gj:')));
  // only rows with visible text can take a caret (an empty / tags-only description has no text node to edit)
  const editable = rows.filter((r, i) => i !== chm && HAS_TEXT(r.description)).length;
  while (picked.size < Math.min(20, editable)) { const i = Math.floor(rand() * rows.length); if (i !== chm && HAS_TEXT(rows[i].description)) picked.add(i); }
  const sim = [...picked];
  if (chm >= 0) sim.push(chm);
  state.jobs = sim.map((i) => job(rows[i], i));
  const page = await ctx.newPage();
  page.on('pageerror', (e) => R.page_errors.push(String(e).slice(0, 200)));
  await page.goto(base + '/admin/');
  await page.waitForSelector('#jobs tr');
  const mod = process.platform === 'darwin' ? 'Meta' : 'Control';
  const html = () => page.$eval('#desc-editor', (e) => e.innerHTML);
  const caret = () => page.evaluate(() => {
    const ed = document.getElementById('desc-editor'); const s = window.getSelection();
    if (!s.rangeCount || !ed.contains(s.getRangeAt(0).endContainer)) return null;
    const r = s.getRangeAt(0); const pre = document.createRange(); pre.selectNodeContents(ed); pre.setEnd(r.endContainer, r.endOffset);
    const post = document.createRange(); post.selectNodeContents(ed); post.setStart(r.endContainer, r.endOffset);
    return { before: pre.toString(), after: post.toString() };
  });
  for (const i of sim) {
    const r = rows[i]; const tok = 'CJ' + i + 'Z job';
    const res = { id: r.id, chm: i === chm, caret_kept: false, undo_restores: false, original_restorable: false, unedited_save_identical: false, note: '' };
    try {
      await page.click(`#jobs tr:has-text("${tok}") button:has-text("Edit")`);
      const h0 = await html();
      const placed = await page.evaluate(() => {
        const ed = document.getElementById('desc-editor');
        const w = document.createTreeWalker(ed, NodeFilter.SHOW_TEXT); const nodes = []; let n; let total = 0;
        while ((n = w.nextNode())) { if (n.nodeValue.trim().length >= 2) { nodes.push(n); total += n.nodeValue.length; } }
        if (!nodes.length) return false;
        let target = Math.floor(total / 2);
        for (const x of nodes) {
          if (target < x.nodeValue.length) {
            const off = Math.max(1, Math.min(x.nodeValue.length - 1, target));
            const rg = document.createRange(); rg.setStart(x, off); rg.collapse(true);
            ed.focus(); const s = window.getSelection(); s.removeAllRanges(); s.addRange(rg); return true;
          }
          target -= x.nodeValue.length;
        }
        return false;
      });
      if (!placed) { res.note = 'no text node'; R.edit_sim.push(res); continue; }
      await page.waitForTimeout(30);
      await page.click('#desc-tools button[data-fmt="b"]');
      await page.keyboard.type('Zq7');
      const h1 = await html();
      await page.click('#desc-tools button[data-fmt="ul"]');
      const c = await caret();
      res.caret_kept = Boolean(c && c.before.endsWith('Zq7') && c.after.replace(/\s/g, '').length > 0);
      // where the caret went: right after the typed chars (kept), at the end of the box, or elsewhere (the block start)
      res.caret = c ? { pos: c.before.length, len: c.before.length + c.after.length, typed_at: (c.before + c.after).indexOf('Zq7') + 3 } : null;
      res.caret_at_end = Boolean(c && c.after.replace(/\s/g, '').length === 0);
      if (c && !res.caret_kept) {
        const full = c.before + c.after; const blockStart = Math.max(full.lastIndexOf('\n', res.caret.typed_at - 4) + 1, 0);
        res.caret_class = res.caret_at_end ? 'jumped_to_end' : c.before.length === blockStart || /\n$/.test(c.before) || c.before.length < res.caret.typed_at ? 'moved_back_to_block_start_or_earlier' : 'moved_elsewhere';
      }
      res.bold_typed = /<b>Zq7<\/b>/.test(h1);
      await page.keyboard.press(mod + '+z');
      res.undo_restores = (await html()) === h1;
      for (let k = 0; k < 8 && (await html()) !== h0; k++) await page.keyboard.press(mod + '+z');
      res.original_restorable = (await html()) === h0;
      // fresh load, no edits, Save: the PUT carries the stored description byte-identical
      await page.click(`#jobs tr:has-text("${tok}") button:has-text("Edit")`);
      await page.evaluate(() => {
        const s = document.querySelector('select[name="sector1"]');
        if (!s.value) { const o = Array.from(s.options).find((x) => x.value); if (o) s.value = o.value; }
        document.getElementById('msg').textContent = '';
      });
      const n0 = state.puts.length;
      await page.click('#job-form button[type="submit"]');
      await page.waitForFunction(() => /Saved|Not saved/.test(document.getElementById('msg').textContent), null, { timeout: 5000 });
      res.unedited_save_identical = state.puts.length === n0 + 1 && state.puts[n0].description === r.description;
      if (!res.unedited_save_identical) {
        const got = state.puts.length === n0 + 1 ? state.puts[n0].description : null;
        res.unedited_save_diag = {
          saved: got !== null, msg: got === null ? (await page.textContent('#msg')).slice(0, 80) : '',
          stored_has_cr: /\r/.test(r.description), equal_after_crlf_to_lf: got !== null && got === r.description.replace(/\r\n?/g, '\n'),
          stored_len: r.description.length, put_len: got === null ? -1 : got.length,
        };
      }
      R.unedited_save_ui.checked++;
      if (!res.unedited_save_identical) R.unedited_save_ui.fail.push(r.id);
      await page.waitForSelector(`#jobs tr:has-text("${tok}")`);
    } catch (e) { res.note = 'error: ' + String(e.message || e).slice(0, 120); }
    if (!res.caret_kept || !res.undo_restores) sample('edit_sim:' + r.id, r.description);
    R.edit_sim.push(res);
  }
  await ctx.close();

  R.runtime_s = Math.round((Date.now() - t0) / 1000);
  const summary = {
    corpus: label, total: R.total, by_site_status: R.by_site_status,
    roundtrip: { fail: R.roundtrip_fail.length, classes: R.roundtrip_classes },
    idempotent_fail: R.idempotent_fail.length, edited_save_text_changed: R.edited_save_text_changed.length,
    raw_codes: { fail: R.raw_codes_fail.length, also_on_public_page: R.raw_codes_also_on_public_page.length, tokens: R.raw_code_tokens },
    edited_save_diff_classes: R.edited_save_diff_classes,
    public_code_fail: R.public_code_fail.length, public_glued_fail: R.public_glued_fail.length,
    unedited_save_ui: { checked: R.unedited_save_ui.checked, fail: R.unedited_save_ui.fail.length, crlf_only: R.edit_sim.filter((x) => x.unedited_save_diag && x.unedited_save_diag.equal_after_crlf_to_lf).length },
    stored_with_cr: R.stored_cr.length,
    edit_sim: { n: R.edit_sim.length, caret_fail: R.edit_sim.filter((x) => !x.caret_kept).length, caret_at_end: R.edit_sim.filter((x) => x.caret_at_end).length, undo_fail: R.edit_sim.filter((x) => !x.undo_restores).length },
    page_errors: R.page_errors.length, runtime_s: R.runtime_s,
  };
  console.log('# editor_corpus_roundtrip ' + JSON.stringify(summary));
  if (REPORT) writeFileSync(REPORT, JSON.stringify({ summary, ...R }, null, 1), { mode: 0o600 });

  assert.ok(R.total > 0, 'empty corpus');
  assert.deepEqual(R.page_errors, [], 'no page errors');
  assertIds('unedited_save_ui', R.unedited_save_ui.fail, known, 'unedited Save changed the stored description: ');
  assertIds('idempotent_fail', R.idempotent_fail, known, 'a second save of an edited description is not stable: ');
  assertIds('raw_codes_fail', R.raw_codes_fail, known, 'raw codes visible in the editor: ');
  assertIds('public_code_fail', R.public_code_fail, known, 'raw codes visible on the public page: ');
  assertIds('public_glued_fail', R.public_glued_fail, known, 'blocks glued on one line on the public page: ');
  // the caret must neither jump to the end nor leave the typed text (the next key must land right after it)
  for (const x of R.edit_sim) assert.ok(!x.caret_at_end && x.caret_kept && x.undo_restores, 'edit simulation ' + x.id + ': ' + JSON.stringify(x));
  // Agreed 2026-12-10: the byte-identical roundtrip of serialiseEditor(storedToEditor(d)) is replaced by three checks.
  // (a) an unedited save is byte-identical: asserted above (unedited_save_ui). (b) an edited save keeps the visible text:
  assertIds('edited_save_text_changed', R.edited_save_text_changed, known, 'an edited save changed the visible text: ');
  // (c) a second save is idempotent: asserted above (idempotent_fail).
  return summary;
}

test('GRE-5 editor over the SYNTHETIC corpus (generated shapes, no real data): round-trip, no raw codes, public render, edit simulation', { timeout: 600_000 }, async (t) => {
  const rows = JSON.parse(readFileSync(SYNTH, 'utf8'));
  const summary = await runCorpus(t, 'synthetic', rows, KNOWN);
  // the synthetic run must really exercise the checks: every row, and a full edit simulation
  assert.equal(summary.total, rows.length);
  assert.ok(summary.edit_sim.n >= 20, 'edit simulation ran on >= 20 rows, got ' + summary.edit_sim.n);
  assert.ok(summary.unedited_save_ui.checked >= 20, 'unedited Save checked on >= 20 rows, got ' + summary.unedited_save_ui.checked);
});

// Registered only with an export: without one there is no production run to report (the log line above says so),
// so CI shows one synthetic test, not a pass and not a silent skip under the production name.
if (CORPUS) {
  test('GRE-5 editor over every stored production description: round-trip, no raw codes, public render, edit simulation', { timeout: 3_600_000 }, async (t) => {
    await runCorpus(t, 'production', loadCorpus(CORPUS), null);
  });
}
