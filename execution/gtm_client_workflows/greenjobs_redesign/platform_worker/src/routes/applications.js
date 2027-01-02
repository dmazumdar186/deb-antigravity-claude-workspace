// Past and new applications, read only (operator ruling 2026-11-22: zero data loss; customers see no change except the
// UI). Tables: applications (schema.sql) + migration 0009 (application_files, application_answers, application_accounts,
// job_strategies_meta). Nothing here writes.
//
// Employers (called from routes/employer.js AFTER its authentication; `who` = authenticateEmployer()):
//   GET /employer/applications/[?page=N]        every own job (live AND closed) with its application count
//   GET /employer/applications/?job=ID          the applicants of one job: name, email, date, files, answers
//   GET /api/employer/jobs/:id/applications     the same as JSON
//   GET /api/employer/applications/:id/files/:n download one file of an application (CV, cover letter, attachment)
//   GET /api/employer/application-files/manifest[?after=&limit=]  staff only: every imported file with the sha256 and
//                                               size of the STORED object (reconcile_jobs.py --store-manifest)
// Scope: an application is visible only through a job whose employer_id is one of `who.employers` on this site
// (staff: every job of the site); anything else is 404, never 403 (no probing of other employers' ids).
//
// Candidates (one read-only route; the hook goes in accounts/routes.js, GET branch):
//   GET /{site}/account/applications            the signed-in member's own applications (imported and new), any board

import { accountOrigin, currentSession, cvStore } from '../accounts/core.js';
import { esc } from '../render/lib.js';
import { shellCtx, shellPage } from '../render/pages.js';
import { CONSOLE_CSP, err, json, nowIso, SECURITY_HEADERS, todayUtc } from '../util.js';
import { isLive } from '../live.js';
import { edOrigins, slugOf } from './board.js';

const ID_RE = /^(ie|uk):[a-z]{1,12}:[A-Za-z0-9._-]{1,80}$/;
const APPS_PATH = /^\/api\/employer\/jobs\/([^/]+)\/applications$/;
const FILE_PATH = /^\/api\/employer\/applications\/([^/]+)\/files\/(\d{1,3})$/;
const PAGE = 50;
const MAX_APPS = 2000;

const wantsJson = (request) => /application\/json/i.test(request.headers.get('Accept') || '') && !/^text\/html/i.test(request.headers.get('Accept') || '');

function decodeId(raw) {
  let v;
  try {
    v = decodeURIComponent(raw);
  } catch {
    return null;
  }
  return ID_RE.test(v) ? v : null;
}

function scopeIds(who) {
  return who.staff ? null : JSON.stringify(who.employers.map((e) => e.employer_id));
}

/** The job if it is on this site and in the caller's scope, else null. */
async function scopedJob(db, site, who, id) {
  const j = await db.prepare(`SELECT j.id, j.title, j.status, j.closing_at, j.employer_id, e.name AS employer, m.job_ref, m.no_applications
      FROM jobs j LEFT JOIN employers e ON e.id = j.employer_id LEFT JOIN job_strategies_meta m ON m.job_id = j.id
     WHERE j.id = ?1 AND j.site = ?2 AND (?3 IS NULL OR j.employer_id IN (SELECT value FROM json_each(?3)))`)
    .bind(id, site, scopeIds(who)).first();
  return j || null;
}

