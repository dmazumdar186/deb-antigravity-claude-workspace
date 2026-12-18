// Worker fallback redirect rules against the generated table (node --test; offline).
// Every target carries the edition prefix (/ie/, /uk/) and the board's own filter keys (USER_IMPACT_DIFF X3, J14).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { redirectFor } from '../../../execution/gtm_client_workflows/greenjobs_redesign/ops/worker/redirect_rules.js';

const table = JSON.parse(readFileSync(fileURLToPath(new URL('../../../execution/gtm_client_workflows/greenjobs_redesign/ops/generated/worker_redirects.json', import.meta.url)), 'utf8'));
const liveUk = table.live_ids.uk[0];

test('old results page with a region goes to the board filtered by region name (?loc=)', () => {
  assert.equal(redirectFor('https://www.greenjobs.co.uk/jobboard/cands/JobResults.asp?c=1&lstRegion=South%20East', table), 'https://www.greenjobs.co.uk/uk/jobs/?loc=South%20East');
  assert.equal(redirectFor('https://greenjobs.ie/jobboard/cands/jobresults.asp?lstVicinity=Cork', table), 'https://www.greenjobs.ie/ie/jobs/?loc=Cork');
  assert.equal(redirectFor('https://www.greenjobs.ie/jobboard/cands/jobresults.asp?lstVicinity=Dublin', table), 'https://www.greenjobs.ie/ie/jobs/?loc=Dublin');
});

test('unknown region and plain paging go to the board', () => {
  assert.equal(redirectFor('https://www.greenjobs.ie/jobboard/cands/jobresults.asp?lstRegion=Atlantis', table), 'https://www.greenjobs.ie/ie/jobs/');
  assert.equal(redirectFor('https://www.greenjobs.ie/jobboard/cands/jobresults.asp?pg=7', table), 'https://www.greenjobs.ie/ie/jobs/');
});

test('job ids: live ones keep their page, others go to the board', () => {
  assert.equal(redirectFor(`https://www.greenjobs.co.uk/jobboard/cands/jobview.asp?v=${liveUk}`, table), `https://www.greenjobs.co.uk/uk/jobs/${liveUk}/`);
  assert.equal(redirectFor('https://www.greenjobs.co.uk/jobboard/cands/jobview.asp?v=1', table), 'https://www.greenjobs.co.uk/uk/jobs/');
  assert.equal(redirectFor('https://www.greenjobs.co.uk/jobs/1/old-role.asp', table), 'https://www.greenjobs.co.uk/uk/jobs/');
  assert.equal(redirectFor('https://www.greenjobs.co.uk/jobboard/cands/jobview.asp?v=../../x', table), 'https://www.greenjobs.co.uk/uk/jobs/');
});

test('facet case and slash variants take one normalising hop, canonical misses go to the board', () => {
  assert.equal(redirectFor('https://www.greenjobs.ie/browse-jobs/Antrim', table), 'https://www.greenjobs.ie/browse-jobs/antrim/');
  assert.equal(redirectFor('https://www.greenjobs.ie/browse-jobs/antrim/', table), 'https://www.greenjobs.ie/ie/jobs/');
});

test('account / contact URLs: the new page once built, else the edition home', () => {
  for (const [old, rel] of [['/jobboard/cands/CANDLOGIN.asp?r=/x', 'account/'], ['/contact-us.cms.asp', 'contact/'], ['/grievance-form.asp', 'report-a-concern/']]) {
    const want = Object.values(table.pages.uk).includes(`https://www.greenjobs.co.uk/uk/${rel}`) ? `https://www.greenjobs.co.uk/uk/${rel}` : 'https://www.greenjobs.co.uk/uk/';
    assert.equal(redirectFor(`https://www.greenjobs.co.uk${old}`, table), want, old);
  }
});

test('other legacy .asp goes home; new-site paths and unknown hosts pass through', () => {
  assert.equal(redirectFor('https://www.greenjobs.ie/some-old-page.cms.asp', table), 'https://www.greenjobs.ie/ie/');
  assert.equal(redirectFor('https://www.greenjobs.ie/ie/jobs/', table), null);
  assert.equal(redirectFor('https://www.greenjobs.ie/ie/sectors/wind-energy/', table), null);
  assert.equal(redirectFor('https://evil.example/jobboard/cands/jobview.asp?v=1', table), null);
  assert.equal(redirectFor('not a url', table), null);
  assert.equal(redirectFor('https://www.greenjobs.ie/jobboard/cands/jobresults.asp?lstRegion=__proto__', table), 'https://www.greenjobs.ie/ie/jobs/');
  assert.equal(redirectFor('https://www.greenjobs.ie/__proto__', table), null);
});

test('B4: old staff admin bookmarks (/jobboard/admin/...) 301 to the new staff console on both boards, any case/query', () => {
  const boards = [['www.greenjobs.ie', 'https://www.greenjobs.ie'], ['greenjobs.ie', 'https://www.greenjobs.ie'],
    ['www.greenjobs.co.uk', 'https://www.greenjobs.co.uk'], ['greenjobs.co.uk', 'https://www.greenjobs.co.uk']];
  for (const [host, canon] of boards) {
    for (const p of ['/jobboard/admin/', '/jobboard/admin', '/jobboard/admin/default.asp', '/jobboard/Admin/jobs/editJob.asp?id=123', '/JOBBOARD/ADMIN/x/y/']) {
      assert.equal(redirectFor(`https://${host}${p}`, table), `${canon}/admin/`, `${host}${p}`);
    }
  }
  // neighbours keep their rules: a look-alike prefix and the rest of /jobboard/ are unchanged
  assert.equal(redirectFor('https://www.greenjobs.ie/jobboard/administration/', table), 'https://www.greenjobs.ie/ie/');
  assert.equal(redirectFor('https://www.greenjobs.ie/jobboard/cands/jobresults.asp?pg=2', table), 'https://www.greenjobs.ie/ie/jobs/');
  assert.equal(redirectFor('https://evil.example/jobboard/admin/', table), null);
});
