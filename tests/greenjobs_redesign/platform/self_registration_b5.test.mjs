// B5 (operator 3 Dec 2026): self-registration of candidates and companies (migration 0014, src/accounts/register.js),
// staff approval of new companies, and the rule that the screen never says "we have emailed" unless a mail went.
// Every test checks screen answers against the recorded outbound mail (w.mail.calls).

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { adminRequest, makeWorld, PDF_BYTES, REPO, seedJob } from './helpers.mjs';

const KEY = 'test-account-signing-key-0123456789abcdef';
const SVC = 'svc-smoke.access';
const T0 = '2026-11-01T09:00:00Z';

async function world(env = {}) {
  const w = await makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, ACCOUNT_CV_STORE: 'r2', EMPLOYER_POSTING_ENABLED: '1',
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ACCESS_SERVICE_TOKEN_IDS: SVC, OPS_ALERT_EMAIL: 'ops@greenjobs.ie', ...env,
  });
  const ins = w.db.sqlite.prepare(`INSERT INTO accounts (id, email_norm, status, recovery_reason, first_name, origin, created_at, updated_at)
    VALUES (?1, ?2, ?3, ?4, ?5, 'import', ?6, ?6)`);
  ins.run('acct:aaaaaaaaaaaaaaaaaaaaaaaa', 'known@example.com', 'active', null, 'Kim', T0);
  ins.run('acct:bbbbbbbbbbbbbbbbbbbbbbbb', 'stuck@example.com', 'needs_recovery', 'email_dead', null, T0);
  return w;
}

const host = (site) => (site === 'uk' ? 'greenjobs.co.uk' : 'greenjobs.ie');
let ipN = 0;
function req(method, path, { site = 'ie', body, cookie, origin, json = true, ip } = {}) {
  const h = new Headers({ 'CF-Connecting-IP': ip || `198.51.100.${(ipN++ % 200) + 1}` });
  if (json) h.set('Accept', 'application/json');
  if (cookie) h.set('Cookie', cookie);
  if (method !== 'GET' && origin !== null) h.set('Origin', origin || `https://${host(site)}`);
  let b;
  if (body !== undefined) {
    h.set('Content-Type', 'application/json');
    b = JSON.stringify(body);
  }
  return new Request(`https://${host(site)}${path}`, { method, headers: h, body: b });
}
const cookieOf = (res) => (res.headers.get('Set-Cookie') || '').split(';')[0];
const linkIn = (mail, kind = 'register/verify') => {
  const m = new RegExp(`/account/${kind.replace('/', '\\/')}\\?t=([^\\s]+)`).exec(mail.payload.text);
  return m ? decodeURIComponent(m[1]) : null;
};
const candidate = (o = {}) => ({ name: 'Nora Field', email: 'nora@example.com', privacy: 'yes', ...o });
const company = (o = {}) => ({ company_name: 'Bright Wind Ltd', contact_name: 'Pat Byrne', email: 'pat@brightwind.example', phone: '+353 1 234 5678',
  website: 'brightwind.example', sites: 'ie', privacy: 'yes', ...o });

const EMAILED = new Set(['sent', 'register_sent', 'company_sent']);
/**
 * Send one request that answers with an on-screen message; assert the message is TRUE against the mail record: an
 * "emailed" message has exactly one new outbound mail to that address; the throttle message has none.
 */
async function ask(w, path, body, opts = {}) {
  const before = w.mail.calls.length;
  const r = await w.fetch(req('POST', path, { body, ...opts }));
  const j = await r.clone().json();
  const to = String(body.email || '').trim().toLowerCase();
  const fresh = w.mail.calls.slice(before);
  if (EMAILED.has(j.message)) {
    assert.equal(fresh.length, 1, `"${j.message}" on screen: exactly one mail went`);
    assert.deepEqual(fresh[0].payload.to, [to]);
  }
  if (j.message === 'throttled') assert.equal(fresh.length, 0, 'throttle message: nothing was sent');
  if (r.status >= 400) assert.equal(fresh.length, 0, 'an error answer sends nothing');
  return { r, j, mail: fresh[0] || null };
}

