// The staff "Company report" (client request D, Keith + Diana, 3 Dec 2026): how many views and clicks a company's jobs
// and adverts had between two dates. Staff only: index.js refuses a service token on every data route here.
//   GET /admin/report, /admin/report.js        the page: company, dates, tables, "Download CSV"
//   GET /api/admin/report/companies?q=         up to 20 companies and advertisers by name
//   GET /api/admin/report?company=<normalised name>&from=YYYY-MM-DD&to=YYYY-MM-DD[&format=csv]
// A company is its normalised name on this board (employers.name_norm), the rule the console already uses to find the
// employer of a job; an advert belongs to it when the advertiser's normalised name is the same (daily_counts.tag).
// Views and clicks come from daily_counts (src/clicks.js, migration 0023), applications from applications.submitted_at.
// Without that table (release before migration, or rolled back) they read 0 and the page says so. Every value is bound.

import { adverts as advertsOf, isMissingTable } from '../clicks.js';
import { CONSOLE_CSP, err, json, lowerSql, SECURITY_HEADERS, todayUtc } from '../util.js';
import { escapeHtml, isIsoDate, toCsvCell } from '../validate.js';
import { titleQuery } from './admin.js';

export const REPORT_API = '/api/admin/report';
export const REPORT_COMPANIES_API = '/api/admin/report/companies';
export const SMOKE_COMPANY = 'greenjobs staging smoke'; // deploy/smoke.py's own employer, normalised
export const REPORT_MAX_DAYS = 366;
const MAX_JOBS = 5000;
const HEADERS = { ...SECURITY_HEADERS, 'Content-Security-Policy': CONSOLE_CSP, 'Cache-Control': 'no-store' };
const DAY_MS = 86400000;
const BOARD = { ie: 'GreenJobs.ie', uk: 'GreenJobs.co.uk' };
const STATUS = { live: 'Live', closed: 'Closed', draft: 'Draft' };

/** {ok, company, from, to, csv} or {ok: false, res} with the fields that are wrong. */
function reportParams(url) {
  const q = url.searchParams;
  const company = q.get('company') || '';
  const from = q.get('from') || '';
  const to = q.get('to') || '';
  const fields = [];
  if (!company.trim() || company.length > 200 || /[\u0000-\u001f\u007f]/.test(company)) fields.push('company');
  if (!isIsoDate(from)) fields.push('from');
  if (!isIsoDate(to)) fields.push('to');
  if (!fields.length) {
    const days = (Date.parse(to) - Date.parse(from)) / DAY_MS;
    if (days < 0) fields.push('to');
    else if (days >= REPORT_MAX_DAYS) fields.push('range');
  }
  if (!['', 'json', 'csv'].includes(q.get('format') || '')) fields.push('format');
  return fields.length ? { ok: false, res: json({ error: 'invalid_request', fields }, 400) } : { ok: true, company, from, to, csv: q.get('format') === 'csv' };
}

/** Companies with a job or a console account on this board, then advertisers without one; both by part of the name. */
export async function reportCompanies(ctx) {
  const { env, site, request } = ctx;
  const q = titleQuery(new URL(request.url).searchParams);
  if (q === false) return err('invalid_q', 400);
  if (q === null) return json({ companies: [] });
  const name = lowerSql('e.name', q);
  const { results } = await env.DB.prepare(
    `SELECT e.name_norm AS company, MIN(e.name) AS name, COUNT(j.id) AS jobs FROM employers e LEFT JOIN jobs j ON j.employer_id = e.id AND j.site = ?1
      WHERE e.site = ?1 AND instr(${name}, ?2) > 0 AND (j.id IS NOT NULL OR e.source = 'console')
      GROUP BY e.name_norm ORDER BY COUNT(j.id) DESC, name LIMIT 20`,
  ).bind(site, q).all();
  const companies = results.map((r) => ({ company: r.company, name: r.name, jobs: Number(r.jobs) }));
  const seen = new Set(companies.map((c) => c.company));
  for (const ad of advertsOf(site).values()) {
    if (!seen.has(ad.tag) && ad.name.toLowerCase().includes(q)) companies.push({ company: ad.tag, name: ad.name, jobs: 0 });
    seen.add(ad.tag);
  }
  return json({ companies });
}

