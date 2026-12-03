'use strict';
// B5 fix pass (gate MAJOR 1) + B5.1 (prod E2E 3 Dec): saved-jobs sync between the board (localStorage gj-saved-{site},
// plus gj-synced-{site}: the ids the account last held) and the signed-in account. Both sides use the full job id
// ('ie:strat:11501648'). main.js is a DOM IIFE, so the pure merge step is lifted from its source and run here.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const SRC = fs.readFileSync(path.join(__dirname, 'main.js'), 'utf8');
const m = /function mergeSaves\(mine, acctJobs, ed, was\) \{[\s\S]*?\n {2}\}/.exec(SRC);
assert.ok(m, 'mergeSaves is in main.js');
const mergeSaves = new Function(`${m[0]}; return mergeSaves;`)();

/** One device: its local list and synced record, as main.js keeps them in localStorage. */
const device = (local = [], synced = []) => ({ local: local.slice(), synced: synced.slice() });
/** One page view on a device: merge, store local + synced, POST what is missing (acctSave records a 2xx save). */
function pageView(dev, account, ed) {
  const r = mergeSaves(dev.local, account.map((j) => ({ ...j })), ed, dev.synced);
  dev.local = r.local; dev.synced = r.synced;
  r.push.forEach((id) => { account.push({ job_id: id, site: id.slice(0, 2) }); dev.synced.push(id); });
  return { local: r.local, posts: r.push.slice() };
}
/** A click on a device while signed in (the click handler + acctSave on a 2xx). */
function click(dev, account, id) {
  const i = dev.local.indexOf(id);
  if (i >= 0) {
    dev.local.splice(i, 1);
    const k = account.findIndex((j) => j.job_id === id); if (k >= 0) account.splice(k, 1);
    dev.synced = dev.synced.filter((x) => x !== id);
  } else {
    dev.local.push(id);
    if (!account.some((j) => j.job_id === id)) account.push({ job_id: id, site: id.slice(0, 2) });
    dev.synced = dev.synced.filter((x) => x !== id).concat(id);
  }
}

test('local saves are POSTed once; a second page view POSTs nothing (no re-POST loop)', () => {
  const account = [];
  const d = device(['ie:strat:11501648', 'ie:gj:abc']);
  let v = pageView(d, account, 'ie');
  assert.deepEqual(v.posts, ['ie:strat:11501648', 'ie:gj:abc']);
  v = pageView(d, account, 'ie');
  assert.deepEqual(v.posts, [], 'already saved: no POST');
  assert.deepEqual(v.local, ['ie:strat:11501648', 'ie:gj:abc']);
});

test('account saves show on this board as full ids (match data-save), counted once; other board stays out', () => {
  const account = [{ job_id: 'ie:strat:4242', site: 'ie' }, { job_id: 'uk:strat:77', site: 'uk' }, { job_id: 'ie:strat:1', site: null }];
  const v = pageView(device(['ie:strat:4242']), account, 'ie');
  assert.deepEqual(v.local, ['ie:strat:4242'], 'the same job is not added twice (no inflated count)');
  assert.deepEqual(v.posts, []);
  assert.deepEqual(pageView(device(), account, 'ie').local, ['ie:strat:4242'], 'pulled as the full id, never a slug');
  assert.deepEqual(pageView(device(), account, 'uk').local, ['uk:strat:77']);
});

test('both directions converge and stay stable', () => {
  const account = [{ job_id: 'ie:strat:9', site: 'ie' }];
  const d = device(['ie:strat:5']);
  const v = pageView(d, account, 'ie');
  assert.deepEqual(v.posts, ['ie:strat:5']);
  assert.deepEqual(v.local.slice().sort(), ['ie:strat:5', 'ie:strat:9']);
  const again = pageView(d, account, 'ie');
  assert.deepEqual(again.posts, []);
  assert.deepEqual(again.local.slice().sort(), ['ie:strat:5', 'ie:strat:9']);
  assert.equal(account.length, 2);
});

test('B5.1: a job unsaved on device B is NOT resurrected by device A, which still holds it locally', () => {
  const account = [];
  const A = device(); const B = device();
  pageView(A, account, 'ie');
  click(A, account, 'ie:gj:x'); // save X on A
  pageView(A, account, 'ie');
  assert.deepEqual(pageView(B, account, 'ie').local, ['ie:gj:x'], 'X syncs to B');
  click(B, account, 'ie:gj:x'); // unsave X on B
  assert.deepEqual(account, []);
  const v = pageView(A, account, 'ie'); // A opens any page with X still in its local list
  assert.deepEqual(v.posts, [], 'A does not re-POST X');
  assert.deepEqual(v.local, [], 'X is dropped on A');
  assert.deepEqual(account, [], 'the account stays without X');
  assert.deepEqual(pageView(B, account, 'ie').local, [], 'B still without X at its next load');
});

test('B5.1: removal elsewhere is honoured for a job A only ever got via sync (no click on A)', () => {
  const account = [{ job_id: 'ie:gj:y', site: 'ie' }, { job_id: 'ie:gj:z', site: 'ie' }];
  const A = device();
  pageView(A, account, 'ie');
  account.splice(0, 1); // removed on another device
  const v = pageView(A, account, 'ie');
  assert.deepEqual(v.posts, []);
  assert.deepEqual(v.local, ['ie:gj:z']);
});

test('B5.1: saves made while signed out are merged into the account on sign-in; synced ones are not re-pushed', () => {
  const account = [{ job_id: 'ie:gj:old', site: 'ie' }];
  const d = device(['ie:gj:old'], ['ie:gj:old']); // synced before signing out
  d.local.push('ie:gj:new1', 'ie:gj:new2'); // saved while signed out (no POST, never synced)
  const v = pageView(d, account, 'ie');
  assert.deepEqual(v.posts, ['ie:gj:new1', 'ie:gj:new2']);
  assert.deepEqual(account.map((j) => j.job_id).sort(), ['ie:gj:new1', 'ie:gj:new2', 'ie:gj:old']);
  assert.deepEqual(v.local.slice().sort(), ['ie:gj:new1', 'ie:gj:new2', 'ie:gj:old']);
});

test('B5.1: idempotent: re-running the merge over its own output is a no-op; duplicates collapse', () => {
  const account = [{ job_id: 'ie:gj:a', site: 'ie' }];
  const d = device(['ie:gj:a', 'ie:gj:a', 'ie:gj:b']);
  pageView(d, account, 'ie');
  const snap = JSON.stringify({ d, account });
  for (let i = 0; i < 3; i++) assert.deepEqual(pageView(d, account, 'ie').posts, []);
  assert.equal(JSON.stringify({ d, account }), snap);
  assert.deepEqual(d.local, ['ie:gj:a', 'ie:gj:b']);
  assert.deepEqual(mergeSaves([], [], 'ie', undefined), { push: [], local: [], synced: [] }, 'empty input: nothing');
});

test('the slug conversion is gone; the page passes the synced record, stores it, and records 2xx saves/removes', () => {
  assert.ok(!/slugOf/.test(SRC));
  assert.match(SRC, /mergeSaves\(saved\(\), a\.saved_jobs \|\| \[\], ED, synced\(\)\)/);
  assert.match(SRC, /store\(YKEY, JSON\.stringify\(m\.synced\)\)/);
  assert.match(SRC, /YKEY = 'gj-synced-' \+ ED/);
  assert.match(SRC, /if \(!r\.ok\) return;[\s\S]{0,300}if \(a == 'save'\) y\.push\(id\);/);
});
