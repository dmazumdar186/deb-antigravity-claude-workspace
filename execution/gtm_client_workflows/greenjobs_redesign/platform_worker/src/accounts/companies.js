// Staff "Companies" page (operator 10 Dec 2026): a site-scoped, paginated company list with name search, Edit company,
// Disable company and Enable. Staff only (index.js refuses service tokens); every write goes through the admin router's
// Origin / JSON / Idempotency-Key checks and writes an audit_log row (field names and counts only, never an address).
//   GET  /admin/companies, /admin/companies.js         the page
//   GET  /api/admin/companies?q=&offset=               50 a page, ordered by name; q = 1..100 chars, case-insensitive
//   PUT  /api/admin/companies/{id}                     edit name, website, contact name, contact email, phone: the SAME
//                                                      checks as Create company (register.js checkCompanyFields) and the
//                                                      SAME duplicate rule (findCompanyDuplicate: 409 company_exists)
//   POST /api/admin/companies/{id}/disable             stops posting (staff console + the company's own sign-in) and
//                                                      closes its live jobs, recording exactly which (migration 0020)
//   POST /api/admin/companies/{id}/enable {reopen}     posting again; reopen: true reopens ONLY the jobs that disable
//                                                      closed, untouched since and not past their closing date
// Nothing here deletes a row: a company is switched off and on, never removed.

import { nameNorm, readJson, SQL_AUDIT, titleQuery } from '../routes/admin.js';
import { err, json, nowIso, SECURITY_HEADERS, CONSOLE_CSP } from '../util.js';
import { normEmail } from '../validate.js';
import { isLive } from '../live.js';
import { checkCompanyFields, CREATE_FIELDS, dedupeDomain, findCompanyDuplicate } from './register.js';

export const COMPANIES_API = '/api/admin/companies';
export const COMPANY_PATH = /^\/api\/admin\/companies\/((?:ie|uk):(?:gj|strat):[A-Za-z0-9_.-]{1,40})(?:\/(disable|enable))?$/;
const EDIT_FIELDS = ['company_name', 'website', 'contact_name', 'contact_email', 'phone'];
const PAGE = 50;
const HEADERS = { ...SECURITY_HEADERS, 'Content-Security-Policy': CONSOLE_CSP, 'Cache-Control': 'no-store' };

const companyRow = (db, site, id) => db.prepare(
  `SELECT e.id, e.name, e.website, e.contact_name, e.contact_email, e.phone, e.source, e.updated_at, COALESCE(s.disabled, 0) AS disabled, s.disabled_at
     FROM employers e LEFT JOIN employer_status s ON s.employer_id = e.id WHERE e.id = ?1 AND e.site = ?2`,
).bind(id, site).first();

const view = (r) => ({ id: r.id, name: r.name, website: r.website || null, contact_name: r.contact_name || null, contact_email: r.contact_email || null,
  phone: r.phone || null, source: r.source, updated_at: r.updated_at, disabled: r.disabled === 1, live_jobs: r.live_jobs ?? null, closed_by_disable: r.closed_by_disable ?? 0 });

export async function listCompanies(ctx) {
  const { env, site, request } = ctx;
  const params = new URL(request.url).searchParams;
  const q = titleQuery(params);
  if (q === false) return err('invalid_q', 400);
  const rawOff = params.get('offset') || '0';
  if (!/^\d{1,6}$/.test(rawOff)) return err('invalid_offset', 400);
  const offset = Number(rawOff);
  const where = q === null ? 'e.site = ?1' : 'e.site = ?1 AND instr(lower(e.name), ?2) > 0';
  const binds = q === null ? [site] : [site, q];
  const n = binds.length;
  const [{ results }, count] = await Promise.all([
    env.DB.prepare(`SELECT e.id, e.name, e.website, e.contact_name, e.contact_email, e.phone, e.source, e.updated_at, COALESCE(s.disabled, 0) AS disabled,
        (SELECT COUNT(*) FROM jobs j WHERE j.employer_id = e.id AND j.status = 'live') AS live_jobs,
        (SELECT COUNT(*) FROM employer_disable_jobs d WHERE d.employer_id = e.id AND d.disabled_at = s.disabled_at AND d.outcome IS NULL AND s.disabled = 1) AS closed_by_disable
       FROM employers e LEFT JOIN employer_status s ON s.employer_id = e.id
      WHERE ${where} ORDER BY lower(e.name), e.id LIMIT ?${n + 1} OFFSET ?${n + 2}`).bind(...binds, PAGE + 1, offset).all(),
    env.DB.prepare(`SELECT COUNT(*) AS n FROM employers e WHERE ${where}`).bind(...binds).first(),
  ]);
  const more = results.length > PAGE;
  return json({ companies: results.slice(0, PAGE).map(view), offset, limit: PAGE, next_offset: more ? offset + PAGE : null, total: count ? count.n : 0 });
}

