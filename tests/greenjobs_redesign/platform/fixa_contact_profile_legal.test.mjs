// E06 (HideContactDetails honoured), E15 (company profile page per employer) and E49 (footer legal links) on the
// Worker board. Real SQLite D1 (schema.sql + every migration, 0011 included), the real Worker handler, no network.
import assert from 'node:assert/strict';
import test from 'node:test';
import { makeWorld, seedJob, workerModule } from './helpers.mjs';

const get = (host, path) => new Request(`https://${host}${path}`);
const page = async (w, host, path, status = 200) => {
  const r = await w.fetch(get(host, path));
  assert.equal(r.status, status, path);
  return r.text();
};
const hide = (w, id, v = 1) => w.db.sqlite
  .prepare(`INSERT INTO job_promotions (job_id, premium, feature_score, hide_contact, source, updated_at) VALUES (?1, 0, NULL, ?2, 'import', '2026-11-01T09:00:00Z')`)
  .run(id, v);
const CONTACT = 'Contact Jane on 087 123 4567 or +44 20 7946 0958, email jane.doe@acme.example.com. Salary 30000 - 40000, start 2026-12-01.';

test('redactContacts: emails, mailto/tel links and phone numbers go; dates, salaries and years stay', async () => {
  const { redactContacts, CONTACT_WITHHELD } = await workerModule('render/sanitise.js');
  const out = redactContacts(`<p>${CONTACT}</p><p><a href="mailto:x@y.ie">Email us</a> <a href="tel:+35312345678">Call</a></p><p>Founded 2008, 2019-2024.</p>`);
  for (const gone of ['087 123 4567', '+44 20 7946 0958', 'jane.doe@acme.example.com', 'mailto:', 'tel:', 'Email us']) assert.ok(!out.includes(gone), gone);
  for (const kept of ['30000 - 40000', '2026-12-01', 'Founded 2008, 2019-2024.']) assert.ok(out.includes(kept), kept);
  assert.ok(out.includes(CONTACT_WITHHELD));
  assert.equal(redactContacts(''), '');
  assert.equal(redactContacts(null), '');
});

test('E06: a job with hide_contact = 1 renders no contact details on its page or the list; hide_contact = 0 / no row keeps them', async () => {
  const w = await makeWorld();
  const hidden = seedJob(w, { site: 'ie', title: 'Hidden Contact Role', description: CONTACT, summary: 'Call 087 123 4567 today.' });
  hide(w, hidden, 1);
  const shown = seedJob(w, { site: 'ie', title: 'Shown Contact Role', description: CONTACT });
  hide(w, shown, 0);
  const plain = seedJob(w, { site: 'ie', title: 'No Promo Row Role', description: CONTACT });
  const slug = (id) => id.split(':')[2];
  const h = await page(w, 'greenjobs.ie', `/ie/jobs/${slug(hidden)}/`);
  for (const gone of ['087 123 4567', '+44 20 7946 0958', 'jane.doe@acme.example.com']) assert.ok(!h.includes(gone), `hidden page: ${gone}`);
  assert.ok(h.includes('contact details withheld'));
  for (const id of [shown, plain]) assert.ok((await page(w, 'greenjobs.ie', `/ie/jobs/${slug(id)}/`)).includes('jane.doe@acme.example.com'), id);
  const list = await page(w, 'greenjobs.ie', '/ie/jobs/');
  const raw = list.slice(list.indexOf('>', list.indexOf('id="gj-data"')) + 1, list.indexOf('</script>', list.indexOf('id="gj-data"')));
  const rows = JSON.parse(raw).jobs;
  const row = rows.find((j) => j.title === 'Hidden Contact Role');
  assert.ok(row, 'hidden job is listed');
  assert.doesNotMatch(JSON.stringify(row), /087 123 4567|jane\.doe@acme/, 'list dataset: hidden job carries no contacts');
  assert.match(JSON.stringify(rows.find((j) => j.title === 'Shown Contact Role')), /jane\.doe@acme/, 'a shown job keeps them');
});

test('E06: the public JSON readers (/api/jobs, /api/jobs/<id>) withhold a hidden job\'s contacts too; a shown job keeps them (QA 2026-11-23)', async () => {
  const w = await makeWorld();
  const hidden = seedJob(w, { site: 'ie', title: 'Hidden Api Role', description: CONTACT, summary: 'Call 087 123 4567 today.' });
  hide(w, hidden, 1);
  const shown = seedJob(w, { site: 'ie', title: 'Shown Api Role', description: CONTACT, summary: 'Call 087 123 4567 today.' });
  const body = async (path) => {
    const r = await w.fetch(get('greenjobs.ie', path));
    assert.equal(r.status, 200, path);
    return r.text();
  };
  const leak = /087 123 4567|\+44 20 7946 0958|jane\.doe@acme/;
  const list = JSON.parse(await body('/api/jobs')).jobs;
  assert.doesNotMatch(JSON.stringify(list.find((j) => j.id === hidden)), leak, '/api/jobs: hidden job');
  assert.match(JSON.stringify(list.find((j) => j.id === shown)), /087 123 4567/, '/api/jobs: shown job keeps them');
  const one = await body(`/api/jobs/${encodeURIComponent(hidden)}`);
  assert.doesNotMatch(one, leak, '/api/jobs/<id>: hidden job');
  assert.ok(one.includes('contact details withheld'));
  assert.match(await body(`/api/jobs/${encodeURIComponent(shown)}`), /jane\.doe@acme/, '/api/jobs/<id>: shown job keeps them');
});

