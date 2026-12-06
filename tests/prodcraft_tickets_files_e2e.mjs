// Attachments test for Prodcraft Tickets (upload in parts, download, isolation, delete rights, limits).
// Usage: BASE=http://127.0.0.1:8787 STAFF_EMAIL=.. STAFF_PW=.. node tests/prodcraft_tickets_files_e2e.mjs
// Run against `wrangler dev --local --persist-to <scratch>` only, never production.
const BASE = process.env.BASE || 'http://127.0.0.1:8787';
let pass = 0, fail = 0;
const ok = (cond, name, extra = '') => { if (cond) pass++; else { fail++; console.log('FAIL', name, extra); } };

function client() {
  let ck = '';
  return async (path, { method, body, bin, headers = {} } = {}) => {
    const h = { 'x-pt': '1', ...headers };
    if (ck) h.cookie = ck;
    if (body) h['content-type'] = 'application/json';
    if (bin) h['content-type'] = 'application/octet-stream';
    const r = await fetch(BASE + path, { method: method || (body || bin ? 'POST' : 'GET'), headers: h, body: bin || (body ? JSON.stringify(body) : undefined) });
    const sc = r.headers.get('set-cookie'); if (sc) ck = sc.split(';')[0];
    const buf = new Uint8Array(await r.arrayBuffer());
    let d; try { d = JSON.parse(new TextDecoder().decode(buf)); } catch { d = null; }
    return { s: r.status, d, buf, r };
  };
}

async function signIn(c, email, pw, slug, next) {
  let x = await c('/api/login', { body: { email, password: pw, slug } });
  if (x.s !== 200) return x;
  x = await c('/api/me');
  if (x.d.must_change_pw) await c('/api/password', { body: { current: pw, next } });
  return x;
}

const staff = client();
let x = await signIn(staff, process.env.STAFF_EMAIL, process.env.STAFF_PW, '', 'staff-pass-123456');
ok(x.s === 200, 'staff login', JSON.stringify(x.d));
await staff('/api/tenants', { body: { name: 'Acme', slug: 'acme' } });
await staff('/api/tenants', { body: { name: 'Beta', slug: 'beta' } });
const tenants = (await staff('/api/tenants')).d;
const A = tenants.find((t) => t.slug === 'acme').id, B = tenants.find((t) => t.slug === 'beta').id;
const st = Date.now();
const mk = async (name, email, tid) => (await staff('/api/users', { body: { name, email, tenant_id: tid, role: 'client' } })).d;
const ua = await mk('Ann A', `ann${st}@acme.test`, A), ua2 = await mk('Al A', `al${st}@acme.test`, A), ub = await mk('Bob B', `bob${st}@beta.test`, B);
const a = client(), a2 = client(), b = client();
await signIn(a, `ann${st}@acme.test`, ua.password, 'acme', 'ann-pass-123456');
await signIn(a2, `al${st}@acme.test`, ua2.password, 'acme', 'al-pass-1234567');
await signIn(b, `bob${st}@beta.test`, ub.password, 'beta', 'bob-pass-123456');

x = await a('/api/tickets', { body: { type: 'bug', title: 'Admin access blocked', severity: 'S2', priority: 'P2',
  impact: 'Admins cannot log in, so no jobs get approved.', steps: '1. Go to /admin 2. See 403', acceptance: 'All admins can log in.' } });
ok(x.s === 201, 'create ticket', JSON.stringify(x.d));
const T = x.d.id;

// Upload a 2.5 MB file in three parts.
const SIZE = 2.5 * 1024 * 1024;
const data = new Uint8Array(SIZE); for (let i = 0; i < SIZE; i++) data[i] = (i * 7 + 13) % 251;
x = await a(`/api/tickets/${T}/files`, { body: { name: 'big log.txt', size: SIZE, mime: 'text/plain' } });
ok(x.s === 201 && x.d.chunks === 3, 'start upload', JSON.stringify(x.d));
const F = x.d.id, CH = x.d.chunk_size;
ok((await b(`/api/files/${F}/chunk?i=0`, { bin: data.slice(0, CH) })).s === 404, 'other client cannot write a part');
ok((await a2(`/api/files/${F}/chunk?i=0`, { bin: data.slice(0, CH) })).s === 400, 'teammate cannot write my upload');
ok((await a(`/api/files/${F}/chunk?i=0`, { bin: data.slice(0, 100) })).s === 400, 'wrong-size part refused');
ok((await a(`/api/files/${F}/chunk?i=9`, { bin: data.slice(0, CH) })).s === 400, 'out-of-range part refused');
ok((await a(`/api/files/${F}/chunk?i=0`, { bin: data.slice(0, CH) })).s === 200, 'part 0');
ok((await a(`/api/files/${F}/done`, { body: {} })).s === 400, 'finish with missing parts refused');
ok((await a(`/api/files/${F}/chunk?i=0`, { bin: data.slice(0, CH) })).s === 200, 'part 0 again (retry is safe)');
ok((await a(`/api/files/${F}/chunk?i=1`, { bin: data.slice(CH, 2 * CH) })).s === 200, 'part 1');
ok((await a(`/api/files/${F}/chunk?i=2`, { bin: data.slice(2 * CH) })).s === 200, 'part 2');
ok((await a(`/api/files/${F}`)).s === 404, 'not downloadable before finish');
x = await a(`/api/files/${F}/done`, { body: {} }); ok(x.s === 200, 'finish', JSON.stringify(x.d));
ok((await a(`/api/files/${F}/done`, { body: {} })).s === 200, 'finish twice is a no-op');
ok((await a(`/api/files/${F}/chunk?i=0`, { bin: data.slice(0, CH) })).s === 400, 'no writes after finish');

