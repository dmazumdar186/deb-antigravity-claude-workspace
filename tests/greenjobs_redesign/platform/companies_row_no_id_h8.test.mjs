// H8: the Companies console rows show the company name only, never its internal id.
import test from 'node:test';
import assert from 'node:assert/strict';
import { companiesConsoleJs } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/accounts/companies.js';

test('H8: Companies row name cell does not append the internal id', async () => {
  const js = await companiesConsoleJs().text();
  assert.match(js, /cell\(tr, c\.name\);/);
  assert.doesNotMatch(js, /c\.name \+ ' \(' \+ c\.id/);
});
