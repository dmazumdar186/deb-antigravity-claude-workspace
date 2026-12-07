// Prodcraft Tickets: a small, client-isolated issue tracker (Cloudflare Worker + D1).
// Isolation rule: every client query is filtered by the tenant_id of the signed-in user's
// session, never by anything the browser sends. Staff (Prodcraft) see all clients.

import { WorkerMailer } from 'worker-mailer';

const SESSION_DAYS = 14;
const PBKDF2_ITERS = 100000;
const SEVERITIES = ['S1', 'S2', 'S3', 'S4'];
const PRIORITIES = ['P0', 'P1', 'P2', 'P3'];
const NEW_TYPES = ['bug', 'suggestion']; // older rows may still say defect / feedback
const STATUSES = ['new', 'in_progress', 'need_info', 'resolved', 'closed', 'wont_fix'];
const OPEN_STATUSES = ['new', 'in_progress', 'need_info'];
const GATES = ['fix_deployed', 'tested', 'client_verified'];
// Highest priority a client may pick for each severity (P0 is the most urgent).
const MAX_PRIORITY = { S1: 0, S2: 1, S3: 2, S4: 3 };

// ---------- helpers ----------
class HttpError extends Error { constructor(status, msg) { super(msg); this.status = status; } }
const bad = (msg) => { throw new HttpError(400, msg); };

function json(data, status = 200, headers = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', ...headers },
  });
}

function withSecurityHeaders(resp) {
  const r = new Response(resp.body, resp);
  r.headers.set('content-security-policy',
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'");
  r.headers.set('x-content-type-options', 'nosniff');
  r.headers.set('referrer-policy', 'no-referrer');
  r.headers.set('x-frame-options', 'DENY');
  r.headers.set('strict-transport-security', 'max-age=31536000');
  return r;
}

const enc = new TextEncoder();
const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
const randHex = (n) => hex(crypto.getRandomValues(new Uint8Array(n)));
async function sha256(s) { return hex(await crypto.subtle.digest('SHA-256', enc.encode(s))); }

async function pbkdf2(password, saltHex) {
  const key = await crypto.subtle.importKey('raw', enc.encode(password), 'PBKDF2', false, ['deriveBits']);
  const salt = new Uint8Array(saltHex.match(/../g).map((h) => parseInt(h, 16)));
  const bits = await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt, iterations: PBKDF2_ITERS }, key, 256);
  return hex(bits);
}