async function registerCandidate(w, o = {}, site = 'ie') {
  const a = await ask(w, `/${site}/account/register`, candidate(o), { site });
  assert.equal(a.r.status, 200);
  assert.equal(a.j.message, 'register_sent');
  const v = await w.fetch(req('POST', `/${site}/account/register/verify`, { site, body: { t: linkIn(a.mail) } }));
  assert.equal(v.status, 200, await v.clone().text());
  const cookie = cookieOf(v);
  const me = await (await w.fetch(req('GET', `/${site}/account/`, { site, cookie }))).json();
  return { cookie, me, token: linkIn(a.mail), verify: await v.json() };
}

// ---------- candidate ----------

test('candidate: create page, verify link (GET never spends it), account active with site + consent, profile and CV work', async () => {
  const w = await world();
  const page = await w.fetch(req('GET', '/ie/account/register', { json: false }));
  assert.equal(page.status, 200);
  assert.equal(page.headers.get('Referrer-Policy'), 'same-origin');
  const html = await page.text();
  assert.match(html, /<h1>Create an account<\/h1>/);
  assert.match(html, /<input type="checkbox" id="rg-consent" name="consent" value="yes">/, 'consent box present and NOT pre-ticked');
  assert.ok(html.includes('href="/ie/privacy/index.html"'));
  assert.match(html, /Used GreenJobs before\?/);
  assert.ok(html.includes('mailto:rashieda.ely@greenjobs.ie'));
  // the static build's directory URL is served too (old candRegister.asp redirects there)
  assert.equal((await w.fetch(req('GET', '/ie/account/register/', { json: false }))).status, 200);

  const a = await ask(w, '/ie/account/register', candidate({ email: ' Nora@Example.com ', consent: 'yes' }));
  assert.equal(a.j.message, 'register_sent');
  assert.equal(a.mail.payload.subject, 'Finish creating your GreenJobs account');
  const token = linkIn(a.mail);
  const row = w.db.q('SELECT token_hash, kind, site, payload_json, expires_at FROM account_signups')[0];
  assert.notEqual(row.token_hash, token);
  assert.ok(!JSON.stringify(row).includes(token.split('.')[0]), 'token hashed at rest');
  assert.equal(row.expires_at, '2026-11-07T10:15:00Z');
  const g = await w.fetch(req('GET', `/ie/account/register/verify?t=${encodeURIComponent(token)}`, { json: false }));
  assert.match(await g.text(), /Finish registering/);
  assert.equal(w.db.q('SELECT used_at FROM account_signups')[0].used_at, null);

  const v = await w.fetch(req('POST', '/ie/account/register/verify', { body: { t: token } }));
  assert.equal(v.status, 200);
  assert.equal((await v.json()).message, 'registered');
  const acct = w.db.q("SELECT id, status, origin, first_name, last_name FROM accounts WHERE email_norm = 'nora@example.com'")[0];
  assert.deepEqual({ ...acct, id: undefined }, { id: undefined, status: 'active', origin: 'signup', first_name: 'Nora', last_name: 'Field' });
  assert.deepEqual(w.db.q('SELECT site, kind, marketing_consent, consent_at FROM account_registrations WHERE account_id = ?1', acct.id),
    [{ site: 'ie', kind: 'candidate', marketing_consent: 1, consent_at: '2026-11-07T10:00:00Z' }]);
  assert.deepEqual(w.db.q('SELECT status, consent_at FROM newsletter_subscribers WHERE email_norm = ?1', 'nora@example.com'), [{ status: 'active', consent_at: '2026-11-07T10:00:00Z' }]);
  assert.equal(w.db.q('SELECT payload_json FROM account_signups')[0].payload_json, '{}', 'typed details cleared once used');
  assert.ok(w.db.q("SELECT 1 FROM audit_log WHERE action = 'account.register' AND entity_id = ?1", acct.id).length === 1);
  assert.ok(!JSON.stringify(w.db.q("SELECT detail_json FROM audit_log WHERE action = 'account.register'")).includes('nora'));

  const cookie = cookieOf(v);
  const me = await (await w.fetch(req('GET', '/ie/account/', { cookie }))).json();
  assert.equal(me.signed_in, true);
  assert.equal(me.account.email, 'nora@example.com');
  // the existing profile and CV features work for the new account
  const p = await w.fetch(req('POST', '/ie/account/profile', { cookie, body: { csrf: me.csrf, first_name: 'Nora', last_name: 'Field', headline: 'Ecologist' } }));
  assert.equal(p.status, 200);
  const fd = new FormData();
  fd.set('csrf', me.csrf);
  fd.set('cv', new Blob([PDF_BYTES], { type: 'application/pdf' }), 'cv.pdf');
  const cv = await w.fetch(new Request('https://greenjobs.ie/ie/account/cv', { method: 'POST', body: fd, headers: { Cookie: cookie, Origin: 'https://greenjobs.ie', Accept: 'application/json', 'CF-Connecting-IP': '198.51.100.250' } }));
  assert.equal(cv.status, 200, await cv.clone().text());
  // a reused link is refused cleanly
  const again = await w.fetch(req('POST', '/ie/account/register/verify', { body: { t: token } }));
  assert.equal(again.status, 400);
  assert.deepEqual(await again.json(), { error: 'link_invalid', reason: 'used' });
  const againHtml = await w.fetch(req('POST', '/ie/account/register/verify', { body: { t: token }, json: false }));
  assert.match(await againHtml.text(), /not valid, has expired or was already used/);
});