const replayed = async (db, idemKey, action, id) =>
  db.prepare('SELECT detail_json FROM audit_log WHERE request_id = ?1 AND action = ?2 AND entity_id = ?3 LIMIT 1').bind(idemKey, action, id).first();

export async function editCompany(ctx, id) {
  const { env, site, now, actor, idemKey } = ctx;
  const db = env.DB;
  const rb = await readJson(ctx.request);
  if (!rb.ok) return rb.res;
  const { bad, raw, company, web, contact } = checkCompanyFields(rb.body, EDIT_FIELDS);
  bad.sort((x, y) => CREATE_FIELDS.indexOf(x) - CREATE_FIELDS.indexOf(y));
  if (bad.length) return json({ error: 'invalid_input', fields: [...new Set(bad)] }, 400);
  const cur = await companyRow(db, site, id);
  if (!cur) return err('not_found', 404);
  if (await replayed(db, idemKey, 'employer.edit', id)) return json({ status: 'saved', replayed: true, company: view(cur) });
  const norm = nameNorm(company.value) || company.value.toLowerCase();
  const domain = dedupeDomain(web.value);
  const dup = await findCompanyDuplicate(db, site, norm, domain, id);
  if (dup) return json({ error: 'company_exists', ...dup, employer_id: dup.employer.id }, 409);
  const next = { name: company.value, website: web.value, contact_name: contact.full, contact_email: normEmail(raw.contact_email), phone: raw.phone };
  const changed = Object.keys(next).filter((k) => (cur[k] ?? null) !== next[k]);
  if (!changed.length) return json({ status: 'saved', replayed: false, changed: [], company: view(cur) });
  // H5: the form sends back the updated_at it loaded; another save since then refuses this one. No value sent: no check.
  const seen = rb.body.updated_at === undefined || rb.body.updated_at === null || rb.body.updated_at === '' ? null : String(rb.body.updated_at);
  if (seen !== null && seen !== cur.updated_at) return err('stale_version', 409);
  // whole seconds: a second save within one second still gets a new value
  const t = nowIso(new Date(Math.max(now.getTime(), (Date.parse(cur.updated_at) || 0) + 1000)));
  const unchanged = (n) => `(?${n} IS NULL OR (SELECT updated_at FROM employers WHERE id = ?${n + 1}) = ?${n})`; // the update runs last
  // claim the new name / host (a plain INSERT unless this company already holds it: another holder aborts the batch).
  // The old claims stay (no delete): a later company with this company's old name is still shown this company.
  const claim = (kind, key) => db.prepare(`INSERT INTO employer_dedupe_keys (site, kind, key, employer_id, created_at)
    SELECT ?1, ?2, ?3, ?4, ?5 WHERE NOT EXISTS (SELECT 1 FROM employer_dedupe_keys WHERE site = ?1 AND kind = ?2 AND key = ?3 AND employer_id = ?4)
      AND ${unchanged(6)}`).bind(site, kind, key, id, t, seen, id);
  const stmts = [claim('name', norm)];
  if (domain) stmts.push(claim('domain', domain));
  stmts.push(
    db.prepare(SQL_AUDIT.replace('VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)', `SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7 WHERE ${unchanged(8)}`))
      .bind(nowIso(now), actor, 'employer.edit', 'employer', id, idemKey, JSON.stringify({ fields: changed }), seen, id),
    db.prepare(`UPDATE employers SET name = ?3, name_norm = ?4, website = ?5, contact_name = ?6, contact_email = ?7, phone = ?8, updated_at = ?9
      WHERE id = ?1 AND site = ?2 AND ${unchanged(10)}`).bind(id, site, next.name, norm, next.website, next.contact_name, next.contact_email, next.phone, t, seen, id),
  );
  try {
    const res = await db.batch(stmts);
    if (seen !== null && !res[res.length - 1].meta?.changes) return err('stale_version', 409);
  } catch (e) {
    const won = await findCompanyDuplicate(db, site, norm, domain, id);
    if (won) return json({ error: 'company_exists', ...won, employer_id: won.employer.id }, 409);
    console.error('companies: edit failed', String(e && e.message || e).slice(0, 200));
    return err('write_failed', 503);
  }
  return json({ status: 'saved', replayed: false, changed, company: view(await companyRow(db, site, id)) });
}

