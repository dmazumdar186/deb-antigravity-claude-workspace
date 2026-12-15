// Render corpus sweep (9 Dec 2026): run every public render function over EVERY stored job from a read-only
// production export, on the job's own edition AND on the other edition (edition currency), and count each bug class
// ("€20–25/hr (advertised in euros, about £0/hr)" and its kin) separately for live and closed jobs.
// No network, no database: the export is a local file or directory of JSON pages.
//
// Usage: RENDER_CORPUS=/path/export(.json|dir of *.json) node --test tests/greenjobs_redesign/platform/render_corpus_sweep.test.mjs
// Export rows: the board SELECT of routes/board.js (j.*, employer, employer_norm, logo_key, featured, hide_contact, f_*).
// Optional: RENDER_CORPUS_REPORT=/path/report.json, RENDER_CORPUS_MD=/path/table.md (counts, ids and rendered
// salary / date / location / title strings only; never employer names, emails, CV or description text),
// RENDER_CORPUS_LIMIT=N, RENDER_CORPUS_POOL=N (the "other live jobs" list a closed or cross-edition page is
// rendered against; the job's own live board is used for its own live page), RENDER_CORPUS_NOW=ISO instant.
// Without an export (CI) the same sweep runs over the checked-in SYNTHETIC corpus (generated shapes, no real data:
// tests/greenjobs_redesign/fixtures/synthetic_corpus/). With an export, BOTH runs happen: synthetic, then production.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const SRC = '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/';
const { toJob } = await import(SRC + 'routes/board.js');
const lib = await import(SRC + 'render/lib.js');
const { jobPage, listRow, slim } = await import(SRC + 'render/pages.js');
const { isLive } = await import(SRC + 'live.js');
const { logoFor } = await import(SRC + 'render/brand.js');
const { annualMid, currencyNote, salaryLabel, roleCard, edition, fxConvert, CUR_SYM, ANNUAL_MULT, dateLong, ago, displayLocation } = lib;

const CORPUS = process.env.RENDER_CORPUS || '';
const REPORT = process.env.RENDER_CORPUS_REPORT || '';
const MD = process.env.RENDER_CORPUS_MD || '';
const LIMIT = Number(process.env.RENDER_CORPUS_LIMIT || 0);
const POOL = Number(process.env.RENDER_CORPUS_POOL || 300);
const NOW = process.env.RENDER_CORPUS_NOW ? new Date(process.env.RENDER_CORPUS_NOW) : new Date();
const AT = NOW.toISOString().replace(/\.\d{3}Z$/, 'Z');
const TODAY = AT.slice(0, 10);
const ORIGIN = { ie: 'https://greenjobs.ie', uk: 'https://greenjobs.co.uk' };
const SYNTH = fileURLToPath(new URL('../fixtures/synthetic_corpus/render_corpus.json', import.meta.url));
if (!CORPUS) console.log('# render_corpus_sweep: no export given (RENDER_CORPUS unset): running the SYNTHETIC corpus only; the production sweep needs RENDER_CORPUS=/path/export.json');

