// B5.5 staff page /admin/companies (items G and 2): create a company and its login (accounts/admin.js createCompany),
// and set or remove any employer's logo (routes/media.js). The employer's own logo section on /employer/ uses the same
// script with data-mode="employer" (its own companies only; the API checks scope again). No inline script or style.

import { CONSOLE_CSP, SECURITY_HEADERS } from '../util.js';
import { escapeHtml } from '../validate.js';
import { LOGO_MAX_BYTES } from './media.js';

const HEADERS = { ...SECURITY_HEADERS, 'Content-Security-Policy': CONSOLE_CSP, 'Cache-Control': 'no-store' };

/** The logo block: staff pick any employer (typeahead); an employer picks among its own (options). */
export function logoSection(mode, own = []) {
  const picker = mode === 'staff'
    ? '<label>Company <input id="logo-q" type="search" maxlength="100" placeholder="Start typing a company name"></label><ul id="logo-list" class="picks"></ul>'
    : `<label>Company <select id="logo-emp">${own.map((e) => `<option value="${escapeHtml(e.employer_id)}">${escapeHtml(e.name)}</option>`).join('')}</select></label>`;
  return `<section id="logo-section" data-mode="${mode}"><h2>Company logo</h2>${picker}<input type="hidden" id="logo-id">
<p id="logo-current">No company chosen.</p><img id="logo-img" alt="Current logo" hidden width="200" height="80">
<label>New logo (PNG, JPG or WebP, up to ${LOGO_MAX_BYTES / 1024} KB; SVG is not accepted) <input id="logo-file" type="file" accept="image/png,image/jpeg,image/webp"></label>
<button type="button" id="logo-upload">Upload logo</button> <button type="button" id="logo-remove">Remove logo</button>
<p id="logo-msg" role="status"></p></section>`;
}

