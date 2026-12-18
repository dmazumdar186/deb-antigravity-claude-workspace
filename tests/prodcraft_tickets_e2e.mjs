// End-to-end + isolation test for Prodcraft Tickets.
// Usage: BASE=http://127.0.0.1:8787 STAFF_EMAIL=.. STAFF_PW=.. node tests/prodcraft_tickets_e2e.mjs
// Creates throwaway clients "acme" and "beta" (run against a local or scratch database only).
const BASE = process.env.BASE || 'http://127.0.0.1:8787';
let pass = 0, fail = 0;
const ok = (cond, name, extra = '') => { if (cond) pass++; else { fail++; console.log('FAIL', name, extra); } };

function client() {
  let ck = '';
  return async (path, { method, body, raw, headers = {} } = {}) => {
    const h = { 'x-pt': '1', ...headers };
    if (ck) h.cookie = ck;
    if (body) h['content-type'] = 'application/json';
    const r = await fetch(BASE + path, { method: method || (body ? 'POST' : 'GET'), headers: h, body: body ? JSON.stringify(body) : undefined });
    const sc = r.headers.get('set-cookie'); if (sc) ck = sc.split(';')[0];
    const text = await r.text(); let data; try { data = JSON.parse(text); } catch { data = text; }
    return raw ? { r, data, text } : { s: r.status, d: data };
  };
}

const bug = (o = {}) => ({ type: 'bug', title: 'Admin access blocked', severity: 'S1', priority: 'P0', affected: 'admins', workaround: 'none',
  impact: 'Admins cannot log in, so no jobs can be approved today.', steps: '1. Go to /admin 2. Log in 3. See 403', expected: 'Admin dashboard loads',
  actual: '403 Forbidden', acceptance: 'All admins can log in and approve a job.', ...o });

const staff = client();
let x = await staff('/api/login', { body: { email: process.env.STAFF_EMAIL, password: process.env.STAFF_PW, slug: '' } });
ok(x.s === 200, 'staff login', JSON.stringify(x.d));
x = await staff('/api/tickets'); ok(x.s === 403, 'must change pw first', x.s);
const NEWPW = 'staff-pass-123456';
x = await staff('/api/password', { body: { current: process.env.STAFF_PW, next: NEWPW } }); ok(x.s === 200, 'staff change pw');
await staff('/api/tenants', { body: { name: 'Acme', slug: 'acme' } });
await staff('/api/tenants', { body: { name: 'Beta', slug: 'beta' } });
await staff('/api/tenants', { body: { name: 'Acme', slug: 'acme' } }); // idempotent
const tenants = (await staff('/api/tenants')).d; ok(tenants.filter((t) => t.slug === 'acme').length === 1, 'tenant idempotent');
const A = tenants.find((t) => t.slug === 'acme').id, B = tenants.find((t) => t.slug === 'beta').id;
const stamp = Date.now();
x = await staff('/api/tickets?status=all'); ok(Array.isArray(x.d), 'list ok');
const ua = (await staff('/api/users', { body: { name: 'Ann A', email: `ann${stamp}@acme.test`, tenant_id: A, role: 'client' } })).d;
const ub = (await staff('/api/users', { body: { name: 'Bob B', email: `bob${stamp}@beta.test`, tenant_id: B, role: 'client' } })).d;
ok(ua.password && ub.password, 'create client users');
x = await staff('/api/users', { body: { name: 'dup', email: `ann${stamp}@acme.test`, tenant_id: A } }); ok(x.s === 400, 'duplicate email rejected');

const ann = client(), bob = client();
// Cross-link login must fail: Ann (acme) on beta's link.
x = await ann('/api/login', { body: { email: `ann${stamp}@acme.test`, password: ua.password, slug: 'beta' } }); ok(x.s === 401, 'acme login on beta link refused', x.s);
x = await ann('/api/login', { body: { email: `ann${stamp}@acme.test`, password: ua.password, slug: '' } }); ok(x.s === 401, 'client login on staff link refused', x.s);
x = await ann('/api/login', { body: { email: `ann${stamp}@acme.test`, password: 'wrong', slug: 'acme' } }); ok(x.s === 401, 'wrong pw refused');
x = await ann('/api/login', { body: { email: `ann${stamp}@acme.test`, password: ua.password, slug: 'acme' } }); ok(x.s === 200, 'acme login on own link');
await ann('/api/password', { body: { current: ua.password, next: 'ann-pass-123456' } });
await bob('/api/login', { body: { email: `bob${stamp}@beta.test`, password: ub.password, slug: 'beta' } });
await bob('/api/password', { body: { current: ub.password, next: 'bob-pass-1234567' } });

