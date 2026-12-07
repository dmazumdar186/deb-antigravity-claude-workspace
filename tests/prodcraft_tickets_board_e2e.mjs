// Board UX test for Prodcraft Tickets (2026-12-07): search, people filters, sort, dashboard, export, client-visibility leaks.
// Usage: BASE=.. STAFF_EMAIL=.. STAFF_PW=.. PERSIST=<dir> APP=<app dir> node tests/prodcraft_tickets_board_e2e.mjs
// Local only (wrangler dev --local --persist-to $PERSIST); seeds rows with `wrangler d1 execute --local`.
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
    const raw = new Uint8Array(await r.arrayBuffer()); const bom = raw[0] === 0xef && raw[1] === 0xbb && raw[2] === 0xbf; const t = new TextDecoder().decode(raw); let d; try { d = JSON.parse(t); } catch { d = t; } return { s: r.status, d, t, bom, ct: r.headers.get('content-type') || '' };
  };
}
const sql = (q) => execFileSync('npx', ['wrangler', 'd1', 'execute', 'prodcraft-tickets', '--local', '--persist-to', process.env.PERSIST, '--command', q],
  { cwd: process.env.APP, stdio: 'pipe', encoding: 'utf-8' });

const stamp = Date.now();
const staff = client();
await staff('/api/login', { body: { email: process.env.STAFF_EMAIL, password: process.env.STAFF_PW, slug: '' } });
ok((await staff('/api/password', { body: { current: process.env.STAFF_PW, next: 'staff-pass-board-1' } })).s === 200, 'staff pw');
await staff('/api/tenants', { body: { name: 'Green', slug: 'green' } });
await staff('/api/tenants', { body: { name: 'Other', slug: 'other' } });
const T = (await staff('/api/tenants')).d; const G = T.find((t) => t.slug === 'green').id, O = T.find((t) => t.slug === 'other').id;
const mkUser = async (name, tid) => (await staff('/api/users', { body: { name, email: `${name.split(' ')[0].toLowerCase()}${stamp}@t.test`, tenant_id: tid, role: 'client' } })).d;
const keith = await mkUser('Keith K', G); await mkUser('Diana D', G); await mkUser('Zed Other', O);
const kc = client();
await kc('/api/login', { body: { email: `keith${stamp}@t.test`, password: keith.password, slug: 'green' } });
ok((await kc('/api/password', { body: { current: keith.password, next: 'keith-pass-123456' } })).s === 200, 'client pw');
const uid = (n) => sql(`SELECT id FROM users WHERE email='${n}${stamp}@t.test'`).match(/"id":\s*(\d+)/)[1];
const KID = uid('keith'), DID = uid('diana');

const mk = async (title, tid = G) => (await staff('/api/tickets', { body: { tenant_id: tid, type: 'suggestion', title, steps: 'staff created ticket', impact: 'board test' } })).d.id;
const t1 = await mk('Login page broken'), t2 = await mk('Export missing column'), t3 = await mk('=HYPERLINK("x") "quoted", comma'), tHid = await mk('Secret staff work');
const tOther = await mk('Other tenant login', O);
const SECRET = `STAFFONLY-${stamp}`;
sql(`UPDATE tickets SET priority='P2', status='new', owner='Diana', due_date='2000-01-01', reporter_id=${KID}, external_key='B2' WHERE id=${t1}`);
sql(`UPDATE tickets SET priority='P0', status='in_progress', owner='Keith K', reporter_id=${DID} WHERE id=${t2}`);
sql(`UPDATE tickets SET priority='P1', status='closed', closed_at=datetime('now'), owner='', reporter_id=${DID} WHERE id=${t3}`);
sql(`UPDATE tickets SET internal=1, number=-17, priority='P0', status='new', owner='Diana', due_date='2000-01-01', title='${SECRET}', staff_notes='${SECRET}' WHERE id=${tHid}`);
const num = (id) => Number(sql(`SELECT number FROM tickets WHERE id=${id}`).match(/"number":\s*(-?\d+)/)[1]);
const n2 = num(t2);
const ids = (x) => (Array.isArray(x.d) ? x.d.map((t) => t.id) : []);

// 1. Search
let x = await kc(`/api/tickets?status=all&q=${encodeURIComponent(`GRE-${n2}`)}`); ok(ids(x).join() === String(t2), 'search by key GRE-n', x.t.slice(0, 200));
x = await kc(`/api/tickets?status=all&q=${n2}`); ok(ids(x).join() === String(t2), 'search by number', x.t.slice(0, 200));
x = await kc('/api/tickets?status=all&q=b2'); ok(ids(x).join() === String(t1), 'search by external key (case-insensitive)', x.t.slice(0, 200));
x = await kc('/api/tickets?status=all&q=LOGIN'); ok(ids(x).join() === String(t1), 'search title substring, tenant-scoped', x.t.slice(0, 200));
x = await kc('/api/tickets?status=all&q=%25'); ok(x.s === 200 && ids(x).length === 0, 'LIKE wildcard escaped', ids(x).join());
x = await staff(`/api/tickets?status=all&q=GRE-INT-17`); ok(ids(x).join() === String(tHid), 'staff search GRE-INT-17', x.t.slice(0, 200));
x = await kc(`/api/tickets?status=all&q=GRE-INT-17`); ok(x.s === 200 && ids(x).length === 0 && !x.t.includes(SECRET), 'client search cannot reach internal');
x = await kc(`/api/tickets?status=all&q=${encodeURIComponent(SECRET)}`); ok(ids(x).length === 0, 'client title search cannot reach internal');