const countCol = (on, kind) => (on ? `(SELECT COALESCE(SUM(d.n), 0) FROM daily_counts d WHERE d.kind = '${kind}' AND d.ref = j.id AND d.site = ?1 AND d.day BETWEEN ?3 AND ?4)` : '0');

/** Jobs open at some time in the period, plus any other job of the company that was viewed, clicked or applied to. */
async function jobRows(db, site, p, counted) {
  const { results } = await db.prepare(
    `SELECT * FROM (
       SELECT j.id, j.title, j.status, substr(COALESCE(j.posted_at, j.created_at), 1, 10) AS posted, substr(COALESCE(j.closing_at, ''), 1, 10) AS closing,
              COALESCE(m.job_ref, '') AS reference, ${countCol(counted, 'view')} AS views, ${countCol(counted, 'apply_click')} AS apply_clicks,
              (SELECT COUNT(*) FROM applications a WHERE a.job_id = j.id AND substr(a.submitted_at, 1, 10) BETWEEN ?3 AND ?4) AS applications
         FROM employers e JOIN jobs j ON j.employer_id = e.id AND j.site = ?1 LEFT JOIN job_strategies_meta m ON m.job_id = j.id
        WHERE e.site = ?1 AND e.name_norm = ?2)
      WHERE views + apply_clicks + applications > 0 OR (status <> 'draft' AND posted <= ?4 AND (closing = '' OR closing >= ?3))
      ORDER BY posted DESC, id LIMIT ${MAX_JOBS}`,
  ).bind(site, p.company, p.from, p.to).all();
  return results.map((r) => ({ ...r, views: Number(r.views), apply_clicks: Number(r.apply_clicks), applications: Number(r.applications) }));
}

async function advertRows(db, site, p) {
  const { results } = await db.prepare(
    `SELECT ref, SUM(n) AS clicks FROM daily_counts WHERE kind = 'ad_click' AND site = ?1 AND tag = ?2 AND day BETWEEN ?3 AND ?4 GROUP BY ref`,
  ).bind(site, p.company, p.from, p.to).all();
  const clicks = new Map(results.map((r) => [r.ref, Number(r.clicks)]));
  const known = advertsOf(site);
  for (const [id, ad] of known) if (ad.tag === p.company && !clicks.has(id)) clicks.set(id, 0); // shown but never clicked
  return [...clicks].sort(([a], [b]) => (a < b ? -1 : 1)).map(([id, n]) => ({ advert: `${(known.get(id) || { type: 'Advert' }).type} ${id}`, clicks: n }));
}