// Validation
x = await ann('/api/tickets', { body: bug({ impact: 'short' }) }); ok(x.s === 400, 'short impact rejected');
x = await ann('/api/tickets', { body: bug({ severity: 'S3', priority: 'P0' }) }); ok(x.s === 400 && /Urgent/.test(x.d.error), 'Urgent with Medium rejected', x.d.error);
x = await ann('/api/tickets', { body: bug({ severity: 'S2', priority: 'P1' }) }); ok(x.s === 201, 'High + Today allowed');
x = await ann('/api/tickets', { body: bug({ type: 'defect' }) }); ok(x.s === 400, 'old type defect not accepted for new tickets');
x = await ann('/api/tickets', { body: bug({ steps: '' }) }); ok(x.s === 400, 'missing steps rejected');
x = await ann('/api/tickets', { body: bug({ type: 'epic' }) }); ok(x.s === 400, 'bad type rejected');
x = await ann('/api/tickets', { body: { type: 'suggestion', title: 'Dark mode please', steps: 'Add a dark theme toggle', impact: 'Late-night admins', acceptance: 'Toggle persists across visits' } });
ok(x.s === 201, 'suggestion created', JSON.stringify(x.d));
x = await ann('/api/tickets', { body: bug({ title: '<img src=x onerror=alert(1)>', steps: '=HYPERLINK("http://x") 1. open admin' }) });
ok(x.s === 201, 'P0 bug created'); const tA = x.d.id;
x = await bob('/api/tickets', { body: bug({ title: 'Beta bug', severity: 'S2', priority: 'P1', affected: 'some', workaround: 'partial' }) }); ok(x.s === 201, 'beta bug created'); const tB = x.d.id;

// Isolation
x = await bob(`/api/tickets/${tA}`); ok(x.s === 404, 'beta cannot read acme ticket', x.s);
x = await bob(`/api/tickets/${tA}/comments`, { body: { body: 'hi' } }); ok(x.s === 404, 'beta cannot comment on acme ticket');
x = await bob(`/api/tickets/${tA}/update`, { body: { action: 'reopen', reason: 'xxxxxx' } }); ok(x.s === 404, 'beta cannot update acme ticket');
x = await bob('/api/tickets?status=all'); ok(x.d.every((t) => t.id !== tA) && x.d.length === 1, 'beta list only own', JSON.stringify(x.d.map((t) => t.id)));
x = await bob(`/api/tickets?status=all&tenant=${A}`); ok(x.d.every((t) => t.id !== tA), 'beta tenant param ignored');
x = await bob('/api/export.csv', { raw: true }); ok(!x.text.includes('Admin access blocked') && !x.text.includes('onerror'), 'beta export excludes acme');
x = await bob(`/api/report?tenant=${A}`); ok(x.s === 200 && x.d.reduce((a, r) => a + r.opened, 0) === 1, 'beta report only own');
x = await bob('/api/users'); ok(x.s === 403, 'client cannot list users');
x = await bob('/api/tenants', { body: { name: 'z', slug: 'zz' } }); ok(x.s === 403, 'client cannot add tenant');
x = await bob(`/api/tickets/${tB}/update`, { body: { status: 'closed' } }); ok(x.s === 400, 'client cannot set status directly');
x = await staff('/api/tickets?status=all'); ok([tA, tB].every((id) => x.d.some((t) => t.id === id)), 'staff sees all');

// CSRF
x = await ann('/api/tickets', { body: bug(), headers: { 'x-pt': '0' } }); ok(x.s === 403, 'missing csrf header refused');
x = await ann('/api/tickets', { body: bug(), headers: { origin: 'https://evil.example' } }); ok(x.s === 403, 'foreign origin refused');

// "Raised by me": only the caller's own tickets, never another client's
x = await ann('/api/tickets?status=all&mine=1'); ok(x.d.length > 0 && x.d.every((t) => t.reporter_name === 'Ann A'), 'mine shows only own', JSON.stringify(x.d.map((t) => t.reporter_name)));
x = await bob('/api/tickets?status=all&mine=1'); ok(x.d.every((t) => t.id !== tA) && x.d.length === 1, 'mine stays inside own client');