// 2. People filters
x = await kc('/api/people'); const names = x.d.users.map((u) => u.name);
ok(names.includes('Keith K') && names.includes('Diana D') && !names.includes('Zed Other'), 'people: own tenant only', names.join());
ok(x.d.assignees.includes('Diana') && x.d.assignees.includes('Keith K'), 'people: assignees from visible rows', x.d.assignees.join());
x = await kc('/api/tickets?status=all&reporter=me'); ok(ids(x).join() === String(t1), 'reporter=me');
x = await kc(`/api/tickets?status=all&reporter=${DID}`); ok(ids(x).sort().join() === [t2, t3].sort().join(), 'reporter=<id>');
x = await kc('/api/tickets?status=all&mine=1'); ok(ids(x).join() === String(t1), 'legacy mine=1');
x = await kc('/api/tickets?status=all&assignee=me'); ok(ids(x).join() === String(t2), 'assignee=me (full name)');
x = await kc('/api/tickets?status=all&assignee=Diana%20D'); ok(ids(x).join() === String(t1), 'assignee by first name, internal excluded', ids(x).join());
x = await kc('/api/tickets?status=all&assignee=none'); ok(ids(x).join() === String(t3), 'assignee=none');

// 3. Sort
x = await kc('/api/tickets?status=all&sort=priority&dir=asc'); ok(x.d.map((t) => t.priority).join() === 'P0,P1,P2', 'priority asc P0<P1<P2', x.d.map((t) => t.priority).join());
x = await kc('/api/tickets?status=all&sort=priority&dir=desc'); ok(x.d.map((t) => t.priority).join() === 'P2,P1,P0', 'priority desc');
x = await kc('/api/tickets?status=all&sort=title'); ok(x.d[0].id === t3 && x.d[2].id === t1, 'title sort', ids(x).join());
x = await kc('/api/tickets?status=all&sort=due'); ok(x.d[0].id === t1, 'due sort, blanks last');
x = await kc(`/api/tickets?status=all&sort=${encodeURIComponent('t.id; DROP TABLE tickets')}&dir=${encodeURIComponent('desc; --')}`);
ok(x.s === 200 && x.d.length === 3, 'unknown sort/dir ignored (whitelist)', x.s);
x = await kc('/api/tickets?status=all&sort=__proto__'); ok(x.s === 200, 'proto sort key ignored');

// 4. Dashboard (client: never counts the internal row)
x = await kc('/api/dashboard'); const d = x.d;
ok(d.total === 3, 'dash total excludes internal', d.total);
ok(d.status.new === 1 && d.status.in_progress === 1 && d.status.done === 1, 'dash status counts', JSON.stringify(d.status));
ok(d.pct_closed === 33, 'dash pct closed', d.pct_closed);
ok(d.by_priority.P0.open === 1 && d.by_priority.P1.done === 1 && d.by_priority.P2.open === 1, 'dash by priority (internal P0 not counted)', JSON.stringify(d.by_priority));
ok(d.overdue === 1, 'dash overdue excludes internal', d.overdue);
ok(d.by_assignee.Diana.open === 1 && d.by_assignee.Unassigned.done === 1, 'dash by assignee', JSON.stringify(d.by_assignee));
ok(d.closed_per_day.length === 14 && d.closed_per_day.reduce((a, r) => a + r.n, 0) === 1, 'dash closed per day');
ok(!x.t.includes(SECRET), 'dash payload has no secret');
x = await kc(`/api/dashboard?tenant=${O}`); ok(x.d.total === 3, 'client tenant param ignored on dashboard');
x = await staff(`/api/dashboard?tenant=${G}`); ok(x.d.total === 4 && x.d.overdue === 2 && x.d.by_priority.P0.open === 2, 'staff dash includes internal', JSON.stringify(x.d.by_priority.P0));

// 5. Export (CSV)
x = await kc('/api/export.csv?list=1&status=all&q=login');
ok(x.ct.includes('text/csv') && x.bom, 'export: csv + BOM');
ok(x.t.includes('Login page broken') && !x.t.includes('Export missing column') && !x.t.includes('Other tenant'), 'export respects search + tenant');
x = await kc('/api/export.csv?list=1&status=all&sort=priority');
ok(!x.t.includes(SECRET) && !x.t.includes('INT-'), 'client export: no internal row / notes');
const lines = x.t.slice(1).split('\r\n'); ok(lines[1].includes('Export missing column') && lines[3].includes('Login page broken'), 'export keeps sort order');
ok(x.t.includes(`"'=HYPERLINK(""x"") ""quoted"", comma"`), 'export: formula guard + RFC4180 quoting', lines.find((l) => l.includes('HYPERLINK')));
x = await kc('/api/export.csv'); ok(!x.t.includes(SECRET), 'client full export: no internal');
x = await staff(`/api/export.csv?list=1&status=all&tenant=${G}`); ok(x.t.includes(SECRET), 'staff export includes internal');
x = await kc('/api/dashboard.csv'); ok(x.bom && x.t.includes('Status,new,1') && !x.t.includes(SECRET), 'dashboard csv', x.t.slice(0, 120));
x = await kc('/api/tickets?status=all'); ok(x.d.every((t) => !('external_key' in t)), 'client list strips external_key');

console.log(`${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
