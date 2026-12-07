'use strict';
// Prodcraft Tickets front end. Every piece of user text is rendered with textContent (no innerHTML).

const $app = document.getElementById('app');
let ME = null;
let TENANTS = [];

// ---------- tiny DOM helper ----------
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const k of kids.flat()) if (k != null && k !== false) el.append(k instanceof Node ? k : String(k));
  return el;
}
const show = (...nodes) => { $app.replaceChildren(...nodes); window.scrollTo(0, 0); };
const errBox = (msg) => h('div', { class: 'err', role: 'alert' }, msg);

async function api(path, opts = {}) {
  const init = { method: opts.method || 'GET', headers: { 'x-pt': '1' }, credentials: 'same-origin' };
  if (opts.body) { init.method = opts.method || 'POST'; init.headers['content-type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
  const r = await fetch(path, init);
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== '/api/login' && path !== '/api/me') { ME = null; route(); throw new Error(data.error || 'Please sign in.'); }
  if (!r.ok) throw new Error(data.error || `Error ${r.status}`);
  return data;
}

function go(path) { history.pushState({}, '', path); route(); }
window.addEventListener('popstate', route);
document.addEventListener('click', (e) => {
  const a = e.target.closest('a[data-nav]');
  if (a && !e.metaKey && !e.ctrlKey) { e.preventDefault(); closeMenu(); go(a.getAttribute('href')); }
});

// ---------- labels (plain words; the codes S1/P0 stay internal) ----------
const isProblem = (t) => t === 'bug' || t === 'defect';
const TYPE = (t) => (isProblem(t) ? 'Problem' : 'Suggestion');
const STATUS = { new: 'New', in_progress: 'In progress', need_info: 'Needs your input',
  resolved: 'Fixed – please check', closed: 'Closed', wont_fix: 'Not doing' };
const NEXT = { new: 'Prodcraft has been alerted and will pick it up.',
  in_progress: 'Prodcraft is working on it.',
  need_info: 'Prodcraft needs more information. Please add a comment below.',
  resolved: 'Prodcraft says this is fixed. Please check, then press "Yes, it\'s fixed" or "Still broken".',
  closed: 'Done.', wont_fix: 'Prodcraft will not do this. The reason is in the comments.' };
const SEV = { S1: 'Critical – stops work (e.g. admins can\'t log in, site down)', S2: 'High – something important is broken',
  S3: 'Medium – annoying, but work continues', S4: 'Low – looks wrong, works fine' };
const SEV_SHORT = { S1: 'Critical', S2: 'High', S3: 'Medium', S4: 'Low' };
const PRI = { P0: 'Urgent – drop everything', P1: 'Today', P2: 'This week', P3: 'When possible' };
const PRI_SHORT = { P0: 'Urgent', P1: 'Today', P2: 'This week', P3: 'When possible' };
// Most urgent choice allowed for each seriousness (matches the server rule).
const MAX_PRI = { S1: 0, S2: 1, S3: 2, S4: 3 };
const GATE = { fix_deployed: 'Fixed', tested: 'Tested by Prodcraft', client_verified: 'Confirmed by you' };
const fmt = (s) => (s ? new Date(s.replace(' ', 'T') + 'Z').toLocaleString() : '');
const pill = (cls, text) => h('span', { class: `pill ${cls}` }, text);

// ---------- menu ----------
const $menu = document.getElementById('menu');
const $menubtn = document.getElementById('menubtn');
function closeMenu() { $menu.hidden = true; $menubtn.setAttribute('aria-expanded', 'false'); }
$menubtn.addEventListener('click', (e) => { e.stopPropagation(); $menu.hidden = !$menu.hidden; $menubtn.setAttribute('aria-expanded', String(!$menu.hidden)); });
document.addEventListener('click', (e) => { if (!$menu.hidden && !$menu.contains(e.target)) closeMenu(); });

function renderChrome() {
  document.getElementById('client').textContent = ME ? (ME.role === 'staff' ? 'Prodcraft team view' : ME.tenant) : '';
  document.getElementById('menuwrap').hidden = !ME;
  if (!ME) return;
  const link = (href, text) => h('a', { href, 'data-nav': '' }, text);
  $menu.replaceChildren(
    link('/new', '+ Report a problem'),
    link('/new?type=suggestion', '💡 Make a suggestion'),
    link('/', 'All tickets'),
    link('/dashboard', 'Dashboard'),
    link('/report', 'Weekly report'),
    h('a', { href: '/api/export.csv', download: '' }, 'Download tickets'),
    ME.role === 'staff' ? link('/admin', 'Clients & logins') : null,
    h('hr'),
    link('/password', 'Change password'),
    h('button', { onclick: logout }, 'Sign out'),
  );
}

async function logout() {
  closeMenu();
  await api('/api/logout', { body: {} }).catch(() => {});
  const slug = ME && ME.tenant_slug; ME = null;
  go(slug ? `/c/${slug}` : '/');
}

// ---------- router ----------
async function route() {
  PASTE_TO = null;
  const path = location.pathname;
  if (!ME) {
    try { ME = await api('/api/me'); } catch { ME = null; }
  }
  renderChrome();
  if (!ME) {
    const m = path.match(/^\/c\/([a-z0-9-]+)\/?$/);
    // A client whose session expired on another page goes back to their own link.
    const saved = localStorage.getItem('pt_slug');
    if (!m && saved && /^[a-z0-9-]+$/.test(saved)) { history.replaceState({}, '', `/c/${saved}`); return viewLogin(saved); }
    return viewLogin(m ? m[1] : '');
  }
  if (ME.must_change_pw) return viewPassword(true);
  try {
    let m;
    if (path === '/new') return await viewNew(new URLSearchParams(location.search).get('type'));
    if ((m = path.match(/^\/t\/(\d+)$/))) return await viewTicket(m[1]);
    if (path === '/report') return await viewReport();
    if (path === '/dashboard') return await viewDashboard();
    if (path === '/password') return viewPassword(false);
    if (path === '/admin' && ME.role === 'staff') return await viewAdmin();
    return await viewList();
  } catch (e) { show(h('div', { class: 'card' }, errBox(e.message), h('p', {}, h('a', { href: '/', 'data-nav': '' }, '← Back to tickets')))); }
}

// ---------- login ----------
// Password box with an eye button to show or hide what was typed.
const SVGNS = 'http://www.w3.org/2000/svg';
function eyeIcon(open) {
  const svg = document.createElementNS(SVGNS, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('width', '20'); svg.setAttribute('height', '20'); svg.setAttribute('aria-hidden', 'true');
  const path = (d) => { const p = document.createElementNS(SVGNS, 'path'); p.setAttribute('d', d); p.setAttribute('fill', 'none'); p.setAttribute('stroke', 'currentColor'); p.setAttribute('stroke-width', '2'); p.setAttribute('stroke-linecap', 'round'); svg.append(p); };
  path('M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z');
  if (open) { const c = document.createElementNS(SVGNS, 'circle'); c.setAttribute('cx', '12'); c.setAttribute('cy', '12'); c.setAttribute('r', '3'); c.setAttribute('fill', 'none'); c.setAttribute('stroke', 'currentColor'); c.setAttribute('stroke-width', '2'); svg.append(c); }
  else path('M3 3l18 18');
  return svg;
}
function pwField(autocomplete) {
  const input = h('input', { type: 'password', autocomplete, required: true });
  const btn = h('button', { type: 'button', class: 'eye', 'aria-label': 'Show password', title: 'Show password' });
  const set = (visible) => {
    input.type = visible ? 'text' : 'password';
    btn.replaceChildren(eyeIcon(!visible));
    btn.setAttribute('aria-label', visible ? 'Hide password' : 'Show password'); btn.title = btn.getAttribute('aria-label');
  };
  btn.addEventListener('click', () => { set(input.type === 'password'); input.focus(); });
  set(false);
  return { input, el: h('div', { class: 'pwwrap' }, input, btn) };
}

function viewLogin(slug) {
  const email = h('input', { type: 'email', autocomplete: 'username', required: true });
  const pw = pwField('current-password');
  const msg = h('div');
  const btn = h('button', { class: 'primary', type: 'submit' }, 'Sign in');
  const form = h('form', { class: 'card narrow', onsubmit: async (e) => {
    e.preventDefault(); btn.disabled = true; msg.replaceChildren();
    try {
      await api('/api/login', { body: { email: email.value, password: pw.input.value, slug } });
      if (slug) localStorage.setItem('pt_slug', slug); else localStorage.removeItem('pt_slug');
      ME = null; history.replaceState({}, '', '/'); await route();
    } catch (err) { msg.replaceChildren(errBox(err.message)); btn.disabled = false; }
  } },
  h('h1', {}, 'Sign in'),
  h('p', { class: 'muted' }, slug ? 'Use the login Prodcraft gave you.' : 'Clients: please use the link Prodcraft sent you. This page is for the Prodcraft team.'),
  h('label', {}, 'Email', email), h('label', {}, 'Password', pw.el),
  h('div', { class: 'actions' }, btn, h('button', { type: 'button', class: 'linkbtn', onclick: () => viewForgot(slug, email.value) }, 'Forgot password?')), msg);
  show(form);
}

function viewForgot(slug, prefill) {
  const email = h('input', { type: 'email', autocomplete: 'username', value: prefill || '' });
  const msg = h('div');
  const btn = h('button', { class: 'primary', type: 'submit' }, 'Send reset request');
  show(h('form', { class: 'card narrow', onsubmit: async (e) => {
    e.preventDefault(); msg.replaceChildren();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.value.trim())) { msg.replaceChildren(errBox('Please enter the email you sign in with.')); return; }
    btn.disabled = true;
    try {
      await api('/api/forgot', { body: { email: email.value, slug } });
      msg.replaceChildren(h('div', { class: 'ok' }, 'Thanks. Prodcraft has been told and will email you a new temporary password shortly.'));
    } catch (err) { msg.replaceChildren(errBox(err.message)); btn.disabled = false; }
  } },
  h('h1', {}, 'Forgot password'),
  h('p', { class: 'muted' }, 'Enter your email. Prodcraft will be notified and will send you a new temporary password.'),
  h('label', {}, 'Email', email),
  h('div', { class: 'actions' }, btn, h('button', { type: 'button', class: 'linkbtn', onclick: () => viewLogin(slug) }, '← Back to sign in')), msg));
}