test('E15: /{site}/employers/<slug>/ shows the employer, its profile text (escaped) and its live roles; unknown -> 404', async () => {
  const w = await makeWorld();
  const id = seedJob(w, { site: 'uk', employer: 'Mattinson Partnership', title: 'Senior Landscape Architect' });
  const emp = w.db.sqlite.prepare('SELECT employer_id FROM jobs WHERE id = ?1').get(id).employer_id;
  w.db.sqlite.prepare(`INSERT INTO employer_profiles (employer_id, profile_text, source, updated_at) VALUES (?1, ?2, 'import', '2026-11-22T00:00:00Z')`)
    .run(emp, 'We place ecologists <script>alert(1)</script>.\n\nSince 1998.');
  const html = await page(w, 'greenjobs.co.uk', '/uk/employers/mattinson-partnership/');
  assert.match(html, /<h1>Mattinson Partnership<\/h1>/);
  assert.ok(html.includes('We place ecologists &lt;script&gt;alert(1)&lt;/script&gt;.'));
  assert.ok(!html.includes('<script>alert(1)'));
  assert.ok(html.includes('<p>Since 1998.</p>'));
  assert.ok(html.includes('Senior Landscape Architect'));
  assert.match(html, /1 live role on GreenJobs UK/);
  await page(w, 'greenjobs.co.uk', '/uk/employers/nobody-at-all/', 404);
  await page(w, 'greenjobs.co.uk', '/uk/employers/Bad_Slug!/', 404);
  // /{site}/employers/ itself stays the static page (the route answers null -> Pages)
  const { boardRoute } = await workerModule('routes/board.js');
  assert.equal(await boardRoute(get('greenjobs.co.uk', '/uk/employers/'), w.env, 'uk', new Date('2026-11-07T10:00:00Z')), null);
});

test('E49: every Worker page footer links About, Testimonials, Privacy, Terms and Cookies (the static pages)', async () => {
  const w = await makeWorld();
  seedJob(w, { site: 'ie' });
  const html = await page(w, 'greenjobs.ie', '/ie/jobs/');
  for (const slug of ['about', 'testimonials', 'privacy', 'terms', 'cookies']) assert.ok(html.includes(`href="/ie/${slug}/index.html"`), slug);
});

test('U-S2: a human GET of a live job page counts one view (job_counters); HEAD, bots, no UA, prefetch and misses do not', async () => {
  const w = await makeWorld();
  const id = seedJob(w, { site: 'ie', title: 'Counted Role' });
  const path = `/ie/jobs/${id.split(':')[2]}/`;
  const views = () => (w.db.sqlite.prepare('SELECT views FROM job_counters WHERE job_id = ?1').get(id) || { views: 0 }).views;
  const human = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36';
  const send = (o = {}) => w.fetch(new Request(`https://greenjobs.ie${path}`, { method: o.method || 'GET', headers: o.headers || {} }));
  assert.equal((await send({ headers: { 'User-Agent': human } })).status, 200);
  assert.equal(views(), 1);
  for (const o of [{ method: 'HEAD', headers: { 'User-Agent': human } }, { headers: { 'User-Agent': 'Mozilla/5.0 (compatible; Googlebot/2.1)' } },
    { headers: {} }, { headers: { 'User-Agent': human, 'Sec-Purpose': 'prefetch' } }, { headers: { 'User-Agent': 'UptimeRobot/2.0' } }]) await send(o);
  assert.equal(views(), 1, 'none of those counted');
  await w.fetch(new Request('https://greenjobs.ie/ie/jobs/999999/', { headers: { 'User-Agent': human } }));
  assert.equal(w.db.sqlite.prepare('SELECT COUNT(*) AS n FROM job_counters').get().n, 1, 'a 404 counts nothing');
  // with the Worker ctx the count is handed to waitUntil (after the response), not awaited inline
  const { boardRoute } = await workerModule('routes/board.js');
  const pending = [];
  const res = await boardRoute(new Request(`https://greenjobs.ie${path}`, { headers: { 'User-Agent': human } }), w.env, 'ie', new Date('2026-11-07T10:00:00Z'), { waitUntil: (p) => pending.push(p) });
  assert.equal(res.status, 200);
  assert.equal(pending.length, 1);
  await Promise.all(pending);
  assert.equal(views(), 2);
});