export async function reportRoute(ctx) {
  const { env, site, request } = ctx;
  const p = reportParams(new URL(request.url));
  if (!p.ok) return p.res;
  const db = env.DB;
  const emp = await db.prepare('SELECT name FROM employers WHERE site = ?1 AND name_norm = ?2 ORDER BY id LIMIT 1').bind(site, p.company).first();
  const own = [...advertsOf(site).values()].find((a) => a.tag === p.company);
  if (!emp && !own) return err('not_found', 404);
  const name = emp ? emp.name : own.name;
  let counted = true;
  let since = null;
  let adverts = [];
  try {
    since = ((await db.prepare('SELECT MIN(day) AS day FROM daily_counts WHERE site = ?1').bind(site).first()) || {}).day || null;
    adverts = await advertRows(db, site, p);
  } catch (e) {
    if (!isMissingTable(e)) throw e;
    counted = false;
  }
  const jobs = await jobRows(db, site, p, counted);
  const sum = (rows, k) => rows.reduce((s, r) => s + r[k], 0);
  const totals = { views: sum(jobs, 'views'), apply_clicks: sum(jobs, 'apply_clicks'), applications: sum(jobs, 'applications'), advert_clicks: sum(adverts, 'clicks') };
  if (!p.csv) {
    return json({ site, board: BOARD[site], company: { company: p.company, name }, from: p.from, to: p.to, counted, counted_since: since, cut: jobs.length >= MAX_JOBS, jobs, adverts, totals });
  }
  const rows = [['Company', name], ['Board', BOARD[site]], ['From', p.from], ['To', p.to], [],
    ['Job', 'Reference', 'Status', 'Posted', 'Closing', 'Views', 'Clicks on Apply', 'Applications'],
    ...jobs.map((j) => [j.title, j.reference, STATUS[j.status] || j.status, j.posted, j.closing, j.views, j.apply_clicks, j.applications]),
    ['Total', '', '', '', '', totals.views, totals.apply_clicks, totals.applications], [],
    ['Advert', 'Clicks'], ...adverts.map((a) => [a.advert, a.clicks]), ['Total', totals.advert_clicks]];
  const slug = p.company.replace(/[^a-z0-9]+/gi, '-').replace(/^-+|-+$/g, '').slice(0, 60) || 'company';
  // the byte order mark makes Excel read accented names correctly
  return new Response(`\ufeff${rows.map((r) => r.map(toCsvCell).join(',')).join('\r\n')}\r\n`, { status: 200, headers: {
    ...HEADERS, 'Content-Type': 'text/csv; charset=utf-8', 'Content-Disposition': `attachment; filename="greenjobs-${site}-${slug}-${p.from}-to-${p.to}.csv"` } });
}

export function reportHtml(site, email, now) {
  const to = todayUtc(now);
  const from = todayUtc(new Date(now.getTime() - 29 * DAY_MS));
  return new Response(`<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GreenJobs company report (${escapeHtml(site)})</title><link rel="stylesheet" href="/admin/console.css"></head>
<body data-site="${escapeHtml(site)}"><header><h1>Company report</h1><p>Board <strong>${BOARD[site]}</strong> &middot; signed in as ${escapeHtml(email)} &middot; <a href="/admin/">Posting console</a></p></header>
<main><form id="report" autocomplete="off">
<label for="q">Company</label><input id="q" type="search" maxlength="100" aria-describedby="q-hint">
<p id="q-hint">Type part of the name, then choose the company from the list.</p><ul id="found"></ul>
<label for="from">From</label><input id="from" type="date" value="${from}" required>
<label for="to">To</label><input id="to" type="date" value="${to}" required>
<p><button type="submit">Show report</button> <a id="csv" hidden>Download CSV</a></p>
</form><p id="msg" role="status"></p>
<div id="out" hidden><h2 id="title" tabindex="-1"></h2>
<h3>Jobs</h3><table><thead><tr><th scope="col">Job</th><th scope="col">Reference</th><th scope="col">Status</th><th scope="col">Posted</th><th scope="col">Closing</th><th scope="col">Views</th><th scope="col">Clicks on Apply</th><th scope="col">Applications</th></tr></thead><tbody id="jobs"></tbody></table>
<h3>Banners and featured employer logos</h3><table><thead><tr><th scope="col">Advert</th><th scope="col">Clicks</th></tr></thead><tbody id="ads"></tbody></table>
<p>"Clicks on Apply" are for jobs where people apply on the company's own website. For the other jobs, see Applications.</p></div></main>
<script src="/admin/report.js" defer></script></body></html>`, { status: 200, headers: { ...HEADERS, 'Content-Type': 'text/html; charset=utf-8' } });
}

