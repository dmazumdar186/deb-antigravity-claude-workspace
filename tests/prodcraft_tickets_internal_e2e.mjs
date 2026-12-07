// Two-layer visibility test for Prodcraft Tickets (2026-12-07): internal tickets and the staff_notes field.
// Usage: BASE=.. STAFF_EMAIL=.. STAFF_PW=.. PERSIST=<dir> APP=<app dir> node tests/prodcraft_tickets_internal_e2e.mjs
// Local only (wrangler dev --local --persist-to $PERSIST); seeds flags with `wrangler d1 execute --local`.
import { execFileSync } from 'node:child_process';
const BASE = process.env.BASE || 'http://127.0.0.1:8787';
let pass = 0, fail = 0;
const ok = (c, n, e = '') => { if (c) pass++; else { fail++; console.log('FAIL', n, e); } };
function client() {
  let ck = '';
  return async (path, { body } = {}) => {
    const h = { 'x-pt': '1', origin: BASE }; if (ck) h.cookie = ck; if (body) h['content-type'] = 'application/json';
    const r = await fetch(BASE + path, { method: body ? 'POST' : 'GET', headers: h, body: body ? JSON.stringify(body) : undefined });
    const sc = r.headers.get('set-cookie'); if (sc) ck = sc.split(';')[0];
    const t = await r.text(); let d; try { d = JSON.parse(t); } catch { d = t; } return { s: r.status, d, t };
  };
}
const sql = (q) => execFileSync('npx', ['wrangler', 'd1', 'execute', 'prodcraft-tickets', '--local', '--persist-to', process.env.PERSIST, '--command', q],
  { cwd: process.env.APP, stdio: 'pipe', encoding: 'utf-8' });

const stamp = Date.now();
const staff = client();
await staff('/api/login', { body: { email: process.env.STAFF_EMAIL, password: process.env.STAFF_PW, slug: '' } });
ok((await staff('/api/password', { body: { current: process.env.STAFF_PW, next: 'staff-pass-internal-1' } })).s === 200, 'staff pw');
await staff('/api/tenants', { body: { name: 'Gamma', slug: 'gamma' } });
const G = (await staff('/api/tenants')).d.find((t) => t.slug === 'gamma').id;
const u = (await staff('/api/users', { body: { name: 'Cat C', email: `cat${stamp}@gamma.test`, tenant_id: G, role: 'client' } })).d;
const cat = client();
ok((await cat('/api/login', { body: { email: `cat${stamp}@gamma.test`, password: u.password, slug: 'gamma' } })).s === 200, 'client login');
await cat('/api/password', { body: { current: u.password, next: 'cat-pass-1234567' } });

const mk = async (title) => (await staff('/api/tickets', { body: { tenant_id: G, type: 'suggestion', title, steps: 'staff created ticket', impact: 'progress view' } })).d.id;
const vis = await mk('Visible progress row'), hid = await mk('Internal tracker row');
const SECRET = `MISTAKE-RULING-${stamp}`;
sql(`UPDATE tickets SET staff_notes='${SECRET}', owner='Prodcraft', due_date='2026-12-10', progress_note='Work in progress.' WHERE id=${vis}`);
sql(`UPDATE tickets SET internal=1, number=-1, staff_notes='${SECRET}' WHERE id=${hid}`);

// Client: sees the visible ticket's title, status and progress layer, never staff_notes; internal ticket is 404 everywhere.
let x = await cat(`/api/tickets/${vis}`);
ok(x.s === 200 && x.d.title === 'Visible progress row' && x.d.status === 'new', 'client sees title + status');
ok(x.d.owner === 'Prodcraft' && x.d.due_date === '2026-12-10' && x.d.progress_note === 'Work in progress.', 'client sees progress layer');
ok(!('staff_notes' in x.d) && !x.t.includes(SECRET), 'client never gets staff_notes', Object.keys(x.d).join(','));
ok(!('internal' in x.d) && !('external_key' in x.d), 'client gets no internal/external_key keys');
x = await cat(`/api/tickets/${hid}`); ok(x.s === 404, 'client cannot read internal ticket', x.s);
x = await cat(`/api/tickets/${hid}/comments`, { body: { body: 'hello there' } }); ok(x.s === 404, 'client cannot comment on internal ticket');
x = await cat(`/api/tickets/${hid}/update`, { body: { action: 'reopen', reason: 'xxxxxx' } }); ok(x.s === 404, 'client cannot update internal ticket');
x = await cat('/api/tickets?status=all'); ok(x.s === 200 && x.d.length === 1 && x.d[0].id === vis && !x.t.includes(SECRET), 'client list: visible only', x.t.slice(0, 200));
x = await cat('/api/export.csv'); ok(!x.t.includes('Internal tracker row') && !x.t.includes(SECRET), 'client CSV excludes internal + notes', x.s);
x = await cat('/api/report'); const opened = Array.isArray(x.d) ? x.d.reduce((a, r) => a + r.opened, 0) : -1; ok(opened === 1, 'client report counts visible only', opened);
// Client-created ticket keeps gap-free numbering despite the internal row
x = await cat('/api/tickets', { body: { type: 'suggestion', title: 'Client idea here', steps: 'a client idea text', impact: 'helps a lot' } });
ok(x.s === 201 && x.d.key === 'GAM-2', 'client numbering gap-free: 2 (internal row is INT-1)', JSON.stringify(x.d));
// Staff: sees everything
x = await staff(`/api/tickets/${hid}`); ok(x.s === 200 && x.d.staff_notes === SECRET && x.d.key === 'GAM-INT-1', 'staff sees internal + notes', x.d.key);
x = await staff(`/api/tickets?status=all&tenant=${G}`); ok(x.d.some((t) => t.id === hid), 'staff list includes internal');

// Reporter + assignee (2026-12-07): a ticket raised on a client's behalf shows that client's name to the client.
await staff('/api/users', { body: { name: 'Dee D', email: `dee${stamp}@gamma.test`, tenant_id: G, role: 'client' } });
sql(`UPDATE tickets SET reporter_id=(SELECT id FROM users WHERE email='dee${stamp}@gamma.test'), owner='Debanjan' WHERE id=${vis}`);
x = await cat(`/api/tickets/${vis}`); ok(x.d.reporter_name === 'Dee D' && x.d.owner === 'Debanjan', 'client sees reporter + assignee', `${x.d.reporter_name}/${x.d.owner}`);
x = await cat('/api/tickets?status=all'); ok(x.d.find((t) => t.id === vis)?.reporter_name === 'Dee D', 'client list shows reporter');
x = await cat('/app.js'); ok(x.s === 200 && x.t.includes("add('Assigned to', t.owner)") && x.t.includes('t.reporter_name'), 'UI renders reporter + assignee');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
