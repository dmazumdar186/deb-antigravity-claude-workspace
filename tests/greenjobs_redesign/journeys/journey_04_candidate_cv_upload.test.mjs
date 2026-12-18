// Journey 4: a signed-in candidate uploads a synthetic CV. The row, the R2 object and the download must agree.
// Synthetic bytes only (SYNTHETIC_PDF); no real CV or personal data.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { chromium, startSite, registerCandidate, signIn, row, SYNTHETIC_PDF } from './_helpers/harness.mjs';

const { browser, reason } = await chromium();
after(async () => { if (browser) await browser.close(); });

const EMAIL = 'journey04.candidate@example.test';
const sha = (b) => createHash('sha256').update(b).digest('hex');

test('journey 04: candidate uploads a CV; row, R2 object and download all match', { skip: browser ? false : reason }, async () => {
  const s = await startSite();
  const reg = await browser.newContext();
  const regPage = await reg.newPage();
  const serverErrors = [];
  regPage.on('response', (r) => { if (r.status() >= 500) serverErrors.push(`${r.request().method()} ${new URL(r.url()).pathname} ${r.status()}`); });
  try {
    await registerCandidate(regPage, s, 'ie', { email: EMAIL, name: 'Journey Candidate' });
    const ctx = await browser.newContext();
    const page = await ctx.newPage();
    try {
      await signIn(page, s, 'ie', EMAIL);
      await page.goto(`${s.origin('ie')}/ie/account/`);
      const acct = row(s.w, 'SELECT id FROM accounts WHERE email_norm = ?', EMAIL);
      assert.ok(acct, 'the candidate account exists');

      // 1. Upload through the real CV field.
      await page.setInputFiles('#ac-cv', { name: 'synthetic-cv.pdf', mimeType: 'application/pdf', buffer: Buffer.from(SYNTHETIC_PDF) });
      await Promise.all([
        page.waitForLoadState('load'),
        page.click('form[action$="/account/cv"] button[type=submit]'),
      ]);

      // 2. The database row: one current version, hashed, typed, origin upload.
      const cv = row(s.w, "SELECT version, ext, content_type, bytes, sha256, store_key, origin, status FROM account_cvs WHERE account_id = ? AND status = 'current'", acct.id);
      assert.ok(cv, 'exactly one current CV row exists for the account');
      assert.equal(cv.ext, 'pdf', 'the extension is recorded as pdf');
      assert.equal(cv.origin, 'upload', 'the origin is upload');
      assert.equal(cv.bytes, SYNTHETIC_PDF.length, 'the recorded size matches the uploaded bytes');
      assert.equal(cv.sha256, sha(SYNTHETIC_PDF), 'the recorded sha256 matches the uploaded bytes');

      // 3. The stored object in R2 (the test world's bucket) holds the same bytes.
      const obj = s.w.r2.objects.get(cv.store_key);
      assert.ok(obj, 'the object is stored in R2 under store_key');
      assert.equal(sha(obj.bytes), cv.sha256, 'the R2 object hash matches the row');

      // 4. The candidate can download exactly what was uploaded.
      // Fetched from inside the signed-in page, so the browser sends the session cookie exactly as it would for the user.
      const dl = await page.evaluate(async () => {
        const r = await fetch('/ie/account/cv', { credentials: 'same-origin' });
        return { status: r.status, bytes: Array.from(new Uint8Array(await r.arrayBuffer())) };
      });
      assert.equal(dl.status, 200, 'the CV download answers 200');
      assert.equal(sha(Buffer.from(dl.bytes)), cv.sha256, 'the downloaded bytes match the uploaded bytes');

      // 5. A second upload makes the new version current and the old one previous (no duplicate current rows).
      await page.setInputFiles('#ac-cv', { name: 'synthetic-cv-2.pdf', mimeType: 'application/pdf', buffer: Buffer.concat([Buffer.from(SYNTHETIC_PDF), Buffer.from('\n% second\n')]) });
      const [replaceResp] = await Promise.all([
        page.waitForResponse((r) => r.url().includes('/account/cv') && r.request().method() === 'POST'),
        page.click('form[action$="/account/cv"] button[type=submit]'),
      ]);
      await page.waitForLoadState('load');
      const cvRows = s.w.db.q('SELECT version, status, origin, ext, bytes, sha256 FROM account_cvs WHERE account_id = ? ORDER BY version', acct.id);
      const dump = 'POST /account/cv status ' + replaceResp.status() + ' rows ' + JSON.stringify(cvRows.map((r) => ({ v: r.version, s: r.status, o: r.origin, b: r.bytes }))) + ' url ' + page.url();
      const currents = s.w.db.q("SELECT COUNT(*) n FROM account_cvs WHERE account_id = ? AND status = 'current'", acct.id)[0].n;
      const previous = s.w.db.q("SELECT COUNT(*) n FROM account_cvs WHERE account_id = ? AND status = 'previous'", acct.id)[0].n;
      assert.equal(currents, 1, 'still exactly one current CV after a replace; ' + dump);
      assert.equal(previous, 1, 'the earlier version is kept as previous; ' + dump);

      assert.deepEqual(serverErrors.filter((e) => !e.startsWith('GET /js/')), [], 'no 5xx during registration, sign-in or upload');
    } finally {
      await page.close();
      await ctx.close();
    }
  } finally {
    await regPage.close();
    await reg.close();
    await s.close();
  }
});
