// Staff console: one form that posts to IE, UK or both; sector / region / type / workplace are dropdowns
// from the frozen taxonomy.json (rendered server-side, so no inline data or script); every field stays
// editable after posting; Close asks for confirmation; a closed job can be reopened; after Save the
// console links to the live page. Copy (B4) loads any job (live or closed) as a NEW post: same content, no id or
// version, status Live, closing date empty and required, the original's site(s) ticked. No inline script or style: the JS is a same-origin static file so the
// strict CSP (default-src 'self') holds. Auth (Access JWT + allow-list) and the version lock are upstream.

import { CONSOLE_TYPES, MAX_REGIONS, MAX_SECTORS, WORKPLACES, regionChoices } from '../facets.js';
import { DOC_MAX_BYTES } from './media.js';
import { TAXONOMY } from '../render/lib.js';
import { CONSOLE_CSP, SECURITY_HEADERS } from '../util.js';
import { escapeHtml } from '../validate.js';
import { staffAddress } from '../accounts/core.js';

const CONSOLE_HEADERS = {
  ...SECURITY_HEADERS,
  'Content-Security-Policy': CONSOLE_CSP,
  'Cache-Control': 'no-store',
  'Cross-Origin-Opener-Policy': 'same-origin',
};

// Description formatting toolbar (operator 3 Dec 2026): buttons insert only tags the board's sanitiser keeps
// (render/sanitise.js KEEP: b, i, ul, ol, li, p, br, a with an http(s)/mailto href). No library; native buttons, so
// Tab / Enter / Space work; Ctrl+B / Ctrl+I in the textarea.
const DESC_TOOLS = [['b', '<b>B</b>', 'Bold'], ['i', '<i>I</i>', 'Italic'], ['ul', '&bull; List', 'Bulleted list'],
  ['ol', '1. List', 'Numbered list'], ['a', 'Link', 'Link']];

/**
 * Pure: apply one toolbar action to the textarea value and selection. Returns {value, start, end} (the new
 * selection) or {error}. A plain-text description (no tags yet) is first turned into the paragraphs the board would
 * show for it (blank line = new paragraph, newline = <br>, & < > escaped), so adding one tag never loses its line
 * breaks; the selection is carried across. Runs in the browser (embedded in console.js) and in the tests.
 */