export async function disableCompany(ctx, id) {
  const { env, site, now, actor, idemKey } = ctx;
  const db = env.DB;
  const rb = await readJson(ctx.request);
  if (!rb.ok) return rb.res;
  const cur = await companyRow(db, site, id);
  if (!cur) return err('not_found', 404);
  const prior = await replayed(db, idemKey, 'employer.disable', id);
  if (prior || cur.disabled === 1) {
    let d = {};
    try { d = prior ? JSON.parse(prior.detail_json) : {}; } catch { d = {}; }
    return json({ status: 'disabled', replayed: !!prior, already_disabled: !prior, jobs_closed: prior ? d.jobs_closed ?? 0 : 0 });
  }
  const t = nowIso(now);
  await db.batch([
    db.prepare(`INSERT INTO employer_status (employer_id, site, disabled, disabled_at, updated_by, updated_at) VALUES (?1, ?2, 1, ?3, ?4, ?3)
      ON CONFLICT (employer_id) DO UPDATE SET disabled = 1, disabled_at = excluded.disabled_at, updated_by = excluded.updated_by, updated_at = excluded.updated_at
      WHERE employer_status.disabled = 0`).bind(id, site, t, actor),
    // record exactly which jobs this disable closes, then close them (the same UPDATE as a staff close)
    db.prepare(`INSERT OR IGNORE INTO employer_disable_jobs (employer_id, disabled_at, job_id)
      SELECT ?1, ?3, id FROM jobs WHERE employer_id = ?1 AND site = ?2 AND status = 'live'`).bind(id, site, t),
    db.prepare(`UPDATE jobs SET status = 'closed', closed_at = ?3, version = version + 1, updated_at = ?3
      WHERE employer_id = ?1 AND site = ?2 AND status = 'live'`).bind(id, site, t),
    db.prepare(`INSERT OR IGNORE INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json)
      SELECT ?2, ?3, 'job.close', 'job', job_id, ?4, '{"fields":["status","closed_at"],"reason":"company_disabled"}'
      FROM employer_disable_jobs WHERE employer_id = ?1 AND disabled_at = ?2`).bind(id, t, actor, idemKey),
    db.prepare(`INSERT OR IGNORE INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json)
      SELECT ?2, ?3, 'employer.disable', 'employer', ?1, ?4,
        json_object('jobs_closed', (SELECT COUNT(*) FROM employer_disable_jobs WHERE employer_id = ?1 AND disabled_at = ?2))`).bind(id, t, actor, idemKey),
  ]);
  const closed = await db.prepare('SELECT COUNT(*) AS n FROM employer_disable_jobs WHERE employer_id = ?1 AND disabled_at = ?2').bind(id, t).first();
  return json({ status: 'disabled', replayed: false, already_disabled: false, jobs_closed: closed ? closed.n : 0 });
}