// ---------- password ----------
function viewPassword(forced) {
  const cur = pwField('current-password');
  const nxt = pwField('new-password');
  const RULES = [
    ['At least 10 characters', (v) => v.length >= 10],
    ['Different from your current password', (v) => v.length > 0 && v !== cur.input.value],
  ];
  const ruleEls = RULES.map(([t]) => h('li', {}, t));
  const check = () => RULES.forEach(([, ok], i) => { const pass = ok(nxt.input.value); ruleEls[i].className = pass ? 'rule ok' : 'rule'; ruleEls[i].dataset.mark = pass ? '✓' : '○'; });
  nxt.input.addEventListener('input', check); cur.input.addEventListener('input', check); check();
  const msg = h('div');
  show(h('form', { class: 'card narrow', onsubmit: async (e) => {
    e.preventDefault(); msg.replaceChildren();
    if (!RULES.every(([, ok]) => ok(nxt.input.value))) { msg.replaceChildren(errBox('Your new password does not meet the rules above yet.')); nxt.input.focus(); return; }
    try {
      await api('/api/password', { body: { current: cur.input.value, next: nxt.input.value } });
      ME = null; go('/');
    } catch (err) { msg.replaceChildren(errBox(err.message)); }
  } },
  h('h1', {}, forced ? 'Choose your own password' : 'Change password'),
  forced ? h('p', { class: 'muted' }, 'First sign-in: please replace the temporary password.') : null,
  h('label', {}, forced ? 'Temporary password' : 'Current password', cur.el),
  h('label', {}, 'New password', nxt.el), h('ul', { class: 'rules', 'aria-live': 'polite' }, ...ruleEls),
  h('div', { class: 'actions' }, h('button', { class: 'primary', type: 'submit' }, 'Save')), msg));
}

