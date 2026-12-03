// B5.5 item 4 (Keith Molony, 3 Dec 2026): the staff per-client report.
//   GET /api/admin/report?employer=<id>&from=YYYY-MM-DD&to=YYYY-MM-DD[&format=csv]  (staff only; index.js admin())
//   per job of the employer on this board: job-page views, external apply clicks (both daily_counts, migration 0015)
//   and applications received (applications.created_at) in the date range, plus the employer's advert clicks (banner
//   and tile adverts that point at its company page, daily_counts ad_click by tag). Range bounded: from <= to, at most
//   366 days. JSON for the page; CSV (formula-safe cells, validate.toCsvCell) for the download.
//   GET /admin/report, /admin/report.js: the page (employer picker, dates, table, "Download CSV").
// Daily views and clicks exist from the B5.5 release on; earlier days read 0 (job_counters, 0010, is the cumulative
// count the employer console shows). Every SQL parameter is bound.

import { CONSOLE_CSP, err, json, SECURITY_HEADERS } from '../util.js';
import { escapeHtml, isIsoDate, safeParam, toCsvCell } from '../validate.js';
import { EMPLOYER_ID_RE } from './admin.js';
import { employerSlug } from '../render/pages.js';

export const REPORT_MAX_DAYS = 366;
const HEADERS = { ...SECURITY_HEADERS, 'Content-Security-Policy': CONSOLE_CSP, 'Cache-Control': 'no-store' };