test('candidate: consent is OFF by default (recorded as 0, no newsletter row)', async () => {
  const w = await world();
  const s = await registerCandidate(w);
  assert.equal(s.verify.message, 'registered');
  assert.deepEqual(w.db.q('SELECT marketing_consent FROM account_registrations'), [{ marketing_consent: 0 }]);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM newsletter_subscribers')[0].n, 0);
});

test('candidate: bad input is refused and nothing is mailed or stored', async () => {
  const w = await world();
  const cases = [
    [{ email: 'not-an-email' }, ['email']],
    [{ email: 'a@b.c\r\nBcc: x@evil.example' }, ['email']],
    [{ name: '' }, ['name']],
    [{ name: '<script>alert(1)</script>' }, ['name']],
    [{ name: 'x'.repeat(121) }, ['name']],
    [{ privacy: undefined }, ['privacy']],
    [{ privacy: 'no' }, ['privacy']],
    [{ consent: 'maybe' }, ['consent']],
  ];
  for (const [o, fields] of cases) {
    const body = candidate(o);
    for (const k of Object.keys(body)) if (body[k] === undefined) delete body[k];
    const { r, j } = await ask(w, '/ie/account/register', body);
    assert.equal(r.status, 400, JSON.stringify(o));
    assert.deepEqual(j.fields, fields);
  }
  assert.equal(w.mail.calls.length, 0);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM account_signups')[0].n, 0);
  // oversized body
  const big = await w.fetch(req('POST', '/ie/account/register', { body: candidate({ name: 'x'.repeat(20000) }) }));
  assert.equal(big.status, 413);
});

test('candidate: an already-registered address gets the identical answer; its mail is a sign-in link, no second account', async () => {
  const w = await world();
  const fresh = await ask(w, '/ie/account/register', candidate({ email: 'brand.new@example.com' }));
  const dup = await ask(w, '/ie/account/register', candidate({ email: 'known@example.com' }));
  assert.equal(fresh.r.status, dup.r.status);
  assert.deepEqual(fresh.j, dup.j, 'same JSON for a new and a known address');
  const h1 = await w.fetch(req('POST', '/ie/account/register', { body: candidate({ email: 'brand.two@example.com' }), json: false }));
  const h2 = await w.fetch(req('POST', '/ie/account/register', { body: candidate({ email: 'KNOWN@example.com' }), json: false }));
  assert.equal(h1.status, h2.status);
  assert.equal(h1.headers.get('Location'), h2.headers.get('Location'));
  assert.equal(dup.mail.payload.subject, 'You already have a GreenJobs account');
  assert.match(dup.mail.payload.text, /You already have an account/);
  const t = linkIn(dup.mail, 'verify');
  assert.ok(t, 'a normal sign-in link');
  const v = await w.fetch(req('POST', '/ie/account/verify', { body: { t } }));
  assert.equal(v.status, 200);
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM accounts WHERE email_norm = 'known@example.com'")[0].n, 1);
  // an account needing staff help: same answer, a "where to write" mail, nothing usable
  const stuck = await ask(w, '/ie/account/register', candidate({ email: 'stuck@example.com' }));
  assert.deepEqual(stuck.j, fresh.j);
  assert.equal(stuck.mail.payload.subject, 'Your GreenJobs account');
  assert.equal(linkIn(stuck.mail, 'verify'), null);
  assert.equal(linkIn(stuck.mail), null);
});

