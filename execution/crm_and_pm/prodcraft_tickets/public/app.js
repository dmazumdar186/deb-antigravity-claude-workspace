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

// ---------- labels ----------
const TYPE = { bug: 'Bug', defect: 'Defect', suggestion: 'Suggestion', feedback: 'Feedback' };
const STATUS = { new: 'New', acknowledged: 'Acknowledged', in_progress: 'In progress', testing: 'In testing',
  need_info: 'Needs info from you', resolved: 'Resolved – please verify', closed: 'Closed', wont_fix: "Won't fix" };
const NEXT = { new: 'Prodcraft has been notified and will acknowledge it shortly.',
  acknowledged: 'Prodcraft has seen it and will start work in priority order.',
  in_progress: 'Prodcraft is working on it now.', testing: 'A fix is ready and being tested.',
  need_info: 'Prodcraft needs more information from you. Please add a comment below.',
  resolved: 'Prodcraft says this is fixed. Please check it and press "Confirm fixed" or "Reopen".',
  closed: 'Done and verified.', wont_fix: 'Prodcraft will not change this. The reason is in the comments.' };
const SEV = { S1: 'S1 – Showstopper: a core function is blocked (e.g. admin access blocked, site down, payments fail)',
  S2: 'S2 – Major: an important feature is broken or wrong, but work can continue',
  S3: 'S3 – Minor: small problem, limited effect', S4: 'S4 – Cosmetic: looks wrong, works fine' };
const PRI = { P0: 'P0 – Drop everything (S1 only, no workaround)', P1: 'P1 – Fix within a day', P2: 'P2 – Fix this week', P3: 'P3 – When possible' };
const AFF = { all: 'All users / the whole site', admins: 'The admin team', some: 'Some users', one: 'One user' };
const WORK = { none: 'No workaround', partial: 'Partial / painful workaround', yes: 'Easy workaround' };
const GATE = { root_cause: 'Root cause found', fix_deployed: 'Fix deployed', tested: 'Tested by Prodcraft',
  acceptance_met: 'Acceptance criteria met', client_verified: 'Client verified' };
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
    link('/new', '+ Report a bug or defect'),
    link('/new?type=suggestion', '💡 Suggestion or feedback'),
    link('/', 'All tickets'),
    link('/report', 'Weekly report'),
    h('a', { href: '/api/export.csv', download: '' }, 'Export tickets (CSV)'),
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
    if (path === '/password') return viewPassword(false);
    if (path === '/admin' && ME.role === 'staff') return await viewAdmin();
    return await viewList();
  } catch (e) { show(h('div', { class: 'card' }, errBox(e.message), h('p', {}, h('a', { href: '/', 'data-nav': '' }, '← Back to tickets')))); }
}

// ---------- login ----------
function viewLogin(slug) {
  const email = h('input', { type: 'email', autocomplete: 'username', required: true });
  const pw = h('input', { type: 'password', autocomplete: 'current-password', required: true });
  const msg = h('div');
  const btn = h('button', { class: 'primary', type: 'submit' }, 'Sign in');
  const form = h('form', { class: 'card narrow', onsubmit: async (e) => {
    e.preventDefault(); btn.disabled = true; msg.replaceChildren();
    try {
      await api('/api/login', { body: { email: email.value, password: pw.value, slug } });
      if (slug) localStorage.setItem('pt_slug', slug); else localStorage.removeItem('pt_slug');
      ME = null; history.replaceState({}, '', '/'); await route();
    } catch (err) { msg.replaceChildren(errBox(err.message)); btn.disabled = false; }
  } },
  h('h1', {}, 'Sign in'),
  h('p', { class: 'muted' }, slug ? 'Use the login Prodcraft gave you.' : 'Clients: please use the link Prodcraft sent you. This page is for the Prodcraft team.'),
  h('label', {}, 'Email', email), h('label', {}, 'Password', pw),
  h('div', { class: 'actions' }, btn), msg,
  h('p', { class: 'muted small' }, 'Forgot your password? Ask your Prodcraft contact to reset it.'));
  show(form);
}