// ---------- list ----------
// List keys kept in the URL so any view (search, filters, sort) is a shareable link.
const LIST_KEYS = ['q', 'status', 'type', 'tenant', 'reporter', 'assignee', 'sort', 'dir'];
const listParams = () => { const q = new URLSearchParams(location.search); const o = {}; for (const k of LIST_KEYS) if (q.get(k)) o[k] = q.get(k); if (q.get('mine') === '1' && !o.reporter) o.reporter = 'me'; return o; };
const setQ = (base, k, v) => { const p = new URLSearchParams(location.search); p.delete('mine'); if (v) p.set(k, v); else p.delete(k); go(`${base}?${p}`); };
const selFor = (base, k, val, opts, label) => h('select', { 'aria-label': label, onchange: (e) => setQ(base, k, e.target.value) },
  ...opts.map(([v, t]) => h('option', { value: v, selected: v === val }, t)));

async function peopleFilters(base, P) {
  const people = await api(`/api/people?${new URLSearchParams(P.tenant ? { tenant: P.tenant } : {})}`);
  const everyone = ME.role === 'staff' ? 'Everyone' : `Everyone at ${ME.tenant}`;
  const asg = [...new Set(people.assignees)];
  return [
    selFor(base, 'reporter', P.reporter || '', [['', `Raised by: ${everyone}`], ['me', 'Raised by: Me'], ...people.users.map((u) => [String(u.id), `Raised by: ${u.name}`])], 'Raised by'),
    selFor(base, 'assignee', P.assignee || '', [['', `Assigned to: ${everyone}`], ['me', 'Assigned to: Me'], ['none', 'Assigned to: Nobody'],
      ...[...new Set([...people.users.map((u) => u.name), ...asg])].map((n) => [n, `Assigned to: ${n}`])], 'Assigned to'),
  ];
}

function exportBox(csvHref, jsonHref) {
  const fmtSel = h('select', { 'aria-label': 'Export format' }, h('option', { value: 'csv' }, 'CSV (Excel)'), h('option', { value: 'json' }, 'JSON'));
  return h('span', { class: 'exportbox' }, fmtSel, h('button', { type: 'button', class: 'ghost', onclick: () => {
    const a = h('a', { href: fmtSel.value === 'csv' ? csvHref : jsonHref, download: fmtSel.value === 'csv' ? '' : 'prodcraft-export.json' });
    document.body.append(a); a.click(); a.remove();
  } }, 'Export'));
}

async function viewList() {
  const P = listParams(); P.status ||= 'open';
  if (ME.role === 'staff' && !TENANTS.length) TENANTS = await api('/api/tenants');
  const qs = new URLSearchParams(P);
  const [rows, ppl] = await Promise.all([api(`/api/tickets?${qs}`), peopleFilters('/', P)]);
  const sel = (k, opts, label) => selFor('/', k, P[k] || '', opts, label);
  const search = h('input', { type: 'search', value: P.q || '', placeholder: 'Search ID (GRE-17, 17, B2) or title', 'aria-label': 'Search tickets', maxlength: '100' });
  const filters = h('div', { class: 'filters' },
    h('form', { class: 'searchform', role: 'search', onsubmit: (e) => { e.preventDefault(); setQ('/', 'q', search.value.trim()); } }, search, h('button', { class: 'ghost', type: 'submit' }, 'Search')),
    ...ppl,
    sel('status', [['open', 'Open'], ['done', 'Fixed & closed'], ['all', 'Everything']], 'Status'),
    sel('type', [['', 'Problems & suggestions'], ['bug', 'Problems'], ['suggestion', 'Suggestions']], 'Type'),
    ME.role === 'staff' ? sel('tenant', [['', 'All clients'], ...TENANTS.map((t) => [String(t.id), t.name])], 'Client') : null,
    exportBox(`/api/export.csv?list=1&${qs}`, `/api/tickets?${qs}`));
  const urgency = (t) => (isProblem(t.type) ? pill(`p-${t.priority}`, PRI_SHORT[t.priority]) : '–');
  // Sortable header: a real link, so the sorted view can be opened in a new tab or shared.
  const th = (key, text, cls) => {
    const on = P.sort === key; const dir = on && P.dir !== 'desc' ? 'desc' : 'asc';
    const p = new URLSearchParams(location.search); p.delete('mine'); p.set('sort', key); p.set('dir', dir);
    return h('th', { class: cls, 'aria-sort': on ? (P.dir === 'desc' ? 'descending' : 'ascending') : null },
      h('a', { href: `/?${p}`, 'data-nav': '', class: 'sort' }, text, on ? (P.dir === 'desc' ? ' ▼' : ' ▲') : ''));
  };
  const table = rows.length ? h('div', { class: 'tablewrap' }, h('table', {},
    h('thead', {}, h('tr', {}, th('id', 'ID', 'opt'), ME.role === 'staff' ? h('th', { class: 'opt' }, 'Client') : null, th('title', 'Title'),
      th('reporter', 'Raised by', 'opt'), th('assignee', 'Assigned to', 'opt'), h('th', { class: 'opt' }, 'Type'), th('priority', 'Urgency'), th('status', 'Status'),
      th('due', 'Due', 'opt'), th('updated', 'Updated', 'opt'))),
    h('tbody', {}, ...rows.map((t) => h('tr', { class: 'click', onclick: () => go(`/t/${t.id}`) },
      h('td', { class: 'opt' }, h('a', { href: `/t/${t.id}`, 'data-nav': '' }, t.key)), ME.role === 'staff' ? h('td', { class: 'opt' }, t.tenant_name) : null,
      h('td', {}, h('a', { href: `/t/${t.id}`, 'data-nav': '' }, t.title)), h('td', { class: 'opt' }, t.reporter_name), h('td', { class: 'opt' }, t.owner || '–'),
      h('td', { class: 'opt' }, TYPE(t.type)), h('td', {}, urgency(t)),
      h('td', {}, pill(`st-${t.status}`, STATUS[t.status] || t.status)), h('td', { class: 'small opt' }, t.due_date || ''), h('td', { class: 'small muted opt' }, fmt(t.updated_at)))))))
    : h('div', { class: 'card muted' }, P.q ? `No tickets match "${P.q}".` : P.status === 'open' ? 'Nothing open. 🎉' : 'Nothing here yet.');
  show(
    h('div', { class: 'actions' }, h('h1', {}, 'Tickets'),
      h('a', { class: 'primary', href: '/new', 'data-nav': '' }, '+ Report a problem'),
      h('a', { class: 'ghost', href: '/new?type=suggestion', 'data-nav': '' }, '💡 Make a suggestion'),
      h('a', { class: 'ghost', href: `/dashboard${P.tenant ? `?tenant=${encodeURIComponent(P.tenant)}` : ''}`, 'data-nav': '' }, '📊 Dashboard')),
    h('details', { class: 'card help', open: !rows.length && P.status === 'open' && !P.q }, h('summary', {}, 'How it works'),
      h('ol', {},
        h('li', {}, 'Something wrong? Press "Report a problem". An idea or feedback? Press "Make a suggestion".'),
        h('li', {}, 'Add screenshots, videos or logs (up to 25 MB each) with "Add files", or paste a screenshot.'),
        h('li', {}, 'Prodcraft is alerted at once. Follow it here: New → In progress → Fixed – please check.'),
        h('li', {}, 'When it says "Fixed – please check", try it and press "Yes, it\'s fixed" or "Still broken".'),
        h('li', {}, 'Search by ticket number or title, filter by who raised it or who it is assigned to, and click a column to sort.'))),
    filters, table);
}