/** Files of one application, in a fixed order (n = index): imported files, then a CV stored by the new apply form. */
const CV_TYPES = { pdf: 'application/pdf', doc: 'application/msword', docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' };
const FILE_ORDER = "CASE kind WHEN 'cv' THEN 0 WHEN 'cover' THEN 1 ELSE 2 END, source_path";
function fileList(rows, app) {
  const out = rows.map((f) => ({ kind: f.kind, name: f.file_name || f.kind, store_key: f.store_key, bytes: f.bytes, content_type: f.content_type }));
  if (app.cv_key) {
    const ext = (app.cv_key.match(/\.(pdf|docx?)$/) || [])[1];
    // apply_cv: this key was written to R2 (CVS) by the apply form / one-click apply (CV_STORAGE r2), never to the
    // account CV store, so it is read from CVS even where ACCOUNT_CV_STORE is "d1" (staging).
    out.push({ kind: 'cv', name: ext ? `cv.${ext}` : 'cv', store_key: app.cv_key, bytes: null, content_type: CV_TYPES[ext] || null, apply_cv: true });
  }
  return out.map((f, n) => ({ n, ...f, available: Boolean(f.store_key) }));
}

async function filesOf(db, app) {
  const { results } = await db.prepare(`SELECT kind, file_name, store_key, bytes, content_type FROM application_files
     WHERE application_id = ?1 ORDER BY ${FILE_ORDER}`).bind(app.id).all();
  return fileList(results, app);
}

// B3 R2-02 (QA round 2): answers and files for every application of a job in a constant number of queries (chunks of
// APP_CHUNK ids through json_each), not 2 per application: a job with 1,024 applications went over the Worker's
// 1,000-subrequest limit (HTTP 500). Rows come back ordered per application exactly as the per-application queries were.
const APP_CHUNK = 400;
async function rowsByApp(db, sql, ids) {
  const by = new Map();
  for (let i = 0; i < ids.length; i += APP_CHUNK) {
    const { results } = await db.prepare(sql).bind(JSON.stringify(ids.slice(i, i + APP_CHUNK))).all();
    for (const r of results) {
      if (!by.has(r.application_id)) by.set(r.application_id, []);
      by.get(r.application_id).push(r);
    }
  }
  return by;
}

export async function applicationsForJob(db, job) {
  const { results } = await db.prepare(`SELECT id, applicant_name, applicant_email, phone, cover_note, cv_key, submitted_at, source
       FROM applications WHERE job_id = ?1 ORDER BY submitted_at DESC, id LIMIT ${MAX_APPS}`).bind(job.id).all();
  const ids = results.map((a) => a.id);
  const answersBy = await rowsByApp(db, `SELECT application_id, question, answer FROM application_answers
     WHERE application_id IN (SELECT value FROM json_each(?1)) ORDER BY application_id, position, question_key`, ids);
  const filesBy = await rowsByApp(db, `SELECT application_id, kind, file_name, store_key, bytes, content_type FROM application_files
     WHERE application_id IN (SELECT value FROM json_each(?1)) ORDER BY application_id, ${FILE_ORDER}`, ids);
  const out = [];
  for (const a of results) {
    const answers = (answersBy.get(a.id) || []).map((r) => ({ question: r.question, answer: r.answer }));
    const files = fileList(filesBy.get(a.id) || [], a).map(({ store_key: _k, apply_cv: _a, ...f }) => f);
    out.push({ id: a.id, name: a.applicant_name, email: a.applicant_email, phone: a.phone || null, cover_note: a.cover_note || null,
      date: a.submitted_at, source: a.source, files, answers });
  }
  return out;
}

function r2Store(env) {
  if (!env.CVS || typeof env.CVS.get !== 'function') return null;
  return { kind: 'r2', async get(key) { const o = await env.CVS.get(key); return o ? new Uint8Array(await o.arrayBuffer()) : null; } };
}

function storeOf(env) {
  const s = cvStore(env);
  if (s) return s;
  return r2Store(env);
}

async function sha256Bytes(bytes) {
  const d = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  return [...d].map((b) => b.toString(16).padStart(2, '0')).join('');
}

function page(site, email, title, body) {
  const html = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(title)} | GreenJobs</title><link rel="stylesheet" href="/employer/console.css"></head>
<body data-site="${esc(site)}"><header><h1>${esc(title)}</h1><p>Site <strong>${esc(site)}</strong> &middot; signed in as ${esc(email)} &middot;
<a href="/employer/">Post and manage jobs</a> &middot; <a href="/employer/applications/">Applicants</a></p></header><main>${body}</main></body></html>`;
  return new Response(html, { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store', 'Content-Security-Policy': CONSOLE_CSP, ...SECURITY_HEADERS } });
}

async function jobsPage(ctx, who, url) {
  const { env, site, now } = ctx;
  const p = Math.max(1, Math.min(10000, Number.parseInt(url.searchParams.get('page') || '1', 10) || 1));
  const { results } = await env.DB.prepare(`SELECT j.id, j.title, j.status, j.closing_at, j.posted_at, e.name AS employer, m.job_ref,
        (SELECT COUNT(*) FROM applications a WHERE a.job_id = j.id) AS n
       FROM jobs j LEFT JOIN employers e ON e.id = j.employer_id LEFT JOIN job_strategies_meta m ON m.job_id = j.id
      WHERE j.site = ?1 AND (?2 IS NULL OR j.employer_id IN (SELECT value FROM json_each(?2)))
      ORDER BY COALESCE(j.posted_at, j.created_at) DESC, j.id LIMIT ${PAGE + 1} OFFSET ?3`)
    .bind(site, scopeIds(who), (p - 1) * PAGE).all();
  const more = results.length > PAGE;
  const rows = results.slice(0, PAGE);
  const today = todayUtc(now);
  if (wantsJson(ctx.request)) {
    return json({ page: p, next_page: more ? p + 1 : null, jobs: rows.map((r) => ({ id: r.id, title: r.title, employer: r.employer || '', job_ref: r.job_ref || null,
      live: isLive(r, nowIso(now)), status: r.status, posted: r.posted_at ? r.posted_at.slice(0, 10) : null, closing: r.closing_at ? r.closing_at.slice(0, 10) : null, applications: r.n })) });
  }
  const tr = rows.map((r) => `<tr><td>${esc(r.title)}</td><td>${esc(r.employer || '')}</td><td>${esc(r.job_ref || '')}</td>
<td>${isLive(r, nowIso(now)) ? 'Live' : 'Closed'}</td><td>${esc(r.posted_at ? r.posted_at.slice(0, 10) : '')}</td><td>${esc(r.closing_at ? r.closing_at.slice(0, 10) : '')}</td>
<td>${r.n ? `<a href="/employer/applications/?job=${encodeURIComponent(r.id)}">${r.n} applicant${r.n === 1 ? '' : 's'}</a>` : '0'}</td></tr>`).join('');
  const nav = `${p > 1 ? `<a href="/employer/applications/?page=${p - 1}">Newer jobs</a> ` : ''}${more ? `<a href="/employer/applications/?page=${p + 1}">Older jobs</a>` : ''}`;
  return page(site, who.email, 'Your jobs and applicants', `<table><thead><tr><th>Job</th><th>Employer</th><th>Reference</th><th>Status</th><th>Posted</th><th>Closing</th><th>Applicants</th></tr></thead>
<tbody>${tr || '<tr><td colspan="7">No jobs yet.</td></tr>'}</tbody></table><p>${nav}</p>`);
}

async function applicantsPage(ctx, who, id) {
  const { env, site } = ctx;
  const job = await scopedJob(env.DB, site, who, id);
  if (!job) return err('not_found', 404);
  const apps = await applicationsForJob(env.DB, job);
  const body = { job: { id: job.id, title: job.title, employer: job.employer || '', job_ref: job.job_ref || null, status: job.status,
    closing: job.closing_at ? job.closing_at.slice(0, 10) : null }, applications: apps, total: apps.length };
  if (wantsJson(ctx.request) || ctx.path.startsWith('/api/')) return json(body);
  const fid = (a, f) => `/api/employer/applications/${encodeURIComponent(a.id)}/files/${f.n}`;
  const rows = apps.map((a) => `<tr><td>${esc(a.name)}</td><td><a href="mailto:${esc(a.email)}">${esc(a.email)}</a>${a.phone ? `<br>${esc(a.phone)}` : ''}</td>
<td>${esc((a.date || '').slice(0, 10))}</td>
<td>${a.files.every((f) => f.kind === 'cover') ? `No CV${a.files.length ? '<br>' : ''}` : ''}${a.files.map((f) => (f.available ? `<a href="${fid(a, f)}">Download ${esc(f.kind === 'cv' ? 'CV' : f.kind === 'cover' ? 'cover letter' : f.name)}</a>` : `${esc(f.kind === 'cv' ? 'CV' : f.name)} (file not available)`)).join('<br>')}</td>
<td>${a.cover_note ? `<details><summary>Cover note</summary><p>${esc(a.cover_note)}</p></details>` : ''}${a.answers.length ? `<dl>${a.answers.map((x) => `<dt>${esc(x.question)}</dt><dd>${esc(x.answer)}</dd>`).join('')}</dl>` : ''}</td></tr>`).join('');
  return page(site, who.email, `Applicants: ${job.title}`, `<p>${esc(job.employer || '')}${job.job_ref ? ` &middot; ref ${esc(job.job_ref)}` : ''} &middot; ${apps.length} applicant${apps.length === 1 ? '' : 's'}</p>
<table><thead><tr><th>Name</th><th>Email</th><th>Applied</th><th>Files</th><th>Cover note and answers</th></tr></thead><tbody>${rows || '<tr><td colspan="5">No applications.</td></tr>'}</tbody></table>
<p><a href="/employer/applications/">All your jobs</a></p>`);
}

async function download(ctx, who, appId, n) {
  const { env, site } = ctx;
  const app = await env.DB.prepare('SELECT id, job_id, cv_key FROM applications WHERE id = ?1 AND site = ?2').bind(appId, site).first();
  if (!app || !(await scopedJob(env.DB, site, who, app.job_id))) return err('not_found', 404);
  const f = (await filesOf(env.DB, app))[n];
  if (!f || !f.available) return err('not_found', 404);
  const store = f.apply_cv ? r2Store(env) : storeOf(env);
  if (!store) return err('store_unavailable', 503);
  const bytes = await store.get(f.store_key);
  if (!bytes) return err('not_found', 404);
  const ext = (f.store_key.match(/\.([a-z0-9]{1,5})$/) || [])[1] || 'bin';
  const safe = String(f.name || f.kind).replace(/[^A-Za-z0-9._-]/g, '_').slice(0, 80) || `${f.kind}.${ext}`;
  return new Response(bytes, { status: 200, headers: { 'Content-Type': f.content_type || 'application/octet-stream',
    'Content-Disposition': `attachment; filename="${safe.includes('.') ? safe : `${safe}.${ext}`}"`, 'Cache-Control': 'no-store', ...SECURITY_HEADERS } });
}

async function manifest(ctx, who, url) {
  if (!who.staff) return err('not_found', 404);
  const { env, site } = ctx;
  const after = Math.max(0, Number.parseInt(url.searchParams.get('after') || '0', 10) || 0);
  const limit = Math.max(1, Math.min(50, Number.parseInt(url.searchParams.get('limit') || '50', 10) || 50));
  const { results } = await env.DB.prepare(`SELECT f.rowid AS rid, f.application_id, f.kind, f.source_path, f.store_key, f.sha256, f.bytes
       FROM application_files f JOIN applications a ON a.id = f.application_id
      WHERE a.site = ?1 AND f.rowid > ?2 ORDER BY f.rowid LIMIT ?3`).bind(site, after, limit).all();
  const store = storeOf(env);
  const files = [];
  for (const r of results) {
    let present = false;
    let sha = null;
    let size = null;
    if (r.store_key && store) {
      const b = await store.get(r.store_key);
      if (b) {
        present = true;
        sha = await sha256Bytes(b);
        size = b.length;
      }
    }
    files.push({ application_id: r.application_id, kind: r.kind, source_path: r.source_path, store_key: r.store_key, present,
      sha256: sha, bytes: size, d1_sha256: r.sha256, d1_bytes: r.bytes });
  }
  return json({ site, files, next: results.length === limit ? results[results.length - 1].rid : null, store: store ? store.kind : null });
}

/** Employer + staff read routes; null when the path is not one of them (employer.js carries on). */
export async function employerApplicationsRoute(ctx, who, path, url) {
  if (path === '/employer/applications') return new Response(null, { status: 301, headers: { Location: '/employer/applications/' } });
  if (path === '/employer/applications/') {
    const job = url.searchParams.get('job');
    if (job === null) return jobsPage(ctx, who, url);
    const id = decodeId(job);
    return id && id.startsWith(`${ctx.site}:`) ? applicantsPage(ctx, who, id) : err('not_found', 404);
  }
  if (path === '/api/employer/application-files/manifest') return manifest(ctx, who, url);
  const a = APPS_PATH.exec(path);
  if (a) {
    const id = decodeId(a[1]);
    return id && id.startsWith(`${ctx.site}:`) ? applicantsPage(ctx, who, id) : err('not_found', 404);
  }
  const f = FILE_PATH.exec(path);
  if (f) {
    const id = decodeId(f[1]);
    return id && id.startsWith(`${ctx.site}:`) ? download(ctx, who, id, Number(f[2])) : err('not_found', 404);
  }
  return null;
}

// ---------------------------------------------------------------- the member's own history

/** Every application of one account: linked at import (application_accounts) or with the account's email. */
export async function applicationsForAccount(db, account) {
  const { results } = await db.prepare(`SELECT a.id, a.site, a.job_id, a.submitted_at, a.source, j.title, j.status, j.closing_at, e.name AS employer
       FROM applications a LEFT JOIN jobs j ON j.id = a.job_id LEFT JOIN employers e ON e.id = j.employer_id
      WHERE a.id IN (SELECT application_id FROM application_accounts WHERE account_id = ?1) OR a.applicant_email = ?2
      ORDER BY a.submitted_at DESC, a.id LIMIT ${MAX_APPS}`).bind(account.id, account.email_norm).all();
  return results;
}

/** GET /{site}/account/applications (hook in accounts/routes.js: `if (sub === '/applications') return candidateApplications(c);`). */
export async function candidateApplications(c) {
  const { env, site, request, url, now } = c;
  const sess = await currentSession(request, env, now);
  if (!sess) {
    if (wantsJson(request)) return err('unauthenticated', 401);
    return new Response(null, { status: 303, headers: { Location: `/${site}/account/`, 'Cache-Control': 'no-store', ...SECURITY_HEADERS } });
  }
  const today = todayUtc(now);
  const rows = (await applicationsForAccount(env.DB, sess.account)).map((r) => ({ id: r.id, site: r.site, job_id: r.job_id,
    title: r.title || null, employer: r.employer || null, date: r.submitted_at, live: isLive(r, nowIso(now)) }));
  if (wantsJson(request)) return json({ applications: rows, total: rows.length });
  const eds = edOrigins(env);
  // P0 14 Dec: a job from the OTHER edition links to that edition's own host; this host has no Worker route for it.
  const jobRoot = (s) => (s !== site && /^https:\/\//.test(String(eds[s] || '')) ? String(eds[s]).replace(/\/+$/, '') : '');
  const li = rows.map((r) => `<li>${r.live && r.site ? `<a href="${jobRoot(r.site)}/${esc(r.site)}/jobs/${esc(slugOf(r.job_id))}/">${esc(r.title || 'A job')}</a>` : `${esc(r.title || 'A job')} <span class="note">(closed)</span>`}
${r.employer ? ` &middot; ${esc(r.employer)}` : ''} &middot; applied ${esc((r.date || '').slice(0, 10))}${r.site !== site ? ` (${esc(String(r.site).toUpperCase())})` : ''}</li>`).join('');
  const root = `${accountOrigin(env, site, url)}/`;
  const ctx = shellCtx(site, { page: 'account', title: 'Your applications | GreenJobs', desc: 'Your applications', nJobs: 0, today, indexable: false, reqHost: '', root, edOrigins: eds });
  const content = `<h1>Your applications</h1><ul class="account__list">${li || '<li>No applications yet.</li>'}</ul><p><a class="btn" href="/${site}/account/">Back to your account</a></p>`;
  return new Response(shellPage(ctx, `<div class="wrap pagehead account">${content}</div>`, []), {
    status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store', ...SECURITY_HEADERS } });
}