export function companiesHtml(site, email) {
  const html = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GreenJobs companies (${escapeHtml(site)})</title><link rel="stylesheet" href="/admin/console.css"></head>
<body data-site="${escapeHtml(site)}"><header><h1>Companies</h1><p>Site <strong>${escapeHtml(site)}</strong> &middot; signed in as ${escapeHtml(email)} &middot; <a href="/admin/">Posting console</a> &middot; <a href="/admin/report">Client report</a></p></header>
<main><section><h2>Create a company and its login</h2>
<p>Creates the company on this board (and, with an email, its login), so you can then post for it in the posting console. Paid self-serve posting is not available yet.</p>
<form id="company-form" autocomplete="off">
<label>Company name <input name="name" required minlength="2" maxlength="200"></label>
<label>Website (https, optional) <input name="website" type="url" maxlength="2000" pattern="https://.+"></label>
<label>Login email (optional) <input name="email" type="email" maxlength="254"></label>
<label class="inline"><input name="send_link" type="checkbox"> Email the login the normal sign-in link</label>
<p><button type="submit">Create company</button></p></form>
<div id="near" hidden><p>Similar companies already exist on this board. Use one of them in the posting console, or create the new company anyway:</p><ul id="near-list"></ul>
<button type="button" id="near-confirm">Create the new company anyway</button></div>
<p id="company-msg" role="status"></p></section>
${logoSection('staff')}
</main><script src="/admin/companies.js" defer></script></body></html>`;
  return new Response(html, { status: 200, headers: { ...HEADERS, 'Content-Type': 'text/html; charset=utf-8' } });
}

export const COMPANIES_JS = `'use strict';
(function () {
  const $ = (s) => document.querySelector(s);
  const uuid = () => crypto.randomUUID();
  const form = $('#company-form');
  async function createCompany(confirmNew) {
    const f = form.elements;
    const body = { name: f.name.value, apply: true, send_link: f.send_link.checked };
    if (f.website.value) body.website = f.website.value;
    if (f.email.value) body.email = f.email.value;
    if (confirmNew) body.confirm_new_employer = true;
    const r = await fetch('/api/admin/companies', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': uuid() }, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    const near = $('#near');
    if (r.status === 409 && j.error === 'employer_near_match') {
      const ul = $('#near-list'); ul.replaceChildren();
      for (const m of j.matches || []) { const li = document.createElement('li'); li.textContent = m.name; ul.appendChild(li); }
      near.hidden = false; $('#company-msg').textContent = 'Not created yet: similar names exist.';
      return;
    }
    near.hidden = true;
    $('#company-msg').textContent = r.ok ? (j.status === 'exists' ? 'Already on this board: ' : 'Created: ') + j.name + (j.account_id ? ' (login ' + (j.login_created ? 'created' : 'already there') + ')' : '') + (j.mail ? ', link: ' + j.mail : '') + '. Post for it in the posting console.'
      : 'Not created: ' + (j.error || r.status) + (j.fields ? ' (' + j.fields.join(', ') + ')' : '');
  }
  if (form) {
    form.addEventListener('submit', (ev) => { ev.preventDefault(); createCompany(false); });
    $('#near-confirm').addEventListener('click', () => createCompany(true));
  }
  const sec = $('#logo-section');
  if (!sec) return;
  const staff = sec.getAttribute('data-mode') === 'staff';
  const idEl = $('#logo-id'); const msg = $('#logo-msg'); const img = $('#logo-img'); const cur = $('#logo-current');
  const base = staff ? (id) => '/api/admin/employers/' + encodeURIComponent(id) + '/logo' : (id) => '/api/employer/logo?employer=' + encodeURIComponent(id);
  const removePath = staff ? (id) => '/api/admin/employers/' + encodeURIComponent(id) + '/logo/remove' : (id) => '/api/employer/logo/remove?employer=' + encodeURIComponent(id);
  function show(name, url) {
    cur.textContent = url ? name + ': current logo' : name + ': no uploaded logo (the board shows its earlier logo or initial)';
    img.hidden = !url; if (url) img.src = url;
  }
  async function current(id) {
    const r = await fetch(staff ? '/api/admin/employers?q=' : '/api/employer/logo?employer=' + encodeURIComponent(id), { credentials: 'same-origin' });
    return r.json().catch(() => ({}));
  }
  if (staff) {
    const q = $('#logo-q'); const list = $('#logo-list'); let t = null;
    q.addEventListener('input', () => {
      clearTimeout(t);
      t = setTimeout(async () => {
        const r = await fetch('/api/admin/employers?q=' + encodeURIComponent(q.value.trim().slice(0, 100)), { credentials: 'same-origin' });
        const j = await r.json().catch(() => ({}));
        list.replaceChildren();
        for (const e of j.employers || []) {
          const li = document.createElement('li'); const b = document.createElement('button'); b.type = 'button'; b.textContent = e.name + ' (' + e.live_jobs + ' live)';
          b.addEventListener('click', () => { idEl.value = e.id; q.value = e.name; list.replaceChildren(); show(e.name, e.logo_url); });
          li.appendChild(b); list.appendChild(li);
        }
      }, 250);
    });
  } else {
    const sel = $('#logo-emp');
    const pick = async () => { idEl.value = sel.value; const j = await current(sel.value); show(sel.options[sel.selectedIndex] ? sel.options[sel.selectedIndex].text : '', j.url || ''); };
    sel.addEventListener('change', pick); if (sel.value) pick();
  }
  $('#logo-upload').addEventListener('click', async () => {
    const file = $('#logo-file').files[0];
    if (!idEl.value) { msg.textContent = 'Choose the company first.'; return; }
    if (!file) { msg.textContent = 'Choose a logo file first.'; return; }
    const r = await fetch(base(idEl.value), { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/octet-stream', 'Idempotency-Key': uuid() }, body: file });
    const j = await r.json().catch(() => ({}));
    if (r.ok) { msg.textContent = 'Logo saved. It shows on the boards within 5 minutes.'; img.src = j.url; img.hidden = false; cur.textContent = 'Current logo'; }
    else msg.textContent = 'Not saved: ' + (j.error === 'invalid_file_type' ? 'use a PNG, JPG or WebP image' : j.error === 'file_too_large' ? 'the file is too large' : (j.error || r.status));
  });
  $('#logo-remove').addEventListener('click', async () => {
    if (!idEl.value) { msg.textContent = 'Choose the company first.'; return; }
    const r = await fetch(removePath(idEl.value), { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': uuid() }, body: '{}' });
    msg.textContent = r.ok ? 'Logo removed.' : 'Not removed: ' + r.status; if (r.ok) { img.hidden = true; cur.textContent = 'No uploaded logo'; }
  });
})();
`;

export function companiesJs() {
  return new Response(COMPANIES_JS, { status: 200, headers: { ...HEADERS, 'Content-Type': 'text/javascript; charset=utf-8' } });
}