// ---------- dashboard ----------
const CH = ['#1f4fd1', '#b26a00', '#c62828', '#2e7d32', '#6a1b9a', '#00838f'];
function svgEl(tag, attrs, ...kids) { const e = document.createElementNS(SVGNS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); e.append(...kids); return e; }
function donut(parts) {
  const total = parts.reduce((a, p) => a + p.n, 0) || 1; let a0 = -Math.PI / 2;
  const svg = svgEl('svg', { viewBox: '0 0 120 120', width: '160', height: '160', role: 'img', 'aria-hidden': 'true', class: 'chart' });
  parts.forEach((p, i) => {
    if (!p.n) return;
    const a1 = a0 + (p.n / total) * Math.PI * 2 - (p.n === total ? 0.0001 : 0);
    const pt = (a, r) => `${60 + r * Math.cos(a)} ${60 + r * Math.sin(a)}`;
    const big = a1 - a0 > Math.PI ? 1 : 0;
    svg.append(svgEl('path', { d: `M${pt(a0, 50)} A50 50 0 ${big} 1 ${pt(a1, 50)} L${pt(a1, 30)} A30 30 0 ${big} 0 ${pt(a0, 30)} Z`, fill: CH[i % CH.length] }, svgEl('title', {}, `${p.label}: ${p.n}`)));
    a0 = a1;
  });
  return svg;
}
function bars(groups) { // groups: [{label, open, done}]
  const max = Math.max(1, ...groups.map((g) => g.open + g.done)); const rowH = 22; const W = 320; const L = 110;
  const svg = svgEl('svg', { viewBox: `0 0 ${W} ${groups.length * rowH + 4}`, width: '100%', role: 'img', 'aria-hidden': 'true', class: 'chart' });
  groups.forEach((g, i) => {
    const y = i * rowH + 2; const wo = ((W - L - 30) * g.open) / max; const wd = ((W - L - 30) * g.done) / max;
    svg.append(svgEl('text', { x: L - 6, y: y + 14, 'text-anchor': 'end', 'font-size': '11', fill: 'currentColor' }, g.label.slice(0, 18)),
      svgEl('rect', { x: L, y, width: wo, height: rowH - 6, fill: CH[1] }), svgEl('rect', { x: L + wo, y, width: wd, height: rowH - 6, fill: CH[3] }),
      svgEl('text', { x: L + wo + wd + 4, y: y + 14, 'font-size': '11', fill: 'currentColor' }, `${g.open}/${g.done}`));
  });
  return svg;
}
function columns(days) {
  const max = Math.max(1, ...days.map((d) => d.n)); const W = 320; const H = 100; const bw = W / days.length;
  const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H + 16}`, width: '100%', role: 'img', 'aria-hidden': 'true', class: 'chart' });
  days.forEach((d, i) => {
    const bh = (H - 12) * d.n / max;
    svg.append(svgEl('rect', { x: i * bw + 2, y: H - bh, width: bw - 4, height: bh, fill: CH[0] }, svgEl('title', {}, `${d.date}: ${d.n}`)));
    if (d.n) svg.append(svgEl('text', { x: i * bw + bw / 2, y: H - bh - 2, 'text-anchor': 'middle', 'font-size': '10', fill: 'currentColor' }, String(d.n)));
    if (i % 2 === 0) svg.append(svgEl('text', { x: i * bw + bw / 2, y: H + 12, 'text-anchor': 'middle', 'font-size': '9', fill: 'currentColor' }, d.date.slice(5)));
  });
  return svg;
}
const dataTable = (caption, head, rows) => h('details', { class: 'small' }, h('summary', {}, 'Show as table'), h('table', { class: 'compact datatable' }, h('caption', {}, caption),
  h('thead', {}, h('tr', {}, ...head.map((x) => h('th', { scope: 'col' }, x)))), h('tbody', {}, ...rows.map((r) => h('tr', {}, ...r.map((c) => h('td', {}, String(c))))))));

async function viewDashboard() {
  const P = listParams(); delete P.status; delete P.sort; delete P.dir;
  if (ME.role === 'staff' && !TENANTS.length) TENANTS = await api('/api/tenants');
  const qs = new URLSearchParams(P);
  const [d, ppl] = await Promise.all([api(`/api/dashboard?${qs}`), peopleFilters('/dashboard', P)]);
  const ST = [['new', 'New'], ['in_progress', 'In progress'], ['need_info', 'Needs input'], ['done', 'Closed']];
  const parts = ST.map(([k, label]) => ({ label, n: d.status[k] }));
  const legend = h('ul', { class: 'legend' }, ...parts.map((p, i) => h('li', {}, h('span', { class: 'sw', style: `background:${CH[i]}` }), `${p.label}: ${p.n}`)));
  const pri = Object.entries(d.by_priority).map(([k, v]) => ({ label: `${k} ${PRI_SHORT[k] || ''}`, ...v }));
  const asg = Object.entries(d.by_assignee).sort((a, b) => (b[1].open + b[1].done) - (a[1].open + a[1].done)).map(([k, v]) => ({ label: k, ...v }));
  const stat = (n, label, cls) => h('div', { class: `stat ${cls || ''}` }, h('b', {}, String(n)), h('span', {}, label));
  const key = h('p', { class: 'small muted' }, h('span', { class: 'sw', style: `background:${CH[1]}` }), ' open  ', h('span', { class: 'sw', style: `background:${CH[3]}` }), ' closed');
  show(
    h('div', { class: 'actions' }, h('h1', {}, 'Dashboard'), h('a', { class: 'ghost', href: `/${P.tenant ? `?tenant=${encodeURIComponent(P.tenant)}` : ''}`, 'data-nav': '' }, '← Ticket list'),
      exportBox(`/api/dashboard.csv?${qs}`, `/api/dashboard?${qs}`)),
    h('div', { class: 'filters' }, ...ppl,
      selFor('/dashboard', 'type', P.type || '', [['', 'Problems & suggestions'], ['bug', 'Problems'], ['suggestion', 'Suggestions']], 'Type'),
      ME.role === 'staff' ? selFor('/dashboard', 'tenant', P.tenant || '', [['', 'All clients'], ...TENANTS.map((t) => [String(t.id), t.name])], 'Client') : null),
    h('div', { class: 'stats' }, stat(d.total, 'tickets'), stat(`${d.pct_closed}%`, 'closed'), stat(d.status.new + d.status.in_progress + d.status.need_info, 'open'),
      stat(d.overdue, 'overdue', d.overdue ? 'warn' : '')),
    h('div', { class: 'dash' },
      h('section', { class: 'card' }, h('h2', {}, 'By status'), h('div', { class: 'donutwrap' }, donut(parts), legend),
        dataTable('Tickets by status', ['Status', 'Count'], parts.map((p) => [p.label, p.n]))),
      h('section', { class: 'card' }, h('h2', {}, 'By urgency'), key, bars(pri), dataTable('Open and closed by urgency', ['Urgency', 'Open', 'Closed'], pri.map((g) => [g.label, g.open, g.done]))),
      h('section', { class: 'card' }, h('h2', {}, 'By assignee'), key, asg.length ? bars(asg) : h('p', { class: 'muted' }, 'No tickets yet.'),
        dataTable('Open and closed by assignee', ['Assigned to', 'Open', 'Closed'], asg.map((g) => [g.label, g.open, g.done]))),
      h('section', { class: 'card' }, h('h2', {}, 'Closed per day (last 14 days)'), columns(d.closed_per_day),
        dataTable('Closed per day', ['Date', 'Closed'], d.closed_per_day.map((x) => [x.date, x.n])))));
}

// ---------- new ticket ----------
async function viewNew(preset) {
  if (ME.role === 'staff' && !TENANTS.length) TENANTS = await api('/api/tenants');
  const type = preset === 'suggestion' ? 'suggestion' : 'bug';
  const F = {}; const ERR = {};
  // Same minimums as the server, shown up front so nobody is surprised after pressing Send.
  const MIN = { title: 5, impact: type === 'bug' ? 15 : 10, steps: 10, acceptance: 10, severity: 1, priority: 1, tenant_id: 1 };
  const field = (name, label, hint, el) => {
    F[name] = el; ERR[name] = h('span', { class: 'ferr', role: 'alert' });
    const need = MIN[name] > 1 ? ` (at least ${MIN[name]} characters)` : '';
    return h('label', {}, label, hint || need ? h('span', { class: 'hint' }, `${hint || ''}${need}`) : null, el, ERR[name]);
  };
  const ta = (ph) => h('textarea', { placeholder: ph || '' });
  const parts = [ME.role === 'staff' ? field('tenant_id', 'Client', null, h('select', {}, h('option', { value: '' }, 'Choose…'), ...TENANTS.map((t) => h('option', { value: t.id }, t.name)))) : null];
  if (type === 'bug') {
    const sev = h('select', {}, h('option', { value: '' }, 'Choose…'), ...Object.entries(SEV).map(([v, t]) => h('option', { value: v }, t)));
    const pri = h('select', { disabled: true }, h('option', { value: '' }, 'Choose how serious first'));
    // Only offer urgencies the chosen seriousness allows.
    sev.addEventListener('change', () => {
      const max = MAX_PRI[sev.value];
      if (max == null) { pri.replaceChildren(h('option', { value: '' }, 'Choose how serious first')); pri.disabled = true; return; }
      pri.replaceChildren(h('option', { value: '' }, 'Choose…'),
        ...Object.entries(PRI).filter(([v]) => Number(v[1]) >= max).map(([v, t]) => h('option', { value: v }, t)));
      pri.disabled = false;
    });
    parts.push(
      field('title', 'Title', 'One line, e.g. "Admins can\'t log in"', h('input', { maxlength: '150' })),
      h('div', { class: 'row' }, field('severity', 'How serious?', null, sev), field('priority', 'How urgent?', null, pri)),
      field('impact', 'Impact', 'What can\'t people do because of this?', ta()),
      field('steps', 'Steps to see it', 'What you did, and what went wrong.', ta('1. \n2. \n3. ')),
      field('acceptance', 'Done when', 'How we\'ll both know it\'s fixed, e.g. "All admins can log in."', ta()),
      field('page_url', 'Page link (optional)', null, h('input', { type: 'url', placeholder: 'https://' })));
  } else {
    parts.push(
      field('title', 'Title', 'One line', h('input', { maxlength: '150' })),
      field('steps', 'Your idea', null, ta()),
      field('impact', 'Why it helps', null, ta()),
      field('page_url', 'Page link (optional)', null, h('input', { type: 'url', placeholder: 'https://' })));
  }
  const msg = h('div');
  const queued = [];
  const qlist = h('ul', { class: 'files' });
  const drawQueue = () => qlist.replaceChildren(...queued.map((f, i) => h('li', {}, `${f.name} · ${fsize(f.size)} `,
    h('button', { type: 'button', class: 'linkbtn', onclick: () => { queued.splice(i, 1); drawQueue(); } }, 'Remove'))));
  const files = h('label', {}, 'Screenshots, videos or logs (optional)', fileBox((list) => { queued.push(...list); drawQueue(); }), qlist);
  parts.push(files);
  const btn = h('button', { class: 'primary', type: 'submit' }, 'Send');
  show(h('form', { class: 'card', novalidate: true, onsubmit: async (e) => {
    e.preventDefault(); msg.replaceChildren();
    const data = { type }; for (const [k, el] of Object.entries(F)) data[k] = el.value;
    let first = null;
    for (const [k, el] of Object.entries(F)) {
      const short = MIN[k] && data[k].trim().length < MIN[k];
      el.classList.toggle('bad', !!short);
      ERR[k].textContent = short ? (MIN[k] > 1 ? `Please write at least ${MIN[k]} characters.` : 'Please choose one.') : '';
      if (short && !first) first = el;
    }
    if (first) { first.focus(); first.scrollIntoView({ block: 'center', behavior: 'smooth' }); return; }
    btn.disabled = true;
    let r;
    try { r = await api('/api/tickets', { body: data }); }
    catch (err) { msg.replaceChildren(errBox(err.message)); btn.disabled = false; msg.scrollIntoView({ block: 'center', behavior: 'smooth' }); return; }
    const failed = [];
    for (const [i, f] of queued.entries()) {
      const prog = h('div', { class: 'ok' }, `Ticket sent. Uploading ${f.name} (${i + 1} of ${queued.length})…`);
      msg.replaceChildren(prog);
      try { await uploadFile(r.id, f, (p) => { prog.textContent = `Ticket sent. Uploading ${f.name} (${i + 1} of ${queued.length}): ${Math.round(p * 100)}%`; }); }
      catch (err) { failed.push(err.message); }
    }
    if (!failed.length) return go(`/t/${r.id}`);
    msg.replaceChildren(errBox(`Your ticket ${r.key} was sent, but some files did not upload: ${failed.join(' ')}`),
      h('p', {}, h('a', { href: `/t/${r.id}`, 'data-nav': '' }, `Open ${r.key} to add them again →`)));
  } },
  h('h1', {}, type === 'bug' ? 'Report a problem' : 'Make a suggestion'),
  h('p', { class: 'muted' }, type === 'bug' ? 'Something broken or not working as agreed. All fields needed except the page link.' : 'An idea or feedback.'),
  ...parts.filter(Boolean), msg,
  h('div', { class: 'actions' }, btn, h('a', { class: 'ghost', href: '/', 'data-nav': '' }, 'Cancel'))));
}


// ---------- files (screenshots, videos, logs) ----------
const MAX_FILE = 25 * 1024 * 1024;
const fsize = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
let PASTE_TO = null; // the file box on the current page, if any; pasting a screenshot adds it there
document.addEventListener('paste', (e) => {
  if (!PASTE_TO) return;
  const files = [...(e.clipboardData?.files || [])];
  if (!files.length) return; // plain text pastes as normal
  e.preventDefault();
  const stamp = new Date().toISOString().slice(0, 19).replace(/[T:]/g, '-');
  PASTE_TO(files.map((f, i) => (f.name && f.name !== 'image.png' ? f : new File([f], `screenshot-${stamp}${i ? '-' + i : ''}.${(f.type.split('/')[1] || 'png').replace('jpeg', 'jpg')}`, { type: f.type }))));
});

async function uploadFile(ticketId, file, onProgress) {
  const s = await api(`/api/tickets/${ticketId}/files`, { body: { name: file.name, size: file.size, mime: file.type } });
  for (let i = 0; i < s.chunks; i++) {
    const part = file.slice(i * s.chunk_size, (i + 1) * s.chunk_size);
    let done = false; let err = '';
    for (let tries = 0; tries < 3 && !done; tries++) {
      try {
        const r = await fetch(`/api/files/${s.id}/chunk?i=${i}`, { method: 'POST', credentials: 'same-origin',
          headers: { 'x-pt': '1', 'content-type': 'application/octet-stream' }, body: part });
        if (r.ok) done = true;
        else { err = (await r.json().catch(() => ({}))).error || `Error ${r.status}`; if (r.status < 500) break; }
      } catch (e) { err = 'Connection problem'; }
    }
    if (!done) throw new Error(`"${file.name}" did not upload: ${err}`);
    if (onProgress) onProgress((i + 1) / s.chunks);
  }
  await api(`/api/files/${s.id}/done`, { body: {} });
}

// A box to add files: the button, drag and drop, or paste. onAdd receives the accepted files.
function fileBox(onAdd) {
  const note = h('span', { class: 'ferr', role: 'alert' });
  const input = h('input', { type: 'file', multiple: true, class: 'fileinput' });
  const accept = (list) => {
    const good = []; const big = [];
    for (const f of list) (f.size > MAX_FILE ? big : f.size ? good : big).push(f);
    note.textContent = big.length ? `Not added (over 25 MB or empty): ${big.map((f) => f.name).join(', ')}. Trim it, or put a link to it in a comment.` : '';
    if (good.length) onAdd(good);
  };
  input.addEventListener('change', () => { accept([...input.files]); input.value = ''; });
  const box = h('div', { class: 'drop' },
    h('label', { class: 'filebtn' }, input, '📎 Add files'),
    h('div', { class: 'small muted drophint' }, 'Screenshots, videos, logs, up to 25 MB each. You can also drag files here or paste a screenshot.'),
    note);
  box.addEventListener('dragover', (e) => { e.preventDefault(); box.classList.add('over'); });
  box.addEventListener('dragleave', () => box.classList.remove('over'));
  box.addEventListener('drop', (e) => { e.preventDefault(); box.classList.remove('over'); accept([...(e.dataTransfer?.files || [])]); });
  PASTE_TO = accept;
  return box;
}

// ---------- ticket detail ----------
async function viewTicket(id) {
  const t = await api(`/api/tickets/${id}`);
  const prob = isProblem(t.type);
  const dl = h('dl', { class: 'fields' });
  const add = (k, v) => { if (v) dl.append(h('dt', {}, k), h('dd', {}, v)); };
  if (prob) { add('Impact', t.impact); add('Steps to see it', t.steps); add('What happens instead', t.actual); add('Done when', t.acceptance); }
  else { add('Idea', t.steps); add('Why it helps', t.impact); add('Done when', t.acceptance); }
  add('Assigned to', t.owner); add('Due', t.due_date); add('Progress', t.progress_note);
  if (ME.role === 'staff') add('Staff only (clients never see this)', t.staff_notes); // server strips it for clients too
  if (t.page_url) dl.append(h('dt', {}, 'Page link'), h('dd', {}, /^https?:\/\//i.test(t.page_url) ? h('a', { href: t.page_url, target: '_blank', rel: 'noopener noreferrer' }, t.page_url) : t.page_url));

  const timeline = h('div', { class: 'timeline' }, ...(t.comments.length ? t.comments.map((c) => h('div', { class: `c ${c.kind === 'event' ? 'event' : ''} ${c.author_role === 'staff' ? 'staff' : ''}` },
    h('div', { class: 'meta' }, `${c.author || 'System'}${c.author_role === 'staff' ? ' (Prodcraft)' : ''} · ${fmt(c.created_at)}`), c.body)) : [h('p', { class: 'muted' }, 'No comments yet.')]));
  const cbox = h('textarea', { placeholder: 'Add a comment…' });
  const msg = h('div');
  const run = async (fn) => { msg.replaceChildren(); try { await fn(); await viewTicket(id); } catch (e) { msg.replaceChildren(errBox(e.message)); } };

  const side = h('div', { class: 'card' }, h('h2', {}, 'Status'), pill(`st-${t.status}`, STATUS[t.status] || t.status), h('p', { class: 'small muted' }, NEXT[t.status] || ''));
  const gateBoxes = {};
  side.append(h('h2', {}, 'Checklist'), h('div', { class: 'gates' }, ...Object.entries(GATE).map(([g, label]) => {
    if (ME.role !== 'staff') return h('div', { class: t.gates[g] ? 'tick done' : 'tick' }, `${t.gates[g] ? '✓' : '○'} ${label}`);
    gateBoxes[g] = h('input', { type: 'checkbox', checked: !!t.gates[g] });
    return h('label', {}, gateBoxes[g], g === 'client_verified' ? 'Confirmed by client' : label);
  })));
  if (ME.role === 'staff') {
    const st = h('select', {}, ...Object.entries(STATUS).map(([v, l]) => h('option', { value: v, selected: v === t.status }, l)));
    const sv = h('select', {}, ...Object.keys(SEV).map((v) => h('option', { value: v, selected: v === t.severity }, SEV_SHORT[v])));
    const pr = h('select', {}, ...Object.keys(PRI).map((v) => h('option', { value: v, selected: v === t.priority }, PRI_SHORT[v])));
    side.append(h('label', {}, 'Status', st),
      prob ? h('div', { class: 'row' }, h('label', {}, 'How serious', sv), h('label', {}, 'How urgent', pr)) : null,
      h('div', { class: 'actions' }, h('button', { class: 'primary', onclick: () => run(() => api(`/api/tickets/${id}/update`, { body: {
        status: st.value, ...(prob ? { severity: sv.value, priority: pr.value } : {}),
        gates: Object.fromEntries(Object.entries(gateBoxes).map(([g, b]) => [g, b.checked])) } })) }, 'Save')));
  } else if (t.status === 'resolved' || t.status === 'closed') {
    const why = h('textarea', { placeholder: 'What is still wrong?' });
    side.append(
      t.status === 'resolved' ? h('div', { class: 'actions' }, h('button', { class: 'primary', onclick: () => run(() => api(`/api/tickets/${id}/update`, { body: { action: 'verify' } })) }, '✓ Yes, it\'s fixed')) : null,
      h('details', {}, h('summary', {}, 'Still broken?'), why,
        h('div', { class: 'actions' }, h('button', { class: 'ghost', onclick: () => run(() => api(`/api/tickets/${id}/update`, { body: { action: 'reopen', reason: why.value } })) }, 'Reopen'))));
  }
  side.append(msg);

  const fileList = h('ul', { class: 'files' }, ...(t.files.length ? t.files.map((f) => {
    const url = `/api/files/${f.id}`;
    const isImg = /^image\/(png|jpeg|gif|webp)$/.test(f.mime);
    return h('li', {},
      h('div', { class: 'fslot' }, isImg ? h('a', { href: url, target: '_blank', rel: 'noopener' }, h('img', { class: 'thumb', src: url, alt: f.name, loading: 'lazy' }))
        : h('span', { class: 'ficon', 'aria-hidden': 'true' }, /^video\//.test(f.mime) ? '🎬' : '📄')),
      h('div', { class: 'fmain' }, h('a', { href: url, target: isImg ? '_blank' : null, rel: 'noopener', download: isImg ? null : f.name }, f.name),
        h('div', { class: 'small muted' }, `${fsize(f.size)} · ${f.author || ''} · ${fmt(f.created_at)}`)),
      f.can_delete ? h('button', { type: 'button', class: 'linkbtn fremove', onclick: () => { if (confirm(`Remove ${f.name}?`)) run(() => api(`/api/files/${f.id}/delete`, { body: {} })); } }, 'Remove') : null);
  }) : [h('li', { class: 'muted small' }, 'No files yet.')]));
  const fmsg = h('div');
  const filesCard = h('div', { class: 'card' }, h('h2', {}, 'Files'), fileList, fileBox(async (list) => {
    fmsg.replaceChildren(); const failed = [];
    for (const [i, f] of list.entries()) {
      const prog = h('div', { class: 'ok' }, `Uploading ${f.name}…`); fmsg.replaceChildren(prog);
      try { await uploadFile(id, f, (p) => { prog.textContent = `Uploading ${f.name} (${i + 1} of ${list.length}): ${Math.round(p * 100)}%`; }); }
      catch (e) { failed.push(e.message); }
    }
    if (failed.length) fmsg.replaceChildren(errBox(failed.join(' ')));
    else { await viewTicket(id); }
  }), fmsg);

  show(
    h('p', {}, h('a', { href: '/', 'data-nav': '' }, '← All tickets')),
    h('div', { class: 'card' },
      h('div', { class: 'small muted' }, `${t.key} · ${TYPE(t.type)}${ME.role === 'staff' ? ` · ${t.tenant_name}` : ''} · ${t.reporter_name} · ${fmt(t.created_at)}`),
      h('h1', {}, t.title),
      h('div', { class: 'actions' }, pill(`st-${t.status}`, STATUS[t.status] || t.status),
        prob ? pill(`s-${t.severity}`, `Serious: ${SEV_SHORT[t.severity]}`) : null, prob ? pill(`p-${t.priority}`, `Urgency: ${PRI_SHORT[t.priority]}`) : null),
      h('p', { class: 'small muted' }, NEXT[t.status] || '')),
    h('div', { class: 'grid2' },
      h('div', {},
        h('div', { class: 'card' }, dl),
        filesCard,
        h('div', { class: 'card' }, h('h2', {}, 'Comments'), timeline, cbox,
          h('div', { class: 'actions' }, h('button', { class: 'primary', onclick: () => run(() => api(`/api/tickets/${id}/comments`, { body: { body: cbox.value } })) }, 'Post comment')))),
      side));
}

// ---------- weekly report ----------
async function viewReport() {
  if (ME.role === 'staff' && !TENANTS.length) TENANTS = await api('/api/tenants');
  const tenant = new URLSearchParams(location.search).get('tenant') || '';
  const qs = tenant ? `?tenant=${encodeURIComponent(tenant)}` : '';
  const rows = await api(`/api/report${qs}`);
  const cols = [['week_of', 'Week'], ['opened', 'New'], ['urgent_opened', 'Urgent*'], ['resolved', 'Fixed'],
    ['open_at_week_end', 'Open'], ['median_first_response_h', 'Reply (h)'], ['median_time_to_resolve_h', 'Fix (h)']];
  for (const r of rows) r.week_of = new Date(r.week_of + 'T00:00:00Z').toLocaleDateString(undefined, { day: 'numeric', month: 'short', timeZone: 'UTC' });
  const tot = (k) => rows.reduce((a, r) => a + (Number(r[k]) || 0), 0);
  show(
    h('div', { class: 'actions' }, h('h1', {}, 'Weekly report'),
      ME.role === 'staff' ? h('select', { onchange: (e) => go(`/report${e.target.value ? `?tenant=${e.target.value}` : ''}`) },
        h('option', { value: '' }, 'All clients'), ...TENANTS.map((t) => h('option', { value: t.id, selected: String(t.id) === tenant }, t.name))) : null,
      h('a', { class: 'ghost', href: `/api/report.csv${qs}`, download: '' }, 'Download')),
    h('div', { class: 'tablewrap' }, h('table', { class: 'compact' },
      h('thead', {}, h('tr', {}, ...cols.map(([, l]) => h('th', {}, l)))),
      h('tbody', {}, ...rows.slice().reverse().map((r) => h('tr', {}, ...cols.map(([k]) => h('td', {}, r[k] === '' ? '–' : r[k])))),
        h('tr', {}, h('td', {}, h('b', {}, 'Last 12 weeks')), h('td', {}, h('b', {}, tot('opened'))), h('td', {}, h('b', {}, tot('urgent_opened'))),
          h('td', {}, h('b', {}, tot('resolved'))), h('td', {}), h('td', {}), h('td', {}))))),
    h('p', { class: 'muted small' }, 'Week = week starting Monday. Urgent* = tickets marked Urgent or Today. Reply (h) = typical hours until Prodcraft first replied. Fix (h) = typical hours to fix. Download gives the full table.'));
}

// ---------- admin ----------
async function viewAdmin(notice) {
  TENANTS = await api('/api/tenants');
  const users = await api('/api/users');
  const msg = h('div');
  if (notice) msg.append(h('div', { class: 'ok' }, `Temporary password for ${notice[0]} (shown once; they change it at first sign-in): `, h('span', { class: 'pw' }, notice[1])));
  const pwShow = (who, pw) => msg.replaceChildren(h('div', { class: 'ok' }, `Temporary password for ${who} (shown once, they must change it on first sign-in): `, h('span', { class: 'pw' }, pw)));
  const run = async (fn) => { msg.replaceChildren(); try { await fn(); } catch (e) { msg.replaceChildren(errBox(e.message)); } };

  const tName = h('input', { placeholder: 'GreenJobs' }); const tSlug = h('input', { placeholder: 'greenjobs' });
  const uName = h('input'); const uEmail = h('input', { type: 'email' });
  const uTenant = h('select', {}, h('option', { value: '' }, 'Prodcraft team (sees all clients)'), ...TENANTS.map((t) => h('option', { value: t.id }, t.name)));
  const origin = location.origin;
  show(
    h('h1', {}, 'Clients & logins'), msg,
    h('div', { class: 'card' }, h('h2', {}, 'Clients'),
      h('div', { class: 'tablewrap' }, h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Client'), h('th', {}, 'Their link (share this)'))),
        h('tbody', {}, ...TENANTS.map((t) => h('tr', {}, h('td', {}, t.name), h('td', {}, h('span', { class: 'pw small' }, `${origin}/c/${t.slug}`))))))),
      h('p', { class: 'muted small' }, 'A link only works with a login for that client. Logins from one client never work on another client\'s link.'),
      h('div', { class: 'row' }, h('label', {}, 'Client name', tName), h('label', {}, 'Link name', tSlug),
        h('div', {}, h('button', { class: 'ghost', onclick: () => run(async () => { await api('/api/tenants', { body: { name: tName.value, slug: tSlug.value } }); await viewAdmin(); }) }, 'Add client')))),
    h('div', { class: 'card' }, h('h2', {}, 'Logins'),
      h('div', { class: 'tablewrap' }, h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Name'), h('th', {}, 'Email'), h('th', {}, 'Client'), h('th', {}, 'State'), h('th', {}, ''))),
        h('tbody', {}, ...users.map((u) => h('tr', {}, h('td', {}, u.name), h('td', {}, u.email), h('td', {}, u.tenant_name || 'Prodcraft team'),
          h('td', {}, u.disabled ? 'Disabled' : (u.must_change_pw ? 'Not signed in yet' : 'Active')),
          h('td', {}, u.email === ME.email ? '' : h('span', {},
            h('button', { class: 'ghost', onclick: () => run(async () => { const r = await api(`/api/users/${u.id}/reset`, { body: {} }); pwShow(u.email, r.password); }) }, 'Reset password'), ' ',
            h('button', { class: 'ghost', onclick: () => run(async () => { await api(`/api/users/${u.id}/${u.disabled ? 'enable' : 'disable'}`, { body: {} }); await viewAdmin(); }) }, u.disabled ? 'Enable' : 'Disable')))))))),
      h('h2', { style: null }, 'Add a login'),
      h('div', { class: 'row' }, h('label', {}, 'Name', uName), h('label', {}, 'Email', uEmail), h('label', {}, 'Belongs to', uTenant),
        h('div', {}, h('button', { class: 'primary', onclick: () => run(async () => {
          const r = await api('/api/users', { body: { name: uName.value, email: uEmail.value, tenant_id: uTenant.value, role: uTenant.value ? 'client' : 'staff' } });
          await viewAdmin([uEmail.value, r.password]);
        }) }, 'Create login')))));
}

route();