// Cause lines (file:line, as of 9 Dec 2026), filled in by the sweep's author from the source; '' = data, not code.
const P = 'platform_worker/src/';
export const CLASSES = {
  render_exception: ['A renderer threw', ''],
  salary_zero_shown: ['A 0 amount is shown (£0 / €0 / 0k)', P + 'render/lib.js:108'],
  about_off_10pct: ['"about" equivalent off > 10% from the exact conversion at FX_GBP_EUR', P + 'render/lib.js:108'],
  salary_nan_undefined: ['NaN / undefined / null / [object in a salary string', ''],
  salary_raw_out_of_range: ['Stored sal_min / sal_max outside 1..400000 (0, negative, huge)', ''],
  salary_min_gt_max: ['Stored sal_min > sal_max (label prints a descending range)', P + 'render/lib.js:103'],
  salary_period_implausible: ['Amount implausible for its period (annualised < 5,000 or > 400,000)', ''],
  salary_no_symbol: ['Salary figures with no / unknown currency (label has no symbol)', P + 'render/lib.js:95'],
  salary_unknown_period: ['Period not in year/month/week/day/hour (label drops the unit)', P + 'render/lib.js:100'],
  salary_primary_off: ['Primary label off > 10% from stored figures', ''],
  sal_text_currency_conflict: ['Salary text names a different currency symbol than the stored currency', ''],
  sticky_not_disclosed_but_text: ['Sticky bar says "Salary not disclosed" while the Salary row shows a salary text WITH figures', P + 'render/pages.js:190'],
  sticky_not_disclosed_words: ['Sticky bar says "Salary not disclosed" while the Salary row shows a words-only salary text ("Negotiable")', P + 'render/pages.js:190'],
  salary_mixed_magnitude: ['Stored min and max on different scales (max / min > 20, e.g. 33 and 42000 -> "£33–42k")', P + 'render/lib.js:103'],
  currency_note_missing: ['Foreign-currency salary with no "Advertised in" note', ''],
  annualmid_nan: ['annualMid returns NaN / lo > hi', ''],
  posted_missing: ['No posted date (no "Posted" line, no JSON-LD datePosted)', P + 'routes/board.js:98'],
  posted_unparseable: ['Posted date not YYYY-MM-DD (dateLong prints it raw)', P + 'render/lib.js:186'],
  posted_future: ['Posted date in the future', ''],
  closing_unparseable: ['Closing date not YYYY-MM-DD', P + 'render/lib.js:186'],
  closing_before_posted: ['Closing date before posted date', ''],
  closing_past_live: ['Live job with closing date in the past', ''],
  location_empty: ['Location empty (no chip, Location row falls back to the class label or nothing)', ''],
  location_duplicated: ['Location parts repeat', P + 'render/lib.js:369'],
  location_markup: ['Raw HTML entities / tags / "||" in the shown location', ''],
  meta_chip_duplicate: ['Two chips with the same text in the job meta row', P + 'render/pages.js:166'],
  title_empty: ['Title empty', ''],
  title_markup: ['Raw HTML entities or tags in the title', ''],
  employer_fallback: ['Employer missing: "Confidential employer" shown', P + 'routes/board.js:94'],
  employer_markup: ['Raw HTML entities or tags in the employer name', ''],
  summary_markup: ['Raw HTML entities or tags in the summary (meta description, card, RSS)', ''],
  sal_text_markup: ['Raw HTML entities or tags in the salary text', ''],
  logo_no_dims: ['Logo file without dimensions (width="0")', P + 'render/lib.js:278'],
  apply_link_demoted: ['Stored link-apply job rendered as the email form (non-https or old-platform URL)', P + 'routes/board.js:92'],
  apply_mode_unknown: ['Stored apply_mode not link/email', ''],
  apply_host_empty: ['Link apply with an empty host in "Apply on"', ''],
  jsonld_parse_error: ['JobPosting JSON-LD does not parse', ''],
  jsonld_missing_required: ['JSON-LD missing title / datePosted / hiringOrganization.name / jobLocation locality / description', ''],
  jsonld_validthrough_past: ['JSON-LD validThrough in the past on a live job', ''],
  jsonld_validthrough_missing: ['Live job with no JSON-LD validThrough', ''],
  jsonld_currency_mismatch: ['JSON-LD baseSalary currency differs from the shown currency', ''],
  jsonld_salary_bad: ['JSON-LD baseSalary value 0 / NaN / min > max', P + 'render/lib.js:495'],
  jsonld_salary_dropped: ['Figures shown but no JSON-LD baseSalary (currency missing)', P + 'render/lib.js:495'],
  page_text_bad_token: ['NaN / undefined / [object / null in page text outside the description', ''],
  card_bad: ['Board card / list row / slim row: NaN, undefined, [object, a 0 amount or empty posted "ago"', ''],
};

function loadCorpus(p) {
  const files = statSync(p).isDirectory() ? readdirSync(p).filter((f) => f.endsWith('.json')).sort().map((f) => join(p, f)) : [p];
  const rows = [];
  for (const f of files) rows.push(...JSON.parse(readFileSync(f, 'utf8')));
  return LIMIT > 0 ? rows.slice(0, LIMIT) : rows;
}

