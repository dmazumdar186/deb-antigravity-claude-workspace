// Bot check on the anonymous account forms that mail a typed address (28 Dec 2026: 929 scripted sign-ups, 1.7% confirmed).
// src/accounts/formguard.js: signed form token + honeypot. A caught bot gets the answer a person gets; nothing is
// mailed or stored except one audit row without the address or the IP. Requests here use w.rawFetch (sent as is).

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { formTokenIn, makeWorld, openForm } from './helpers.mjs';

const KEY = 'test-account-signing-key-0123456789abcdef';
const HOSTS = { ie: 'greenjobs.ie', uk: 'greenjobs.co.uk' };
const IP = '198.51.100.77';
const EMAIL = 'nora.typed@example.com';
const HOUR = 3600_000;
const FORMS = {
  register: { message: 'register_sent', minAge: 3000, body: { name: 'Nora Field', email: EMAIL, consent: 'yes', privacy: 'yes' } },
  'register-company': { message: 'company_sent', minAge: 3000, body: { company_name: 'Bright & Wind Ltd', contact_name: 'Pat Byrne', email: EMAIL, phone: '+353 1 234 5678', website: 'brightwind.example', sites: 'both', privacy: 'yes' } },
  'sign-in': { message: 'sent', minAge: 2000, body: { email: EMAIL } },
};
const CASES = Object.keys(HOSTS).flatMap((site) => Object.keys(FORMS).map((form) => ({ site, form, ...FORMS[form], url: `https://${HOSTS[site]}/${site}/account/${form}` })));