// ---------- password ----------
function viewPassword(forced) {
  const cur = h('input', { type: 'password', autocomplete: 'current-password' });
  const nxt = h('input', { type: 'password', autocomplete: 'new-password', minlength: '10' });
  const msg = h('div');
  show(h('form', { class: 'card narrow', onsubmit: async (e) => {
    e.preventDefault(); msg.replaceChildren();
    try {
      await api('/api/password', { body: { current: cur.value, next: nxt.value } });
      ME = null; go('/');
    } catch (err) { msg.replaceChildren(errBox(err.message)); }
  } },
  h('h1', {}, forced ? 'Choose your own password' : 'Change password'),
  forced ? h('p', { class: 'muted' }, 'First sign-in: please replace the temporary password.') : null,
  h('label', {}, forced ? 'Temporary password' : 'Current password', cur),
  h('label', {}, 'New password', h('span', { class: 'hint' }, 'At least 10 characters.'), nxt),
  h('div', { class: 'actions' }, h('button', { class: 'primary', type: 'submit' }, 'Save')), msg));
}

// ---------- list ----------
async function viewList() {
  const q = new URLSearchParams(location.search);
  const status = q.get('status') || 'open'; const type = q.get('type') || ''; const tenant = q.get('tenant') || '';
  if (ME.role === 'staff' && !TENANTS.length) TENANTS = await api('/api/tenants');
  const rows = await api(`/api/tickets?${new URLSearchParams({ status, type, tenant })}`);
  const setQ = (k, v) => { const p = new URLSearchParams(location.search); if (v) p.set(k, v); else p.delete(k); go(`/?${p}`); };
  const sel = (k, val, opts) => h('select', { onchange: (e) => setQ(k, e.target.value) },
    ...opts.map(([v, t]) => h('option', { value: v, selected: v === val }, t)));
  const filters = h('div', { class: 'filters' },
    sel('status', status, [['open', 'Open tickets'], ['done', 'Resolved & closed'], ['all', 'All tickets']]),
    sel('type', type, [['', 'All types'], ...Object.entries(TYPE)]),
    ME.role === 'staff' ? sel('tenant', tenant, [['', 'All clients'], ...TENANTS.map((t) => [String(t.id), t.name])]) : null);
  const table = rows.length ? h('div', { class: 'tablewrap' }, h('table', {},
    h('thead', {}, h('tr', {}, h('th', {}, 'ID'), ME.role === 'staff' ? h('th', {}, 'Client') : null, h('th', {}, 'Title'),
      h('th', {}, 'Type'), h('th', {}, 'Severity'), h('th', {}, 'Priority'), h('th', {}, 'Status'), h('th', {}, 'Updated'))),
    h('tbody', {}, ...rows.map((t) => h('tr', { class: 'click', onclick: () => go(`/t/${t.id}`) },
      h('td', {}, h('a', { href: `/t/${t.id}`, 'data-nav': '' }, t.key)), ME.role === 'staff' ? h('td', {}, t.tenant_name) : null,
      h('td', {}, t.title), h('td', {}, TYPE[t.type]), h('td', {}, pill(`s-${t.severity}`, t.severity)),
      h('td', {}, pill(`p-${t.priority}`, t.priority)), h('td', {}, pill(`st-${t.status}`, STATUS[t.status])), h('td', { class: 'small muted' }, fmt(t.updated_at)))))))
    : h('div', { class: 'card muted' }, status === 'open' ? 'No open tickets. 🎉' : 'Nothing here yet.');
  show(
    h('div', { class: 'actions', style: null }, h('h1', { style: null }, 'Tickets'),
      h('a', { class: 'primary', href: '/new', 'data-nav': '' }, '+ Report a bug or defect'),
      h('a', { class: 'ghost', href: '/new?type=suggestion', 'data-nav': '' }, '💡 Suggestion or feedback')),
    h('details', { class: 'card help' }, h('summary', {}, 'How this works (1 minute read)'),
      h('ol', {},
        h('li', {}, 'Press "Report a bug or defect" (something broken) or "Suggestion or feedback" (an idea). Every field helps us fix it faster.'),
        h('li', {}, 'Severity = how bad it is. Priority = how fast it must be fixed. P0 is only for showstoppers with no workaround.'),
        h('li', {}, 'Prodcraft is alerted at once. You can follow the status here: New → Acknowledged → In progress → In testing → Resolved.'),
        h('li', {}, 'When a ticket says "Resolved – please verify", check it and press "Confirm fixed", or "Reopen" with a reason.'),
        h('li', {}, 'Use Menu → Export to download your tickets, and Menu → Weekly report for a summary.'))),
    filters, table);
}

