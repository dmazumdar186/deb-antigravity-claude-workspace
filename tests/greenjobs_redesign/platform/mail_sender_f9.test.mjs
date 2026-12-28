// F9 (28 Dec 2026): a mail that belongs to a board leaves from that board's own sender (MAIL_FROM_IE / MAIL_FROM_UK),
// with MAIL_FROM as the fallback. The application mail to the employer used MAIL_FROM for both boards, so a UK
// application left from send.greenjobs.ie. Operator alerts belong to no board and keep MAIL_FROM.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { REPO, applyRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const ONE = 'GreenJobs <applications@greenjobs.ie>'; // helpers baseEnv MAIL_FROM
const IE = 'GreenJobs <no-reply@ie.example>';
const UK = 'GreenJobs <no-reply@uk.example>';
const LIVE = { DRY_RUN: '0', LIVE_CONFIRM: 'send-applications' };

async function applied(site, env) {
  const w = await makeWorld({ ...LIVE, ...env });
  const id = seedJob(w, { site });
  const r = await w.fetch(applyRequest({ job_id: id }, { host: site === 'uk' ? 'greenjobs.co.uk' : 'greenjobs.ie' }));
  assert.equal(r.status, 201);
  assert.equal(w.mail.calls.length, 1);
  return w.mail.calls[0].payload.from;
}

test('F9: the application mail leaves from the sender of the board the job is on', async () => {
  assert.equal(await applied('uk', { MAIL_FROM_IE: IE, MAIL_FROM_UK: UK }), UK);
  assert.equal(await applied('ie', { MAIL_FROM_IE: IE, MAIL_FROM_UK: UK }), IE);
});

test('F9: a missing or blank board sender falls back to MAIL_FROM', async () => {
  assert.equal(await applied('uk', { MAIL_FROM_IE: IE }), ONE);
  assert.equal(await applied('uk', { MAIL_FROM_IE: IE, MAIL_FROM_UK: '  ' }), ONE);
  assert.equal(await applied('ie', {}), ONE);
});

test('F9: the cron retry of a UK application (job without its site) keeps the UK sender', async () => {
  const w = await makeWorld({ ...LIVE, CV_STORAGE: 'r2', MAIL_FROM_IE: IE, MAIL_FROM_UK: UK });
  const id = seedJob(w, { site: 'uk' });
  w.mail.ok = false;
  await w.fetch(applyRequest({ job_id: id }, { host: 'greenjobs.co.uk' }));
  w.mail.ok = true;
  w.mail.calls.length = 0;
  w.advance(20 * 60 * 1000);
  const out = await w.handler.scheduled({}, w.env, {});
  assert.equal(out.retried, 1);
  assert.deepEqual(w.mail.calls.map((c) => c.payload.from), [UK]);
});

test('F9: operator alerts keep MAIL_FROM; a header break in a board sender is removed', async () => {
  const { buildAlertEmail, buildApplicationEmail } = await workerModule('mail.js');
  assert.equal(buildAlertEmail({ MAIL_FROM: ONE, MAIL_FROM_UK: UK, OPS_ALERT_EMAIL: 'ops@example.com' }, 'uk:apply:x', 'provider').from, ONE);
  const p = buildApplicationEmail({ MAIL_FROM: ONE, MAIL_FROM_UK: 'B <b@uk.example>\r\nBcc: e@x' }, {
    app: { id: 'uk:apply:x', applicant_name: 'A B', applicant_email: 'a@example.com', routed_to: 'hr@example.com' }, job: { id: 'uk:strat:1', title: 'T' }, cv: null });
  assert.doesNotMatch(p.from, /[\r\n]/);
});

test('F9: production sets a UK sender on the UK sending domain', () => {
  const toml = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml'), 'utf8');
  const prod = toml.slice(toml.indexOf('[env.production.vars]'));
  assert.match(prod, /^MAIL_FROM_UK = "GreenJobs <no-reply@send\.greenjobs\.co\.uk>"/m);
  assert.match(prod, /^MAIL_FROM_IE = "GreenJobs <no-reply@send\.greenjobs\.ie>"/m);
});