function safeEqual(a, b) {
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

function genPassword() {
  // 14 chars, no look-alike characters.
  const al = 'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  const r = crypto.getRandomValues(new Uint8Array(14));
  return [...r].map((x) => al[x % al.length]).join('');
}

function str(v, field, min, max) {
  const s = typeof v === 'string' ? v.trim() : '';
  if (s.length < min) bad(min > 1 ? `${field}: please write at least ${min} characters.` : `${field} is required.`);
  if (s.length > max) bad(`${field}: keep it under ${max} characters.`);
  return s;
}
async function readBody(req) {
  const b = await req.json().catch(() => null);
  if (!b || typeof b !== 'object' || Array.isArray(b)) bad('Bad request.');
  return b;
}
function oneOf(v, list, field) { if (!list.includes(v)) bad(`${field} is required.`); return v; }

function cookie(req, name) {
  const c = req.headers.get('cookie') || '';
  for (const part of c.split(';')) {
    const [k, ...v] = part.trim().split('=');
    if (k === name) return v.join('=');
  }
  return null;
}

const nowIso = () => new Date().toISOString().replace('T', ' ').slice(0, 19);
// Internal (staff-only) tickets carry negative numbers so client numbering has no gaps: shown as GRE-INT-5.
const ticketKey = (t) => `${(t.tenant_slug || 'T').toUpperCase().slice(0, 3)}-${t.number < 0 ? `INT-${-t.number}` : t.number}`;

// ---------- auth ----------
async function currentUser(req, env) {
  const tok = cookie(req, 'pt_s');
  if (!tok || !/^[0-9a-f]{64}$/.test(tok)) return null;
  const th = await sha256(tok);
  const u = await env.DB.prepare(
    `SELECT u.id, u.tenant_id, u.email, u.name, u.role, u.must_change_pw, t.slug AS tenant_slug, t.name AS tenant_name
     FROM sessions s JOIN users u ON u.id = s.user_id LEFT JOIN tenants t ON t.id = u.tenant_id
     WHERE s.token_hash = ? AND s.expires_at > ? AND u.disabled = 0`).bind(th, nowIso()).first();
  if (!u) return null;
  // Defence in depth: a client account must always carry a tenant.
  if (u.role === 'client' && !u.tenant_id) return null;
  return u;
}

async function login(req, env, ctx) {
  const body = await readBody(req);
  const email = typeof body.email === 'string' ? body.email.trim().toLowerCase() : '';
  const password = typeof body.password === 'string' ? body.password : '';
  const slug = typeof body.slug === 'string' ? body.slug.trim().toLowerCase() : '';
  const ip = req.headers.get('cf-connecting-ip') || 'local';
  const since = new Date(Date.now() - 15 * 60 * 1000).toISOString().replace('T', ' ').slice(0, 19);
  const fails = await env.DB.prepare(
    `SELECT SUM(email = ?) AS e, SUM(email = ?) AS i FROM login_failures WHERE at > ?`).bind(email, 'ip:' + ip, since).first();
  if ((fails?.e || 0) >= 8 || (fails?.i || 0) >= 30) throw new HttpError(429, 'Too many attempts. Please wait 15 minutes and try again.');

  const generic = 'That email and password do not match an account for this link.';
  const u = email ? await env.DB.prepare(
    `SELECT u.*, t.slug AS tenant_slug FROM users u LEFT JOIN tenants t ON t.id = u.tenant_id WHERE u.email = ? AND u.disabled = 0`).bind(email).first() : null;
  let ok = false;
  if (u) ok = safeEqual(await pbkdf2(password, u.pw_salt), u.pw_hash);
  else await pbkdf2(password, '00'.repeat(16)); // same timing whether or not the email exists
  // A client may sign in only through their own company's link; staff use the main link or any.
  if (ok && u.role === 'client' && u.tenant_slug !== slug) ok = false;
  if (!ok) {
    await env.DB.batch([
      env.DB.prepare('INSERT INTO login_failures (email) VALUES (?)').bind(email || '(blank)'),
      env.DB.prepare('INSERT INTO login_failures (email) VALUES (?)').bind('ip:' + ip),
      env.DB.prepare(`DELETE FROM login_failures WHERE at < datetime('now','-1 day')`),
    ]);
    throw new HttpError(401, generic);
  }
  const tok = randHex(32);
  const exp = new Date(Date.now() + SESSION_DAYS * 864e5).toISOString().replace('T', ' ').slice(0, 19);
  await env.DB.batch([
    env.DB.prepare('INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)').bind(await sha256(tok), u.id, exp),
    env.DB.prepare('DELETE FROM sessions WHERE expires_at < ?').bind(nowIso()),
  ]);
  if (u.role === 'client' && u.must_change_pw === 1 && ctx) {
    ctx.waitUntil(sendAlert(env, `${u.name} first login on Tickets`,
      `${u.name} (${u.email}) signed in for the first time at ${new Date().toISOString()}.`, '👋 ', 'first-login').catch(() => {}));
  }
  return json({ ok: true }, 200, {
    'set-cookie': `pt_s=${tok}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=${SESSION_DAYS * 86400}`,
  });
}

async function logout(req, env) {
  const tok = cookie(req, 'pt_s');
  if (tok && /^[0-9a-f]{64}$/.test(tok)) await env.DB.prepare('DELETE FROM sessions WHERE token_hash = ?').bind(await sha256(tok)).run();
  return json({ ok: true }, 200, { 'set-cookie': 'pt_s=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0' });
}

async function changePassword(req, env, me, ctx) {
  const b = await readBody(req);
  const u = await env.DB.prepare('SELECT pw_hash, pw_salt, must_change_pw FROM users WHERE id = ?').bind(me.id).first();
  if (typeof b.current !== 'string' || typeof b.next !== 'string') bad('Please fill in both passwords.');
  if (!safeEqual(await pbkdf2(b.current, u.pw_salt), u.pw_hash)) bad('Your current password is not right.');
  const np = b.next;
  if (np === b.current) bad('Choose a new password that is different from the current one.');
  if (np.length < 10) bad('New password: at least 10 characters.');
  if (np.length > 200) bad('New password is too long.');
  const salt = randHex(16);
  const tokNow = cookie(req, 'pt_s');
  await env.DB.batch([
    env.DB.prepare('UPDATE users SET pw_hash = ?, pw_salt = ?, must_change_pw = 0 WHERE id = ?').bind(await pbkdf2(np, salt), salt, me.id),
    // Sign out every other device.
    env.DB.prepare('DELETE FROM sessions WHERE user_id = ? AND token_hash != ?').bind(me.id, await sha256(tokNow)),
  ]);
  if (u.must_change_pw === 1 && me.role === 'client' && ctx) {
    ctx.waitUntil(sendAlert(env, `${me.name} activated their Tickets login`,
      `${me.name} (${me.email}) logged in and set a password at ${new Date().toISOString()}.`, '👋 ', 'signup').catch(() => {}));
  }
  return json({ ok: true });
}

// ---------- tickets ----------
// Returns the WHERE fragment + binds that scope a query to what `me` may see.
function scope(me, alias = 't') {
  if (me.role === 'staff') return { sql: '1=1', binds: [] };
  // internal = 1 tickets (staff-only imports, e.g. the GreenJobs tracker) never reach a client session.
  return { sql: `${alias}.tenant_id = ? AND ${alias}.internal = 0`, binds: [me.tenant_id] };
}

async function loadTicket(env, me, id) {
  if (!/^\d{1,9}$/.test(String(id))) throw new HttpError(404, 'Ticket not found.');
  const s = scope(me);
  const t = await env.DB.prepare(
    `SELECT t.*, tn.slug AS tenant_slug, tn.name AS tenant_name, u.name AS reporter_name
     FROM tickets t JOIN tenants tn ON tn.id = t.tenant_id JOIN users u ON u.id = t.reporter_id
     WHERE t.id = ? AND ${s.sql}`).bind(Number(id), ...s.binds).first();
  // Same answer for "does not exist" and "belongs to another client".
  if (!t) throw new HttpError(404, 'Ticket not found.');
  // Staff-only layer: internal notes, evidence, rulings. Never sent to a client session.
  if (me.role !== 'staff') { delete t.staff_notes; delete t.external_key; delete t.internal; }
  return t;
}

// Two kinds only: 'bug' (shown as "Problem") and 'suggestion' (ideas and feedback).
const SEV_WORD = { S1: 'Critical', S2: 'High', S3: 'Medium', S4: 'Low' };
const PRI_WORD = { P0: 'Urgent', P1: 'Today', P2: 'This week', P3: 'When possible' };
function validateTicket(b, isStaff) {
  const type = oneOf(b.type, NEW_TYPES, 'Type');
  const out = { type, title: str(b.title, 'Title', 5, 150), page_url: str(b.page_url || '', 'Page link', 0, 500),
    affected: '', workaround: '', expected: '', actual: '' };
  if (type === 'bug') {
    out.severity = oneOf(b.severity, SEVERITIES, 'How serious');
    out.priority = oneOf(b.priority, PRIORITIES, 'How urgent');
    out.impact = str(b.impact, 'Impact', 15, 3000);
    out.steps = str(b.steps, 'Steps to see it', 10, 5000);
    out.acceptance = str(b.acceptance, 'Done when', 10, 3000);
    if (!isStaff && PRIORITIES.indexOf(out.priority) < MAX_PRIORITY[out.severity])
      bad(`"${PRI_WORD[out.priority]}" is too urgent for a ${SEV_WORD[out.severity]} problem. ` +
        'Urgent is only for Critical problems; Today needs Critical or High.');
  } else {
    out.severity = 'S4'; out.priority = 'P3';
    out.steps = str(b.steps, 'Your idea', 10, 5000);
    out.impact = str(b.impact, 'Why it helps', 10, 3000);
    out.acceptance = '';
  }
  return out;
}

async function createTicket(req, env, me, ctx) {
  const b = await readBody(req);
  const v = validateTicket(b, me.role === 'staff');
  let tenantId = me.tenant_id;
  if (me.role === 'staff') {
    tenantId = Number(b.tenant_id);
    if (!Number.isInteger(tenantId)) bad('Choose a client.');
    const ok = await env.DB.prepare('SELECT id FROM tenants WHERE id = ?').bind(tenantId).first();
    if (!ok) bad('Choose a client.');
  }
  // Per-client number; UNIQUE(tenant_id, number) guards a race, so retry once.
  let res;
  for (let attempt = 0; attempt < 3 && !res; attempt++) {
    try {
      res = await env.DB.prepare(
        `INSERT INTO tickets (tenant_id, number, type, title, severity, priority, impact, affected, workaround, steps, expected, actual, acceptance, page_url, reporter_id)
         VALUES (?, (SELECT COALESCE(MAX(number),0)+1 FROM tickets WHERE tenant_id = ? AND number > 0), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id`)
        .bind(tenantId, tenantId, v.type, v.title, v.severity, v.priority, v.impact, v.affected, v.workaround, v.steps, v.expected, v.actual, v.acceptance, v.page_url, me.id).first();
    } catch (e) { if (attempt === 2 || !String(e).includes('UNIQUE')) throw e; }
  }
  const t = await loadTicket(env, me, res.id);
  ctx.waitUntil(notify(env, req, t, t.type === 'bug' ? 'New problem' : 'New suggestion', `${t.impact}`, me));
  return json({ id: t.id, key: ticketKey(t) }, 201);
}

// Sort whitelist: the browser sends a key; only these fixed SQL expressions ever reach ORDER BY.
const SORTS = {
  id: ['t.number'], title: ['lower(t.title)'], priority: ['t.priority'],
  status: [`CASE t.status WHEN 'new' THEN 0 WHEN 'in_progress' THEN 1 WHEN 'need_info' THEN 2 WHEN 'resolved' THEN 3 WHEN 'closed' THEN 4 ELSE 5 END`],
  due: [`CASE WHEN t.due_date = '' THEN 1 ELSE 0 END`, 't.due_date'], reporter: ['lower(u.name)'],
  assignee: [`CASE WHEN t.owner = '' THEN 1 ELSE 0 END`, 'lower(t.owner)'], updated: ['t.updated_at'],
};
const DONE_SQL = `t.status IN ('resolved','closed','wont_fix')`;
// An assignee (free-text owner) may be written as a full name or a first name.
const nameForms = (n) => { const f = String(n || '').trim().toLowerCase(); return [f, f.split(/\s+/)[0]]; };

// Filters shared by the list and the dashboard. Every value is bound, never spliced into SQL.
function ticketFilters(url, me, { withStatus = true } = {}) {
  const s = scope(me);
  const where = [s.sql]; const binds = [...s.binds];
  const p = url.searchParams;
  if (withStatus) {
    const st = p.get('status') || 'open';
    if (st === 'open') where.push(`t.status IN (${OPEN_STATUSES.map(() => '?').join(',')})`), binds.push(...OPEN_STATUSES);
    else if (st === 'done') where.push(DONE_SQL);
  }
  const ty = p.get('type');
  if (ty === 'bug') where.push(`t.type IN ('bug','defect')`);
  else if (ty === 'suggestion') where.push(`t.type IN ('suggestion','feedback')`);
  const tn = p.get('tenant');
  if (me.role === 'staff' && tn && /^\d+$/.test(tn)) where.push('t.tenant_id = ?'), binds.push(Number(tn));
  // Raised by: 'me' or a user id (legacy mine=1 still works).
  const rep = p.get('reporter') || (p.get('mine') === '1' ? 'me' : '');
  if (rep === 'me') where.push('t.reporter_id = ?'), binds.push(me.id);
  else if (/^\d{1,9}$/.test(rep)) where.push('t.reporter_id = ?'), binds.push(Number(rep));
  // Assignee: 'me', 'none', or a person's name (owner is free text).
  const asg = (p.get('assignee') || '').slice(0, 80).trim();
  if (asg === 'none') where.push(`t.owner = ''`);
  else if (asg) { const [full, first] = nameForms(asg === 'me' ? me.name : asg); where.push('lower(trim(t.owner)) IN (?, ?)'), binds.push(full, first); }
  // Search: ticket ID (GRE-17, GRE-INT-17, INT-17, 17), external key (B2) or title text, case-insensitive.
  const q = (p.get('q') || '').slice(0, 100).trim();
  if (q) {
    const or = [`lower(t.title) LIKE ? ESCAPE '\\'`], ob = [`%${q.toLowerCase().replace(/[\\%_]/g, (c) => '\\' + c)}%`];
    const m = q.match(/^(?:[a-z]{1,3}-)?(int-)?(\d{1,9})$/i);
    if (m) or.push('t.number = ?'), ob.push(m[1] ? -Number(m[2]) : Number(m[2]));
    or.push('lower(t.external_key) = ?'), ob.push(q.toLowerCase());
    where.push(`(${or.join(' OR ')})`), binds.push(...ob);
  }
  return { where, binds };
}

async function queryList(url, me, env, full = false) {
  const { where, binds } = ticketFilters(url, me);
  const key = url.searchParams.get('sort');
  const dir = url.searchParams.get('dir') === 'desc' ? 'DESC' : 'ASC';
  const order = Object.hasOwn(SORTS, key)
    ? [...SORTS[key], 't.id'].map((e) => `${e} ${dir}`).join(', ')
    : `CASE WHEN ${DONE_SQL} THEN 1 ELSE 0 END, t.priority, t.updated_at DESC`;
  const rows = await env.DB.prepare(
    `SELECT ${full ? 't.*,' : `t.id, t.number, t.type, t.title, t.severity, t.priority, t.status, t.created_at, t.updated_at, t.owner, t.due_date, t.reporter_id,
            t.external_key,`} tn.slug AS tenant_slug, tn.name AS tenant_name, u.name AS reporter_name
     FROM tickets t JOIN tenants tn ON tn.id = t.tenant_id JOIN users u ON u.id = t.reporter_id WHERE ${where.join(' AND ')}
     ORDER BY ${order} LIMIT 500`)
    .bind(...binds).all();
  return rows.results.map((r) => {
    const o = { ...r, key: ticketKey(r) };
    if (me.role !== 'staff') { delete o.external_key; delete o.staff_notes; delete o.internal; }
    return o;
  });
}

async function listTickets(req, env, me) {
  return json(await queryList(new URL(req.url), me, env));
}

// People a viewer can filter by: the tenant's active users plus Prodcraft staff, and assignee names in use.
async function listPeople(req, env, me) {
  const url = new URL(req.url);
  const tn = me.role === 'staff' ? url.searchParams.get('tenant') : String(me.tenant_id);
  const tid = tn && /^\d+$/.test(tn) ? Number(tn) : null;
  const users = await env.DB.prepare(
    `SELECT id, name FROM users WHERE disabled = 0 AND (role = 'staff' OR ${tid == null ? '1=1' : 'tenant_id = ?'}) ORDER BY lower(name)`)
    .bind(...(tid == null ? [] : [tid])).all();
  const f = ticketFilters(new URL('http://x/?status=all' + (tid != null ? `&tenant=${tid}` : '')), me);
  const owners = await env.DB.prepare(
    `SELECT DISTINCT trim(t.owner) AS name FROM tickets t WHERE ${f.where.join(' AND ')} AND t.owner != '' ORDER BY lower(trim(t.owner))`)
    .bind(...f.binds).all();
  return json({ users: users.results, assignees: owners.results.map((r) => r.name) });
}

// Progress dashboard. Same scope() + filters as the list, so a client's counts never include staff-only rows.
async function dashboard(req, env, me) {
  const resp = await dashboardData(req, env, me);
  if (!new URL(req.url).pathname.endsWith('.csv')) return json(resp);
  const r = resp; const rows = [];
  for (const [k, v] of Object.entries(r.status)) rows.push({ Section: 'Status', Item: k, Count: v });
  rows.push({ Section: 'Summary', Item: 'total', Count: r.total }, { Section: 'Summary', Item: 'pct_closed', Count: r.pct_closed }, { Section: 'Summary', Item: 'overdue', Count: r.overdue });
  for (const [k, v] of Object.entries(r.by_priority)) rows.push({ Section: 'Priority', Item: k, Open: v.open, Closed: v.done });
  for (const [k, v] of Object.entries(r.by_assignee)) rows.push({ Section: 'Assignee', Item: k, Open: v.open, Closed: v.done });
  for (const d of r.closed_per_day) rows.push({ Section: 'Closed per day', Item: d.date, Count: d.n });
  return csvResponse(csv(rows, ['Section', 'Item', 'Count', 'Open', 'Closed']), `prodcraft-dashboard-${new Date().toISOString().slice(0, 10)}.csv`);
}

async function dashboardData(req, env, me) {
  const url = new URL(req.url);
  const { where, binds } = ticketFilters(url, me, { withStatus: false });
  const rows = (await env.DB.prepare(
    `SELECT t.status, t.priority, t.owner, t.due_date, COALESCE(t.closed_at, t.resolved_at, t.updated_at) AS done_at
     FROM tickets t JOIN users u ON u.id = t.reporter_id WHERE ${where.join(' AND ')}`).bind(...binds).all()).results;
  const today = new Date().toISOString().slice(0, 10);
  const out = { total: rows.length, status: { new: 0, in_progress: 0, need_info: 0, done: 0 }, pct_closed: 0, overdue: 0,
    by_priority: {}, by_assignee: {}, closed_per_day: [] };
  for (const p of PRIORITIES) out.by_priority[p] = { open: 0, done: 0 };
  const perDay = {};
  for (let i = 13; i >= 0; i--) perDay[new Date(Date.now() - i * 86400000).toISOString().slice(0, 10)] = 0;
  for (const r of rows) {
    const done = !OPEN_STATUSES.includes(r.status); const k = done ? 'done' : 'open';
    if (done) out.status.done++; else out.status[r.status]++;
    if (out.by_priority[r.priority]) out.by_priority[r.priority][k]++;
    const who = (r.owner || '').trim() || 'Unassigned';
    (out.by_assignee[who] ||= { open: 0, done: 0 })[k]++;
    if (!done && r.due_date && r.due_date < today) out.overdue++;
    const day = done && r.done_at ? String(r.done_at).slice(0, 10) : null;
    if (day && day in perDay) perDay[day]++;
  }
  out.pct_closed = rows.length ? Math.round((out.status.done / rows.length) * 100) : 0;
  out.closed_per_day = Object.entries(perDay).map(([date, n]) => ({ date, n }));
  return out;
}

async function getTicket(env, me, id) {
  const t = await loadTicket(env, me, id);
  const c = await env.DB.prepare(
    `SELECT c.id, c.kind, c.body, c.created_at, u.name AS author, u.role AS author_role
     FROM comments c LEFT JOIN users u ON u.id = c.user_id WHERE c.ticket_id = ? ORDER BY c.id`).bind(t.id).all();
  const f = await env.DB.prepare(
    `SELECT a.id, a.name, a.mime, a.size, a.created_at, a.user_id, u.name AS author FROM attachments a LEFT JOIN users u ON u.id = a.user_id
     WHERE a.ticket_id = ? AND a.status = 'ready' ORDER BY a.id`).bind(t.id).all();
  const files = f.results.map(({ user_id, ...r }) => ({ ...r, can_delete: me.role === 'staff' || user_id === me.id }));
  return json({ ...t, key: ticketKey(t), gates: JSON.parse(t.gates || '{}'), comments: c.results, files });
}

async function addComment(req, env, me, id, ctx) {
  const t = await loadTicket(env, me, id);
  const b = await readBody(req);
  const body = str(b.body, 'Comment', 1, 5000);
  const stmts = [
    env.DB.prepare('INSERT INTO comments (ticket_id, user_id, body) VALUES (?, ?, ?)').bind(t.id, me.id, body),
    env.DB.prepare('UPDATE tickets SET updated_at = ? WHERE id = ?').bind(nowIso(), t.id),
  ];
  if (me.role === 'staff' && !t.first_response_at)
    stmts.push(env.DB.prepare('UPDATE tickets SET first_response_at = ? WHERE id = ?').bind(nowIso(), t.id));
  await env.DB.batch(stmts);
  if (me.role === 'client') ctx.waitUntil(notify(env, req, t, 'New comment', body, me));
  return json({ ok: true });
}

// ---------- attachments ----------
// Kept in D1 as 1 MiB chunks (R2 is not enabled on the account; D1 rows max out near 2 MB).
// The browser uploads chunk by chunk so every request stays small. Only people who can see the
// ticket can see its files; anything that is not a plain image is served as a download.
const CHUNK = 1024 * 1024;
const MAX_FILE = 25 * 1024 * 1024;
const MAX_FILES_PER_TICKET = 30;
const STORE_CAP = 400 * 1024 * 1024; // the free D1 database holds 500 MB; leave room for tickets
const INLINE_IMG = ['image/png', 'image/jpeg', 'image/gif', 'image/webp'];
const mb = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

function cleanName(v) {
  let n = typeof v === 'string' ? v : '';
  n = n.replace(/[\u0000-\u001f\u007f/\\]/g, '_').replace(/\s+/g, ' ').trim().slice(-120);
  return n || 'file';
}

async function loadFile(env, me, aid) {
  if (!/^\d{1,9}$/.test(String(aid))) throw new HttpError(404, 'File not found.');
  const s = scope(me);
  const a = await env.DB.prepare(
    `SELECT a.* FROM attachments a JOIN tickets t ON t.id = a.ticket_id WHERE a.id = ? AND ${s.sql}`).bind(Number(aid), ...s.binds).first();
  if (!a) throw new HttpError(404, 'File not found.');
  return a;
}

async function startUpload(req, env, me, id, ctx) {
  const t = await loadTicket(env, me, id);
  const b = await readBody(req);
  const name = cleanName(b.name);
  const size = Number(b.size);
  if (!Number.isInteger(size) || size < 1) bad(`"${name}" is empty.`);
  if (size > MAX_FILE) bad(`"${name}" is ${mb(size)}; the limit is 25 MB. Please trim it, or share a link to it in a comment.`);
  const mime = typeof b.mime === 'string' && /^[\w.+-]{1,40}\/[\w.+-]{1,60}$/.test(b.mime) ? b.mime.toLowerCase() : 'application/octet-stream';
  // Purge uploads abandoned more than a day ago.
  await env.DB.batch([
    env.DB.prepare(`DELETE FROM attachment_chunks WHERE attachment_id IN (SELECT id FROM attachments WHERE status = 'uploading' AND created_at < datetime('now','-1 day'))`),
    env.DB.prepare(`DELETE FROM attachments WHERE status = 'uploading' AND created_at < datetime('now','-1 day')`),
  ]);
  const n = await env.DB.prepare(`SELECT COUNT(*) AS n FROM attachments WHERE ticket_id = ? AND status != 'deleted'`).bind(t.id).first();
  if (n.n >= MAX_FILES_PER_TICKET) bad(`This ticket already has ${MAX_FILES_PER_TICKET} files. Please put more on a new ticket.`);
  const tot = await env.DB.prepare(`SELECT COALESCE(SUM(size),0) AS s FROM attachments WHERE status != 'deleted'`).first();
  if (tot.s + size > STORE_CAP) {
    ctx.waitUntil(sendAlert(env, 'Prodcraft Tickets: file storage is full',
      `${me.name} could not attach "${name}" (${mb(size)}) to ${ticketKey(t)}: stored files total ${mb(tot.s)} of the ${mb(STORE_CAP)} cap. ` +
      'Remove old files or move attachments to R2.', '⚠️ ', 'storage'));
    bad('File storage is full right now. Prodcraft has been alerted; please email the file to Prodcraft for now.');
  }
  const chunks = Math.ceil(size / CHUNK);
  const r = await env.DB.prepare(
    `INSERT INTO attachments (ticket_id, user_id, name, mime, size, chunks) VALUES (?, ?, ?, ?, ?, ?) RETURNING id`)
    .bind(t.id, me.id, name, mime, size, chunks).first();
  return json({ id: r.id, chunk_size: CHUNK, chunks }, 201);
}

async function putChunk(req, env, me, aid, url) {
  const a = await loadFile(env, me, aid);
  if (a.user_id !== me.id || a.status !== 'uploading') bad('This upload is closed. Please add the file again.');
  const i = Number(url.searchParams.get('i'));
  if (!Number.isInteger(i) || i < 0 || i >= a.chunks) bad('Bad file part.');
  const want = i < a.chunks - 1 ? CHUNK : a.size - CHUNK * (a.chunks - 1);
  const len = Number(req.headers.get('content-length'));
  if (len && len !== want) bad('File part has the wrong size. Please try again.');
  const buf = await req.arrayBuffer();
  if (buf.byteLength !== want) bad('File part has the wrong size. Please try again.');
  await env.DB.prepare('INSERT OR REPLACE INTO attachment_chunks (attachment_id, idx, data) VALUES (?, ?, ?)').bind(a.id, i, buf).run();
  return json({ ok: true });
}

async function finishUpload(req, env, me, aid, ctx) {
  const a = await loadFile(env, me, aid);
  if (a.user_id !== me.id) throw new HttpError(404, 'File not found.');
  if (a.status === 'ready') return json({ ok: true });
  if (a.status !== 'uploading') bad('This upload is closed. Please add the file again.');
  const c = await env.DB.prepare('SELECT COUNT(*) AS n, COALESCE(SUM(length(data)),0) AS s FROM attachment_chunks WHERE attachment_id = ?').bind(a.id).first();
  if (c.n !== a.chunks || c.s !== a.size) bad(`"${a.name}" did not finish uploading. Please add it again.`);
  const t = await loadTicket(env, me, a.ticket_id);
  const ev = `${me.name} attached ${a.name} (${mb(a.size)}).`;
  await env.DB.batch([
    env.DB.prepare(`UPDATE attachments SET status = 'ready' WHERE id = ?`).bind(a.id),
    env.DB.prepare(`INSERT INTO comments (ticket_id, user_id, kind, body) VALUES (?, ?, 'event', ?)`).bind(t.id, me.id, ev),
    env.DB.prepare('UPDATE tickets SET updated_at = ? WHERE id = ?').bind(nowIso(), t.id),
  ]);
  if (me.role === 'client') ctx.waitUntil(notify(env, req, t, 'New file', ev, me));
  return json({ ok: true });
}

async function downloadFile(env, me, aid, url, ctx) {
  const a = await loadFile(env, me, aid);
  if (a.status !== 'ready') throw new HttpError(404, 'File not found.');
  const img = INLINE_IMG.includes(a.mime);
  const inline = img && url.searchParams.get('dl') !== '1';
  const { readable, writable } = new FixedLengthStream(a.size);
  ctx.waitUntil((async () => {
    const w = writable.getWriter();
    try {
      for (let i = 0; i < a.chunks; i++) {
        const r = await env.DB.prepare('SELECT data FROM attachment_chunks WHERE attachment_id = ? AND idx = ?').bind(a.id, i).first();
        if (!r) throw new Error(`missing part ${i} of file ${a.id}`);
        await w.write(new Uint8Array(r.data));
      }
      await w.close();
    } catch (e) { console.error('DOWNLOAD FAILED', e && e.message); await w.abort(e).catch(() => {}); }
  })());
  const ascii = a.name.replace(/[^\x20-\x7e]/g, '_').replace(/["\\]/g, '_');
  return new Response(readable, { headers: {
    'content-type': img ? a.mime : 'application/octet-stream',
    'content-disposition': `${inline ? 'inline' : 'attachment'}; filename="${ascii}"; filename*=UTF-8''${encodeURIComponent(a.name)}`,
    'cache-control': 'private, max-age=86400',
  } });
}

async function deleteFile(env, me, aid) {
  const a = await loadFile(env, me, aid);
  if (a.status === 'deleted') return json({ ok: true });
  if (me.role !== 'staff' && a.user_id !== me.id) throw new HttpError(403, 'Only the person who added a file, or Prodcraft, can remove it.');
  await env.DB.batch([
    env.DB.prepare('DELETE FROM attachment_chunks WHERE attachment_id = ?').bind(a.id),
    env.DB.prepare(`UPDATE attachments SET status = 'deleted' WHERE id = ?`).bind(a.id),
    ...(a.status === 'ready' ? [env.DB.prepare(`INSERT INTO comments (ticket_id, user_id, kind, body) VALUES (?, ?, 'event', ?)`).bind(a.ticket_id, me.id, `${me.name} removed ${a.name}.`)] : []),
  ]);
  return json({ ok: true });
}

const LABEL = { new: 'New', in_progress: 'In progress', need_info: 'Needs your input',
  resolved: 'Fixed - please check', closed: 'Closed', wont_fix: 'Not doing' };
const GATE_LABEL = { fix_deployed: 'Fixed', tested: 'Tested by Prodcraft', client_verified: 'Confirmed by you' };

async function updateTicket(req, env, me, id, ctx) {
  const t = await loadTicket(env, me, id);
  const b = await readBody(req);
  const gates = JSON.parse(t.gates || '{}');
  const events = []; const sets = {}; const now = nowIso();

  if (me.role === 'client') {
    // Clients can only verify-and-close a resolved ticket, or reopen one.
    if (b.action === 'verify') {
      if (t.status !== 'resolved') bad('Only a resolved ticket can be confirmed.');
      gates.client_verified = 1; sets.status = 'closed'; sets.closed_at = now;
      events.push(`${me.name} confirmed the fix and closed the ticket.`);
    } else if (b.action === 'reopen') {
      if (!['resolved', 'closed'].includes(t.status)) bad('Only a resolved or closed ticket can be reopened.');
      const why = str(b.reason, 'Reason for reopening', 5, 3000);
      delete gates.client_verified; delete gates.tested;
      sets.status = 'in_progress'; sets.resolved_at = null; sets.closed_at = null;
      events.push(`${me.name} reopened the ticket: ${why}`);
    } else bad('Unknown action.');
  } else {
    if (b.gates && typeof b.gates === 'object') {
      for (const g of GATES) {
        const want = b.gates[g] ? 1 : 0; const had = gates[g] ? 1 : 0;
        if (want !== had) { if (want) gates[g] = 1; else delete gates[g]; events.push(`${want ? '✓' : '✗'} ${GATE_LABEL[g]}`); }
      }
    }
    for (const [f, list] of [['severity', SEVERITIES], ['priority', PRIORITIES]]) {
      if (b[f] && b[f] !== t[f]) { oneOf(b[f], list, f); sets[f] = b[f]; const W = f === 'severity' ? SEV_WORD : PRI_WORD; events.push(`Prodcraft changed ${f === 'severity' ? 'how serious' : 'how urgent'}: ${W[t[f]]} → ${W[b[f]]}.`); }
    }
    if (b.status && b.status !== t.status) {
      oneOf(b.status, STATUSES, 'Status');
      if (b.status === 'resolved') {
        const missing = ['fix_deployed', 'tested'].filter((g) => !gates[g]);
        if (missing.length) bad(`Tick ${missing.map((g) => `"${GATE_LABEL[g]}"`).join(' and ')} first.`);
        sets.resolved_at = now;
      }
      if (b.status === 'closed' && t.status !== 'resolved') bad('Only a fixed ticket can be closed.');
      if (b.status === 'closed' && !gates.client_verified) bad('Close needs the client to confirm (or tick "Confirmed by you" when they confirm by email).');
      if (b.status === 'closed' || b.status === 'wont_fix') sets.closed_at = now;
      if (OPEN_STATUSES.includes(b.status)) { sets.resolved_at = null; sets.closed_at = null; }
      sets.status = b.status;
      events.push(`Status: ${LABEL[t.status]} → ${LABEL[b.status]}.`);
    }
    if (events.length && !t.first_response_at) sets.first_response_at = now;
  }
  if (!events.length) return json({ ok: true, changed: false });
  sets.gates = JSON.stringify(gates); sets.updated_at = now;
  const cols = Object.keys(sets);
  const stmts = [env.DB.prepare(`UPDATE tickets SET ${cols.map((c) => `${c} = ?`).join(', ')} WHERE id = ?`).bind(...cols.map((c) => sets[c]), t.id)];
  for (const e of events) stmts.push(env.DB.prepare(`INSERT INTO comments (ticket_id, user_id, kind, body) VALUES (?, ?, 'event', ?)`).bind(t.id, me.id, e));
  await env.DB.batch(stmts);
  if (me.role === 'client') ctx.waitUntil(notify(env, req, t, b.action === 'verify' ? 'Client verified fix' : 'Client reopened', events.join(' '), me));
  return json({ ok: true, changed: true });
}

// ---------- export + weekly report ----------
function csvCell(v) {
  let s = v == null ? '' : String(v);
  if (/^[=+\-@\t\r]/.test(s)) s = "'" + s; // stop spreadsheet formula injection
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}
function csv(rows, cols) {
  return '﻿' + [cols.map(csvCell).join(','), ...rows.map((r) => cols.map((c) => csvCell(r[c])).join(','))].join('\r\n');
}
function csvResponse(body, name) {
  return new Response(body, { headers: { 'content-type': 'text/csv; charset=utf-8', 'content-disposition': `attachment; filename="${name}"`, 'cache-control': 'no-store' } });
}

async function scopedTickets(req, env, me) {
  const url = new URL(req.url);
  const s = scope(me); const where = [s.sql]; const binds = [...s.binds];
  const tn = url.searchParams.get('tenant');
  if (me.role === 'staff' && tn && /^\d+$/.test(tn)) where.push('t.tenant_id = ?'), binds.push(Number(tn));
  const r = await env.DB.prepare(
    `SELECT t.*, tn.slug AS tenant_slug, tn.name AS tenant_name, u.name AS reporter_name
     FROM tickets t JOIN tenants tn ON tn.id = t.tenant_id JOIN users u ON u.id = t.reporter_id
     WHERE ${where.join(' AND ')} ORDER BY t.tenant_id, t.number`).bind(...binds).all();
  return r.results;
}

async function exportCsv(req, env, me) {
  const isProblem = (t) => t.type === 'bug' || t.type === 'defect';
  const url = new URL(req.url);
  // list=1: exactly what the list shows (search, filters, sort); otherwise every ticket the viewer may see.
  const src = url.searchParams.get('list') === '1' ? await queryList(url, me, env, true) : await scopedTickets(req, env, me);
  const rows = src.map((t) => ({
    ID: ticketKey(t), Client: t.tenant_name, Type: isProblem(t) ? 'Problem' : 'Suggestion', Title: t.title,
    'How serious': isProblem(t) ? SEV_WORD[t.severity] : '', 'How urgent': isProblem(t) ? PRI_WORD[t.priority] : '',
    Status: LABEL[t.status] || t.status, Impact: t.impact, 'Steps / idea': t.steps, 'Done when': t.acceptance,
    'Page link': t.page_url, 'Reported by': t.reporter_name, Reported: t.created_at, 'First reply': t.first_response_at || '',
    Fixed: t.resolved_at || '', Closed: t.closed_at || '', Assignee: t.owner || '', Due: t.due_date || '' }));
  const cols = rows.length ? Object.keys(rows[0]) : ['ID'];
  return csvResponse(csv(rows, cols), `prodcraft-tickets-${new Date().toISOString().slice(0, 10)}.csv`);
}

const toDate = (s) => (s ? new Date(s.replace(' ', 'T') + 'Z') : null);
const hours = (a, b) => (b - a) / 36e5;
function median(a) { if (!a.length) return null; const s = [...a].sort((x, y) => x - y); const m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; }
function weekStart(d) { const x = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate())); x.setUTCDate(x.getUTCDate() - ((x.getUTCDay() + 6) % 7)); return x; }

async function weeklyReport(req, env, me) {
  const tickets = await scopedTickets(req, env, me);
  const weeks = []; const ws = weekStart(new Date());
  for (let i = 11; i >= 0; i--) { const s = new Date(ws); s.setUTCDate(s.getUTCDate() - 7 * i); weeks.push(s); }
  const rows = weeks.map((s) => {
    const e = new Date(s); e.setUTCDate(e.getUTCDate() + 7);
    const inW = (d) => d && d >= s && d < e;
    const opened = tickets.filter((t) => inW(toDate(t.created_at)));
    const resolved = tickets.filter((t) => inW(toDate(t.resolved_at)));
    const openAtEnd = tickets.filter((t) => { const c = toDate(t.created_at); const r = toDate(t.resolved_at) || toDate(t.closed_at); return c < e && (!r || r >= e); });
    const resp = opened.filter((t) => t.first_response_at).map((t) => hours(toDate(t.created_at), toDate(t.first_response_at)));
    const fix = resolved.map((t) => hours(toDate(t.created_at), toDate(t.resolved_at)));
    const r1 = (x) => (x == null ? '' : Math.round(x * 10) / 10);
    return {
      week_of: s.toISOString().slice(0, 10), opened: opened.length,
      urgent_opened: opened.filter((t) => t.priority === 'P0' || t.priority === 'P1').length,
      resolved: resolved.length, open_at_week_end: openAtEnd.length,
      median_first_response_h: r1(median(resp)), median_time_to_resolve_h: r1(median(fix)),
    };
  });
  const url = new URL(req.url);
  if (url.pathname.endsWith('.csv')) {
    const head = { week_of: 'Week of', opened: 'New tickets', urgent_opened: 'Urgent or Today', resolved: 'Fixed',
      open_at_week_end: 'Still open', median_first_response_h: 'Typical first reply (hours)', median_time_to_resolve_h: 'Typical time to fix (hours)' };
    const out = rows.map((r) => Object.fromEntries(Object.entries(r).map(([k, v]) => [head[k], v])));
    return csvResponse(csv(out, Object.values(head)), `prodcraft-weekly-report-${new Date().toISOString().slice(0, 10)}.csv`);
  }
  return json(rows);
}

// ---------- staff admin ----------
async function admin(req, env, me, path) {
  if (me.role !== 'staff') throw new HttpError(403, 'Not allowed.');
  if (path === '/api/tenants' && req.method === 'GET')
    return json((await env.DB.prepare('SELECT id, slug, name FROM tenants ORDER BY name').all()).results);
  if (path === '/api/tenants' && req.method === 'POST') {
    const b = await readBody(req);
    const name = str(b.name, 'Client name', 2, 80);
    const slug = str(b.slug, 'Link name', 2, 30).toLowerCase();
    if (!/^[a-z0-9-]+$/.test(slug)) bad('Link name: lowercase letters, numbers and dashes only.');
    await env.DB.prepare('INSERT INTO tenants (slug, name) VALUES (?, ?) ON CONFLICT(slug) DO NOTHING').bind(slug, name).run();
    return json({ ok: true });
  }
  if (path === '/api/users' && req.method === 'GET')
    return json((await env.DB.prepare(
      `SELECT u.id, u.email, u.name, u.role, u.disabled, u.must_change_pw, t.name AS tenant_name, t.slug AS tenant_slug
       FROM users u LEFT JOIN tenants t ON t.id = u.tenant_id ORDER BY u.role DESC, t.name, u.name`).all()).results);
  if (path === '/api/users' && req.method === 'POST') {
    const b = await readBody(req);
    const name = str(b.name, 'Name', 2, 80);
    const email = str(b.email, 'Email', 5, 200).toLowerCase();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) bad('Email looks wrong.');
    const role = b.role === 'staff' ? 'staff' : 'client';
    let tenantId = null;
    if (role === 'client') {
      tenantId = Number(b.tenant_id);
      if (!Number.isInteger(tenantId)) bad('Choose a client.');
      if (!(await env.DB.prepare('SELECT id FROM tenants WHERE id = ?').bind(tenantId).first())) bad('Choose a client.');
    }
    if (await env.DB.prepare('SELECT id FROM users WHERE email = ?').bind(email).first()) bad('A user with that email already exists.');
    const pw = genPassword(); const salt = randHex(16);
    await env.DB.prepare('INSERT INTO users (tenant_id, email, name, role, pw_hash, pw_salt) VALUES (?, ?, ?, ?, ?, ?)')
      .bind(tenantId, email, name, role, await pbkdf2(pw, salt), salt).run();
    return json({ ok: true, password: pw });
  }
  const m = path.match(/^\/api\/users\/(\d+)\/(reset|disable|enable)$/);
  if (m && req.method === 'POST') {
    const uid = Number(m[1]);
    if (uid === me.id) bad('Use "Change password" for your own account.');
    if (m[2] === 'reset') {
      const pw = genPassword(); const salt = randHex(16);
      await env.DB.batch([
        env.DB.prepare('UPDATE users SET pw_hash = ?, pw_salt = ?, must_change_pw = 1 WHERE id = ?').bind(await pbkdf2(pw, salt), salt, uid),
        env.DB.prepare('DELETE FROM sessions WHERE user_id = ?').bind(uid),
      ]);
      return json({ ok: true, password: pw });
    }
    const dis = m[2] === 'disable' ? 1 : 0;
    const stmts = [env.DB.prepare('UPDATE users SET disabled = ? WHERE id = ?').bind(dis, uid)];
    if (dis) stmts.push(env.DB.prepare('DELETE FROM sessions WHERE user_id = ?').bind(uid));
    await env.DB.batch(stmts);
    return json({ ok: true });
  }
  throw new HttpError(404, 'Not found.');
}