const world = (env = {}) => makeWorld({ ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', RATE_REGISTER_PER_10MIN: '50', RATE_SIGNIN_PER_10MIN: '50', ...env });

function post(url, body, { json = false, raw } = {}) {
  const headers = { Origin: new URL(url).origin, 'CF-Connecting-IP': IP, 'Content-Type': json ? 'application/json' : 'application/x-www-form-urlencoded' };
  if (json) headers.Accept = 'application/json';
  return new Request(url, { method: 'POST', headers, body: raw ?? (json ? JSON.stringify(body) : new URLSearchParams(body).toString()) });
}
/** Everything a client can see of an answer. */
const seen = async (r) => ({ status: r.status, headers: Object.fromEntries(r.headers), body: await r.text() });
/** The page as a person opens it now: {html, token}. */
async function open(w, c) {
  const page = c.form === 'sign-in' ? c.url.replace(/sign-in$/, '') : c.url;
  const r = await w.rawFetch(new Request(page, { headers: { Accept: 'text/html' } }));
  const html = await r.text();
  return { r, html, token: formTokenIn(html, new URL(c.url).pathname) };
}
const rows = (w) => ['account_signups', 'account_login_tokens', 'accounts'].map((t) => w.db.q(`SELECT count(*) AS n FROM ${t}`)[0].n).join();
const blocked = (w) => w.db.q("SELECT * FROM audit_log WHERE action = 'account.bot_blocked' ORDER BY id");

/** The body of each bot, by the reason that must be recorded. The world's clock is moved as the case needs. */
const BOTS = {
  missing: async (w, c) => c.body,
  forged: async (w, c) => {
    const { token } = await open(w, c);
    w.advance(10_000);
    const [p, sig] = token.split('.');
    return { ...c.body, form_token: `${p}.${sig[0] === 'A' ? 'B' : 'A'}${sig.slice(1)}` };
  },
  too_young: async (w, c) => {
    const { token } = await open(w, c);
    w.advance(c.minAge - 1);
    return { ...c.body, form_token: token };
  },
  honeypot: async (w, c) => {
    const { token } = await open(w, c);
    w.advance(10_000);
    return { ...c.body, form_token: token, extra_details: 'https://spam.example' };
  },
};

for (const c of CASES) {
  const name = `${c.site} ${c.form}`;

  test(`${name}: a person is mailed; every bot gets the identical answer, no mail and no row`, async () => {
    for (const json of [false, true]) {
      const p = await world();
      const { token } = await open(p, c);
      p.advance(c.minAge);
      const person = await seen(await p.rawFetch(post(c.url, { ...c.body, form_token: token, extra_details: '' }, { json })));
      assert.equal(p.mail.calls.length, 1, 'the person is mailed');
      assert.deepEqual(p.mail.calls[0].payload.to, [EMAIL]);
      assert.equal(blocked(p).length, 0);
      if (json) assert.deepEqual([person.status, JSON.parse(person.body)], [200, { ok: true, message: c.message }]);
      else assert.deepEqual([person.status, person.headers.location], [303, `/${c.site}/account/?m=${c.message}`]);

      for (const [reason, make] of Object.entries(BOTS)) {
        const w = await world();
        const before = rows(w);
        const bot = await seen(await w.rawFetch(post(c.url, await make(w, c), { json })));
        assert.deepEqual(bot, person, `${reason}: same status, headers and body as a person (json ${json})`);
        assert.equal(w.mail.calls.length, 0, `${reason}: nothing mailed`);
        assert.equal(rows(w), before, `${reason}: nothing stored`);
        const a = blocked(w);
        assert.equal(a.length, 1, `${reason}: counted once`);
        assert.deepEqual(JSON.parse(a[0].detail_json), { site: c.site, form: c.form === 'register-company' ? 'company' : c.form.replace('-', ''), reason });
        const text = JSON.stringify(a[0]);
        for (const secret of [EMAIL, 'nora', IP, KEY]) assert.ok(!text.includes(secret), `${reason}: the audit row does not hold ${secret}`);
      }
    }
  });

  test(`${name}: an expired page comes back with what was typed; pressing the button again works at once`, async () => {
    const w = await world();
    const { token } = await open(w, c);
    w.advance(4 * HOUR + 1);
    const r = await w.rawFetch(post(c.url, { ...c.body, form_token: token }));
    assert.equal(r.status, 400);
    assert.equal(r.headers.get('Cache-Control'), 'no-store');
    const html = await r.text();
    assert.match(html, /role="(alert|status)"[^>]*>This page was open for a long time/);
    const form = html.split('<form ').find((f) => f.includes(`action="${new URL(c.url).pathname}"`)).split('</form>')[0];
    for (const [k, v] of Object.entries(c.body)) {
      if (v === 'yes') assert.match(form, new RegExp(`name="${k}" value="yes"[^>]* checked`), `${k} still ticked`);
      else if (k === 'sites') assert.match(form, /<option value="both" selected>/);
      else assert.ok(form.includes(`value="${v.replace('&', '&amp;').replace('https://', '')}"`) || form.includes(`value="https://${v}`), `${k} still filled`);
    }
    assert.equal(w.mail.calls.length, 0);
    assert.equal(blocked(w).length, 0, 'a person with an old page is not counted as a bot');
    const again = await w.rawFetch(post(c.url, { ...c.body, form_token: formTokenIn(html, new URL(c.url).pathname) }));
    assert.equal(again.headers.get('Location'), `/${c.site}/account/?m=${c.message}`);
    assert.equal(w.mail.calls.length, 1, 'mailed on the second press');

    const j = await world();
    const old = (await open(j, c)).token;
    j.advance(5 * HOUR);
    const jr = await j.rawFetch(post(c.url, { ...c.body, form_token: old }, { json: true }));
    const body = await jr.json();
    assert.deepEqual([jr.status, body.error], [400, 'form_expired']);
    await j.rawFetch(post(c.url, { ...c.body, form_token: body.form_token }, { json: true }));
    assert.equal(j.mail.calls.length, 1);
  });

  test(`${name}: the page holds the token and an accessible-hidden honeypot, and is never cached`, async () => {
    const w = await world();
    const { r, html, token } = await open(w, c);
    assert.equal(r.status, 200);
    assert.equal(r.headers.get('Cache-Control'), 'no-store');
    assert.match(token, /^[\w-]+\.[\w-]+$/);
    const form = html.split('<form ').find((f) => f.includes(`action="${new URL(c.url).pathname}"`)).split('</form>')[0];
    assert.match(form, /<div class="vh" aria-hidden="true">.*<input[^>]* name="extra_details"[^>]* tabindex="-1" autocomplete="off">/);
    const ids = [...html.matchAll(/ id="([^"]+)"/g)].map((m) => m[1]);
    assert.equal(new Set(ids).size, ids.length, 'no duplicate id on the page');
    assert.ok(!html.includes(KEY));
  });
}

test('a token is good for its own form and its own site only', async () => {
  for (const c of CASES) {
    for (const other of CASES) {
      if (other === c) continue;
      const w = await world();
      const { token } = await open(w, other);
      w.advance(10_000);
      await w.rawFetch(post(c.url, { ...c.body, form_token: token }));
      assert.equal(w.mail.calls.length, 0, `${other.site} ${other.form} token on ${c.site} ${c.form}`);
      assert.equal(JSON.parse(blocked(w)[0].detail_json).reason, 'forged');
    }
  }
});

test('one token cannot feed a list of addresses: 5 sends, then blocked with the same answer', async () => {
  const w = await world();
  const c = CASES[0];
  const { token } = await open(w, c);
  w.advance(10_000);
  const answers = new Set();
  for (let i = 0; i < 9; i++) {
    const r = await w.rawFetch(post(c.url, { ...c.body, email: `victim${i}@example.com`, form_token: token }));
    answers.add(`${r.status} ${r.headers.get('Location')}`);
  }
  assert.equal(w.mail.calls.length, 5);
  assert.equal(answers.size, 1);
  assert.deepEqual(blocked(w).map((a) => JSON.parse(a.detail_json).reason), Array(4).fill('reused'));
});

test('hostile token and honeypot values never mail and never fail the request', async () => {
  const c = CASES[0];
  const w = await world();
  for (const v of [{}, [], 5, true, '.', 'a.b', 'a.b.c', '%00', 'x'.repeat(5000)]) {
    const r = await w.rawFetch(post(c.url, { ...c.body, form_token: v }, { json: true }));
    assert.equal(r.status, 200, JSON.stringify(v).slice(0, 30));
  }
  const { token } = await open(w, c);
  w.advance(10_000);
  for (const v of [{ a: 1 }, ['x'], 1, ' ']) await w.rawFetch(post(c.url, { ...c.body, form_token: token, extra_details: v }, { json: true }));
  assert.equal(w.mail.calls.length, 0);
});

test('typing is escaped when an expired page is shown again', async () => {
  const w = await world();
  const c = CASES.find((x) => x.form === 'register-company');
  const { token } = await open(w, c);
  w.advance(5 * HOUR);
  const html = await (await w.rawFetch(post(c.url, { ...c.body, company_name: 'A"><img src=x onerror=1>', form_token: token }))).text();
  assert.ok(!html.includes('<img src=x'), 'no raw markup');
});

test('no signing key: 503 as for the rest of the account code, never an unchecked send', async () => {
  for (const c of CASES) {
    const w = await world({ ACCOUNT_SIGNING_KEY: '' });
    assert.equal(await openForm(w, c.url), '', 'no token is issued');
    const r = await w.rawFetch(post(c.url, c.body, { json: true }));
    assert.equal(r.status, 503);
    assert.equal(w.mail.calls.length, 0);
  }
});

test('the block stands when the audit row cannot be written, and nothing private is logged', async () => {
  const w = await world();
  w.db.sqlite.exec('DROP TABLE audit_log');
  const logged = [];
  const { error } = console;
  console.error = (...a) => logged.push(a.join(' '));
  let r;
  try {
    r = await w.rawFetch(post(CASES[0].url, CASES[0].body, { json: true }));
  } finally {
    console.error = error;
  }
  assert.equal(r.status, 200);
  assert.equal(w.mail.calls.length, 0);
  assert.ok(logged.some((l) => l.includes('bot_blocked not recorded')));
  assert.ok(!logged.join().includes(EMAIL) && !logged.join().includes(IP) && !logged.join().includes(KEY));
});