// Hostile bodies (audit round 1)
let rr = await fetch(BASE + '/api/login', { method: 'POST', headers: { 'x-pt': '1', 'content-type': 'application/json' }, body: 'null' });
ok(rr.status === 400, 'null login body -> 400', rr.status);
x = await ann('/api/password', { body: { current: 'ann-pass-123456', next: {} } }); ok(x.s === 400, 'object password rejected');
x = await staff('/api/tickets', { body: bug() }); ok(x.s === 400 && /client/i.test(x.d.error), 'staff ticket without client -> 400', x.s);
x = await staff('/api/users', { body: { name: 'No tenant', email: `nt${stamp}@x.test`, role: 'client' } }); ok(x.s === 400, 'client user without tenant -> 400', x.s);
x = await staff(`/api/tickets/${tB}/update`, { body: { status: 'closed' } }); ok(x.s === 400, 'staff cannot close unresolved');
x = await staff(`/api/tickets/${tB}/update`, { body: { status: 'wont_fix' } }); ok(x.s === 200, 'wont_fix');
x = await staff(`/api/report?tenant=${B}`); ok(x.d[x.d.length - 1].open_at_week_end === 0, 'wont_fix not counted open', JSON.stringify(x.d[x.d.length - 1]));

// Export: formula injection neutralised
x = await ann('/api/export.csv', { raw: true }); ok(x.r.headers.get('content-type').includes('text/csv'), 'csv served');
ok(x.text.includes("'=HYPERLINK") && !/,"?=HYPERLINK/.test(x.text), 'csv formula neutralised');

// Gates
x = await staff(`/api/tickets/${tA}/update`, { body: { status: 'resolved' } }); ok(x.s === 400 && /Tick/.test(x.d.error), 'resolve blocked without checklist', x.d.error);
x = await staff(`/api/tickets/${tA}/update`, { body: { status: 'in_progress', gates: { fix_deployed: 1, tested: 1 } } }); ok(x.s === 200, 'staff sets checklist');
x = await staff(`/api/tickets/${tA}/update`, { body: { status: 'closed' } }); ok(x.s === 400, 'staff close blocked without client verify');
x = await staff(`/api/tickets/${tA}/update`, { body: { status: 'resolved', gates: { fix_deployed: 1, tested: 1 } } }); ok(x.s === 200, 'resolve with checklist');
x = await ann(`/api/tickets/${tA}/update`, { body: { action: 'verify' } }); ok(x.s === 200, 'client verify closes');
x = await ann(`/api/tickets/${tA}`); ok(x.d.status === 'closed' && x.d.gates.client_verified === 1 && x.d.first_response_at, 'closed + verified + responded');
x = await ann(`/api/tickets/${tA}/update`, { body: { action: 'reopen', reason: 'Broke again today' } }); ok(x.s === 200, 'client reopen');
x = await ann(`/api/tickets/${tA}`); ok(x.d.status === 'in_progress' && !x.d.gates.client_verified && x.d.comments.some((c) => c.kind === 'event'), 'reopen state + timeline');
x = await staff(`/api/tickets/${tA}/update`, { body: { priority: 'P1' } }); ok(x.s === 200, 'staff re-triage');

// Session handling
await bob('/api/logout', { body: {} });
x = await bob('/api/tickets'); ok(x.s === 401, 'logged out');
x = await client()('/api/tickets', { headers: { cookie: 'pt_s=' + 'a'.repeat(64) } }); ok(x.s === 401, 'forged cookie refused');
x = await client()('/api/tickets/abc'); ok(x.s === 401 || x.s === 404, 'unauth bad id');

// Security headers + SPA shell
x = await client()('/c/acme', { raw: true }); ok(x.r.status === 200 && /Prodcraft Tickets/.test(x.text) && x.r.headers.get('content-security-policy'), 'shell + CSP');
x = await client()('/logo.png', { raw: true }); ok(x.r.status === 200, 'logo served');

// Forgot password: same answer for known and unknown emails; rate limited per IP
x = await client()('/api/forgot', { body: { email: `ann${stamp}@acme.test`, slug: 'acme' } }); ok(x.s === 200 && x.d.ok, 'forgot known email ok');
x = await client()('/api/forgot', { body: { email: 'nobody@nowhere.test', slug: 'acme' } }); ok(x.s === 200 && x.d.ok, 'forgot unknown email same reply');
for (let i = 0; i < 3; i++) await client()('/api/forgot', { body: { email: 'x@y.test' } });
x = await client()('/api/forgot', { body: { email: 'x@y.test' } }); ok(x.s === 429, 'forgot rate limited', x.s);
x = await ann('/api/password', { body: { current: 'ann-pass-123456', next: 'ann-pass-123456' } }); ok(x.s === 400 && /different/.test(x.d.error), 'same password rejected', x.d.error);

// Rate limit (last: locks this email)
let last;
for (let i = 0; i < 9; i++) last = await client()('/api/login', { body: { email: `bob${stamp}@beta.test`, password: 'nope', slug: 'beta' } });
ok(last.s === 429, 'login rate limited', last.s);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