// ---------- notifications (fail loud: each channel reports the other's failure) ----------
async function notify(env, req, t, what, detail, me) {
  const link = `${new URL(req.url).origin}/t/${t.id}`;
  const isProblem = t.type === 'bug' || t.type === 'defect';
  const head = `${what}: ${ticketKey(t)}${isProblem ? ` [${SEV_WORD[t.severity]} / ${PRI_WORD[t.priority]}]` : ''} from ${t.tenant_name}`;
  const text = `${head}\n${t.title}\n\n${String(detail).slice(0, 1500)}\n\nBy: ${me.name}\n${link}`;
  await sendAlert(env, `${t.priority === 'P0' ? '🚨 ' : ''}${head}`, text, t.priority === 'P0' ? '🚨 ' : '🎫 ', ticketKey(t));
}

// Sends one alert to the operator by email and Telegram; each channel reports the other's failure.
async function sendAlert(env, subject, text, icon, tag) {
  const errs = [];
  let emailed = false;
  if (env.SMTP_USER && env.SMTP_PASS && env.NOTIFY_EMAIL) {
    // Free path: the operator's own Gmail account over SMTP (app password), to the operator only.
    try {
      await WorkerMailer.send(
        { host: 'smtp.gmail.com', port: 465, secure: true, authType: 'plain', credentials: { username: env.SMTP_USER, password: env.SMTP_PASS } },
        { from: { name: 'Prodcraft Tickets', email: env.SMTP_USER }, to: { email: env.NOTIFY_EMAIL }, subject, text });
      emailed = true;
    } catch (e) { errs.push(`email ${e.message}`); }
  } else if (env.RESEND_API_KEY && env.NOTIFY_EMAIL) {
    try {
      const r = await fetch('https://api.resend.com/emails', {
        method: 'POST',
        headers: { authorization: `Bearer ${env.RESEND_API_KEY}`, 'content-type': 'application/json' },
        body: JSON.stringify({ from: env.MAIL_FROM, to: [env.NOTIFY_EMAIL], subject, text }),
      });
      if (r.ok) emailed = true; else errs.push(`email HTTP ${r.status}`);
    } catch (e) { errs.push(`email ${e.message}`); }
  } else errs.push('email not configured');
  let tg = false;
  if (env.TELEGRAM_BOT_TOKEN && env.TELEGRAM_CHAT_ID) {
    try {
      const r = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ chat_id: env.TELEGRAM_CHAT_ID, text: icon + text + (errs.length ? `\n\n⚠️ ${errs.join('; ')}` : ''), disable_web_page_preview: true }),
      });
      tg = r.ok; if (!r.ok) errs.push(`telegram HTTP ${r.status}`);
    } catch (e) { errs.push(`telegram ${e.message}`); }
  } else errs.push('telegram not configured');
  if (!tg && !emailed) console.error('NOTIFY FAILED', tag, errs.join('; '));
  else console.log('NOTIFY', tag, `email=${emailed} telegram=${tg}`, errs.join('; '));
}