export async function enableCompany(ctx, id) {
  const { env, site, now, actor, idemKey } = ctx;
  const db = env.DB;
  const rb = await readJson(ctx.request);
  if (!rb.ok) return rb.res;
  if (typeof rb.body.reopen !== 'boolean') return json({ error: 'invalid_input', fields: ['reopen'] }, 400);
  const reopen = rb.body.reopen;
  const cur = await companyRow(db, site, id);
  if (!cur) return err('not_found', 404);
  const prior = await replayed(db, idemKey, 'employer.enable', id);
  if (prior || cur.disabled !== 1) {
    let d = {};
    try { d = prior ? JSON.parse(prior.detail_json) : {}; } catch { d = {}; }
    return json({ status: 'enabled', replayed: !!prior, already_enabled: !prior, reopened: d.reopened ?? 0, skipped_expired: d.skipped_expired ?? 0, skipped_changed: d.skipped_changed ?? 0 });
  }
  const t = nowIso(now);
  const { results } = await db.prepare(`SELECT d.job_id, j.status, j.closed_at, j.closing_at FROM employer_disable_jobs d LEFT JOIN jobs j ON j.id = d.job_id
    WHERE d.employer_id = ?1 AND d.disabled_at = ?2 AND d.outcome IS NULL`).bind(id, cur.disabled_at).all();
  const by = { reopened: [], expired: [], changed: [], not_reopened: [] };
  for (const r of results) {
    if (!reopen) by.not_reopened.push(r.job_id);
    // closed by this disable and untouched since (same closed_at), else someone changed it: leave it alone
    else if (r.status !== 'closed' || r.closed_at !== cur.disabled_at) by.changed.push(r.job_id);
    else if (!isLive({ status: 'live', closing_at: r.closing_at }, t)) by.expired.push(r.job_id);
    else by.reopened.push(r.job_id);
  }
  const stmts = [db.prepare('UPDATE employer_status SET disabled = 0, updated_by = ?3, updated_at = ?4 WHERE employer_id = ?1 AND disabled = 1 AND disabled_at = ?2')
    .bind(id, cur.disabled_at, actor, t)];
  if (by.reopened.length) {
    const ids = JSON.stringify(by.reopened);
    stmts.push(
      db.prepare(`UPDATE jobs SET status = 'live', closed_at = NULL, version = version + 1, updated_at = ?3
        WHERE id IN (SELECT value FROM json_each(?1)) AND status = 'closed' AND closed_at = ?2`).bind(ids, cur.disabled_at, t),
      db.prepare(`INSERT OR IGNORE INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json)
        SELECT ?2, ?3, 'job.reopen', 'job', value, ?4, '{"fields":["status","closed_at"],"reason":"company_enabled"}' FROM json_each(?1)`).bind(ids, t, actor, idemKey),
    );
  }
  for (const [outcome, list] of Object.entries(by)) {
    if (!list.length) continue;
    stmts.push(db.prepare(`UPDATE employer_disable_jobs SET outcome = ?4, decided_at = ?5
      WHERE employer_id = ?1 AND disabled_at = ?2 AND job_id IN (SELECT value FROM json_each(?3)) AND outcome IS NULL`)
      .bind(id, cur.disabled_at, JSON.stringify(list), outcome, t));
  }
  const counts = { reopen, reopened: by.reopened.length, skipped_expired: by.expired.length, skipped_changed: by.changed.length, not_reopened: by.not_reopened.length };
  stmts.push(db.prepare(SQL_AUDIT).bind(t, actor, 'employer.enable', 'employer', id, idemKey, JSON.stringify(counts)));
  await db.batch(stmts);
  return json({ status: 'enabled', replayed: false, already_enabled: false, ...counts });
}