/** Parse and bound the query. {ok, employerId, from, to} or {ok:false, res}. */
export function reportParams(url, site) {
  const q = url.searchParams;
  const bad = [];
  const pe = safeParam(q.get('employer') || '', EMPLOYER_ID_RE);
  if (!pe.ok || !pe.value.startsWith(`${site}:`)) bad.push('employer');
  const from = q.get('from') || '';
  const to = q.get('to') || '';
  if (!isIsoDate(from)) bad.push('from');
  if (!isIsoDate(to)) bad.push('to');
  if (!bad.length) {
    const days = (Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86400000;
    if (days < 0) bad.push('to');
    else if (days >= REPORT_MAX_DAYS) bad.push('range');
  }
  const format = q.get('format') || 'json';
  if (format !== 'json' && format !== 'csv') bad.push('format');
  if (bad.length) return { ok: false, res: json({ error: 'invalid_input', fields: bad }, 400) };
  return { ok: true, employerId: pe.value, from, to, format };
}

export async function reportRoute(ctx) {
  const { env, site, request } = ctx;
  const p = reportParams(new URL(request.url), site);
  if (!p.ok) return p.res;
  const db = env.DB;
  const emp = await db.prepare('SELECT id, name FROM employers WHERE id = ?1 AND site = ?2').bind(p.employerId, site).first();
  if (!emp) return err('not_found', 404);
  const toEnd = `${p.to}T23:59:59Z`;
  const { results } = await db.prepare(
    `SELECT j.id, j.title, j.status, j.posted_at, j.closing_at, x.reference,
       (SELECT COALESCE(SUM(n), 0) FROM daily_counts d WHERE d.kind = 'view' AND d.ref = j.id AND d.day BETWEEN ?3 AND ?4) AS views,
       (SELECT COALESCE(SUM(n), 0) FROM daily_counts d WHERE d.kind = 'apply_click' AND d.ref = j.id AND d.day BETWEEN ?3 AND ?4) AS apply_clicks,
       (SELECT COUNT(*) FROM applications a WHERE a.job_id = j.id AND a.created_at >= ?3 AND a.created_at <= ?5) AS applications
     FROM jobs j LEFT JOIN job_extras x ON x.job_id = j.id
     WHERE j.employer_id = ?1 AND j.site = ?2 ORDER BY COALESCE(j.posted_at, j.created_at) DESC, j.id LIMIT 2000`,
  ).bind(emp.id, site, p.from, p.to, toEnd).all();
  const jobs = (results || []).map((r) => ({
    id: r.id, title: r.title, reference: r.reference || '', status: r.status, posted: (r.posted_at || '').slice(0, 10),
    closing: (r.closing_at || '').slice(0, 10), views: Number(r.views), apply_clicks: Number(r.apply_clicks), applications: Number(r.applications),
  }));
  const tag = employerSlug(emp.name);
  const { results: ads } = await db.prepare(
    `SELECT ref AS ad, SUM(n) AS clicks FROM daily_counts WHERE kind = 'ad_click' AND site = ?1 AND tag = ?2 AND day BETWEEN ?3 AND ?4
     GROUP BY ref ORDER BY ref LIMIT 200`,
  ).bind(site, tag, p.from, p.to).all();
  const adverts = (ads || []).map((a) => ({ ad: a.ad, clicks: Number(a.clicks) }));
  const totals = {
    views: jobs.reduce((s, j) => s + j.views, 0), apply_clicks: jobs.reduce((s, j) => s + j.apply_clicks, 0),
    applications: jobs.reduce((s, j) => s + j.applications, 0), advert_clicks: adverts.reduce((s, a) => s + a.clicks, 0),
  };
  if (p.format === 'csv') {
    const rows = [['Job', 'Reference', 'Status', 'Posted', 'Closing', 'Views', 'Apply clicks', 'Applications']];
    for (const j of jobs) rows.push([j.title, j.reference, j.status, j.posted, j.closing, j.views, j.apply_clicks, j.applications]);
    rows.push(['Total', '', '', '', '', totals.views, totals.apply_clicks, totals.applications]);
    rows.push([]);
    rows.push(['Advert', 'Clicks']);
    for (const a of adverts) rows.push([a.ad, a.clicks]);
    rows.push(['Total advert clicks', totals.advert_clicks]);
    const csv = '﻿' + rows.map((r) => r.map(toCsvCell).join(',')).join('\r\n') + '\r\n';
    const fname = `greenjobs-${site}-${tag}-${p.from}-to-${p.to}.csv`.replace(/[^A-Za-z0-9._-]/g, '-');
    return new Response(csv, { status: 200, headers: { ...HEADERS, 'Content-Type': 'text/csv; charset=utf-8', 'Content-Disposition': `attachment; filename="${fname}"` } });
  }
  return json({ site, employer: { id: emp.id, name: emp.name }, from: p.from, to: p.to, jobs, adverts, totals });
}

export function reportHtml(site, email) {
  const html = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GreenJobs client report (${escapeHtml(site)})</title><link rel="stylesheet" href="/admin/console.css"></head>
<body data-site="${escapeHtml(site)}"><header><h1>Client report</h1><p>Site <strong>${escapeHtml(site)}</strong> &middot; signed in as ${escapeHtml(email)} &middot; <a href="/admin/">Posting console</a></p></header>
<main><section><form id="report-form" autocomplete="off">
<label>Employer <input id="emp-q" type="search" maxlength="100" placeholder="Start typing a company name" aria-describedby="emp-hint"></label>
<p id="emp-hint" class="hint">Pick the company from the list.</p>
<ul id="emp-list" class="picks"></ul><input type="hidden" id="emp-id">
<label>From <input id="from" type="date" required></label>
<label>To <input id="to" type="date" required></label>
<button type="submit">Show report</button> <a id="csv" hidden>Download CSV</a>
</form><p id="msg" role="status"></p></section>
<section><h2 id="rep-title">Jobs</h2>
<table><thead><tr><th>Job</th><th>Reference</th><th>Status</th><th>Posted</th><th>Views</th><th>Apply clicks</th><th>Applications</th></tr></thead><tbody id="rows"></tbody></table>
<h2>Advert clicks</h2><table><thead><tr><th>Advert</th><th>Clicks</th></tr></thead><tbody id="ads"></tbody></table>
<p class="hint">Views and clicks are counted per day from the 3 December 2026 release; earlier days show 0.</p></section></main>
<script src="/admin/report.js" defer></script></body></html>`;
  return new Response(html, { status: 200, headers: { ...HEADERS, 'Content-Type': 'text/html; charset=utf-8' } });
}

const REPORT_JS = `'use strict';
(function () {
  const $ = (s) => document.querySelector(s);
  const q = $('#emp-q'); const list = $('#emp-list'); const id = $('#emp-id'); const msg = $('#msg'); const csv = $('#csv');
  const today = new Date().toISOString().slice(0, 10);
  $('#to').value = today;
  $('#from').value = new Date(Date.now() - 29 * 86400000).toISOString().slice(0, 10);
  const cell = (tr, t) => { const td = document.createElement('td'); td.textContent = t == null ? '' : String(t); tr.appendChild(td); };
  let timer = null;
  q.addEventListener('input', () => {
    id.value = ''; csv.hidden = true;
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const r = await fetch('/api/admin/employers?q=' + encodeURIComponent(q.value.trim().slice(0, 100)), { credentials: 'same-origin' });
      const j = await r.json().catch(() => ({}));
      list.replaceChildren();
      for (const e of (j.employers || [])) {
        const li = document.createElement('li'); const b = document.createElement('button'); b.type = 'button';
        b.textContent = e.name + ' (' + e.live_jobs + ' live)';
        b.addEventListener('click', () => { id.value = e.id; q.value = e.name; list.replaceChildren(); });
        li.appendChild(b); list.appendChild(li);
      }
    }, 250);
  });
  $('#report-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (!id.value) { msg.textContent = 'Pick the company from the list first.'; return; }
    const qs = 'employer=' + encodeURIComponent(id.value) + '&from=' + encodeURIComponent($('#from').value) + '&to=' + encodeURIComponent($('#to').value);
    const r = await fetch('/api/admin/report?' + qs, { credentials: 'same-origin' });
    const j = await r.json().catch(() => ({}));
    if (r.status !== 200) { msg.textContent = 'No report: ' + (j.error || r.status) + (j.fields ? ' (' + j.fields.join(', ') + ')' : ''); return; }
    $('#rep-title').textContent = j.employer.name + ': ' + j.from + ' to ' + j.to;
    const rows = $('#rows'); rows.replaceChildren();
    for (const x of j.jobs) { const tr = document.createElement('tr'); [x.title, x.reference, x.status, x.posted, x.views, x.apply_clicks, x.applications].forEach((v) => cell(tr, v)); rows.appendChild(tr); }
    const tt = document.createElement('tr'); ['Total', '', '', '', j.totals.views, j.totals.apply_clicks, j.totals.applications].forEach((v) => cell(tt, v)); rows.appendChild(tt);
    const ads = $('#ads'); ads.replaceChildren();
    for (const a of j.adverts) { const tr = document.createElement('tr'); cell(tr, a.ad); cell(tr, a.clicks); ads.appendChild(tr); }
    const ta = document.createElement('tr'); cell(ta, 'Total'); cell(ta, j.totals.advert_clicks); ads.appendChild(ta);
    csv.href = '/api/admin/report?' + qs + '&format=csv'; csv.hidden = false;
    msg.textContent = j.jobs.length + (j.jobs.length === 1 ? ' job.' : ' jobs.');
  });
})();
`;

export function reportJs() {
  return new Response(REPORT_JS, { status: 200, headers: { ...HEADERS, 'Content-Type': 'text/javascript; charset=utf-8' } });
}
