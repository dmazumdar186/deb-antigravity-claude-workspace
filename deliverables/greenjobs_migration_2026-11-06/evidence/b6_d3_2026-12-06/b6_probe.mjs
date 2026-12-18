import pw from '/opt/node22/lib/node_modules/playwright/index.js'; const { chromium } = pw;
import fs from 'fs';
const out = process.argv[2]; const host = 'www.greenjobs.co.uk'; const EMAIL = 'debanjan@prodcraft.fyi';
const D = '/tmp/claude-0/s/097048707507/scratchpad/run/';
const R = { started: new Date().toISOString(), signin: {}, authed: [], unauth: [] };
const save = () => fs.writeFileSync(out, JSON.stringify(R, null, 2));
const waitIn = async (f) => { for (let i = 0; i < 400; i++) { if (fs.existsSync(D + f)) { const v = fs.readFileSync(D + f, 'utf8').trim(); fs.unlinkSync(D + f); return v; } await new Promise(r => setTimeout(r, 1500)); } throw new Error('timeout'); };
const OTHER_UK1 = 'uk:apply:3fafbaff-d50a-49dc-9846-1176b7b0555e', OTHER_UK2 = 'uk:apply:d1cd596e-d528-4503-8c7b-73d5d5d1c893';
const OTHER_IE = 'ie:apply:067ff1c6-d8b3-4256-ab2c-d98d49a189eb', OWN = 'uk:apply:4e186f34-f2b0-4625-96a5-95ecfcf0220f';
const e = encodeURIComponent;
const AUTHED = [
  ['other_uk1_cv', `/api/employer/applications/${e(OTHER_UK1)}/files/0`],
  ['other_uk2_cv', `/api/employer/applications/${e(OTHER_UK2)}/files/0`],
  ['other_uk1_job_apps_json', `/api/employer/jobs/${e('uk:strat:11513839')}/applications`],
  ['other_uk2_job_apps_json', `/api/employer/jobs/${e('uk:gj:4198458a-03f1-45ba-8c7a-aaa7a22d1642')}/applications`],
  ['other_uk1_job_apps_html', `/employer/applications/?job=${e('uk:strat:11513839')}`],
  ['other_ie_cv_on_uk_host', `/api/employer/applications/${e(OTHER_IE)}/files/0`],
  ['other_ie_job_apps_on_uk_host', `/api/employer/jobs/${e('ie:strat:11519621')}/applications`],
  ['guessed_id_cv', `/api/employer/applications/${e('uk:apply:00000000-0000-0000-0000-000000000000')}/files/0`],
  ['invalid_id_cv', `/api/employer/applications/${e("x' OR 1=1--")}/files/0`],
  ['own_invalid_file_n', `/api/employer/applications/${e(OWN)}/files/7`],
  ['own_job_apps_json', `/api/employer/jobs/${e('uk:gj:35072729-2b1b-4526-b79c-ac826984ed2c')}/applications`],
  ['own_cv', `/api/employer/applications/${e(OWN)}/files/0`, true],
];
const b = await chromium.launch({ args: ['--no-sandbox'] }); const ctx = await b.newContext(); const page = await ctx.newPage();
try {
  await page.goto(`https://${host}/uk/account/`, { waitUntil: 'load', timeout: 60000 });
  const form = page.locator('form[action$="/account/sign-in"]');
  await form.locator('input[name="email"]').fill(EMAIL);
  await Promise.all([page.waitForLoadState('load'), form.locator('[type="submit"]').click()]);
  R.signin.requested_at = new Date().toISOString(); save(); fs.writeFileSync(D + 'b6.ready', R.signin.requested_at);
  const link = await waitIn('link_b6.txt');
  await page.goto(link, { waitUntil: 'load', timeout: 60000 });
  const fin = page.locator('main form button[type="submit"], main form input[type="submit"]').filter({ hasText: /sign in/i }).first();
  if (await fin.count()) await Promise.all([page.waitForNavigation({ waitUntil: 'load', timeout: 45000 }), fin.click()]);
  const body = await page.locator('body').innerText();
  R.signin.signed_in = body.includes(EMAIL) && body.includes('ZZ Test'); save();
  for (const [k, p, own] of AUTHED) {
    const r = await page.evaluate(async ([p, own]) => {
      const r = await fetch(p, { credentials: 'include' });
      const h = { ct: r.headers.get('content-type'), cl: r.headers.get('content-length'), cd: r.headers.get('content-disposition') ? 'attachment (present)' : null };
      if (own) { try { await r.body.cancel(); } catch {} return { status: r.status, ...h, body_bytes: 'not read (headers only)' }; }
      const t = await r.arrayBuffer(); const s = new TextDecoder().decode(t.slice(0, 200));
      return { status: r.status, ...h, body_bytes: t.byteLength, pdf_magic: s.startsWith('%PDF') || s.startsWith('PK'), err: /^\{/.test(s) ? s.slice(0, 80) : null };
    }, [p, !!own]);
    R.authed.push({ k, path: p, ...r }); save();
  }
  // unauthenticated: fresh context, no cookies, both hosts
  const c2 = await b.newContext(); const p2 = await c2.newPage();
  for (const h of ['www.greenjobs.co.uk', 'www.greenjobs.ie']) {
    for (const [k, p] of [['other_cv', `/api/employer/applications/${e(h.endsWith('.ie') ? OTHER_IE : OTHER_UK1)}/files/0`], ['own_cv', `/api/employer/applications/${e(OWN)}/files/0`], ['job_apps_json', `/api/employer/jobs/${e('uk:strat:11513839')}/applications`]]) {
      const r = await p2.request.get(`https://${h}${p}`, { maxRedirects: 0 });
      const t = await r.body();
      R.unauth.push({ host: h, k, path: p, status: r.status(), ct: r.headers()['content-type'], body_bytes: t.length, pdf_magic: t.slice(0, 4).toString() === '%PDF' });
    }
  }
  // signed-in context against IE host (UK session cookie is host-scoped)
  const r3 = await page.request.get(`https://www.greenjobs.ie/api/employer/applications/${e(OTHER_IE)}/files/0`, { maxRedirects: 0 });
  R.authed.push({ k: 'ie_host_other_ie_cv_with_uk_session_ctx', status: r3.status(), ct: r3.headers()['content-type'], body_bytes: (await r3.body()).length });
} catch (err) { R.error = String(err.message).slice(0, 300); }
finally { R.finished = new Date().toISOString(); save(); await b.close(); }
