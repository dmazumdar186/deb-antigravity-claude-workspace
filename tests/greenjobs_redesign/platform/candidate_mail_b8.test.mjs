// B8 / F10 (Dec 2026): the candidate's "application sent" mail and the welcome mail. Once per event, never in the way of
// the application or the sign-in, on the right board, with nothing in them but the job, the company and the date.
// Real Worker, real migrations, the recording mail transport. No network.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { applyRequest, fromFormPage, makeWorld, NOW, PDF_BYTES, seedJob, workerModule } from './helpers.mjs';

const HOSTS = { ie: 'greenjobs.ie', uk: 'greenjobs.co.uk' };
const BOARD = {
  ie: { staff: 'rashieda.ely@greenjobs.ie', name: 'greenjobs.ie' },
  uk: { staff: 'info@greenjobs.co.uk', name: 'greenjobs.co.uk' },
};
const HR = 'hr@acme.example';
const WHO = 'aoife@example.ie';
const NOTE = 'SECRET-COVER-NOTE';
const world = (env = {}) => makeWorld({ ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: 'account-signing-key-0123456789abcdef-test', ACCOUNT_CV_STORE: 'r2', CV_STORAGE: 'r2',
  EMPLOYER_POSTING_ENABLED: '1', DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', APPLY_ROUTING: 'employer', MAIL_DAILY_CAP: '1300', OPS_ALERT_EMAIL: 'ops@greenjobs.ie', CANDIDATE_MAILS_ENABLED: '1', ...env });
let ip = 0;
const nextIp = () => `198.51.100.${(ip += 1) % 250}`;
const seed = (w, site = 'ie', o = {}) => seedJob(w, { site, apply_email: HR, ...o });
const form = (job, site = 'ie', fields = {}) => applyRequest({ job_id: job, cover_note: NOTE, phone: '+353 87 000 1111', ...fields }, { host: HOSTS[site], ip: nextIp() });
const n = (w, sql, ...b) => w.db.q(sql, ...b)[0].n;
const CANDIDATE = /^Your (application: |GreenJobs account is ready)/;
const confirms = (w) => w.mail.calls.filter((c) => /^Your application: /.test(c.payload.subject));
const welcomes = (w) => w.mail.calls.filter((c) => c.payload.subject === 'Your GreenJobs account is ready');
const toEmployer = (w) => w.mail.calls.filter((c) => c.payload.to[0] === HR);
const reEsc = (s) => s.replaceAll('.', '\\.');

/** Fetch with a real waitUntil: the answer first, then everything that was deferred. */
async function live(w, req) {
  const jobs = [];
  const res = await w.handler.fetch(await fromFormPage(w, req), w.env, { waitUntil: (p) => jobs.push(p) });
  return { res, settle: () => Promise.all(jobs) };
}
async function go(w, req) {
  const { res, settle } = await live(w, req);
  await settle();
  return res;
}
/** Replace the provider: `fn(payload)` answers for a mail (or throws / hangs); every attempt is recorded. */
async function withProvider(env, fn) {
  const w = await world(env);
  const { createHandler } = await workerModule('index.js');
  w.handler = createHandler({ now: () => new Date(w.clock.now), originFetch: async () => new Response('x'),
    mailTransport: async (payload, _e, key) => { w.mail.calls.push({ payload, key }); return (await fn(payload)) || { ok: true, status: 200 }; } });
  w.fetch = async (r) => w.handler.fetch(await fromFormPage(w, r), w.env, {});
  return w;
}

const post = (path, body, { site = 'ie', cookie } = {}) => new Request(`https://${HOSTS[site]}${path}`, { method: 'POST', body: new URLSearchParams(body).toString(),
  headers: { Origin: `https://${HOSTS[site]}`, 'Content-Type': 'application/x-www-form-urlencoded', 'CF-Connecting-IP': nextIp(), Accept: 'application/json', ...(cookie ? { Cookie: cookie } : {}) } });
async function regLink(w, site = 'ie', body = {}, path = 'register') {
  const at = w.mail.calls.length;
  const r = await go(w, post(`/${site}/account/${path}`, { name: 'Nora Field', email: 'nora@example.com', privacy: 'yes', ...body }, { site }));
  assert.equal(r.status, 200, await r.clone().text());
  const m = w.mail.calls.slice(at).find((c) => /register\/verify\?t=/.test(c.payload.text));
  assert.ok(m, 'a link was mailed');
  return decodeURIComponent(/register\/verify\?t=(\S+)/.exec(m.payload.text)[1]);
}
const press = (token, site = 'ie') => post(`/${site}/account/register/verify`, { t: token }, { site });
async function member(w, site = 'ie') {
  const v = await go(w, press(await regLink(w, site), site));
  assert.equal(v.status, 200);
  const cookie = v.headers.get('Set-Cookie').split(';')[0];
  const me = await (await w.fetch(new Request(`https://${HOSTS[site]}/${site}/account/`, { headers: { Cookie: cookie, Accept: 'application/json', 'CF-Connecting-IP': nextIp() } }))).json();
  const fd = new FormData();
  fd.append('csrf', me.csrf);
  fd.append('cv', new File([PDF_BYTES], 'cv.pdf'));
  const up = await w.fetch(new Request(`https://${HOSTS[site]}/${site}/account/cv`, { method: 'POST', body: fd, headers: { Origin: `https://${HOSTS[site]}`, Cookie: cookie, Accept: 'application/json', 'CF-Connecting-IP': nextIp() } }));
  assert.equal(up.status, 200, await up.clone().text());
  return { cookie, csrf: me.csrf };
}

for (const site of ['ie', 'uk']) {
  const b = BOARD[site];
  const other = BOARD[site === 'ie' ? 'uk' : 'ie'];
  test(`${site}: a guest application is confirmed once, to the applicant, with the exact text and nothing private`, async () => {
    const w = await world();
    const r = await go(w, form(seed(w, site), site));
    assert.equal(r.status, 201);
    assert.equal(toEmployer(w).length, 1);
    assert.equal(confirms(w).length, 1);
    const { payload: m, key } = confirms(w)[0];
    assert.equal(key, `cand-apply:${w.db.q('SELECT id FROM applications')[0].id}`);
    assert.deepEqual(m.to, [WHO]);
    assert.equal(m.reply_to, b.staff);
    assert.equal(m.subject, 'Your application: Senior Wind Engineer');
    assert.equal(m.attachments, undefined);
    assert.match(m.text, new RegExp(`https://(www\\.)?${reEsc(HOSTS[site])}/${site}/account/applications\\n`));
    assert.equal(m.text.replace(/https:\/\/\S+/, 'LINK'), ['Application sent', '', `Your application on ${b.name} was sent to Acme Renewables Ltd.`, '',
      'Job: Senior Wind Engineer', 'Company: Acme Renewables Ltd', 'Date sent: Saturday 7th November 2026', '',
      'If you have a GreenJobs account with this email address, sign in to see your applications:', 'LINK', '',
      `If you did not apply for this job, or you have a question about this email, write to ${b.staff}.`].join('\n'));
    assert.match(m.html, /^<!doctype html><html><body/);
    assert.match(m.html, /Acme Renewables Ltd/);
    const all = JSON.stringify({ ...m, from: '' });
    for (const s of [NOTE, 'Aoife', '000 1111', HR, 'cv.pdf', other.staff, `//www.${other.name}`]) assert.ok(!all.includes(s), s);
    assert.ok(!JSON.stringify(w.db.q("SELECT * FROM audit_log WHERE action = 'candidate.mail'")).includes('@'), 'no address in the ledger');
  });

  test(`${site}: the welcome goes once, when the registration link proves the address, with the exact text`, async () => {
    const w = await world();
    const token = await regLink(w, site);
    assert.equal(welcomes(w).length, 0, 'nothing before the address is proven');
    assert.equal((await (await go(w, press(token, site))).json()).message, 'registered');
    assert.equal(welcomes(w).length, 1);
    const m = welcomes(w)[0].payload;
    assert.deepEqual(m.to, ['nora@example.com']);
    assert.equal(m.reply_to, b.staff);
    assert.match(m.text, new RegExp(`https://(www\\.)?${reEsc(HOSTS[site])}/${site}/account/\\n`));
    assert.equal(m.text.replace(/https:\/\/\S+/, 'LINK'), ['Welcome to GreenJobs', '', `Your email address is confirmed and your candidate account on ${b.name} is ready.`, '',
      'In your account you can add your CV and see the jobs you have applied for:', 'LINK', '',
      'To sign in, enter this email address on that page and press "Email me a sign-in link".', '',
      `Questions, or you did not create this account? Write to ${b.staff}.`].join('\n'));
    assert.ok(!JSON.stringify(m).includes('Nora'));
    // the same link again, then a new registration of the same address: no second welcome
    await go(w, press(token, site));
    const at = w.mail.calls.length;
    await go(w, post(`/${site}/account/register`, { name: 'Nora Field', email: 'nora@example.com', privacy: 'yes' }, { site }));
    const again = w.mail.calls.slice(at).map((c) => /register\/verify\?t=(\S+)/.exec(c.payload.text)).find(Boolean);
    if (again) await go(w, press(decodeURIComponent(again[1]), site));
    assert.equal(welcomes(w).length, 1);
  });

  test(`${site}: one-click apply from an account is confirmed once; applying again is not`, async () => {
    const w = await world();
    const id = seed(w, site);
    const s = await member(w, site);
    const one = () => go(w, post(`/${site}/account/apply`, { job_id: id, consent: 'yes', csrf: s.csrf, cover_note: NOTE }, { site, cookie: s.cookie }));
    assert.equal((await one()).status, 201);
    assert.equal((await (await one()).json()).status, 'already_received');
    assert.equal(confirms(w).length, 1);
    assert.deepEqual(confirms(w)[0].payload.to, ['nora@example.com']);
    assert.ok(!JSON.stringify(confirms(w)[0].payload).includes(NOTE));
  });

  test(`${site}: routed to the GreenJobs inbox: the mail says so and never claims the company got it`, async () => {
    const w = await world({ APPLY_ROUTING: 'inbox' });
    await go(w, form(seed(w, site, { apply_email: null }), site)); // no employer address: the board's own inbox
    const t = confirms(w)[0].payload.text;
    assert.match(t, /was sent to the GreenJobs team\./);
    assert.ok(!t.includes('sent to Acme'));
    assert.match(t, /^Company: Acme Renewables Ltd$/m);
  });
}

test('double submit, one after the other and at the same moment: one confirmation per application', async () => {
  const w = await world();
  const [id, id2] = [seed(w), seed(w)];
  await go(w, form(id));
  assert.equal((await (await go(w, form(id))).json()).status, 'already_received');
  assert.equal(confirms(w).length, 1);
  await Promise.all([1, 2, 3].map(() => go(w, form(id2))));
  assert.equal(n(w, 'SELECT COUNT(*) AS n FROM applications'), 2);
  assert.equal(confirms(w).length, 2);
});

test('the same registration link five times at once, and two links together: one welcome per address', async () => {
  const w = await world();
  const token = await regLink(w);
  await Promise.all([1, 2, 3, 4, 5].map(() => go(w, press(token))));
  assert.equal(welcomes(w).length, 1);
  const x = await world();
  const [a, b] = [await regLink(x), await regLink(x)];
  await Promise.all([go(x, press(a)), go(x, press(b))]);
  assert.equal(welcomes(x).length, 1);
});

test('the sender called again for the same application sends nothing (the claim row, not luck)', async () => {
  const w = await world();
  await go(w, form(seed(w)));
  assert.equal(confirms(w).length, 1);
  const { confirmApplication } = await workerModule('candidate_mail.js');
  let sent = 0;
  const mailer = { deliver: async () => { sent++; return { status: 'sent' }; } };
  assert.equal(await confirmApplication(w.env, mailer, w.db.q('SELECT id FROM applications')[0].id, 'sent', NOW), 'skipped');
  assert.equal(sent, 0);
});

test('the application fails first and the cron sends it later: confirmed only then, and once', async () => {
  let down = true;
  const w = await withProvider({}, () => (down ? { ok: false, status: 500 } : null));
  assert.equal((await go(w, form(seed(w)))).status, 201);
  assert.equal(w.db.q('SELECT delivery_status FROM applications')[0].delivery_status, 'failed');
  assert.equal(confirms(w).length, 0, 'nothing reached the employer, so nothing is confirmed');
  down = false;
  for (let i = 0; i < 3; i++) {
    w.advance(20 * 60 * 1000);
    await w.handler.scheduled({}, w.env, {});
  }
  assert.equal(w.db.q('SELECT delivery_status FROM applications')[0].delivery_status, 'sent');
  assert.equal(confirms(w).length, 1);
});

for (const how of ['refuses', 'throws', 'hangs']) {
  test(`the provider ${how} on the candidate mail: the application and the sign-in are answered first and stand`, async () => {
    let release;
    const gate = new Promise((ok) => { release = ok; });
    const w = await withProvider({}, async (p) => {
      if (!CANDIDATE.test(p.subject)) return null;
      if (how === 'throws') throw new Error('socket');
      if (how === 'hangs') await gate;
      return { ok: false, status: 500 };
    });
    const a = await live(w, form(seed(w))); // answered while the candidate mail is still open
    assert.equal(a.res.status, 201);
    const v = await live(w, press(await regLink(w)));
    assert.equal(v.res.status, 200);
    assert.match(v.res.headers.get('Set-Cookie'), /=[^;]+/);
    assert.equal((await v.res.json()).message, 'registered');
    release();
    await Promise.all([a.settle(), v.settle()]);
    assert.equal(w.db.q('SELECT delivery_status FROM applications')[0].delivery_status, 'sent');
    assert.equal(toEmployer(w).length, 1, 'the employer is not mailed again');
    assert.deepEqual([confirms(w).length, welcomes(w).length], [1, 1]);
    w.advance(20 * 60 * 1000);
    await w.handler.scheduled({}, w.env, {});
    assert.deepEqual([confirms(w).length, welcomes(w).length], [1, 1], 'not retried');
  });
}

test('synchronous path (CV only in the request): the answer does not wait for the candidate mail, and without waitUntil a failure changes nothing', async () => {
  let release;
  const gate = new Promise((ok) => { release = ok; });
  const w = await withProvider({ CV_STORAGE: 'attach' }, async (p) => { if (CANDIDATE.test(p.subject)) await gate; return null; });
  const a = await live(w, form(seed(w)));
  assert.equal((await a.res.json()).delivery, 'sent');
  release();
  await a.settle();
  assert.equal(confirms(w).length, 1);
  const x = await withProvider({ CV_STORAGE: 'attach' }, (p) => { if (CANDIDATE.test(p.subject)) throw new Error('x'); return null; });
  const r = await x.fetch(form(seed(x)));
  assert.equal(r.status, 201);
  assert.equal((await r.json()).delivery, 'sent');
  assert.equal(confirms(x).length, 1);
});

test('hostile job title and company name: escaped in HTML, one line in the subject and the text', async () => {
  const w = await world();
  const title = 'Engineer <img src=x onerror=alert(1)> & "Co"\r\nBcc: victim@example.com';
  await go(w, form(seed(w, 'ie', { title, employer: '<script>steal()</script>\r\nX: 1' })));
  const m = confirms(w)[0].payload;
  assert.ok(!/[\r\n]/.test(m.subject));
  assert.ok(!/<img|<script/i.test(m.html));
  assert.match(m.html, /&lt;img src=x/);
  assert.match(m.html, /&lt;script&gt;/);
  assert.ok(!/^(Bcc|X):/m.test(m.text), 'no injected line');
  assert.deepEqual(m.to, [WHO]);
  assert.equal(m.bcc, undefined);
});

test('a suppressed address, and one outside a test allowlist, get no candidate mail; the application still goes', async () => {
  const w = await world();
  const { listHash } = await workerModule('listmail/suppression.js');
  w.db.sqlite.prepare("INSERT INTO mail_suppression (site, email_hash, scope, reason, origin, created_at) VALUES ('all', ?1, 'all', 'hard_bounce', 'import', '2026-11-01T00:00:00Z')").run(await listHash(WHO));
  await go(w, form(seed(w)));
  assert.equal(toEmployer(w).length, 1);
  assert.equal(confirms(w).length, 0);
  const x = await world({ MAIL_RECIPIENT_ALLOWLIST: HR });
  await go(x, form(seed(x)));
  assert.equal(toEmployer(x).length, 1);
  assert.equal(confirms(x).length, 0);
});

test('switched off, or mail dry: nothing is sent and nothing is claimed', async () => {
  for (const env of [{ CANDIDATE_MAILS_ENABLED: '0' }, { CANDIDATE_MAILS_ENABLED: undefined }, { DRY_RUN: '1' }]) {
    const w = await world(env);
    assert.equal((await go(w, form(seed(w)))).status, 201);
    assert.equal(confirms(w).length, 0);
    assert.equal(n(w, "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'candidate.mail'"), 0);
  }
});

test('its own daily budget: over it the mail is dropped with one ops alert a day; applications and links still go', async () => {
  const w = await world({ CANDIDATE_MAIL_DAILY_CAP: '1' });
  for (let i = 0; i < 4; i++) await go(w, form(seed(w), 'ie', { email: `a${i}@example.ie` }));
  assert.equal(toEmployer(w).length, 4);
  assert.equal(confirms(w).length, 1);
  assert.equal(w.mail.calls.filter((c) => /candidate mail budget reached/.test(c.payload.subject)).length, 1);
  assert.equal(n(w, "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'delivery.failed'"), 0);
  assert.ok(await regLink(w));
});

test('failed candidate mails raise ONE ops alert a day, not one each, and no delivery.failed row (the alert reserve stays for uptime and applications)', async () => {
  for (const how of ['refuses', 'throws', 'suppressed']) {
    const w = await withProvider({}, async (p) => {
      if (how === 'suppressed' || !CANDIDATE.test(p.subject)) return null;
      if (how === 'throws') throw new Error('socket');
      return { ok: false, status: 500 };
    });
    if (how === 'suppressed') {
      const { listHash } = await workerModule('listmail/suppression.js');
      for (let i = 0; i < 4; i++) w.db.sqlite.prepare("INSERT INTO mail_suppression (site, email_hash, scope, reason, origin, created_at) VALUES ('all', ?1, 'all', 'hard_bounce', 'import', '2026-11-01T00:00:00Z')").run(await listHash(`a${i}@example.ie`));
    }
    for (let i = 0; i < 4; i++) await go(w, form(seed(w), 'ie', { email: `a${i}@example.ie` }));
    const alerts = w.mail.calls.filter((c) => /could not be sent|delivery failed/.test(c.payload.subject));
    assert.equal(alerts.length, 1, how);
    assert.ok(!/@example\.ie/.test(alerts[0].payload.text), 'no applicant address in the alert');
    assert.equal(toEmployer(w).length, 4, how);
    assert.equal(n(w, "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'delivery.failed'"), 0, how);
  }
});

test('company registration sends no candidate welcome', async () => {
  const w = await world();
  const token = await regLink(w, 'ie', { company_name: 'Bright Wind Ltd', contact_name: 'Pat Byrne', email: 'pat@brightwind.example', phone: '+353 1 234 5678', website: 'brightwind.example', sites: 'ie' }, 'register-company');
  assert.equal((await (await go(w, press(token))).json()).message, 'company_registered');
  assert.equal(welcomes(w).length, 0);
});

test('accounts switched off: the confirmation does not point to an account page', async () => {
  const w = await world({ ACCOUNTS_ENABLED: '0' });
  await go(w, form(seed(w)));
  assert.equal(confirms(w).length, 1);
  assert.ok(!/account/i.test(confirms(w)[0].payload.text));
});