test('candidate: expired and forged links are refused; a deleted account can register again', async () => {
  const w = await world();
  const a = await ask(w, '/ie/account/register', candidate());
  w.advance(16 * 60 * 1000);
  const v = await w.fetch(req('POST', '/ie/account/register/verify', { body: { t: linkIn(a.mail) } }));
  assert.equal(v.status, 400);
  assert.equal((await v.json()).reason, 'expired');
  const forged = await w.fetch(req('POST', '/ie/account/register/verify', { body: { t: 'cmd8eHw5OTk5OTk5OTk5.AAAA' } }));
  assert.equal((await forged.json()).reason, 'invalid');
  // a sign-in token is not a registration token (and vice versa)
  const b = await ask(w, '/ie/account/sign-in', { email: 'known@example.com' });
  const cross = await w.fetch(req('POST', '/ie/account/register/verify', { body: { t: linkIn(b.mail, 'verify') } }));
  assert.equal((await cross.json()).reason, 'invalid');
  // delete then re-register: the same id comes back to life, empty
  const s = await registerCandidate(w, { email: 'again@example.com' });
  const del = await w.fetch(req('POST', '/ie/account/delete', { cookie: s.cookie, body: { csrf: s.me.csrf, confirm: 'delete' } }));
  assert.equal(del.status, 200);
  const s2 = await registerCandidate(w, { email: 'again@example.com', name: 'Again Person' });
  assert.equal(s2.me.account.id, s.me.account.id);
  assert.equal(s2.me.account.first_name, 'Again');
});

test('rate limits: 5 registrations per IP per 10 min; 3 links per address per hour and 6 a day across sign-in + registration', async () => {
  const w = await world();
  const ip = '203.0.113.77';
  for (let i = 0; i < 5; i++) assert.equal((await ask(w, '/ie/account/register', candidate({ email: `r${i}@example.com` }), { ip })).r.status, 200);
  const sixth = await w.fetch(req('POST', '/ie/account/register', { body: candidate({ email: 'r9@example.com' }), ip }));
  assert.equal(sixth.status, 429);
  // per recipient: sign-in + register + company share one cap
  const w2 = await world();
  assert.equal((await ask(w2, '/ie/account/sign-in', { email: 'cap@example.com' })).j.message, 'sent');
  assert.equal((await ask(w2, '/ie/account/register', candidate({ email: 'cap@example.com' }))).j.message, 'register_sent');
  assert.equal((await ask(w2, '/ie/account/register-company', company({ email: 'cap@example.com' }))).j.message, 'company_sent');
  const over = await ask(w2, '/ie/account/register', candidate({ email: 'cap@example.com' }));
  assert.equal(over.j.message, 'throttled');
  const overSignIn = await ask(w2, '/ie/account/sign-in', { email: 'cap@example.com' });
  assert.equal(overSignIn.j.message, 'throttled');
  const page = await (await w2.fetch(req('GET', '/ie/account/?m=throttled', { json: false }))).text();
  assert.match(page, /We already emailed that address a few minutes ago, so we did not send another email now/);
  assert.equal(w2.mail.calls.filter((c) => c.payload.to[0] === 'cap@example.com').length, 3);
  // the hour passes: 3 more today, then the daily cap
  w2.advance(61 * 60 * 1000);
  for (let i = 0; i < 3; i++) assert.equal((await ask(w2, '/ie/account/sign-in', { email: 'cap@example.com' })).j.message, 'sent');
  w2.advance(61 * 60 * 1000);
  assert.equal((await ask(w2, '/ie/account/sign-in', { email: 'cap@example.com' })).j.message, 'throttled', '6 a day');
});

// ---------- sign-in never says "emailed" unless it emailed ----------

