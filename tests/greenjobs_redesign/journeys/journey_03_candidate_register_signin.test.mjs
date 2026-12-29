// Journey 3: a candidate registers, then signs in with a magic link (real Chromium, real Worker).
// Tokens come from the recording mail transport only. The database is asserted directly: the token is stored as a
// sha256 hash, single use, and a replayed link creates no second session.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { chromium, startSite, mailLink, registerCandidate, typingTime, row, count, mailTo } from './_helpers/harness.mjs';

const { browser, reason } = await chromium();
after(async () => { if (browser) await browser.close(); });

const EMAIL = 'journey03.candidate@example.test';
const sha = (s) => createHash('sha256').update(s).digest('hex');
const tokenOf = (path) => new URL(path, 'http://local').searchParams.get('t');

test('journey 03: candidate registers, signs in by magic link, link is single use', { skip: browser ? false : reason }, async () => {
  const s = await startSite();
  const reg = await browser.newContext();
  const page = await reg.newPage();
  const serverErrors = [];
  page.on('response', (r) => { if (r.status() >= 500) serverErrors.push(`${r.request().method()} ${new URL(r.url()).pathname} ${r.status()}`); });
  try {
    // 1. Register through the page, then confirm the address through the link in the recording transport.
    await registerCandidate(page, s, 'ie', { email: EMAIL, name: 'Journey Candidate' });
    const acct = row(s.w, "SELECT id, status, origin, email_norm FROM accounts WHERE email_norm = ?", EMAIL);
    assert.ok(acct, 'an accounts row exists for the registered address');
    assert.deepEqual({ status: acct.status, origin: acct.origin, email_norm: acct.email_norm },
      { status: 'active', origin: 'signup', email_norm: EMAIL });
    assert.equal(mailTo(s.w, EMAIL).length >= 1, true, 'the verification mail was recorded for the address');

    // 2. The registration link: consumed, stored as a hash only.
    const regPath = mailLink(s.w, '/account/register/verify?t=');
    const regToken = tokenOf(regPath);
    assert.ok(regToken && regToken.length > 20, 'the link carries a token');
    // Registration links are stored in account_signups (register.js:68), not account_login_tokens.
    const regRow = row(s.w, 'SELECT used_at FROM account_signups WHERE token_hash = ?', sha(regToken));
    assert.ok(regRow, 'the registration token is stored under its sha256 in account_signups');
    assert.ok(regRow.used_at, 'the registration link was consumed by the verify step');
    assert.equal(count(s.w, 'SELECT COUNT(*) n FROM account_signups WHERE token_hash = ?', regToken), 0, 'the raw token is never stored');

    // 3. A fresh browser (no cookies) signs in with a new magic link.
    const sessionsBefore = count(s.w, 'SELECT COUNT(*) n FROM account_sessions WHERE account_id = ?', acct.id);
    const fresh = await browser.newContext();
    const p2 = await fresh.newPage();
    try {
      await p2.goto(`${s.origin('ie')}/ie/account/`);
      await p2.fill('#ac-email', EMAIL);
      typingTime(s);
      await Promise.all([p2.waitForLoadState('load'), p2.click('form[action$="/account/sign-in"] button[type=submit]')]);
      const signInPath = mailLink(s.w, '/account/verify?t=');
      const signInToken = tokenOf(signInPath);
      await p2.goto(s.origin('ie') + signInPath);
      await Promise.all([p2.waitForLoadState('load'), p2.click('form[action$="/account/verify"] button[type=submit]')]);

      // 4. The session: a __Host- cookie, HttpOnly, stored in the database as sha256(cookie value).
      const cookies = await fresh.cookies();
      const sess = cookies.find((c) => c.name === '__Host-gj_acct');
      assert.ok(sess, 'the session cookie is set after sign-in');
      assert.equal(sess.httpOnly, true, 'the session cookie is HttpOnly');
      assert.equal(count(s.w, 'SELECT COUNT(*) n FROM account_sessions WHERE session_hash = ? AND account_id = ?', sha(sess.value), acct.id), 1,
        'the session row is keyed by sha256 of the cookie value');
      assert.equal(count(s.w, 'SELECT COUNT(*) n FROM account_sessions WHERE account_id = ?', acct.id), sessionsBefore + 1, 'exactly one new session');
      assert.ok(row(s.w, 'SELECT used_at FROM account_login_tokens WHERE token_hash = ?', sha(signInToken))?.used_at, 'the sign-in link is marked used');

      // 5. Replay the used sign-in link from a clean browser: refused, no new session, no change to the row.
      const usedAt = row(s.w, 'SELECT used_at FROM account_login_tokens WHERE token_hash = ?', sha(signInToken)).used_at;
      const replay = await browser.newContext();
      const p3 = await replay.newPage();
      try {
        await p3.goto(`${s.origin('ie')}/ie/account/`);
        const status = await p3.evaluate(async (t) => {
          const body = new URLSearchParams({ t });
          const r = await fetch('/ie/account/verify', { method: 'POST', body, headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, credentials: 'include', redirect: 'manual' });
          return r.status;
        }, signInToken);
        assert.ok(status >= 400 || status === 0 || status === 303 || status === 302, 'a replayed link is not a successful sign-in: status ' + status);
        assert.equal(replay.cookies ? (await replay.cookies()).some((c) => c.name === '__Host-gj_acct') : false, false, 'a replayed link sets no session cookie');
      } finally {
        await p3.close();
        await replay.close();
      }
      assert.equal(count(s.w, 'SELECT COUNT(*) n FROM account_sessions WHERE account_id = ?', acct.id), sessionsBefore + 1, 'the replay created no session');
      assert.equal(row(s.w, 'SELECT used_at FROM account_login_tokens WHERE token_hash = ?', sha(signInToken)).used_at, usedAt, 'the first use stands');
    } finally {
      await p2.close();
      await fresh.close();
    }
    assert.deepEqual(serverErrors, [], 'no 5xx during registration or sign-in');
  } finally {
    await page.close();
    await reg.close();
    await s.close();
  }
});