// "Forgot password": alerts Prodcraft, who resets it in Clients & logins. Same reply whether or
// not the email exists, so nobody can probe which emails have accounts.
async function forgotPassword(req, env, ctx) {
  const b = await readBody(req);
  const email = typeof b.email === 'string' ? b.email.trim().toLowerCase().slice(0, 200) : '';
  const ip = req.headers.get('cf-connecting-ip') || 'local';
  const since = new Date(Date.now() - 15 * 60 * 1000).toISOString().replace('T', ' ').slice(0, 19);
  const n = await env.DB.prepare('SELECT COUNT(email) AS n FROM login_failures WHERE email = ? AND at > ?').bind('forgot:' + ip, since).first();
  if ((n?.n || 0) >= 5) throw new HttpError(429, 'Too many requests. Please wait 15 minutes and try again.');
  await env.DB.prepare('INSERT INTO login_failures (email) VALUES (?)').bind('forgot:' + ip).run();
  const u = email ? await env.DB.prepare(
    `SELECT u.name, u.email, t.name AS tenant FROM users u LEFT JOIN tenants t ON t.id = u.tenant_id WHERE u.email = ? AND u.disabled = 0`).bind(email).first() : null;
  if (u) {
    const admin = `${new URL(req.url).origin}/admin`;
    ctx.waitUntil(sendAlert(env, `Password reset request: ${u.name} (${u.tenant || 'Prodcraft team'})`,
      `${u.name} <${u.email}> from ${u.tenant || 'the Prodcraft team'} asked to reset their password.\n\n` +
      `Open Clients & logins, press "Reset password" next to their name, and send them the new temporary password.\n${admin}`, '🔑 ', 'forgot'));
  }
  return json({ ok: true });
}

