// Release E (23 Dec 2026). Synthetic data only.
// A test / internal company (name starts "ZZ Test", "TEST please ignore" or "[Test data]") showed on the public
// /{site}/employers/ list: it must never appear in a public tile or company list, hiring or waiting.
import test from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const { createHandler } = await workerModule('index.js');
const { liveEmployers, isTestEmployer } = await workerModule('routes/board.js');
const IE = 'https://greenjobs.ie';
const ANCHOR = '<section class="wrap band--tight" aria-labelledby="h-orgs">';
const ORIGIN_HTML = `<!doctype html><html><head><title>Employers</title></head><body><main><h1>Employers</h1>${ANCHOR}<h2 id="h-orgs">Clients</h2></section></main></body></html>`;

async function world() {
  const w = await makeWorld({ ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: 'test-account-signing-key-0123456789abcdef', EMPLOYER_POSTING_ENABLED: '1' });
  const html = createHandler({
    now: () => new Date(w.clock.now),
    originFetch: async () => new Response(ORIGIN_HTML, { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8' } }),
  });
  w.page = (path, init = {}) => html.fetch(new Request(`${IE}${path}`, init), w.env, {});
  return w;
}
const createCompany = async (w, name, email) => {
  const r = await w.fetch(await adminRequest('POST', '/api/admin/accounts/create-company', {
    body: { company_name: name, website: email.split('@')[1], contact_name: 'Ciara Walsh', contact_email: email, phone: '+353 21 123 4567', job_credits: 2, ticket: 'GJ-954' },
  }));
  assert.equal(r.status, 201, await r.clone().text());
};

test('Release E: a test company is in no public employer list (waiting or hiring); real companies stay', async () => {
  const w = await world();
  seedJob(w, { site: 'ie', employer: 'Zeta Wind Ltd' });
  seedJob(w, { site: 'ie', employer: 'ZZ Test GreenJobs QA' });
  seedJob(w, { site: 'ie', employer: 'Test Valley Council' });
  await createCompany(w, 'Tidal Power Ltd', 'ciara@tidal-power.example');
  await createCompany(w, 'TEST please ignore B5 Co', 'qa@b5-co.example');
  await createCompany(w, 'ZZ Test Waiting Co', 'qa@zz-waiting.example');
  await createCompany(w, '[Test data] Seed Co', 'qa@seed-co.example');

  const ih = await (await w.page('/ie/employers/')).text();
  assert.match(ih, /data-live-employers/, 'the live section is injected');
  assert.match(ih, /Zeta Wind Ltd/);
  assert.match(ih, /Tidal Power Ltd/);
  assert.match(ih, /Test Valley Council/, 'a real name that merely starts with "Test" is not hidden');
  assert.doesNotMatch(ih, /zz[- ]test|please[- ]ignore|test data/i, 'no test company row, name or link');

  const home = await (await w.fetch(new Request(`${IE}/api/home?site=ie`, { headers: { Accept: 'application/json' } }))).json();
  assert.doesNotMatch(home.employers.html, /zz[- ]test|please[- ]ignore|test data/i);
  assert.match(home.employers.html, /Zeta Wind Ltd/);
  assert.equal(home.employers.n, 2, 'Zeta Wind + Test Valley; the test employer is not counted');
});

test('Release E: the test-company rule is narrow', () => {
  for (const n of ['ZZ Test GreenJobs QA', 'zz-test co', 'TEST please ignore B5 Co', 'Test, please ignore', '[Test data] Acme', '  zz test']) assert.equal(isTestEmployer(n), true, n);
  for (const n of ['Test Valley Council', 'Testo Ltd', 'Contest Energy', 'Pizza Test Kitchen', 'ZZ Testing Labs', '', null]) assert.equal(isTestEmployer(n), false, String(n));
});

test('Release E: liveEmployers drops test names from both lists', async () => {
  const w = await world();
  await createCompany(w, 'ZZ Test Waiting Co', 'qa@zz-waiting.example');
  await createCompany(w, 'Tidal Power Ltd', 'ciara@tidal-power.example');
  const { hiring, waiting } = await liveEmployers(w.env, 'ie', [{ employer: 'ZZ Test Hiring' }, { employer: 'Zeta Wind Ltd' }]);
  assert.deepEqual(hiring.map((e) => e.name), ['Zeta Wind Ltd']);
  assert.deepEqual(waiting.map((e) => e.name), ['Tidal Power Ltd']);
});

test('Release E: a test company has no public company page and no company link on its job page; a real one keeps both', async () => {
  const w = await world();
  const slugify = (s) => s.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean).join('-');
  const realId = seedJob(w, { site: 'ie', employer: 'Zeta Wind Ltd' });
  const testId = seedJob(w, { site: 'ie', employer: 'ZZ Test GreenJobs QA' });
  const num = (id) => id.split(':').pop();

  assert.equal((await w.fetch(new Request(`${IE}/ie/employers/${slugify('Zeta Wind Ltd')}/`))).status, 200, 'the real company page is served');
  assert.equal((await w.fetch(new Request(`${IE}/ie/employers/${slugify('ZZ Test GreenJobs QA')}/`))).status, 404, 'the test company page is a 404');

  const realJob = await w.fetch(new Request(`${IE}/ie/jobs/${num(realId)}/`));
  assert.equal(realJob.status, 200);
  assert.match(await realJob.text(), /href="\/ie\/employers\/zeta-wind-ltd\/"/, 'a real company is linked from its job page');
  const testJob = await w.fetch(new Request(`${IE}/ie/jobs/${num(testId)}/`));
  assert.equal(testJob.status, 200, 'the job page itself still renders (no missing-name error)');
  assert.doesNotMatch(await testJob.text(), /href="\/ie\/employers\/zz-test/, 'no link to a test company page');
});