export function companiesConsoleHtml(site, email) {
  const e = (s) => String(s).replace(/[&<>"']/g, (ch) => `&#${ch.charCodeAt(0)};`);
  return new Response(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GreenJobs companies (${e(site)})</title><link rel="stylesheet" href="/admin/console.css"></head>
<body data-site="${e(site)}"><header><h1>Companies</h1><p>Site <strong>${e(site)}</strong> &middot; signed in as ${e(email)} &middot; <a href="/admin/">Posting console</a> &middot; <a href="/admin/accounts">Accounts</a></p></header>
<main><section><h2>Find a company</h2><form id="find"><label>Name contains <input name="q" maxlength="100"></label><button type="submit">Search</button></form>
<table><thead><tr><th>Company</th><th>Website</th><th>Contact</th><th>Live jobs</th><th>Status</th><th>Actions</th></tr></thead><tbody id="rows"></tbody></table>
<p><button type="button" id="prev">Previous</button> <span id="page" role="status"></span> <button type="button" id="next">Next</button></p></section>
<section id="edit-section" hidden><h2>Edit company</h2><p>The same rules as Create company: every field is required, no field may contain &lt; or &gt; or HTML codes, and the name and website must not belong to another company on this board.</p>
<form id="edit"><input type="hidden" name="employer_id"><input type="hidden" name="updated_at">
<label>Company name <input name="company_name" required minlength="2" maxlength="200"></label>
<label>Website <input name="website" required maxlength="200"></label>
<label>Contact name <input name="contact_name" required maxlength="120"></label>
<label>Contact email <input name="contact_email" type="email" required maxlength="254"></label>
<label>Phone <input name="phone" type="tel" required minlength="7" maxlength="20"></label>
<button type="submit">Save changes</button> <button type="button" id="edit-cancel">Cancel</button></form></section>
<section id="enable-section" hidden><h2>Enable company</h2><p>The company can post jobs again. Jobs that were closed for any other reason (by staff, filled, or past their closing date) stay closed; reopen those one by one if needed.</p>
<form id="enable"><input type="hidden" name="employer_id"><label><input type="checkbox" name="reopen" checked> <span id="reopen-label"></span></label>
<p>Only jobs whose closing date has not passed are reopened.</p><button type="submit">Enable</button> <button type="button" id="enable-cancel">Cancel</button></form></section>
<p id="result" role="status"></p>
<dialog id="ask" aria-labelledby="ask-title"><h2 id="ask-title"></h2><p id="ask-text"></p><p><button type="button" id="ask-ok"></button> <button type="button" id="ask-cancel">Cancel</button></p></dialog></main>
<script src="/admin/companies.js" defer></script></body></html>`, { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8', ...HEADERS } });
}

const JS = `(() => {
  const $ = (s) => document.querySelector(s);
  const ERR = { company_exists: 'another company on this board already has this name or website', invalid_input: 'please check these fields (every field is needed, without < > or HTML codes):', internal: 'the site could not complete this just now; nothing was changed. Wait a minute and try again', rate_limited: 'too many requests; wait a minute and try again', network: 'the request did not reach the site; check your connection and try again',
    stale_version: 'someone else changed this company after you opened it. Note your changes, reload the page and enter them again',
    not_found: 'company not found on this board', forbidden: 'staff only' };
  let q = '';
  let offset = 0;
  let rows = [];
  const LABEL = { company_name: 'Company name', website: 'Website', contact_name: 'Contact name', contact_email: 'Contact email', phone: 'Phone', reopen: 'Reopen jobs' };
  const say = (t) => { $('#result').textContent = t; };
  const DOWN = { r: { ok: false, status: 0 }, j: { error: 'network' } };
  const send = async (method, path, body) => {
    try {
      const r = await fetch(path, { method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() }, body: JSON.stringify(body) });
      return { r, j: await r.json().catch(() => ({})) };
    } catch (e) { return DOWN; }
  };
  const show = (sec, form) => { $(sec).hidden = false; $(sec).scrollIntoView({ block: 'start' }); const el = $(form).querySelector('input:not([type=hidden]),button'); if (el) el.focus({ preventScroll: true }); };
  const fail = (r, j) => 'Not done: ' + (ERR[j.error] || String(j.error || r.status).replace(/_/g, ' ')) + (j.fields ? ' ' + j.fields.map((k) => LABEL[k] || k).join(', ') : '') + (j.employer ? ': ' + (j.employer.name || '') + ' (' + j.employer.id + ')' : '');
  const ask = (title, text, okLabel) => new Promise((done) => {
    const d = $('#ask');
    $('#ask-title').textContent = title; $('#ask-text').textContent = text; $('#ask-ok').textContent = okLabel;
    const end = (v) => { $('#ask-ok').onclick = null; $('#ask-cancel').onclick = null; d.oncancel = null; d.close(); done(v); };
    $('#ask-ok').onclick = () => end(true); $('#ask-cancel').onclick = () => end(false); d.oncancel = (ev) => { ev.preventDefault(); end(false); };
    d.showModal(); $('#ask-cancel').focus();
  });
  const btn = (label, fn) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = label; b.addEventListener('click', fn); return b; };
  const cell = (tr, text) => { const td = document.createElement('td'); td.textContent = text == null ? '' : String(text); tr.appendChild(td); return td; };
  async function load() {
    let r = DOWN.r; let j = DOWN.j;
    try {
      r = await fetch('/api/admin/companies?offset=' + offset + (q ? '&q=' + encodeURIComponent(q) : ''), { credentials: 'same-origin' });
      j = await r.json().catch(() => ({}));
    } catch (e) { /* shown below */ }
    const body = $('#rows');
    body.replaceChildren();
    rows = j.companies || [];
    if (!r.ok) {
      $('#page').textContent = ''; $('#prev').disabled = true; $('#next').disabled = true;
      say('The company list did not load: ' + (ERR[j.error] || String(j.error || r.status).replace(/_/g, ' ')) + '.');
      return;
    }
    for (const c of rows) {
      const tr = document.createElement('tr');
      cell(tr, c.name); cell(tr, c.website); cell(tr, [c.contact_name, c.contact_email, c.phone].filter(Boolean).join(', '));
      cell(tr, c.live_jobs); cell(tr, c.disabled ? 'Disabled' : 'Active');
      const td = cell(tr, '');
      td.append(btn('Edit', () => edit(c)), ' ', c.disabled ? btn('Enable', () => enable(c)) : btn('Disable company', () => disable(c)));
      body.appendChild(tr);
    }
    $('#page').textContent = j.total ? (offset + 1) + '-' + (offset + rows.length) + ' of ' + j.total : 'No companies found';
    $('#prev').disabled = offset === 0;
    $('#next').disabled = j.next_offset == null;
  }
  function edit(c) {
    const f = $('#edit');
    f.employer_id.value = c.id; f.updated_at.value = c.updated_at || ''; f.company_name.value = c.name || ''; f.website.value = c.website || ''; f.contact_name.value = c.contact_name || '';
    f.contact_email.value = c.contact_email || ''; f.phone.value = c.phone || '';
    $('#enable-section').hidden = true; show('#edit-section', '#edit');
  }
  async function disable(c) {
    const jobs = c.live_jobs === 1 ? 'Its 1 live job will be closed.' : c.live_jobs ? 'Its ' + c.live_jobs + ' live jobs will be closed.' : 'It has no live jobs to close.';
    if (!(await ask('Disable ' + c.name + '?', 'The company will no longer be able to post jobs. ' + jobs + ' Nothing is deleted, and you can enable it again at any time.', 'Disable company'))) return;
    const { r, j } = await send('POST', '/api/admin/companies/' + c.id + '/disable', {});
    const done = r.ok ? c.name + (j.already_disabled ? ' was already disabled.' : ' is now disabled' + (j.jobs_closed ? ' and ' + j.jobs_closed + (j.jobs_closed === 1 ? ' live job was closed.' : ' live jobs were closed.') : '.')) + ' It stays in this list, marked Disabled. Use Enable to let it post again.' : fail(r, j);
    await load();
    say(done);
  }
  function enable(c) {
    const f = $('#enable');
    f.employer_id.value = c.id; f.reopen.checked = true;
    $('#reopen-label').textContent = 'Also reopen the ' + c.closed_by_disable + ' job(s) closed when this company was disabled';
    $('#edit-section').hidden = true; show('#enable-section', '#enable');
  }
  $('#find').addEventListener('submit', (ev) => { ev.preventDefault(); q = new FormData(ev.target).get('q').trim(); offset = 0; load(); });
  $('#prev').addEventListener('click', () => { offset = Math.max(0, offset - 50); load(); });
  $('#next').addEventListener('click', () => { offset += 50; load(); });
  $('#edit-cancel').addEventListener('click', () => { $('#edit-section').hidden = true; });
  $('#enable-cancel').addEventListener('click', () => { $('#enable-section').hidden = true; });
  $('#edit').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target);
    const body = { company_name: f.get('company_name'), website: f.get('website'), contact_name: f.get('contact_name'), contact_email: f.get('contact_email'), phone: f.get('phone'), updated_at: f.get('updated_at') };
    const { r, j } = await send('PUT', '/api/admin/companies/' + f.get("employer_id"), body);
    say(r.ok ? (j.changed && j.changed.length ? 'Saved. Changed for ' + body.company_name + ': ' + j.changed.map((k) => (LABEL[k] || LABEL['company_' + k] || String(k).replace(/_/g, ' ')).toLowerCase()).join(', ') + '.' : 'Nothing was changed for ' + body.company_name + '.') : fail(r, j));
    if (r.ok) { $('#edit-section').hidden = true; load(); }
  });
  $('#enable').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const f = ev.target;
    const { r, j } = await send('POST', '/api/admin/companies/' + f.employer_id.value + '/enable', { reopen: f.reopen.checked });
    say(r.ok ? (j.already_enabled ? 'The company was already enabled. Nothing was changed.' : 'The company is enabled and can post jobs again. ' + (j.reopened === 1 ? '1 job was reopened' : j.reopened ? j.reopened + ' jobs were reopened' : 'No jobs were reopened')
      + (j.skipped_expired ? '; ' + j.skipped_expired + ' left closed because their closing date has passed' : '')
      + (j.skipped_changed ? '; ' + j.skipped_changed + ' left closed because they were changed after the disable' : '') + '. Jobs closed for any other reason stay closed.') : fail(r, j));
    $('#enable-section').hidden = true;
    load();
  });
  load();
})();`;

export function companiesConsoleJs() {
  return new Response(JS, { status: 200, headers: { 'Content-Type': 'text/javascript; charset=utf-8', ...HEADERS } });
}
