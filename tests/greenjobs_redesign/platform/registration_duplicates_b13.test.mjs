// B13 (Dec 2026): one company per address and board. A double press, a second registration or two links pressed at the
// same moment never make a second company; the same company name from another address stays a separate, pending company
// that staff see as a possible duplicate; the anonymous form's answer never changes. Real Worker, real migrations, the
// recording mail transport. No network.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld } from './helpers.mjs';

const HOSTS = { ie: 'greenjobs.ie', uk: 'greenjobs.co.uk' };
const STAFF = 'ops@greenjobs.ie';
const world = (env = {}) => makeWorld({ ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: 'account-signing-key-0123456789abcdef-test', ACCOUNT_CV_STORE: 'r2',
  EMPLOYER_POSTING_ENABLED: '1', DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', OPS_ALERT_EMAIL: STAFF, ...env });
let ip = 0;
const post = (path, body, { site = 'ie', json = true } = {}) => new Request(`https://${HOSTS[site]}${path}`, { method: 'POST', body: new URLSearchParams(body).toString(),
  headers: { Origin: `https://${HOSTS[site]}`, 'Content-Type': 'application/x-www-form-urlencoded', 'CF-Connecting-IP': `198.51.100.${(ip += 1) % 250}`, ...(json ? { Accept: 'application/json' } : {}) } });
const company = (o = {}) => ({ company_name: 'Bright Wind Ltd', contact_name: 'Pat Byrne', email: 'pat@brightwind.example', phone: '+353 1 234 5678', website: 'brightwind.example', sites: 'ie', privacy: 'yes', ...o });
const n = (w, sql, ...b) => w.db.q(sql, ...b)[0].n;
const companies = (w) => n(w, 'SELECT COUNT(*) AS n FROM employers');
const staffMails = (w) => w.mail.calls.filter((c) => /new company waiting for approval/.test(c.payload.subject));
const session = (r) => /=[^;]+/.test(r.headers.get('Set-Cookie') || '');

/** Ask for a registration link; returns {token, status, body}. */
async function link(w, o = {}, site = 'ie') {
  const before = w.mail.calls.length;
  const r = await w.fetch(post(`/${site}/account/register-company`, company(o), { site }));
  const text = await r.text();
  const mail = w.mail.calls.slice(before).find((c) => /register\/verify\?t=/.test(c.payload.text));
  assert.ok(mail, `a link was mailed: ${text}`);
  return { token: decodeURIComponent(/register\/verify\?t=(\S+)/.exec(mail.payload.text)[1]), status: r.status, body: text, mail };
}
const press = (w, token, site = 'ie', json = true) => w.fetch(post(`/${site}/account/register/verify`, { t: token }, { site, json }));
async function register(w, o = {}, site = 'ie') {
  const r = await press(w, (await link(w, o, site)).token, site);
  assert.equal(r.status, 200, await r.clone().text());
  return { r, j: await r.json() };
}
const pending = async (w, site = 'ie') => (await (await w.fetch(await adminRequest('GET', '/api/admin/registrations', { host: HOSTS[site] }))).json()).registrations;

for (const site of ['ie', 'uk']) {
  test(`${site}: a second registration from the same address creates no second company, mails staff once and says so`, async () => {
    const w = await world();
    const a = await register(w, { sites: site }, site);
    assert.equal(a.j.message, 'company_registered');
    const b = await register(w, { sites: site, company_name: 'Bright Wind Limited' }, site); // the 9 Dec case: typed again, slightly different
    assert.equal(b.j.message, 'company_exists');
    assert.deepEqual(b.j.employers, []);
    assert.ok(session(b.r), 'the address is proven: the person is signed in');
    for (const t of ['employers', 'employer_entitlements', 'employer_accounts', 'employer_registrations']) assert.equal(n(w, `SELECT COUNT(*) AS n FROM ${t}`), 1, t);
    assert.equal(staffMails(w).length, 1);
    assert.deepEqual(w.db.q("SELECT entity_id FROM audit_log WHERE action = 'employer.register_exists'").map((x) => x.entity_id), a.j.employers);
    assert.equal(n(w, "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'employer.register'"), 1);
    const page = await (await w.fetch(new Request(`https://${HOSTS[site]}/${site}/account/?m=company_exists`))).text();
    assert.match(page, /already has a company on GreenJobs, so we did not create a second one/);
  });
}

test('double form submit: two links, pressed one after the other or at the same moment -> one company', async () => {
  for (const together of [false, true]) {
    const w = await world();
    const [l1, l2] = [await link(w), await link(w)];
    assert.notEqual(l1.token, l2.token);
    const rs = together ? await Promise.all([press(w, l1.token), press(w, l2.token)]) : [await press(w, l1.token), await press(w, l2.token)];
    const msgs = (await Promise.all(rs.map((r) => r.json()))).map((j) => j.message).sort();
    assert.deepEqual(msgs, ['company_exists', 'company_registered']);
    assert.equal(companies(w), 1);
    assert.equal(n(w, 'SELECT COUNT(*) AS n FROM employer_registrations'), 1);
    assert.equal(staffMails(w).length, 1);
  }
});

test('the account appears between the two account reads of a second press: that person is signed in, not sent to staff', async () => {
  const w = await world();
  const [l1, l2] = [await link(w), await link(w)];
  const real = w.env.DB.prepare.bind(w.env.DB);
  let first = null;
  w.env.DB.prepare = (sql) => {
    const st = real(sql);
    if (first || !/SELECT id, status FROM accounts WHERE email_norm/.test(sql)) return st;
    return { bind: (...b) => ({ first: async () => {
      const row = await st.bind(...b).first(); // read: no account yet
      if (!first) { w.env.DB.prepare = real; first = await press(w, l1.token); } // then the other press finishes
      return row;
    } }) };
  };
  const second = await press(w, l2.token);
  assert.equal(first.status, 200);
  assert.equal((await first.json()).message, 'company_registered');
  assert.equal(second.status, 200, await second.clone().text());
  assert.ok(session(second));
  assert.equal((await second.json()).message, 'company_exists');
  for (const t of ['accounts', 'employers', 'employer_registrations']) assert.equal(n(w, `SELECT COUNT(*) AS n FROM ${t}`), 1, t);
  assert.equal(staffMails(w).length, 1);
});

test('the same link pressed twice, or five times at once: one company, one staff mail; the page does not send the person to register again', async () => {
  const w = await world();
  const { token } = await link(w);
  const rs = await Promise.all([1, 2, 3, 4, 5].map(() => press(w, token)));
  assert.deepEqual(rs.map((r) => r.status).sort(), [200, 400, 400, 400, 400]);
  assert.equal(companies(w), 1);
  assert.equal(staffMails(w).length, 1);
  const again = await press(w, token, 'ie', false);
  assert.equal(again.status, 400);
  assert.ok(!session(again), 'a spent link never opens a session');
  const html = await again.text();
  assert.match(html, /You do not need to register again/);
  assert.doesNotMatch(html, /<main[\s\S]*register-company[\s\S]*<\/main>/);
  assert.equal(companies(w), 1);
});

test('no leak: the anonymous form answers the same for a known address, a known company name and a new one', async () => {
  const w = await world();
  const first = await link(w);
  await press(w, first.token);
  const sameEmail = await link(w);
  const sameName = await link(w, { email: 'sam@elsewhere.example' });
  const fresh = await link(w, { email: 'new@new.example', company_name: 'New Firm' });
  for (const x of [sameEmail, sameName, fresh]) {
    assert.equal(x.status, first.status);
    assert.equal(x.body, first.body);
    assert.equal(x.mail.payload.subject, first.mail.payload.subject);
  }
});

test('same name, other address: a separate PENDING company, never attached to the first; staff see a possible duplicate, the person does not', async () => {
  const w = await world();
  const a = await register(w);
  const b = await register(w, { email: 'sam@elsewhere.example', contact_name: 'Sam Roe', company_name: 'BRIGHT WIND LIMITED', website: '' });
  assert.equal(b.j.message, 'company_registered');
  assert.ok(!JSON.stringify(b.j).includes(a.j.employers[0]), 'the first company is not disclosed');
  assert.deepEqual(w.db.q('SELECT email_norm, employer_id FROM employer_accounts ORDER BY email_norm').map((x) => ({ ...x })),
    [{ email_norm: 'pat@brightwind.example', employer_id: a.j.employers[0] }, { email_norm: 'sam@elsewhere.example', employer_id: b.j.employers[0] }]);
  assert.equal(n(w, 'SELECT pending AS n FROM employer_entitlements WHERE employer_id = ?1', b.j.employers[0]), 1, 'it cannot post until staff approve');
  const [m1, m2] = staffMails(w);
  assert.doesNotMatch(m1.payload.text, /POSSIBLE DUPLICATE/);
  assert.match(m2.payload.text, /POSSIBLE DUPLICATE/);
  assert.ok(m2.payload.text.includes(`Bright Wind Ltd (${a.j.employers[0]}, waiting for approval)`));
  const rows = await pending(w);
  assert.deepEqual(rows.map((r) => r.possible_duplicates.map((d) => d.id)).flat().sort(), [a.j.employers[0], b.j.employers[0]].sort());
});

test('an imported company with that contact email but no login: registered as pending and flagged; an unrelated company is not flagged', async () => {
  const w = await world();
  w.db.sqlite.exec(`INSERT INTO employers (id, site, source, source_id, name, name_norm, contact_email, created_at, updated_at)
    VALUES ('ie:st:9', 'ie', 'strategies', '9', 'Old Name', 'old name', 'Pat@BrightWind.example', '2020-01-01T00:00:00Z', '2020-01-01T00:00:00Z')`);
  await register(w);
  await register(w, { email: 'x@other.example', company_name: 'Other Firm' });
  const rows = await pending(w);
  const by = Object.fromEntries(rows.map((r) => [r.company_name, r.possible_duplicates]));
  assert.deepEqual(by['Bright Wind Ltd'], [{ id: 'ie:st:9', name: 'Old Name', state: 'on the board' }]);
  assert.deepEqual(by['Other Firm'], []);
});

test('boards are separate: a company on IE does not block UK; "both" creates only the missing one', async () => {
  const w = await world();
  const a = await register(w);
  const both = await register(w, { sites: 'both' });
  assert.equal(both.j.message, 'company_registered');
  assert.equal(both.j.employers.length, 1);
  assert.ok(both.j.employers[0].startsWith('uk:'));
  assert.deepEqual(w.db.q('SELECT site FROM employers ORDER BY site').map((x) => x.site), ['ie', 'uk']);
  const last = staffMails(w).at(-1).payload.text;
  assert.match(last, /Boards: greenjobs\.co\.uk\n/);
  assert.ok(!last.includes(a.j.employers[0]));
  assert.deepEqual((await pending(w, 'uk'))[0].possible_duplicates, [], 'the IE company is not a duplicate on UK');
});

test('an APPROVED company also blocks a second one; a rejected or lapsed one does not, and the new one is flagged', async () => {
  const w = await world();
  const a = await register(w);
  const id = a.j.employers[0];
  assert.equal((await w.fetch(await adminRequest('POST', `/api/admin/registrations/${id}/approve`, { body: {} }))).status, 200);
  assert.equal((await register(w)).j.message, 'company_exists');
  assert.equal(companies(w), 1);
  w.db.sqlite.exec("UPDATE employer_accounts SET expires_at = '2026-01-01T00:00:00Z'");
  assert.equal((await register(w)).j.message, 'company_registered');

  const w2 = await world();
  const r1 = await register(w2);
  assert.equal((await w2.fetch(await adminRequest('POST', `/api/admin/registrations/${r1.j.employers[0]}/reject`, { body: {} }))).status, 200);
  assert.equal((await register(w2)).j.message, 'company_registered');
  assert.deepEqual((await pending(w2))[0].possible_duplicates, [{ id: r1.j.employers[0], name: 'Bright Wind Ltd', state: 'rejected' }]);
});

test('a failed staff mail never undoes the registration', async () => {
  const w = await world();
  const { token } = await link(w);
  w.mail.ok = false;
  const r = await press(w, token);
  assert.equal(r.status, 200);
  assert.equal(companies(w), 1);
});

test('staff console: duplicates are shown as text only and approving one asks first', async () => {
  const w = await world();
  const js = await (await w.fetch(await adminRequest('GET', '/admin/accounts.js'))).text();
  assert.match(js, /possible_duplicates/);
  assert.match(js, /Approve it as a separate company\?/);
  assert.doesNotMatch(js, /innerHTML/);
  new Function(js); // parses
});
