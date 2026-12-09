// Release A2 (editor v2): third-party output (JSON-LD, public job API) gets the description without underline and with
// headings as bold paragraphs; the public board page keeps both.
import assert from 'node:assert/strict';
import test from 'node:test';
import { workerModule } from './helpers.mjs';

test('feedHtml: unwraps u, turns h1-h6 into bold paragraphs, leaves the rest, tolerates empty/null', async () => {
  const { feedHtml } = await workerModule('render/lib.js');
  assert.equal(feedHtml('<p>a <u>under</u> b</p>'), '<p>a under b</p>');
  assert.equal(feedHtml('<h3>Role</h3><p>x</p>'), '<p><strong>Role</strong></p><p>x</p>');
  assert.equal(feedHtml('<H2 class="x">Hi <i>there</i></H2 >'), '<p><strong>Hi <i>there</i></strong></p>');
  assert.equal(feedHtml('<ul><li><b>k</b></li></ul>'), '<ul><li><b>k</b></li></ul>');
  assert.equal(feedHtml(''), '');
  assert.equal(feedHtml(null), '');
  assert.equal(feedHtml(undefined), '');
});

test('JobPosting JSON-LD description has no <u> and no heading tags; summary fallback survives', async () => {
  const { jobJsonLdPayload } = await workerModule('render/lib.js');
  const base = { title: 'T', employer: 'E', location: 'Dublin', loc_class: 'ie', url: 'https://x.test/j', summary: 'S & S', apply_mode: 'email' };
  const p = jobJsonLdPayload({ ...base, description_html: '<h3>About</h3><p><u>Join</u> us</p>' }, 'ie');
  assert.equal(p.description, '<p><strong>About</strong></p><p>Join us</p>');
  const q = jobJsonLdPayload({ ...base, description_html: '' }, 'ie');
  assert.equal(q.description, '<p>S &amp; S</p>');
});