const BAD = /\bNaN\b|\bundefined\b|\[object |\bnull\b/;
const MARKUP = /&(?:amp|lt|gt|quot|apos|nbsp|#\d+|#x[0-9a-f]+);|<\/?[a-z][a-z0-9]*(?:\s[^<>]*)?\/?>/i;
const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
const EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
const safe = (s) => String(s ?? '').replace(EMAIL, '[email]').slice(0, 160);
const SYM_CUR = { '€': 'EUR', '£': 'GBP', $: 'USD' };

/** "€17.5k" / "£0" / "20" -> number (k = x1000); null when not a number. */
function amount(tok) {
  const m = /^[€£$]?(\d+(?:\.\d+)?)(k?)$/.exec(tok.trim());
  return m ? Number(m[1]) * (m[2] ? 1000 : 1) : null;
}
/** The figures of one label part: "up to €40k/hr" -> [40000]; "€20–25/hr" -> [20, 25]. */
function figures(part) {
  const core = part.replace(/^up to /, '').replace(/\/(?:mo|hr|day|wk)$/, '');
  return core.split('–').map(amount);
}
/** Split salaryLabel output into the primary part and the "about" part (or null). */
function splitLabel(label) {
  const m = /^(.*?) \(advertised in [^,]+, about (.*)\)$/.exec(label);
  return m ? [m[1], m[2]] : [label, null];
}

function sweepOne(r, ed, pool, findings, live) {
  const hit = (cls, example) => findings.push([cls, example]);
  let j;
  try { j = toJob(r, ed, ORIGIN[ed]); } catch (e) { hit('render_exception', `toJob: ${e && e.name}: ${safe(e && e.message)}`); return; }
  const E = edition(ed);
  const edCur = E.currency;
  const has = j.sal_min != null || j.sal_max != null;
  const call = (name, fn) => { try { return fn(); } catch (e) { hit('render_exception', `${name}: ${e && e.name}: ${safe(e && e.message)}`); return null; } };

  // ---- salary
  const label = call('salaryLabel', () => salaryLabel(j, edCur)) ?? '';
  const note = call('currencyNote', () => currencyNote(j, edCur)) ?? '';
  const mid = call('annualMid', () => annualMid(j, edCur));
  if (BAD.test(label) || BAD.test(note)) hit('salary_nan_undefined', label || note);
  if (has) {
    const [prim, about] = splitLabel(label);
    const pf = figures(prim);
    if (pf.some((x) => x === 0) || (about && figures(about).some((x) => x === 0))) hit('salary_zero_shown', label);
    const raw = [j.sal_min, j.sal_max].filter((x) => x != null);
    if (raw.some((x) => typeof x !== 'number' || !(x >= 1 && x <= 400000))) hit('salary_raw_out_of_range', label || `raw ${raw.join('/')}`);
    if (j.sal_min != null && j.sal_max != null && j.sal_min > j.sal_max) hit('salary_min_gt_max', label);
    if (j.sal_min > 0 && j.sal_max > 0 && j.sal_max / j.sal_min > 20) hit('salary_mixed_magnitude', label);
    const mult = ANNUAL_MULT[j.period || 'year'];
    if (!mult) hit('salary_unknown_period', `${label} (period stored as "${safe(j.period)}")`);
    else if (raw.length && raw.every((x) => typeof x === 'number' && x > 0)) {
      const a = Math.min(...raw) * mult;
      const b = Math.max(...raw) * mult;
      if (a < 5000 || b > 400000) hit('salary_period_implausible', `${label} (period ${j.period || 'year'})`);
    }
    if (!CUR_SYM[j.cur]) hit('salary_no_symbol', `${label} (currency stored as "${safe(j.cur)}")`);
    // primary within 10% of the stored figure
    const want = [j.sal_min, j.sal_max].filter((x) => x != null);
    const uniq = want.length === 2 && want[0] === want[1] ? [want[0]] : want;
    if (pf.length === uniq.length && pf.every((x, i) => x != null && uniq[i] > 0 && Math.abs(x - uniq[i]) / uniq[i] > 0.1)) hit('salary_primary_off', label);
    if (about) {
      const af = figures(about);
      const exact = uniq.map((x) => fxConvert(x, j.cur, edCur));
      const off = af.length !== exact.length || af.some((x, i) => x == null || exact[i] <= 0 || Math.abs(x - exact[i]) / exact[i] > 0.1);
      if (off) hit('about_off_10pct', label);
    }
    if (j.cur && j.cur !== edCur && !note) hit('currency_note_missing', label);
    const syms = [...new Set((j.sal_text.match(/[€£$]/g) || []))];
    if (syms.length && CUR_SYM[j.cur] && !syms.includes(CUR_SYM[j.cur])) hit('sal_text_currency_conflict', `${label} vs text symbols ${syms.join('')}`);
  }
  if (mid && (mid.some((x) => Number.isNaN(x)) || mid[0] > mid[1])) hit('annualmid_nan', label);
  if (MARKUP.test(j.sal_text)) hit('sal_text_markup', safe(j.sal_text));

  // ---- dates
  if (!j.posted) hit('posted_missing', `posted_at ${r.posted_at == null ? 'NULL' : 'empty'}`);
  else if (!ISO_DAY.test(j.posted) || dateLong(j.posted) === j.posted) hit('posted_unparseable', safe(j.posted));
  else if (j.posted > TODAY) hit('posted_future', `${j.posted} ("${ago(j.posted, TODAY)}")`);
  if (j.closing && (!ISO_DAY.test(j.closing) || dateLong(j.closing) === j.closing)) hit('closing_unparseable', safe(j.closing));
  if (j.closing && j.posted && ISO_DAY.test(j.closing) && ISO_DAY.test(j.posted) && j.closing < j.posted) hit('closing_before_posted', `posted ${j.posted}, closes ${j.closing}`);
  if (live && j.closing && j.closing < TODAY) hit('closing_past_live', `closes ${j.closing}`);

  // ---- location, title, employer, summary
  const loc = j.location;
  if (!String(loc || '').trim()) hit('location_empty', `stored ${r.location == null ? 'NULL' : JSON.stringify(safe(r.location))} -> "${safe(loc)}"`);
  else {
    const parts = loc.split(',').map((p) => p.trim().toLowerCase()).filter(Boolean);
    if (new Set(parts).size !== parts.length || displayLocation(loc) !== loc) hit('location_duplicated', safe(loc));
    if (MARKUP.test(loc) || loc.includes('||')) hit('location_markup', safe(loc));
  }
  if (!String(j.title || '').trim()) hit('title_empty', '(empty)');
  else if (MARKUP.test(j.title)) hit('title_markup', safe(j.title));
  if (!r.employer || !String(r.employer).trim()) hit('employer_fallback', j.employer);
  else if (MARKUP.test(r.employer)) hit('employer_markup', `[employer redacted; matches ${(MARKUP.exec(r.employer) || [''])[0].slice(0, 12)}]`);
  if (MARKUP.test(j.summary || '')) hit('summary_markup', `[summary redacted; matches ${(MARKUP.exec(j.summary) || [''])[0].slice(0, 12)}]`);

  // ---- logo, apply
  if (j.logo && (!j.lw || !j.lh)) hit('logo_no_dims', `logo file ${safe(j.logo)}`);
  if (!['link', 'email'].includes(r.apply_mode)) hit('apply_mode_unknown', `apply_mode "${safe(r.apply_mode)}"`);
  if (r.apply_mode === 'link' && j.apply_mode !== 'link') {
    let why = 'no url';
    try { const u = new URL(String(r.apply_url)); why = u.protocol !== 'https:' ? `${u.protocol} url` : `old-platform host ${u.hostname}`; } catch { why = r.apply_url ? 'unparseable url' : 'no url'; }
    hit('apply_link_demoted', why);
  }

  // ---- job page: JSON-LD, sticky, meta chips, page text
  const page = call('jobPage', () => jobPage(j, pool, { site: ed, today: TODAY, canonical: j.url, indexable: true, reqHost: 'sweep.invalid', edOrigins: ORIGIN }));
  if (page) {
    const m = /<script type="application\/ld\+json">([\s\S]*?)<\/script>/.exec(page);
    let ld = null;
    try { ld = JSON.parse(m[1]); } catch (e) { hit('jsonld_parse_error', `${e && e.name}`); }
    if (ld) {
      const missing = [];
      if (!String(ld.title || '').trim()) missing.push('title');
      if (!ld.datePosted) missing.push('datePosted');
      if (!ld.hiringOrganization || !String(ld.hiringOrganization.name || '').trim()) missing.push('hiringOrganization');
      const locs = [].concat(ld.jobLocation || []);
      if (!locs.length || locs.some((l) => !String(l.address && l.address.addressLocality || '').trim())) missing.push('jobLocation');
      if (!String(ld.description || '').replace(/<[^>]*>/g, '').trim()) missing.push('description');
      if (missing.length) hit('jsonld_missing_required', `missing ${missing.join(', ')}`);
      if (live && ld.validThrough && ld.validThrough < `${TODAY}T00:00:00`) hit('jsonld_validthrough_past', ld.validThrough);
      if (live && !ld.validThrough) hit('jsonld_validthrough_missing', 'no closing date');
      if (ld.baseSalary) {
        const shown = SYM_CUR[(splitLabel(label)[0].replace(/^up to /, '')[0])] || '';
        if (ld.baseSalary.currency !== shown) hit('jsonld_currency_mismatch', `${label} vs JSON-LD ${ld.baseSalary.currency}`);
        const v = ld.baseSalary.value || {};
        const nums = [v.minValue, v.maxValue].filter((x) => x !== undefined);
        if (nums.some((x) => typeof x !== 'number' || !(x > 0)) || (v.minValue != null && v.maxValue != null && v.minValue > v.maxValue)) hit('jsonld_salary_bad', `${label} -> ${JSON.stringify(v)}`);
      } else if (label) hit('jsonld_salary_dropped', `${label} (currency "${safe(j.cur)}")`);
    }
    const st = /<span class="job__sticky-sal">([^<]*)<\/span>/.exec(page);
    const sticky = st ? st[1] : '';
    if (sticky === 'Salary not disclosed' && j.sal_text) hit(/\d/.test(j.sal_text) ? 'sticky_not_disclosed_but_text' : 'sticky_not_disclosed_words', `sticky "${sticky}" vs Salary row "${safe(j.sal_text)}"`);
    if (BAD.test(sticky) || /[€£$]0(?![\d.])/.test(sticky)) hit('salary_zero_shown', `sticky ${sticky}`);
    const meta = /<div class="job__meta"[^>]*>([\s\S]*?)<\/div>/.exec(page);
    const chips = meta ? [...meta[1].matchAll(/<span class="tag[^"]*"[^>]*>([^<]*)<\/span>/g)].map((x) => x[1].trim().toLowerCase()).filter(Boolean) : [];
    if (new Set(chips).size !== chips.length) hit('meta_chip_duplicate', chips.join(' | '));
    // page text outside the description and scripts
    let text = page;
    const dh = j.description_html;
    if (dh) text = text.split(dh).join(' ');
    text = text.replace(/<script[\s\S]*?<\/script>/g, ' ').replace(/<style[\s\S]*?<\/style>/g, ' ');
    const plain = text.replace(/<[^>]*>/g, ' ');
    const bad = /\bNaN\b|\bundefined\b|\[object [A-Za-z]+\]|\bnull\b/.exec(plain);
    if (bad) hit('page_text_bad_token', `"${bad[0]}" in page text`);
  }

  // ---- the card on the board, the list row, the slim row
  const card = call('roleCard', () => roleCard(j, '/', '', TODAY, edCur)) || '';
  const row = call('listRow', () => listRow(j, TODAY, edCur)) || '';
  const sl = call('slim', () => JSON.stringify(slim(j, { publicId: true }))) || '';
  for (const [name, html] of [['card', card], ['row', row]]) {
    const t = html.replace(/<[^>]*>/g, ' ');
    const b = /\bNaN\b|\bundefined\b|\[object |[€£$]0(?![\d.])/.exec(t);
    if (b) { hit('card_bad', `${name}: "${b[0]}"`); break; }
    if (j.posted && ISO_DAY.test(j.posted) && !/<time[^>]*>[^<]+<\/time>/.test(html)) { hit('card_bad', `${name}: empty posted "ago"`); break; }
  }
  if (/\bNaN\b|"undefined"|\[object /.test(sl)) hit('card_bad', 'slim row bad token');
}

/** Sweep a corpus; returns { counts, examples, totals }. */
export function sweep(rows) {
  const bySite = { ie: [], uk: [] };
  const liveIds = new Set();
  for (const r of rows) if (isLive(r, AT)) liveIds.add(r.id);
  // the edition's live board, as toJob'd jobs (the list a live job page is rendered against)
  for (const r of rows) if (liveIds.has(r.id) && bySite[r.site]) { try { bySite[r.site].push(toJob(r, r.site, ORIGIN[r.site])); } catch { /* counted below */ } }
  const pools = { ie: bySite.ie.slice(0, POOL), uk: bySite.uk.slice(0, POOL) };
  const stats = {};
  for (const k of Object.keys(CLASSES)) stats[k] = { live: new Set(), closed: new Set(), own: 0, cross: 0, ids: [], example: '' };
  const totals = { rows: rows.length, live: liveIds.size, closed: rows.length - liveIds.size, renders: 0, bySite: {} };
  for (const r of rows) {
    const live = liveIds.has(r.id);
    const own = r.site === 'uk' ? 'uk' : 'ie';
    totals.bySite[`${r.site}:${live ? 'live' : 'closed'}`] = (totals.bySite[`${r.site}:${live ? 'live' : 'closed'}`] || 0) + 1;
    for (const ed of [own, own === 'ie' ? 'uk' : 'ie']) {
      const findings = [];
      const pool = live && ed === own ? bySite[ed] : pools[ed];
      sweepOne(r, ed, pool, findings, live && ed === own);
      totals.renders += 1;
      const seen = new Set();
      for (const [cls, ex] of findings) {
        if (seen.has(cls)) continue;
        seen.add(cls);
        const s = stats[cls];
        s[ed === own ? 'own' : 'cross'] += 1;
        (live ? s.live : s.closed).add(r.id);
        if (s.ids.length < 3 && !s.ids.includes(r.id) && (live || s.live.size === 0)) s.ids.push(r.id);
        if (!s.example || (live && !s.exampleLive)) { s.example = `${ed === own ? 'own' : 'cross'} ${ed}: ${ex}`; s.exampleLive = live; }
      }
    }
  }
  // prefer live ids in the examples
  const out = {};
  for (const [k, s] of Object.entries(stats)) {
    out[k] = { live: s.live.size, closed: s.closed.size, own_renders: s.own, cross_renders: s.cross, ids: [...new Set([...[...s.live].slice(0, 3), ...s.ids])].slice(0, 3), example: s.example };
  }
  return { asof: AT, totals, classes: out };
}

export function markdown(res) {
  const rows = Object.entries(res.classes).filter(([, c]) => c.live || c.closed).sort((a, b) => b[1].live - a[1].live || b[1].closed - a[1].closed);
  const esc = (s) => String(s).replace(/\|/g, '\\|');
  const lines = ['| Class | Live | Closed | Own / cross renders | Example ids | Rendered example | Cause |', '|---|---:|---:|---|---|---|---|'];
  for (const [k, c] of rows) lines.push(`| ${k}: ${esc(CLASSES[k][0])} | ${c.live} | ${c.closed} | ${c.own_renders} / ${c.cross_renders} | ${c.ids.join(', ')} | ${esc(c.example)} | ${CLASSES[k][1] || 'data'} |`);
  return lines.join('\n') + '\n';
}

// The hard defects a client sees as broken: none may be on a LIVE job.
const HARD = ['render_exception', 'salary_zero_shown', 'about_off_10pct', 'salary_nan_undefined', 'jsonld_parse_error', 'page_text_bad_token', 'card_bad'];

function runSweep(label, rows, write) {
  assert.ok(rows.length > 0, 'empty export');
  const res = sweep(rows);
  if (write && REPORT) writeFileSync(REPORT, JSON.stringify(res, null, 1));
  if (write && MD) writeFileSync(MD, markdown(res));
  console.log(`# render_corpus_sweep [${label}]: ${res.totals.rows} rows (${res.totals.live} live), ${res.totals.renders} renders`);
  for (const [k, c] of Object.entries(res.classes)) if (c.live || c.closed) console.log(`#   ${k}: live ${c.live}, closed ${c.closed}`);
  const liveHard = HARD.filter((k) => res.classes[k].live > 0).map((k) => `${k}=${res.classes[k].live}`);
  assert.deepEqual(liveHard, [], 'hard render defects on live jobs');
  return res;
}

test('render sweep over the SYNTHETIC corpus (generated shapes, no real data): every public renderer, both editions', () => {
  const rows = JSON.parse(readFileSync(SYNTH, 'utf8'));
  const res = runSweep('synthetic', rows, !CORPUS);
  // the synthetic run must really exercise the sweep: every row on both editions, live and closed jobs
  assert.equal(res.totals.renders, rows.length * 2);
  assert.ok(res.totals.live > 0 && res.totals.closed > 0, 'synthetic corpus has live and closed jobs');
});

// Registered only with an export (the log line above says when it is not run): no skip under the production name.
if (CORPUS) {
  test('render sweep: every public renderer over every stored job, both editions', () => {
    runSweep('production', loadCorpus(CORPUS), true);
  });
}
