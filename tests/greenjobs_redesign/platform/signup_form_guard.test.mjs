// Bot check on the anonymous account forms that mail a typed address (28 Dec 2026: 929 scripted sign-ups, 1.7% confirmed).
// src/accounts/formguard.js: signed form token + honeypot. Honeypot filled or token forged: the answer a person gets.
// Too young, missing, reused or expired can happen to a person: the form comes back, never a false "sent". Nothing is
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

const formOf = (html, c) => html.split('<form ').find((f) => f.includes(`action="${new URL(c.url).pathname}"`)).split('</form>')[0];
const auditOf = (c, reason) => ({ site: c.site, form: c.form === 'register-company' ? 'company' : c.form.replace('-', ''), reason });
/** The form came back: 400, says nothing was sent, all typing kept. Returns the token in it. */
async function cameBack(r, c, what) {
  assert.equal(r.status, 400, what);
  assert.equal(r.headers.get('Cache-Control'), 'no-store');
  const html = await r.text();
  assert.match(html, /role="(alert|status)"[^>]*>Your request has not been sent yet\. Your details are still here: please press the button again\.</, what);
  assert.ok(!/on its way|we have emailed/i.test(html), `${what}: no claim that a mail went`);
  const form = formOf(html, c);
  for (const [k, v] of Object.entries(c.body)) {
    if (v === 'yes') assert.match(form, new RegExp(`name="${k}" value="yes"[^>]* checked`), `${what}: ${k} still ticked`);
    else if (k === 'sites') assert.match(form, /<option value="both" selected>/);
    else assert.ok(form.includes(`value="${v.replace('&', '&amp;')}"`) || form.includes(`value="https://${v}`), `${what}: ${k} still filled`);
  }
  return formTokenIn(html, new URL(c.url).pathname);
}

/** The body of each bot, by the reason that must be recorded. The world's clock is moved as the case needs. */
const BOTS = {
  forged: async (w, c) => {
    const { token } = await open(w, c);
    w.advance(10_000);
    const [p, sig] = token.split('.');
    return { ...c.body, form_token: `${p}.${sig[0] === 'A' ? 'B' : 'A'}${sig.slice(1)}` };
  },
  honeypot: async (w, c) => {
    const { token } = await open(w, c);
    w.advance(10_000);
    return { ...c.body, form_token: token, extra_details: 'https://spam.example' };
  },
};

/** What a person can run into: the body they send, by reason. `sent`: mails that went out before that. */
const PEOPLE = {
  too_young: { sent: 0, make: async (w, c) => { // autofill or a password manager, then Enter
    const { token } = await open(w, c);
    w.advance(300);
    return { ...c.body, form_token: token, extra_details: '' };
  } },
  'too_young, 1 ms short': { sent: 0, make: async (w, c) => {
    const { token } = await open(w, c);
    w.advance(c.minAge - 1);
    return { ...c.body, form_token: token, extra_details: '' };
  } },
  missing: { sent: 0, make: async (w, c) => c.body }, // a page opened before the deploy, or the static copy: neither field
  expired: { sent: 0, make: async (w, c) => {
    const { token } = await open(w, c);
    w.advance(4 * HOUR + 1);
    return { ...c.body, form_token: token, extra_details: '' };
  } },
  reused: { sent: 5, make: async (w, c) => { // Back and the button again, on one page, for hours
    const { token } = await open(w, c);
    for (let i = 0; i < 5; i++) {
      w.advance(20 * 60_000);
      await w.rawFetch(post(c.url, { ...c.body, email: `other${i}@example.com`, form_token: token }));
    }
    return { ...c.body, form_token: token, extra_details: '' };
  } },
};

