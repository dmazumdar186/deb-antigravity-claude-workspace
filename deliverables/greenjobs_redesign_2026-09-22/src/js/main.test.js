'use strict';
// B5 fix pass (gate MAJOR 1): saved-jobs sync between the board (localStorage gj-saved-{site}) and the signed-in
// account. Both sides use the full job id ('ie:strat:11501648'). main.js is a DOM IIFE, so the pure merge step is
// lifted from its source and run here.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const SRC = fs.readFileSync(path.join(__dirname, 'main.js'), 'utf8');
const m = /function mergeSaves\(mine, acctJobs, ed\) \{[\s\S]*?\n {2}\}/.exec(SRC);
assert.ok(m, 'mergeSaves is in main.js');
const mergeSaves = new Function(`${m[0]}; return mergeSaves;`)();

/** One page view: merge, POST what is missing (the account stores the full id, as /account/saved-jobs does). */
function pageView(local, account, ed) {
  const r = mergeSaves(local, account.map((j) => ({ ...j })), ed);
  const posts = r.push.slice();
  posts.forEach((id) => account.push({ job_id: id, site: id.slice(0, 2) }));
  return { local: r.local, posts };
}

test('local saves are POSTed once; a second page view POSTs nothing (no re-POST loop)', () => {
  const account = [];
  let v = pageView(['ie:strat:11501648', 'ie:gj:abc'], account, 'ie');
  assert.deepEqual(v.posts, ['ie:strat:11501648', 'ie:gj:abc']);
  v = pageView(v.local, account, 'ie');
  assert.deepEqual(v.posts, [], 'already saved: no POST');
  assert.deepEqual(v.local, ['ie:strat:11501648', 'ie:gj:abc']);
});

test('account saves show on this board as full ids (match data-save), counted once; other board stays out', () => {
  const account = [{ job_id: 'ie:strat:4242', site: 'ie' }, { job_id: 'uk:strat:77', site: 'uk' }, { job_id: 'ie:strat:1', site: null }];
  const v = pageView(['ie:strat:4242'], account, 'ie');
  assert.deepEqual(v.local, ['ie:strat:4242'], 'the same job is not added twice (no inflated count)');
  assert.deepEqual(v.posts, []);
  const fresh = pageView([], account, 'ie');
  assert.deepEqual(fresh.local, ['ie:strat:4242'], 'pulled as the full id, never a slug');
  const uk = pageView([], account, 'uk');
  assert.deepEqual(uk.local, ['uk:strat:77']);
});

test('both directions converge and stay stable', () => {
  const account = [{ job_id: 'ie:strat:9', site: 'ie' }];
  let v = pageView(['ie:strat:5'], account, 'ie');
  assert.deepEqual(v.posts, ['ie:strat:5']);
  assert.deepEqual(v.local.sort(), ['ie:strat:5', 'ie:strat:9']);
  const again = pageView(v.local, account, 'ie');
  assert.deepEqual(again.posts, []);
  assert.deepEqual(again.local.sort(), ['ie:strat:5', 'ie:strat:9']);
  assert.equal(account.length, 2);
});

test('the slug conversion that caused the mismatch is gone', () => {
  assert.ok(!/slugOf/.test(SRC));
  assert.match(SRC, /mergeSaves\(saved\(\), a\.saved_jobs \|\| \[\], ED\)/);
});