// ---------- new ticket ----------
async function viewNew(preset) {
  if (ME.role === 'staff' && !TENANTS.length) TENANTS = await api('/api/tenants');
  let type = ['bug', 'defect', 'suggestion', 'feedback'].includes(preset) ? preset : 'bug';
  const F = {};
  const field = (name, label, hint, el) => { F[name] = el; return h('label', {}, label, hint ? h('span', { class: 'hint' }, hint) : null, el); };
  const ta = (ph) => h('textarea', { placeholder: ph });
  const select = (obj, ph) => h('select', {}, h('option', { value: '' }, ph), ...Object.entries(obj).map(([v, t]) => h('option', { value: v }, t)));
  const body = h('div'); const msg = h('div');
  const typeBtns = h('div', { class: 'types' });
  const isIssue = () => type === 'bug' || type === 'defect';

  function draw() {
    for (const k of Object.keys(F)) delete F[k];
    typeBtns.replaceChildren(...[
      ['bug', 'Bug', 'Something is broken or errors out.'],
      ['defect', 'Defect', 'It works, but not as agreed or specified.'],
      ['suggestion', 'Suggestion', 'An idea or improvement.'],
      ['feedback', 'Feedback', 'A comment on how things are going.'],
    ].map(([v, t, d]) => h('button', { type: 'button', class: v === type ? 'on' : '', onclick: () => { type = v; draw(); } }, h('b', {}, t), h('span', { class: 'small muted' }, d))));
    const parts = [
      ME.role === 'staff' ? field('tenant_id', 'Client', null, h('select', {}, h('option', { value: '' }, 'Choose…'), ...TENANTS.map((t) => h('option', { value: t.id }, t.name)))) : null,
      field('title', 'Title', 'One line. Example: "Admin login blocked for all admins"', h('input', { maxlength: '150' })),
    ];
    if (isIssue()) parts.push(
      h('div', { class: 'row' },
        field('severity', 'Severity – how bad?', null, select(SEV, 'Choose…')),
        field('priority', 'Priority – how fast?', null, select(PRI, 'Choose…'))),
      h('div', { class: 'row' },
        field('affected', 'Who is affected?', null, select(AFF, 'Choose…')),
        field('workaround', 'Is there a workaround?', null, select(WORK, 'Choose…'))),
      field('impact', 'Business impact', 'What can people not do, and what does it cost you? Example: "Admins cannot log in, so no jobs can be approved."', ta('')),
      field('steps', 'Steps to reproduce', 'Number each step: 1. Go to… 2. Click… 3. See…', ta('1. \n2. \n3. ')),
      h('div', { class: 'row' },
        field('expected', 'What should happen', null, ta('')),
        field('actual', 'What happens instead', 'Include any error message.', ta(''))),
      field('acceptance', 'Acceptance criteria', 'How will we both know it is fixed? Example: "All 3 admins can log in and approve a job."', ta('')),
      field('page_url', 'Page link (optional)', null, h('input', { type: 'url', placeholder: 'https://' })));
    else parts.push(
      field('steps', type === 'suggestion' ? 'Your suggestion' : 'Your feedback', null, ta('')),
      field('impact', 'Why it matters', 'Who benefits and how?', ta('')),
      field('acceptance', 'What good looks like', 'How would we know it is done well?', ta('')),
      field('page_url', 'Page link (optional)', null, h('input', { type: 'url', placeholder: 'https://' })));
    body.replaceChildren(...parts.filter(Boolean));
  }
  draw();
  const btn = h('button', { class: 'primary', type: 'submit' }, 'Submit ticket');
  show(h('form', { class: 'card', novalidate: true, onsubmit: async (e) => {
    e.preventDefault(); msg.replaceChildren(); btn.disabled = true;
    const data = { type }; for (const [k, el] of Object.entries(F)) data[k] = el.value;
    try { const r = await api('/api/tickets', { body: data }); go(`/t/${r.id}`); }
    catch (err) { msg.replaceChildren(errBox(err.message)); btn.disabled = false; msg.scrollIntoView({ block: 'center', behavior: 'smooth' }); }
  } },
  h('h1', {}, 'New ticket'), h('p', { class: 'muted' }, 'All fields are required unless marked optional.'),
  typeBtns, body, msg, h('div', { class: 'actions' }, btn, h('a', { class: 'ghost', href: '/', 'data-nav': '' }, 'Cancel'))));
}