x = await a2(`/api/files/${F}`);
ok(x.s === 200 && x.buf.length === SIZE && x.buf.every((v, i) => v === data[i]), 'teammate downloads identical bytes', `${x.s} ${x.buf.length}`);
ok(x.r.headers.get('content-type') === 'application/octet-stream' && /^attachment/.test(x.r.headers.get('content-disposition')), 'non-image served as download', x.r.headers.get('content-disposition'));
ok(x.r.headers.get('x-content-type-options') === 'nosniff', 'nosniff on files');
ok((await b(`/api/files/${F}`)).s === 404, 'other client cannot download');
ok((await b(`/api/tickets/${T}/files`, { body: { name: 'x.png', size: 10, mime: 'image/png' } })).s === 404, 'other client cannot attach');

x = await a(`/api/tickets/${T}`);
ok(x.d.files.length === 1 && x.d.files[0].name === 'big log.txt' && x.d.files[0].can_delete === true, 'ticket lists the file', JSON.stringify(x.d.files));
ok(x.d.comments.some((c) => c.kind === 'event' && /attached big log\.txt/.test(c.body)), 'history shows the upload');
ok((await a2(`/api/tickets/${T}`)).d.files[0].can_delete === false, 'teammate sees no remove button');

// Small image: shown inline; HTML pretending to be an image is still a download.
const png = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 0]);
x = await a(`/api/tickets/${T}/files`, { body: { name: 'shot.png', size: png.length, mime: 'image/png' } });
const P = x.d.id; await a(`/api/files/${P}/chunk?i=0`, { bin: png }); await a(`/api/files/${P}/done`, { body: {} });
x = await a(`/api/files/${P}`);
ok(x.r.headers.get('content-type') === 'image/png' && /^inline/.test(x.r.headers.get('content-disposition')), 'png inline');
const html = new TextEncoder().encode('<script>alert(1)</script>');
x = await a(`/api/tickets/${T}/files`, { body: { name: 'evil.html', size: html.length, mime: 'text/html' } });
const E = x.d.id; await a(`/api/files/${E}/chunk?i=0`, { bin: html }); await a(`/api/files/${E}/done`, { body: {} });
x = await a(`/api/files/${E}`);
ok(x.r.headers.get('content-type') === 'application/octet-stream' && /^attachment/.test(x.r.headers.get('content-disposition')), 'html never served inline');

// Limits and names.
ok((await a(`/api/tickets/${T}/files`, { body: { name: 'huge.mp4', size: 26 * 1024 * 1024, mime: 'video/mp4' } })).s === 400, 'over 25 MB refused');
ok((await a(`/api/tickets/${T}/files`, { body: { name: 'empty.txt', size: 0, mime: 'text/plain' } })).s === 400, 'empty refused');
x = await a(`/api/tickets/${T}/files`, { body: { name: '../../etc/pa\u0000ss"wd', size: 1, mime: 'bad mime' } });
ok(x.s === 201, 'odd name accepted');
await a(`/api/files/${x.d.id}/chunk?i=0`, { bin: new Uint8Array([1]) }); await a(`/api/files/${x.d.id}/done`, { body: {} });
const odd = (await a(`/api/tickets/${T}`)).d.files.find((f) => f.id === x.d.id);
ok(odd && !odd.name.includes('/') && !odd.name.includes('\u0000') && odd.mime === 'application/octet-stream', 'name and type cleaned', JSON.stringify(odd));
ok((await a(`/api/tickets/${T}/files`, { body: { name: 'x', size: 1 }, headers: { 'x-pt': '' } })).s === 403, 'CSRF header required');

// Remove rights.
ok((await a2(`/api/files/${F}/delete`, { body: {} })).s === 403, 'teammate cannot remove my file');
ok((await b(`/api/files/${F}/delete`, { body: {} })).s === 404, 'other client cannot remove');
ok((await a(`/api/files/${P}/delete`, { body: {} })).s === 200, 'uploader removes own file');
ok((await staff(`/api/files/${F}/delete`, { body: {} })).s === 200, 'staff removes any file');
ok((await a(`/api/files/${F}`)).s === 404, 'removed file is gone');
x = await a(`/api/tickets/${T}`);
ok(x.d.files.length === 2 && x.d.comments.some((c) => /removed big log\.txt/.test(c.body)), 'list and history updated', x.d.files.length);

console.log(`${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