// ---------- router ----------
async function api(req, env, ctx, path) {
  if (path === '/api/login' && req.method === 'POST') return login(req, env, ctx);
  if (path === '/api/logout' && req.method === 'POST') return logout(req, env);
  if (path === '/api/forgot' && req.method === 'POST') return forgotPassword(req, env, ctx);
  const me = await currentUser(req, env);
  if (!me) throw new HttpError(401, 'Please sign in.');
  if (path === '/api/me') return json({ name: me.name, email: me.email, role: me.role, tenant: me.tenant_name, tenant_slug: me.tenant_slug, must_change_pw: !!me.must_change_pw });
  if (path === '/api/password' && req.method === 'POST') return changePassword(req, env, me, ctx);
  if (me.must_change_pw) throw new HttpError(403, 'Please set a new password first.');
  if (path === '/api/tickets' && req.method === 'GET') return listTickets(req, env, me);
  if (path === '/api/tickets' && req.method === 'POST') return createTicket(req, env, me, ctx);
  if (path === '/api/people' && req.method === 'GET') return listPeople(req, env, me);
  if ((path === '/api/dashboard' || path === '/api/dashboard.csv') && req.method === 'GET') return dashboard(req, env, me);
  let m;
  if ((m = path.match(/^\/api\/tickets\/(\d+)$/)) && req.method === 'GET') return getTicket(env, me, m[1]);
  if ((m = path.match(/^\/api\/tickets\/(\d+)\/files$/)) && req.method === 'POST') return startUpload(req, env, me, m[1], ctx);
  if ((m = path.match(/^\/api\/files\/(\d+)$/)) && req.method === 'GET') return downloadFile(env, me, m[1], new URL(req.url), ctx);
  if ((m = path.match(/^\/api\/files\/(\d+)\/(chunk|done|delete)$/)) && req.method === 'POST') {
    if (m[2] === 'chunk') return putChunk(req, env, me, m[1], new URL(req.url));
    if (m[2] === 'done') return finishUpload(req, env, me, m[1], ctx);
    return deleteFile(env, me, m[1]);
  }
  if ((m = path.match(/^\/api\/tickets\/(\d+)\/comments$/)) && req.method === 'POST') return addComment(req, env, me, m[1], ctx);
  if ((m = path.match(/^\/api\/tickets\/(\d+)\/update$/)) && req.method === 'POST') return updateTicket(req, env, me, m[1], ctx);
  if (path === '/api/export.csv') return exportCsv(req, env, me);
  if (path === '/api/report' || path === '/api/report.csv') return weeklyReport(req, env, me);
  if (path.startsWith('/api/tenants') || path.startsWith('/api/users')) return admin(req, env, me, path);
  throw new HttpError(404, 'Not found.');
}

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    const path = url.pathname;
    try {
      if (path.startsWith('/api/')) {
        if (req.method !== 'GET') {
          // CSRF: custom header (forces a CORS preflight we never answer) + same-origin check.
          if (req.headers.get('x-pt') !== '1') throw new HttpError(403, 'Bad request origin.');
          const origin = req.headers.get('origin');
          if (origin && origin !== url.origin) throw new HttpError(403, 'Bad request origin.');
        }
        return withSecurityHeaders(await api(req, env, ctx, path));
      }
      // Static files; any app route (/, /c/<client>, /t/<id>, ...) gets the app shell.
      const isFile = /\.(js|css|png|ico|svg|txt)$/.test(path);
      const asset = await env.ASSETS.fetch(isFile ? req : new Request(new URL('/', url), { headers: req.headers }));
      return withSecurityHeaders(asset);
    } catch (e) {
      if (e instanceof HttpError) return withSecurityHeaders(json({ error: e.message }, e.status));
      console.error(e && e.stack || e);
      return withSecurityHeaders(json({ error: 'Something went wrong on our side. Please try again.' }, 500));
    }
  },
};