for (const c of CASES) {
  const name = `${c.site} ${c.form}`;

  test(`${name}: a person is mailed; a bot (forged, honeypot) gets the identical answer, no mail and no row`, async () => {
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
        assert.deepEqual(JSON.parse(a[0].detail_json), auditOf(c, reason));
        const text = JSON.stringify(a[0]);
        for (const secret of [EMAIL, 'nora', IP, KEY]) assert.ok(!text.includes(secret), `${reason}: the audit row does not hold ${secret}`);
      }
    }
  });

  test(`${name}: a person (autofill + Enter, page from before the deploy, old page, page used 5 times) gets the form back, then exactly 1 mail`, async () => {
    for (const [what, { sent, make }] of Object.entries(PEOPLE)) {
      const reason = what.split(',')[0];
      for (const json of [false, true]) {
        const w = await world();
        const body = await make(w, c);
        const before = rows(w);
        assert.equal(w.mail.calls.length, sent, what);
        const r = await w.rawFetch(post(c.url, body, { json }));
        let token;
        if (json) {
          const j = await r.json();
          assert.deepEqual([r.status, j.error, Object.keys(j).sort()], [400, 'form_expired', ['error', 'form_token']], what);
          token = j.form_token;
        } else token = await cameBack(r, c, what);
        assert.equal(w.mail.calls.length, sent, `${what}: nothing mailed yet`);
        assert.equal(rows(w), before, `${what}: nothing stored`);
        const a = blocked(w);
        assert.deepEqual(a.map((x) => JSON.parse(x.detail_json)), reason === 'expired' ? [] : [auditOf(c, reason)], `${what}: counted`);
        for (const secret of [EMAIL, 'nora', IP, KEY]) assert.ok(!JSON.stringify(a).includes(secret), `${what}: the audit row does not hold ${secret}`);

        const again = await w.rawFetch(post(c.url, { ...c.body, form_token: token, extra_details: '' }, { json })); // at once
        if (json) assert.deepEqual([again.status, await again.json()], [200, { ok: true, message: c.message }], what);
        else assert.equal(again.headers.get('Location'), `/${c.site}/account/?m=${c.message}`, what);
        assert.equal(w.mail.calls.length, sent + 1, `${what}: exactly one mail on the second press`);
        assert.deepEqual(w.mail.calls.at(-1).payload.to, [EMAIL]);
      }
    }
  });

  test(`${name}: 929 scripted posts that never open the page: 0 mails, 0 sign-up rows`, async () => {
    // no per-IP limit in the way, so it is the form check alone that holds
    const w = await world({ RATE_REGISTER_PER_10MIN: '100000', RATE_SIGNIN_PER_10MIN: '100000', ACCOUNT_MAIL_PER_IP_DAY: '100000' });
    const before = rows(w);
    for (let i = 0; i < 929; i++) {
      const r = await w.rawFetch(post(c.url, { ...c.body, email: `victim${i % 746}@example.com` }));
      assert.equal(r.status, 400);
      w.advance(60_000);
    }
    assert.equal(w.mail.calls.length, 0);
    assert.equal(rows(w), before);
    assert.equal(blocked(w).length, 929, 'every one is counted');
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

test('one token cannot feed a list of addresses: 5 sends, then the form with a new one', async () => {
  const w = await world();
  const c = CASES[0];
  const { token } = await open(w, c);
  w.advance(10_000);
  const answers = [];
  for (let i = 0; i < 9; i++) {
    const r = await w.rawFetch(post(c.url, { ...c.body, email: `victim${i}@example.com`, form_token: token }));
    answers.push(r.status);
  }
  assert.equal(w.mail.calls.length, 5);
  assert.deepEqual(answers, [303, 303, 303, 303, 303, 400, 400, 400, 400]);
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

test('typing is escaped when the form is shown again', async () => {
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
  assert.equal(r.status, 400);
  assert.equal(w.mail.calls.length, 0);
  assert.ok(logged.some((l) => l.includes('bot_blocked not recorded')));
  assert.ok(!logged.join().includes(EMAIL) && !logged.join().includes(IP) && !logged.join().includes(KEY));
});