test('sign-in: unknown address gets exactly one "create an account" mail; the page is identical to a known address', async () => {
  const w = await world();
  const known = await ask(w, '/ie/account/sign-in', { email: 'known@example.com' });
  const unknown = await ask(w, '/ie/account/sign-in', { email: 'nobody.here@example.com' });
  const stuck = await ask(w, '/ie/account/sign-in', { email: 'stuck@example.com' });
  assert.deepEqual(known.j, unknown.j);
  assert.deepEqual(known.j, stuck.j);
  assert.equal(known.j.message, 'sent');
  assert.equal(known.mail.payload.subject, 'Your GreenJobs sign-in link');
  assert.equal(unknown.mail.payload.subject, 'Create your GreenJobs account');
  assert.ok(unknown.mail.payload.text.includes('https://greenjobs.ie/ie/account/register'));
  assert.ok(unknown.mail.payload.text.includes('https://greenjobs.ie/ie/account/register-company'));
  assert.equal(linkIn(unknown.mail, 'verify'), null, 'no usable link for an address with no account');
  assert.equal(stuck.mail.payload.subject, 'Your GreenJobs account');
  // HTML: the same redirect, and the page copy that follows is the same and true
  const l1 = (await w.fetch(req('POST', '/ie/account/sign-in', { body: { email: 'known@example.com' }, json: false }))).headers.get('Location');
  const l2 = (await w.fetch(req('POST', '/ie/account/sign-in', { body: { email: 'other.nobody@example.com' }, json: false }))).headers.get('Location');
  assert.equal(l1, l2);
  const sent = await (await w.fetch(req('GET', l1, { json: false }))).text();
  assert.match(sent, /We have emailed that address\. If it has a GreenJobs account, the email has your sign-in link/);
  // the sign-in page offers both registration routes
  const signin = await (await w.fetch(req('GET', '/ie/account/', { json: false }))).text();
  assert.match(signin, /New here\? <a href="\/ie\/account\/register">Create an account<\/a>/);
  assert.match(signin, /Registering a company\? <a href="\/ie\/account\/register-company">Register your company<\/a>/);
  assert.doesNotMatch(signin, /Your candidate or employer account came with it/);
});