// ---------- ticket detail ----------
async function viewTicket(id) {
  const t = await api(`/api/tickets/${id}`);
  const isIssue = t.type === 'bug' || t.type === 'defect';
  const dl = h('dl', { class: 'fields' });
  const add = (k, v) => { if (v) dl.append(h('dt', {}, k), h('dd', {}, v)); };
  if (isIssue) {
    add('Business impact', t.impact); add('Who is affected', AFF[t.affected]); add('Workaround', WORK[t.workaround]);
    add('Steps to reproduce', t.steps); add('What should happen', t.expected); add('What happens instead', t.actual);
  } else { add(t.type === 'suggestion' ? 'Suggestion' : 'Feedback', t.steps); add('Why it matters', t.impact); }
  add(isIssue ? 'Acceptance criteria' : 'What good looks like', t.acceptance);
  if (t.page_url) dl.append(h('dt', {}, 'Page link'), h('dd', {}, /^https?:\/\//i.test(t.page_url) ? h('a', { href: t.page_url, target: '_blank', rel: 'noopener noreferrer' }, t.page_url) : t.page_url));

  const timeline = h('div', { class: 'timeline' }, ...(t.comments.length ? t.comments.map((c) => h('div', { class: `c ${c.kind === 'event' ? 'event' : ''} ${c.author_role === 'staff' ? 'staff' : ''}` },
    h('div', { class: 'meta' }, `${c.author || 'System'}${c.author_role === 'staff' ? ' (Prodcraft)' : ''} · ${fmt(c.created_at)}`), c.body)) : [h('p', { class: 'muted' }, 'No comments yet.')]));
  const cbox = h('textarea', { placeholder: 'Add a comment or more detail…' });
  const msg = h('div');
  const run = async (fn) => { msg.replaceChildren(); try { await fn(); await viewTicket(id); } catch (e) { msg.replaceChildren(errBox(e.message)); } };

  // Side panel: status, gates, controls
  const side = h('div', { class: 'card' }, h('h2', {}, 'Status'), pill(`st-${t.status}`, STATUS[t.status]), h('p', { class: 'small muted' }, NEXT[t.status]));
  const gateBoxes = {};
  side.append(h('h2', {}, 'Resolution gates'), h('div', { class: 'gates' }, ...Object.entries(GATE).map(([g, label]) => {
    gateBoxes[g] = h('input', { type: 'checkbox', checked: !!t.gates[g], disabled: ME.role !== 'staff' });
    return h('label', {}, gateBoxes[g], label);
  })));
  if (ME.role === 'staff') {
    const st = h('select', {}, ...Object.entries(STATUS).map(([v, l]) => h('option', { value: v, selected: v === t.status }, l)));
    const sv = h('select', {}, ...Object.keys(SEV).map((v) => h('option', { value: v, selected: v === t.severity }, v)));
    const pr = h('select', {}, ...Object.keys(PRI).map((v) => h('option', { value: v, selected: v === t.priority }, v)));
    side.append(h('label', {}, 'Set status', st), h('div', { class: 'row' }, h('label', {}, 'Severity', sv), h('label', {}, 'Priority', pr)),
      h('div', { class: 'actions' }, h('button', { class: 'primary', onclick: () => run(() => api(`/api/tickets/${id}/update`, { body: {
        status: st.value, severity: sv.value, priority: pr.value, gates: Object.fromEntries(Object.entries(gateBoxes).map(([g, b]) => [g, b.checked])) } })) }, 'Save changes')));
  } else if (t.status === 'resolved' || t.status === 'closed') {
    const why = h('textarea', { placeholder: 'What is still wrong?' });
    side.append(
      t.status === 'resolved' ? h('div', { class: 'actions' }, h('button', { class: 'primary', onclick: () => run(() => api(`/api/tickets/${id}/update`, { body: { action: 'verify' } })) }, '✓ Confirm fixed')) : null,
      h('details', {}, h('summary', {}, 'Not fixed? Reopen'), why,
        h('div', { class: 'actions' }, h('button', { class: 'ghost', onclick: () => run(() => api(`/api/tickets/${id}/update`, { body: { action: 'reopen', reason: why.value } })) }, 'Reopen ticket'))));
  }
  side.append(msg);

  show(
    h('p', {}, h('a', { href: '/', 'data-nav': '' }, '← All tickets')),
    h('div', { class: 'card' },
      h('div', { class: 'small muted' }, `${t.key} · ${TYPE[t.type]}${ME.role === 'staff' ? ` · ${t.tenant_name}` : ''} · reported by ${t.reporter_name} · ${fmt(t.created_at)}`),
      h('h1', {}, t.title),
      h('div', { class: 'actions', style: null }, pill(`s-${t.severity}`, SEV[t.severity].split(':')[0]), pill(`p-${t.priority}`, PRI[t.priority].split(' (')[0]))),
    h('div', { class: 'grid2' },
      h('div', {},
        h('div', { class: 'card' }, dl),
        h('div', { class: 'card' }, h('h2', {}, 'Updates & comments'), timeline, cbox,
          h('div', { class: 'actions' }, h('button', { class: 'primary', onclick: () => run(() => api(`/api/tickets/${id}/comments`, { body: { body: cbox.value } })) }, 'Post comment')))),
      side));
}

// ---------- weekly report ----------
async function viewReport() {
  if (ME.role === 'staff' && !TENANTS.length) TENANTS = await api('/api/tenants');
  const tenant = new URLSearchParams(location.search).get('tenant') || '';
  const qs = tenant ? `?tenant=${encodeURIComponent(tenant)}` : '';
  const rows = await api(`/api/report${qs}`);
  const cols = [['week_of', 'Week of'], ['opened', 'Opened'], ['urgent_opened', 'P0/P1 opened'], ['suggestions', 'Suggestions & feedback'],
    ['resolved', 'Resolved'], ['open_at_week_end', 'Open at week end'], ['median_first_response_h', 'Median first response (hours)'], ['median_time_to_resolve_h', 'Median time to resolve (hours)']];
  const tot = (k) => rows.reduce((a, r) => a + (Number(r[k]) || 0), 0);
  show(
    h('div', { class: 'actions' }, h('h1', {}, 'Weekly report – last 12 weeks'),
      ME.role === 'staff' ? h('select', { style: null, onchange: (e) => go(`/report${e.target.value ? `?tenant=${e.target.value}` : ''}`) },
        h('option', { value: '' }, 'All clients'), ...TENANTS.map((t) => h('option', { value: t.id, selected: String(t.id) === tenant }, t.name))) : null,
      h('a', { class: 'ghost', href: `/api/report.csv${qs}`, download: '' }, 'Download CSV')),
    h('div', { class: 'tablewrap' }, h('table', {},
      h('thead', {}, h('tr', {}, ...cols.map(([, l]) => h('th', {}, l)))),
      h('tbody', {}, ...rows.slice().reverse().map((r) => h('tr', {}, ...cols.map(([k]) => h('td', {}, r[k] === '' ? '–' : r[k])))),
        h('tr', {}, h('td', {}, h('b', {}, 'Total')), h('td', {}, h('b', {}, tot('opened'))), h('td', {}, h('b', {}, tot('urgent_opened'))),
          h('td', {}, h('b', {}, tot('suggestions'))), h('td', {}, h('b', {}, tot('resolved'))), h('td', {}), h('td', {}), h('td', {}))))),
    h('p', { class: 'muted small' }, 'Weeks start on Monday (UTC). First response = time until Prodcraft first replied or changed the ticket.'));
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