const REPORT_JS = `'use strict';
(function () {
  const $ = (id) => document.getElementById(id);
  const q = $('q'), found = $('found'), msg = $('msg'), csv = $('csv'), out = $('out');
  const NAMES = { company: 'the company', from: 'the From date', to: 'the To date (it must not be before From)', range: 'the dates (one year at most)' };
  const STATUS = { live: 'Live', closed: 'Closed', draft: 'Draft' };
  let company = '', timer = null, asked = 0;
  const row = (body, cells) => { const tr = document.createElement('tr'); cells.forEach((c) => { const td = document.createElement('td'); td.textContent = c == null ? '' : String(c); tr.appendChild(td); }); body.appendChild(tr); };
  const get = async (url) => { const r = await fetch(url, { credentials: 'same-origin' }); return { status: r.status, body: await r.json().catch(() => ({})) }; };
  const stale = () => { csv.hidden = true; out.hidden = true; };
  const find = async () => {
    const text = q.value.trim(), mine = ++asked;
    found.replaceChildren();
    if (!text) return;
    try {
      const r = await get('/api/admin/report/companies?q=' + encodeURIComponent(text));
      if (mine !== asked) return;
      const list = r.body.companies || [];
      msg.textContent = r.status !== 200 ? 'The company list could not be read. Please try again.' : list.length ? '' : 'No company with that name.';
      list.forEach((c) => {
        const li = document.createElement('li'), b = document.createElement('button');
        b.type = 'button'; b.textContent = c.name + ' (' + c.jobs + (c.jobs === 1 ? ' job)' : ' jobs)');
        b.addEventListener('click', () => { company = c.company; q.value = c.name; found.replaceChildren(); msg.textContent = ''; });
        li.appendChild(b); found.appendChild(li);
      });
    } catch (e) { msg.textContent = 'The company list could not be read. Please try again.'; }
  };
  q.addEventListener('input', () => { company = ''; asked++; stale(); clearTimeout(timer); timer = setTimeout(find, 250); });
  [$('from'), $('to')].forEach((d) => d.addEventListener('change', stale));
  $('report').addEventListener('submit', async (ev) => {
    ev.preventDefault(); stale();
    if (!company) { msg.textContent = 'Choose the company from the list first.'; q.focus(); return; }
    const url = '/api/admin/report?company=' + encodeURIComponent(company) + '&from=' + encodeURIComponent($('from').value) + '&to=' + encodeURIComponent($('to').value);
    msg.textContent = 'Reading the numbers.';
    let r; try { r = await get(url); } catch (e) { r = { status: 0, body: {} }; }
    const j = r.body;
    if (r.status !== 200) { msg.textContent = j.fields ? 'Please check ' + j.fields.map((f) => NAMES[f] || f).join(' and ') + '.' : 'The report could not be made. Please try again.'; return; }
    $('title').textContent = j.company.name + ' on ' + j.board + ', ' + j.from + ' to ' + j.to;
    const jobs = $('jobs'), ads = $('ads'), t = j.totals; jobs.replaceChildren(); ads.replaceChildren();
    j.jobs.forEach((x) => row(jobs, [x.title, x.reference, STATUS[x.status] || x.status, x.posted, x.closing, x.views, x.apply_clicks, x.applications]));
    row(jobs, ['Total', '', '', '', '', t.views, t.apply_clicks, t.applications]);
    j.adverts.forEach((a) => row(ads, [a.advert, a.clicks])); row(ads, ['Total', t.advert_clicks]);
    csv.href = url + '&format=csv'; csv.hidden = false; out.hidden = false;
    msg.textContent = (!j.counted ? 'Views and clicks are not being counted yet, so they show 0.' : !j.counted_since ? 'No views or clicks have been counted yet.'
      : j.from < j.counted_since ? 'Views and clicks are counted from ' + j.counted_since + '. Earlier days show 0.' : 'Report ready.') + (j.cut ? ' Only the newest 5,000 jobs are listed.' : '');
    $('title').focus();
  });
})();
`;

export function reportJs() {
  return new Response(REPORT_JS, { status: 200, headers: { ...HEADERS, 'Content-Type': 'text/javascript; charset=utf-8' } });
}