test('mail failure: an honest "could not send" (never "we have emailed"); the failure is alerted like every failed mail', async () => {
  const w = await world();
  w.mail.ok = false;
  for (const [path, body] of [['/ie/account/sign-in', { email: 'nobody.x@example.com' }], ['/ie/account/sign-in', { email: 'known@example.com' }],
    ['/ie/account/register', candidate({ email: 'fail@example.com' })]]) {
    const r = await w.fetch(req('POST', path, { body }));
    assert.equal(r.status, 503);
    assert.equal((await r.json()).error, 'mail_failed');
  }
  assert.ok(w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'delivery.failed'")[0].n >= 3, 'delivery.failed row per failed mail');
  assert.ok(w.mail.calls.some((c) => c.payload.to[0] === 'ops@greenjobs.ie'), 'ops alert attempted');
});

test('csrf: registration POSTs need a same-origin Origin', async () => {
  const w = await world();
  assert.equal((await w.fetch(req('POST', '/ie/account/register', { body: candidate(), origin: 'https://evil.example' }))).status, 403);
  assert.equal((await w.fetch(req('POST', '/ie/account/register', { body: candidate(), origin: 'null' }))).status, 403);
  assert.equal((await w.fetch(req('POST', '/ie/account/register-company', { body: company(), origin: null }))).status, 403);
  assert.equal(w.mail.calls.length, 0);
  assert.equal((await w.fetch(req('POST', '/ie/account/register', { body: candidate() }))).status, 200);
});

// ---------- companies ----------

async function registerCompany(w, o = {}, site = 'ie') {
  const a = await ask(w, `/${site}/account/register-company`, company(o), { site });
  assert.equal(a.j.message, 'company_sent');
  assert.equal(a.mail.payload.subject, 'Confirm your GreenJobs company registration');
  const n = w.mail.calls.length;
  const v = await w.fetch(req('POST', `/${site}/account/register/verify`, { site, body: { t: linkIn(a.mail) } }));
  assert.equal(v.status, 200, await v.clone().text());
  const j = await v.json();
  assert.equal(j.message, 'company_registered');
  const cookie = cookieOf(v);
  return { cookie, employers: j.employers, staffMail: w.mail.calls.slice(n) };
}

const postJob = (w, cookie, site = 'ie') => w.fetch(new Request(`https://${host(site)}/api/employer/jobs`, {
  method: 'POST',
  body: JSON.stringify({ title: 'Wind Analyst', location: 'Cork', description: 'Analyse wind resource data for onshore projects in Munster.', sectors: ['Wind energy'], status: 'live', closing: '2026-12-20' }),
  headers: { Cookie: cookie, Origin: `https://${host(site)}`, 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID(), 'CF-Connecting-IP': '198.51.100.240' },
}));
const listJobs = (w, cookie, site = 'ie') => w.fetch(new Request(`https://${host(site)}/api/employer/jobs`, { headers: { Cookie: cookie, 'CF-Connecting-IP': '198.51.100.241' } }));

test('company: register (both boards) -> pending, audit-logged, staff mailed; pending cannot post (server-side)', async () => {
  const w = await world();
  const page = await (await w.fetch(req('GET', '/ie/account/register-company', { json: false }))).text();
  assert.match(page, /<h1>Register your company<\/h1>/);
  assert.match(page, /A new company starts with 0 job credits/);
  const s = await registerCompany(w, { sites: 'both', company_name: 'Acme & "Sons"' });
  assert.equal(s.employers.length, 2);
  const emps = w.db.q("SELECT id, site, source, name, contact_email, website FROM employers WHERE source = 'console' ORDER BY site");
  assert.deepEqual(emps.map((e) => [e.site, e.name, e.contact_email, e.website]),
    [['ie', 'Acme & "Sons"', 'pat@brightwind.example', 'https://brightwind.example/'], ['uk', 'Acme & "Sons"', 'pat@brightwind.example', 'https://brightwind.example/']]);
  assert.ok(emps.every((e) => /^(ie|uk):gj:[0-9a-f-]{36}$/.test(e.id)));
  assert.deepEqual(w.db.q('SELECT pending, job_credits FROM employer_entitlements ORDER BY site'), [{ pending: 1, job_credits: 0 }, { pending: 1, job_credits: 0 }]);
  assert.deepEqual(w.db.q('SELECT status FROM employer_registrations ORDER BY site').map((r) => r.status), ['pending', 'pending']);
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'employer.register'")[0].n, 2);
  assert.ok(!JSON.stringify(w.db.q("SELECT detail_json FROM audit_log WHERE action = 'employer.register'")).includes('pat@'));
  assert.equal(s.staffMail.length, 1, 'one staff notification per registration');
  assert.deepEqual(s.staffMail[0].payload.to, ['ops@greenjobs.ie']);
  assert.match(s.staffMail[0].payload.subject, /new company waiting for approval/);
  assert.match(s.staffMail[0].payload.text, /Boards: greenjobs\.ie and greenjobs\.co\.uk/);
  // the account page tells the truth (escaped) and offers no posting button
  const me = await (await w.fetch(req('GET', '/ie/account/', { cookie: s.cookie }))).json();
  assert.equal(me.employer.posting, false);
  assert.equal(me.registrations.length, 2);
  const html = await (await w.fetch(req('GET', '/ie/account/', { cookie: s.cookie, json: false }))).text();
  assert.ok(html.includes('Acme &amp; &quot;Sons&quot;'));
  assert.match(html, /GreenJobs staff review every new company; you will get an email when this one is approved/);
  assert.doesNotMatch(html, /Post and manage your jobs/);
  // server-enforced: the API refuses a pending company
  const l = await listJobs(w, s.cookie);
  assert.equal(l.status, 403);
  assert.equal((await l.json()).error, 'pending_approval');
  assert.equal((await postJob(w, s.cookie)).status, 403);
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM jobs WHERE source = 'console'")[0].n, 0);
});

test('company: bad input refused (XSS, phone, website, sites, privacy); nothing mailed', async () => {
  const w = await world();
  for (const [o, field] of [[{ company_name: '<img src=x onerror=alert(1)>' }, 'company_name'], [{ company_name: 'A' }, 'company_name'],
    [{ phone: 'call me' }, 'phone'], [{ website: 'javascript:alert(1)' }, 'website'], [{ website: 'https://user:pw@x.example' }, 'website'],
    [{ sites: 'fr' }, 'sites'], [{ privacy: '' }, 'privacy'], [{ contact_name: '' }, 'contact_name'], [{ email: 'nope' }, 'email']]) {
    const { r, j } = await ask(w, '/ie/account/register-company', company(o));
    assert.equal(r.status, 400, JSON.stringify(o));
    assert.deepEqual(j.fields, [field]);
  }
  assert.equal(w.mail.calls.length, 0);
});

test('staff: Pending companies list; approve (credits) -> approved mail + can post; reject -> cannot post; decisions are final', async () => {
  const w = await world();
  const s = await registerCompany(w, { sites: 'both' });
  const [ieId, ukId] = s.employers;
  // the console page carries the section; the list is per site
  const consolePage = await (await w.fetch(await adminRequest('GET', '/admin/accounts'))).text();
  assert.match(consolePage, /<h2>Pending companies<\/h2>/);
  const posting = await (await w.fetch(await adminRequest('GET', '/admin/'))).text();
  assert.match(posting, /Pending companies \(self-registered, awaiting approval\)/);
  const js = await (await w.fetch(await adminRequest('GET', '/admin/accounts.js'))).text();
  assert.ok(js.includes('textContent') && !/innerHTML/.test(js), 'staff list renders as text');
  const list = await (await w.fetch(await adminRequest('GET', '/api/admin/registrations'))).json();
  assert.deepEqual(list.registrations.map((r) => r.employer_id), [ieId]);
  // a service token never decides
  const svc = { claims: { email: undefined, sub: '', common_name: SVC } };
  assert.equal((await w.fetch(await adminRequest('POST', `/api/admin/registrations/${ieId}/approve`, { ...svc, body: {} }))).status, 403);
  assert.equal((await w.fetch(await adminRequest('POST', `/api/admin/registrations/${ieId}/approve`, { body: { job_credits: -1 } }))).status, 400);
  assert.equal((await w.fetch(await adminRequest('POST', `/api/admin/registrations/${ukId}/approve`, { body: {} }))).status, 404, 'another board\'s company is not decided here');
  const n = w.mail.calls.length;
  const ok = await w.fetch(await adminRequest('POST', `/api/admin/registrations/${ieId}/approve`, { body: { job_credits: 2 } }));
  assert.equal(ok.status, 200);
  assert.deepEqual(await ok.json(), { employer_id: ieId, status: 'approved', job_credits: 2, mail: 'sent' });
  const approved = w.mail.calls.slice(n);
  assert.equal(approved.length, 1);
  assert.deepEqual(approved[0].payload.to, ['pat@brightwind.example']);
  assert.equal(approved[0].payload.subject, 'Your GreenJobs company account is approved');
  assert.equal((await w.fetch(await adminRequest('POST', `/api/admin/registrations/${ieId}/approve`, { body: {} }))).status, 409, 'decided once');
  assert.deepEqual(w.db.q('SELECT pending, job_credits FROM employer_entitlements WHERE employer_id = ?1', ieId), [{ pending: 0, job_credits: 2 }]);
  assert.equal(w.db.q("SELECT delta FROM employer_entitlement_ledger WHERE employer_id = ?1 AND kind = 'adjust'", ieId)[0].delta, 2);
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'employer.registration_approve'")[0].n, 1);
  // approved: posts on ie, one credit used
  const p = await postJob(w, s.cookie);
  assert.equal(p.status, 201, await p.clone().text());
  assert.equal(w.db.q('SELECT job_credits FROM employer_entitlements WHERE employer_id = ?1', ieId)[0].job_credits, 1);
  const me = await (await w.fetch(req('GET', '/ie/account/', { cookie: s.cookie }))).json();
  assert.equal(me.employer.posting, true);
  // reject the UK one on the UK console: still cannot post there
  const rej = await w.fetch(await adminRequest('POST', `/api/admin/registrations/${ukId}/reject`, { host: 'greenjobs.co.uk', body: {} }));
  assert.equal(rej.status, 200);
  assert.equal(w.mail.calls.length, n + 1, 'no mail on a rejection');
  const ukCookie = (await registerCompanySignIn(w)).cookie;
  assert.equal((await postJob(w, ukCookie, 'uk')).status, 403);
  assert.equal((await w.fetch(await adminRequest('POST', `/api/admin/registrations/${ukId}/approve`, { host: 'greenjobs.co.uk', body: {} }))).status, 409, 'a rejection is final here');
  const rejected = await (await w.fetch(await adminRequest('GET', '/api/admin/registrations?status=rejected', { host: 'greenjobs.co.uk' }))).json();
  assert.deepEqual(rejected.registrations.map((r) => r.employer_id), [ukId]);
});

async function registerCompanySignIn(w) {
  // the company's contact signs in on the UK board (email link)
  const a = await ask(w, '/uk/account/sign-in', { email: 'pat@brightwind.example' }, { site: 'uk' });
  const v = await w.fetch(req('POST', '/uk/account/verify', { site: 'uk', body: { t: linkIn(a.mail, 'verify') } }));
  return { cookie: cookieOf(v) };
}

test('company: approved with the default 0 credits cannot post until staff add credits (no silent unlimited posting)', async () => {
  const w = await world();
  const s = await registerCompany(w);
  const ok = await w.fetch(await adminRequest('POST', `/api/admin/registrations/${s.employers[0]}/approve`, { body: {} }));
  assert.equal((await ok.json()).job_credits, 0);
  const p = await postJob(w, s.cookie);
  assert.equal(p.status, 409);
  assert.equal((await p.json()).error, 'no_job_credits');
});

// ---------- saved roles follow the account (panel item 10) ----------

test('saved roles: the board script syncs with the account API; the API takes the board ids (form POST, same origin)', async () => {
  const main = readFileSync(resolve(REPO, 'deliverables/greenjobs_redesign_2026-09-22/src/js/main.js'), 'utf8');
  assert.match(main, /AU \+ 'saved-jobs'/);
  assert.match(main, /new URLSearchParams\(\{ csrf: acct, action: a, job_id: id \}\)/);
  assert.match(main, /data-live-api/, 'only where the Worker answers on this host');
  const w = await world();
  seedJob(w, { id: 'ie:strat:4242', title: 'Hydrologist' });
  const s = await registerCandidate(w);
  // exactly what main.js sends: urlencoded csrf + action + job_id (the board's data-save id: "4242")
  const send = (action, id) => w.fetch(new Request('https://greenjobs.ie/ie/account/saved-jobs', {
    method: 'POST', body: `csrf=${encodeURIComponent(s.me.csrf)}&action=${action}&job_id=${encodeURIComponent(id)}`,
    headers: { Cookie: s.cookie, Origin: 'https://greenjobs.ie', Accept: 'application/json', 'Content-Type': 'application/x-www-form-urlencoded', 'CF-Connecting-IP': '198.51.100.230' },
  }));
  assert.equal((await send('save', '4242')).status, 200);
  let me = await (await w.fetch(req('GET', '/ie/account/', { cookie: s.cookie }))).json();
  assert.deepEqual(me.saved_jobs.map((j) => j.job_id), ['ie:strat:4242']);
  assert.equal((await send('remove', '4242')).status, 200);
  me = await (await w.fetch(req('GET', '/ie/account/', { cookie: s.cookie }))).json();
  assert.equal(me.saved_jobs.length, 0);
});

test('company: replaying a verify link creates nothing twice', async () => {
  const w = await world();
  const a = await ask(w, '/ie/account/register-company', company());
  const t = linkIn(a.mail);
  assert.equal((await w.fetch(req('POST', '/ie/account/register/verify', { body: { t } }))).status, 200);
  const again = await w.fetch(req('POST', '/ie/account/register/verify', { body: { t } }));
  assert.equal((await again.json()).reason, 'used');
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM employers WHERE source = 'console'")[0].n, 1);
});

test('B5.1: new-company staff notification goes to every address in REGISTRATION_NOTIFY_EMAIL (invalid ones dropped)', async () => {
  const w = await world({ REGISTRATION_NOTIFY_EMAIL: 'diana@greenjobs.ie, rashieda@greenjobs.ie,not-an-email,debanjan@prodcraft.fyi' });
  const s = await registerCompany(w, { sites: 'ie' });
  assert.equal(s.staffMail.length, 1);
  assert.deepEqual(s.staffMail[0].payload.to, ['diana@greenjobs.ie', 'rashieda@greenjobs.ie', 'debanjan@prodcraft.fyi']);
});