export function formatDesc(value, start, end, action, url) {
  let v = String(value == null ? '' : value).replace(/\r\n?/g, '\n');
  let s = Math.max(0, Math.min(Number(start) || 0, v.length));
  let e = Math.max(s, Math.min(Number(end) || 0, v.length));
  const escText = (t) => t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  if (!/<\/?(p|br|ul|ol|li|div|b|strong|em|i|u|h[1-6]|a|span|table|tr|td|blockquote)\b[^>]*>/i.test(v)) {
    let out = '<p>';
    let ns = -1;
    let ne = -1;
    for (let i = 0; i <= v.length; i++) {
      if (i === s && ns < 0) ns = out.length;
      if (i === e && ne < 0) ne = out.length;
      if (i === v.length) break;
      if (v[i] === '\n') {
        let j = i;
        while (j < v.length && v[j] === '\n') j++;
        const rep = j - i > 1 ? '</p>\n<p>' : '<br>\n';
        for (let k = i + 1; k < j; k++) {
          if (k === s && ns < 0) ns = out.length + rep.length;
          if (k === e && ne < 0) ne = out.length + rep.length;
        }
        out += rep;
        i = j - 1;
      } else out += escText(v[i]);
    }
    v = out + '</p>';
    s = ns;
    e = ne;
  }
  const before = v.slice(0, s);
  const sel = v.slice(s, e);
  const after = v.slice(e);
  const put = (open, inner, close) => ({ value: before + open + inner + close + after, start: s + open.length, end: s + open.length + inner.length });
  if (action === 'b' || action === 'i') return put('<' + action + '>', sel, '</' + action + '>');
  if (action === 'a') {
    const u = String(url == null ? '' : url).trim();
    if (!/^(https?:\/\/[^\s"'<>]+\.[^\s"'<>]+|mailto:[^\s"'<>@]+@[^\s"'<>@]+\.[^\s"'<>]+)$/i.test(u)) return { error: 'A link must start with https://, http:// or mailto: and be a full address.' };
    return put('<a href="' + u.replace(/&/g, '&amp;').replace(/"/g, '&quot;') + '">', sel || escText(u.replace(/^mailto:/i, '')), '</a>');
  }
  if (action === 'ul' || action === 'ol') {
    const lines = sel.split(/<br\s*\/?>|<\/?p>|\n/i).map((x) => x.trim()).filter(Boolean);
    const items = (lines.length ? lines : ['']).map((x) => '<li>' + x + '</li>').join('\n');
    const low = v.toLowerCase();
    const inP = (at) => low.lastIndexOf('<p>', at - 1) > low.lastIndexOf('</p>', at - 1);
    const open = (inP(s) ? '</p>\n' : '') + '<' + action + '>\n';
    const close = '\n</' + action + '>' + (inP(e) ? '\n<p>' : '');
    return put(open, items, close);
  }
  return { error: 'unknown action' };
}

/**
 * Pure (B5.1, prod E2E 3 Dec): the console line for a refused save, from the API's status and error code. Each code
 * gets a true message; only the real version clash (stale_version) says someone else edited the job. `staff` is the
 * board's staff address (body data-staff). Runs in the browser (embedded in console.js) and in the tests.
 */
export function saveErrorText(status, data, staff) {
  const code = data && typeof data.error === 'string' ? data.error : '';
  const to = staff || 'GreenJobs staff';
  if (code === 'stale_version') return 'Someone else edited this job. Reload and try again.';
  if (code === 'no_job_credits' || code === 'no_credits') return 'Not saved: no job credits left. GreenJobs staff add credits: email ' + to + '.';
  if (code === 'pending_approval') return 'Not saved: your company is waiting for approval by GreenJobs staff. You will get an email when it is approved.';
  if (code === 'forbidden') return 'Not saved: this account cannot post jobs here (GreenJobs did not approve the company registration, or its posting access has ended). If you think this is a mistake, email ' + to + '.';
  if (code === 'unauthenticated' || status === 401) return 'Not saved: you are signed out. Sign in again in another tab, then Save.';
  if (code === 'rate_limited' || status === 429) return 'Not saved: too many requests. Wait a minute and Save again.';
  return 'Not saved: ' + (code || status) + (data && Array.isArray(data.fields) ? ' (' + data.fields.join(', ') + ')' : '');
}

const opt =(v, label = v) => `<option value="${escapeHtml(v)}">${escapeHtml(label)}</option>`;

export function consoleHtml(site, email) {
  const sectorOpts = TAXONOMY.sectors.map((s) => opt(s.name)).join('');
  // B5.5 item H: a primary region plus up to MAX_REGIONS - 1 more (the job is found under each in the Region filter)
  const regionSelect = (s) => `<label data-region-for="${s}">Region (${s.toUpperCase()}) <select name="region_${s}">${regionChoices(s).map((r) => opt(r)).join('')}</select></label>`
    + `<label data-region-for="${s}">Also list under (${s.toUpperCase()}, optional, up to ${MAX_REGIONS - 1} more; Ctrl/Cmd-click to pick several) <select name="regions_more_${s}" multiple size="4">${regionChoices(s).map((r) => opt(r)).join('')}</select></label>`;
  // B5.5 item B: up to MAX_SECTORS sectors
  const sectorSelects = Array.from({ length: MAX_SECTORS }, (_, i) => (i === 0
    ? `<label>Sector <select name="sector1" required><option value="">Choose a sector</option>${sectorOpts}</select></label>`
    : `<label>Sector ${i + 1} (optional) <select name="sector${i + 1}"><option value="">None</option>${sectorOpts}</select></label>`)).join('\n');
  const html = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GreenJobs posting console (${escapeHtml(site)})</title>
<link rel="stylesheet" href="/admin/console.css"></head>
<body data-site="${escapeHtml(site)}" data-staff="${escapeHtml(staffAddress(site))}" data-taxonomy-version="${TAXONOMY.version}">
<header><h1>GreenJobs posting console</h1><p>Site <strong>${escapeHtml(site)}</strong> &middot; signed in as ${escapeHtml(email)}</p><p data-staff-only><a href="/admin/companies">Companies (create a company + login, logos)</a> &middot; <a href="/admin/report">Client report</a></p></header>
<main>
<section><h2 id="form-title">Post a job</h2>
<form id="job-form" autocomplete="off">
<input type="hidden" name="job_id"><input type="hidden" name="version">
<fieldset id="sites"><legend>Post to</legend>
<label class="inline"><input type="checkbox" name="site_ie" value="ie"${site === 'ie' ? ' checked' : ''}> greenjobs.ie</label>
<label class="inline"><input type="checkbox" name="site_uk" value="uk"${site === 'uk' ? ' checked' : ''}> greenjobs.co.uk</label>
</fieldset>
<label>Title <input name="title" required minlength="3" maxlength="160"></label>
<label>Employer <input name="employer" required maxlength="200" list="employers" aria-describedby="emp-hint"></label><datalist id="employers"></datalist>
<input type="hidden" name="employer_id"><p id="emp-hint" class="hint" data-staff-only>Pick an existing employer from the list below as you type, so its jobs stay together.</p>
<ul id="emp-picks" class="picks" data-staff-only></ul>
<div id="emp-near" class="near" hidden><p>Similar employers already exist. Use one of them, or create a new employer:</p><ul id="emp-near-list" class="picks"></ul><button type="button" id="emp-near-new">Create the new employer anyway and Save</button></div>
<label>Job reference (optional, shown on the job, searchable here) <input name="reference" maxlength="60"></label>
<label>Location (as shown) <input name="location" required maxlength="120" placeholder="e.g. Cork"></label>
${regionSelect('ie')}
${regionSelect('uk')}
${sectorSelects}
<label>Keywords (optional, comma separated; used by the board search) <input name="keywords" maxlength="300" placeholder="e.g. BREEAM, heat pumps, LEED"></label>
<label>Job type <select name="job_type"><option value="">Not stated</option>${CONSOLE_TYPES.map((t) => opt(t)).join('')}</select></label>
<label>Workplace <select name="workplace">${WORKPLACES.map((k) => opt(k, TAXONOMY.workplace[k])).join('')}</select></label>
<label>Salary text <input name="sal_text" maxlength="120" placeholder="e.g. EUR 55,000 - 65,000"></label>
<label>Salary from <input name="sal_min" type="number" min="0" step="1"></label>
<label>Salary to <input name="sal_max" type="number" min="0" step="1"></label>
<label>Salary per <select name="period"><option value="">year</option><option value="month">month</option><option value="day">day</option><option value="hour">hour</option></select></label>
<label>Summary <input name="summary" maxlength="300"></label>
<div class="desc"><label for="desc">Description</label>
<div id="desc-tools" class="tools" role="toolbar" aria-label="Format the description" aria-controls="desc">${DESC_TOOLS.map(([k, label, title]) => `<button type="button" data-fmt="${k}" title="${title}" aria-label="${title}">${label}</button>`).join('')}</div>
<textarea id="desc" name="description" required minlength="20" maxlength="20000" rows="10" aria-describedby="desc-hint"></textarea>
<p id="desc-hint" class="hint">Select text, then use a button (Ctrl+B bold, Ctrl+I italic). Links: https://, http:// or mailto: only.</p></div>
<label>Closing date <input name="closing" type="date"></label>
<label>Apply via <select name="apply_mode"><option value="email">Email (on-site form)</option><option value="link">External link (ATS)</option></select></label>
<label data-apply-for="email">Apply email (blank = site default inbox) <input name="apply_email" type="email" maxlength="254"></label>
<label data-apply-for="link" hidden>Apply URL (https only) <input name="apply_url" type="url" maxlength="2000" pattern="https://.+"></label>
<label>Status <select name="status"><option value="live">Live</option><option value="draft">Draft</option></select></label>
<label class="inline"><input type="checkbox" name="featured" value="1"> Featured advert (listed first, with a Featured tag)</label>
<fieldset id="docs" hidden><legend>Documents on this job (PDF, DOC or DOCX, up to ${DOC_MAX_BYTES / 1048576} MB each, at most 5)</legend>
<ul id="doc-list"></ul><label>Add a document <input type="file" id="doc-file" accept=".pdf,.doc,.docx,application/pdf,application/msword,application/vnd.openxmlformats-officedocument.wordprocessingml.document"></label>
<button type="button" id="doc-upload">Upload document</button> <span id="doc-msg" role="status"></span></fieldset>
<p id="docs-later" class="hint">Documents can be added after the job is saved (Edit the job).</p>
<button type="submit">Save</button> <button type="button" id="new-job">New job</button>
<p id="msg" role="status"></p>
<p id="view" hidden></p>
</form></section>
<section><h2>Jobs</h2>
<label>Search job titles <input id="search" type="search" maxlength="100" placeholder="Part of a job title, e.g. engineer"></label>
<label>Status <select id="status-filter"><option value="">All</option><option value="live">Live</option><option value="draft">Draft</option><option value="closed">Closed</option></select></label>
<p><label class="inline"><input type="checkbox" id="select-all"> Select every open job shown</label> <button type="button" id="bulk-close">Close selected</button> <span id="count" role="status"></span></p>
<table><thead><tr><th>Title</th><th>Employer</th><th>Status</th><th>Closing</th><th></th></tr></thead><tbody id="jobs"></tbody></table></section>
</main>
<script src="/admin/console.js" defer></script>
</body></html>`;
  return new Response(html, { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8', ...CONSOLE_HEADERS } });
}

const CONSOLE_CSS = `body{font:15px/1.45 system-ui,sans-serif;margin:0 auto;max-width:1100px;padding:1rem;color:#14301f}
label{display:block;margin:.4rem 0}input,select,textarea{display:block;width:100%;max-width:42rem;padding:.35rem;font:inherit}
label.inline{display:inline-block;margin-right:1.2rem}label.inline input{display:inline;width:auto}
fieldset{border:1px solid #d5e3d9;max-width:42rem}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #d5e3d9;padding:.35rem;text-align:left}
button{padding:.4rem .9rem;font:inherit;cursor:pointer}#msg{min-height:1.5em}
.desc{margin:.4rem 0}.desc label{margin:0 0 .2rem}.tools{display:flex;flex-wrap:wrap;gap:.3rem;margin:.2rem 0}
.tools button{padding:.2rem .6rem}.tools button:focus-visible,textarea:focus-visible{outline:2px solid #14301f;outline-offset:2px}
.hint{margin:.2rem 0;font-size:.85em;color:#3c5a47}
.picks{list-style:none;padding:0;margin:.2rem 0;max-width:42rem}.picks li{margin:.15rem 0}.picks button{width:100%;text-align:left}
.near{border:1px solid #c98a00;padding:.5rem;max-width:42rem;margin:.4rem 0}`;

const CONSOLE_JS = `'use strict';
(function () {
  const form = document.getElementById('job-form');
  const msg = document.getElementById('msg');
  const view = document.getElementById('view');
  const tbody = document.getElementById('jobs');
  const search = document.getElementById('search');
  const statusFilter = document.getElementById('status-filter');
  const SITE = document.body.getAttribute('data-site');
  const STAFF = document.body.getAttribute('data-staff') || '';
  let all = [];
  // B5.5: the employer picker and the Companies / report links are staff-only (the employer page marks its body)
  const STAFF_CONSOLE = document.body.getAttribute('data-employer-console') === null;
  const EMP_API = '/api/admin/employers?q=';
  if (!STAFF_CONSOLE && typeof document.querySelectorAll === 'function') for (const el of document.querySelectorAll('[data-staff-only]')) el.hidden = true;
  let confirmNew = false;
  let copying = null; // B4: the job a Copy was taken from (the closing date must be set again before Save)
  const say = (t) => { msg.textContent = t; };
  async function api(method, path, body) {
    const headers = { 'Content-Type': 'application/json' };
    if (method !== 'GET') headers['Idempotency-Key'] = crypto.randomUUID();
    const res = await fetch(path, { method, headers, credentials: 'same-origin', body: body ? JSON.stringify(body) : undefined });
    let data = {};
    try { data = await res.json(); } catch (e) { data = {}; }
    return { status: res.status, data };
  }
  function cell(text) { const td = document.createElement('td'); td.textContent = text == null ? '' : String(text); return td; }
  function button(label, fn) { const b = document.createElement('button'); b.type = 'button'; b.textContent = label; b.addEventListener('click', fn); return b; }
  function showView(urls) {
    view.replaceChildren();
    for (const u of urls || []) {
      const a = document.createElement('a'); a.href = u; a.target = '_blank'; a.rel = 'noopener'; a.textContent = 'View live: ' + u;
      view.append(a, ' ');
    }
    view.hidden = !(urls && urls.length);
  }
  // B5.3 (Diana, 3 Dec): the title search and status filter run server-side (?q=, ?status=) over every page,
  // so an employer with hundreds of jobs finds similar titles; ticked open jobs close together (Close selected).
  const countEl = document.getElementById('count');
  const selectAll = document.getElementById('select-all');
  const picked = new Set();
  function render() {
    tbody.replaceChildren();
    for (const id of Array.from(picked)) if (!all.some((j) => j.id === id && j.status !== 'closed')) picked.delete(id);
    for (const j of all) {
      const tr = document.createElement('tr');
      tr.append(cell(j.title), cell(j.employer), cell(j.status), cell(j.closing));
      const td = document.createElement('td');
      if (j.status !== 'closed') { // B5.4: tick to close several at once (Close selected)
        const cb = document.createElement('input'); cb.type = 'checkbox'; cb.className = 'pick'; cb.checked = picked.has(j.id);
        cb.setAttribute('aria-label', 'Select ' + j.title);
        cb.addEventListener('change', () => { if (cb.checked) picked.add(j.id); else picked.delete(j.id); });
        td.append(cb, ' ');
      }
      td.append(button('Edit', () => fill(j)), ' ', button('Copy', () => copyJob(j)));
      if (j.status === 'live') {
        const a = document.createElement('a'); a.href = j.url; a.target = '_blank'; a.rel = 'noopener'; a.textContent = 'View';
        td.append(' ', a);
      }
      if (j.status !== 'closed') {
        td.append(' ', button('Close', async () => {
          if (!window.confirm('Close "' + j.title + '"? It leaves the public board (the page answers "closed"). You can reopen it later.')) return;
          const c = await api('POST', '/api/admin/jobs/' + encodeURIComponent(j.id) + '/close');
          say(c.status === 200 ? 'Closed.' : 'Close failed: ' + (c.data.error || c.status));
          load();
        }));
      } else {
        td.append(' ', button('Reopen', async () => {
          const r = await api('PUT', '/api/admin/jobs/' + encodeURIComponent(j.id), { version: j.version, status: 'live' });
          if (r.status === 400 && (r.data.fields || []).indexOf('closing') >= 0) { fill(j); form.elements.status.value = 'live'; say('The closing date has passed: set a new one and Save to reopen.'); return; }
          say(r.status === 200 ? 'Reopened.' : 'Reopen failed: ' + (r.data.error || r.status));
          if (r.status === 200) showView(r.data.urls || [r.data.url]);
          load();
        }));
      }
      tr.append(td);
      tbody.append(tr);
    }
    const dl = document.getElementById('employers');
    dl.replaceChildren();
    for (const name of Array.from(new Set(all.map((j) => j.employer).filter(Boolean))).sort()) {
      const o = document.createElement('option'); o.value = name; dl.append(o);
    }
  }
  let loadSeq = 0;
  async function load() {
    const seq = ++loadSeq;
    const qs = '&q=' + encodeURIComponent(search.value.trim().slice(0, 100)) + '&status=' + encodeURIComponent(statusFilter.value);
    const got = [];
    let offset = 0;
    for (let page = 0; page < 50 && offset !== null; page++) { // every page (200 each), so no job is cut off
      const r = await api('GET', '/api/admin/jobs?limit=200&offset=' + offset + qs);
      if (seq !== loadSeq) return; // a newer search started
      if (r.status !== 200) { say('Could not load jobs: ' + (r.data.error || r.status)); break; }
      got.push(...(r.data.jobs || []));
      offset = r.data.next_offset ?? null;
    }
    all = got;
    if (countEl) countEl.textContent = all.length + (all.length === 1 ? ' job' : ' jobs') + (search.value.trim() || statusFilter.value ? ' match' : '');
    render();
  }
  let typing = null;
  search.addEventListener('input', () => { clearTimeout(typing); typing = setTimeout(load, 300); });
  statusFilter.addEventListener('change', load);
  if (selectAll) selectAll.addEventListener('change', () => {
    for (const j of all) if (j.status !== 'closed') { if (selectAll.checked) picked.add(j.id); else picked.delete(j.id); }
    render();
  });
  const bulk = document.getElementById('bulk-close');
  if (bulk) bulk.addEventListener('click', async () => {
    const ids = all.filter((j) => picked.has(j.id) && j.status !== 'closed');
    if (!ids.length) { say('Tick the jobs to close first.'); return; }
    if (!window.confirm('Close ' + ids.length + (ids.length === 1 ? ' job' : ' jobs') + '? They leave the public board. You can reopen each one later.')) return;
    let ok = 0; const failed = [];
    for (const j of ids) {
      const c = await api('POST', '/api/admin/jobs/' + encodeURIComponent(j.id) + '/close');
      if (c.status === 200) { ok++; picked.delete(j.id); } else failed.push(j.title);
    }
    say('Closed ' + ok + (failed.length ? '. Not closed: ' + failed.join('; ') : '.'));
    if (selectAll) selectAll.checked = false;
    load();
  });
  // Exactly one apply target per mode: show the matching field, clear the other so the API never sees both.
  function syncMode() {
    const mode = form.elements.apply_mode.value;
    for (const label of form.querySelectorAll('[data-apply-for]')) {
      const on = label.getAttribute('data-apply-for') === mode;
      label.hidden = !on;
      const input = label.querySelector('input');
      input.required = on && mode === 'link';
      if (!on) input.value = '';
    }
  }
  // A region select per chosen site; editing shows only the job's own site.
  function syncSites() {
    const editing = Boolean(form.elements.job_id.value);
    for (const s of ['ie', 'uk']) {
      const on = editing ? form.elements.job_id.value.indexOf(s + ':') === 0 : form.elements['site_' + s].checked;
      form.querySelector('[data-region-for="' + s + '"]').hidden = !on;
    }
    document.getElementById('sites').hidden = editing;
  }
  form.elements.apply_mode.addEventListener('change', syncMode);
  form.elements.site_ie.addEventListener('change', syncSites);
  form.elements.site_uk.addEventListener('change', syncSites);
  function fill(j) {
    copying = null; form.elements.closing.required = false;
    for (const el of form.elements) {
      if (!el.name || el.type === 'checkbox' || /^(sector[1-5]|region_..|regions_more_..)$/.test(el.name)) continue;
      const v = j[el.name];
      el.value = v == null ? '' : String(v);
    }
    form.elements.job_id.value = j.id;
    setSectors(j.sectors || []);
    const site = j.id.split(':')[0];
    if (j.region) form.elements['region_' + site].value = j.region;
    setMore(site, (j.regions || []).slice(1));
    hideNear();
    form.elements.status.value = j.status === 'closed' ? 'live' : j.status;
    form.elements.featured.checked = Boolean(j.featured);
    syncMode(); syncSites(); showView(j.status === 'live' ? [j.url] : []);
    document.getElementById('form-title').textContent = j.status === 'closed' ? 'Edit closed job (Save reopens it)' : 'Edit job';
    loadDocs();
  }
  // ---- B5.5 helpers: sectors 1-5, extra regions, employer picker + near-match warning, documents
  function setSectors(secs) { for (let i = 1; i <= 5; i++) if (form.elements['sector' + i]) form.elements['sector' + i].value = secs[i - 1] || ''; }
  function getSectors() { const out = []; for (let i = 1; i <= 5; i++) { const el = form.elements['sector' + i]; if (el && el.value && out.indexOf(el.value) < 0) out.push(el.value); } return out; }
  function setMore(site, list) {
    const sel = form.elements['regions_more_' + site];
    if (!sel || !sel.options) return;
    for (const o of Array.from(sel.options)) if (o && typeof o === 'object') o.selected = list.indexOf(o.value) >= 0;
  }
  function regionsFor(site) {
    const first = form.elements['region_' + site].value;
    const sel = form.elements['regions_more_' + site];
    const more = sel && sel.selectedOptions ? Array.from(sel.selectedOptions).map((o) => o.value).filter((v) => v !== first) : [];
    return more.length ? [first].concat(more).slice(0, 5) : first;
  }
  const picks = document.getElementById('emp-picks');
  const near = document.getElementById('emp-near');
  function hideNear() { if (near) near.hidden = true; confirmNew = false; }
  function pickEmployer(e) { form.elements.employer.value = e.name; form.elements.employer_id.value = e.id; if (picks) picks.replaceChildren(); hideNear(); }
  function pickButton(e, label) {
    const li = document.createElement('li'); const b = document.createElement('button'); b.type = 'button'; b.textContent = label;
    b.addEventListener('click', () => pickEmployer(e)); li.appendChild(b); return li;
  }
  let empTimer = null;
  form.elements.employer.addEventListener('input', () => {
    form.elements.employer_id.value = ''; hideNear();
    if (!STAFF_CONSOLE || !picks) return;
    clearTimeout(empTimer);
    const q = form.elements.employer.value.trim().slice(0, 100);
    if (q.length < 2) { picks.replaceChildren(); return; }
    empTimer = setTimeout(async () => {
      if (!EMP_API) return;
      const r = await api('GET', EMP_API + encodeURIComponent(q));
      picks.replaceChildren();
      for (const e of (r.data.employers || []).slice(0, 8)) picks.appendChild(pickButton(e, 'Use ' + e.name + ' (' + e.live_jobs + ' live)'));
    }, 250);
  });
  function showNear(matches) {
    const ul = document.getElementById('emp-near-list');
    if (!ul || !near) return;
    ul.replaceChildren();
    for (const m of matches || []) ul.appendChild(pickButton(m, 'Use ' + m.name));
    near.hidden = false;
  }
  const nearNew = document.getElementById('emp-near-new');
  if (nearNew) nearNew.addEventListener('click', () => {
    confirmNew = true; if (near) near.hidden = true;
    if (typeof form.requestSubmit === 'function') form.requestSubmit(); else say('Press Save to create the new employer.');
  });
  const docs = document.getElementById('docs');
  const docsLater = document.getElementById('docs-later');
  const docMsgEl = document.getElementById('doc-msg');
  const docMsg = { set textContent(t) { if (docMsgEl) docMsgEl.textContent = t; else say(t); } };
  const jobsBase = '/api/admin/jobs/';
  async function loadDocs() {
    const id = form.elements.job_id.value;
    if (docs) docs.hidden = !id;
    if (docsLater) docsLater.hidden = Boolean(id);
    const ul = document.getElementById('doc-list');
    if (!ul || !id) return;
    ul.replaceChildren();
    const r = await api('GET', jobsBase + encodeURIComponent(id) + '/attachments');
    for (const a of (r.data.attachments || [])) {
      const li = document.createElement('li');
      const link = document.createElement('a'); link.href = a.url; link.textContent = a.filename; link.target = '_blank'; link.rel = 'noopener';
      li.append(link, ' ', button('Remove', async () => {
        if (!window.confirm('Remove "' + a.filename + '" from this job?')) return;
        const x = await api('POST', jobsBase + encodeURIComponent(id) + '/attachments/' + encodeURIComponent(a.id) + '/remove', {});
        docMsg.textContent = x.status === 200 ? 'Removed.' : 'Not removed: ' + (x.data.error || x.status);
        loadDocs();
      }));
      ul.appendChild(li);
    }
  }
  const docUp = document.getElementById('doc-upload');
  if (docUp) docUp.addEventListener('click', async () => {
    const id = form.elements.job_id.value; const file = document.getElementById('doc-file').files[0];
    if (!id || !file) { docMsg.textContent = 'Choose a file first.'; return; }
    const res = await fetch(jobsBase + encodeURIComponent(id) + '/attachments?filename=' + encodeURIComponent(file.name.slice(0, 120)),
      { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/octet-stream', 'Idempotency-Key': crypto.randomUUID() }, body: file });
    let d = {}; try { d = await res.json(); } catch (e) { d = {}; }
    docMsg.textContent = res.ok ? 'Uploaded: ' + d.filename : 'Not uploaded: ' + (d.error === 'invalid_file_type' ? 'use a PDF, DOC or DOCX file' : d.error === 'file_too_large' ? 'the file is too large' : d.error === 'too_many_documents' ? 'at most 5 documents per job' : (d.error || res.status));
    document.getElementById('doc-file').value = '';
    loadDocs();
  });
  // B4: Copy = a NEW job with the original's content. The original is never touched: job_id/version stay empty, so
  // Save POSTs a create; the closing date is left empty and required (staff set a new one).
  function copyJob(j) {
    document.getElementById('new-job').click();
    for (const el of form.elements) {
      if (!el.name || el.type === 'checkbox' || /^(sector[1-5]|region_..|regions_more_..|job_id|version|closing|status)$/.test(el.name)) continue;
      const v = j[el.name];
      el.value = v == null ? '' : String(v);
    }
    setSectors(j.sectors || []);
    const own = String(j.id).split(':')[0];
    const sites = j.sites && j.sites.length ? j.sites : [own];
    for (const s of ['ie', 'uk']) form.elements['site_' + s].checked = sites.indexOf(s) >= 0;
    if (j.region && form.elements['region_' + own]) form.elements['region_' + own].value = j.region;
    setMore(own, (j.regions || []).slice(1));
    form.elements.status.value = 'live';
    form.elements.closing.value = ''; form.elements.closing.required = true;
    form.elements.featured.checked = !form.elements.featured.disabled && Boolean(j.featured); // employer page: bought, never copied
    copying = j.id;
    syncMode(); syncSites(); showView([]);
    document.getElementById('form-title').textContent = 'New job (copied from "' + j.title + '")';
    say('Copied. Set a new closing date, check the details, then Save to post it as a new job.');
  }
  // B3: reset via the prototype; no control inside the form may take a form member as id/name (it would shadow it)
  document.getElementById('new-job').addEventListener('click', () => {
    copying = null; form.elements.closing.required = false;
    HTMLFormElement.prototype.reset.call(form); form.elements.job_id.value = ''; form.elements.version.value = '';
    form.elements.employer_id.value = ''; hideNear(); if (picks) picks.replaceChildren();
    form.elements['site_' + SITE].checked = true;
    syncMode(); syncSites(); showView([]); loadDocs();
    document.getElementById('form-title').textContent = 'Post a job';
  });
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const f = form.elements;
    if (copying && !f.job_id.value && !f.closing.value) { say('Not saved: invalid_input (closing). A copied job needs a new closing date.'); return; }
    const body = {};
    for (const k of ['title', 'employer', 'location', 'description', 'summary', 'closing', 'apply_mode', 'sal_text', 'status', 'job_type', 'workplace', 'period']) {
      if (f[k].value !== '') body[k] = f[k].value;
    }
    for (const k of ['sal_min', 'sal_max']) body[k] = f[k].value === '' ? null : Number(f[k].value);
    body.sectors = getSectors();
    body.reference = f.reference.value;
    body.keywords = f.keywords.value;
    if (STAFF_CONSOLE && f.employer_id.value) body.employer_id = f.employer_id.value;
    if (confirmNew) body.confirm_new_employer = true;
    // Always sent, blank included, so switching mode on an edit clears the old target.
    body.apply_email = f.apply_email.value;
    body.apply_url = f.apply_url.value;
    body.featured = f.featured.checked;
    let r;
    if (f.job_id.value) {
      const site = f.job_id.value.split(':')[0];
      body.region = regionsFor(site);
      for (const k of ['summary', 'job_type', 'sal_text', 'period']) if (!(k in body)) body[k] = '';
      body.version = Number(f.version.value);
      r = await api('PUT', '/api/admin/jobs/' + encodeURIComponent(f.job_id.value), body);
    } else {
      body.sites = ['ie', 'uk'].filter((s) => f['site_' + s].checked);
      if (!body.sites.length) { say('Choose at least one site to post to.'); return; }
      body.region_by_site = {};
      for (const s of body.sites) body.region_by_site[s] = regionsFor(s);
      r = await api('POST', '/api/admin/jobs', body);
    }
    if (r.status === 409 && r.data && r.data.error === 'employer_near_match') {
      say('Not saved yet: a similar employer already exists. Use it, or create the new employer.');
      showNear(r.data.matches);
      return;
    }
    confirmNew = false;
    if (r.status >= 400) say(saveErrorText(r.status, r.data, STAFF));
    else {
      say('Saved. It is on the public board within 5 minutes.');
      const urls = r.data.urls || (r.data.url ? [r.data.url] : []);
      document.getElementById('new-job').click();
      if (body.status !== 'draft') showView(urls);
    }
    load();
  });
  // Description formatting toolbar (formatDesc above, embedded verbatim)
  // the bundler wraps named functions in __name(...) (esbuild keepNames); define it so the embedded copy runs in the browser
  var __name = (f) => f;
  const formatDesc = ${formatDesc.toString()};
  const saveErrorText = ${saveErrorText.toString()};
  const desc = document.getElementById('desc');
  const tools = document.getElementById('desc-tools');
  function applyFmt(action) {
    if (!desc) return;
    const url = action === 'a' ? window.prompt('Link address (https://... or mailto:...)', 'https://') : '';
    if (action === 'a' && url == null) { desc.focus(); return; }
    const r = formatDesc(desc.value, desc.selectionStart, desc.selectionEnd, action, url);
    if (r.error) { say(r.error); desc.focus(); return; }
    desc.value = r.value;
    desc.focus();
    desc.setSelectionRange(r.start, r.end);
  }
  if (tools && tools.querySelectorAll) {
    for (const b of tools.querySelectorAll('button[data-fmt]')) b.addEventListener('click', () => applyFmt(b.getAttribute('data-fmt')));
  }
  if (desc) {
    desc.addEventListener('keydown', (ev) => {
      if (!(ev.ctrlKey || ev.metaKey) || ev.altKey) return;
      const k = String(ev.key || '').toLowerCase();
      if (k === 'b' || k === 'i') { ev.preventDefault(); applyFmt(k); }
    });
  }
  syncSites();
  load();
})();
`;

export function consoleAsset(name) {
  if (name === 'console.js') return new Response(CONSOLE_JS, { headers: { 'Content-Type': 'text/javascript; charset=utf-8', ...CONSOLE_HEADERS } });
  if (name === 'console.css') return new Response(CONSOLE_CSS, { headers: { 'Content-Type': 'text/css; charset=utf-8', ...CONSOLE_HEADERS } });
  return null;
}
