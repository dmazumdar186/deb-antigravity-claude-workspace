// Guardrail gap 14 (GO_LIVE_GUARDRAILS_2026-11-26 row 10): committed negative test for the R2 CV put failure that was
// only injected ad hoc on 26 Nov (Appendix A). With CV_STORAGE="r2", a throwing CVS.put() during an application must
// fail the request with a 5xx JSON error and write ZERO application rows (no silent 201, no orphan row, no mail).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { PDF_BYTES, applyRequest, makeWorld, seedJob } from './helpers.mjs';

const count = (w, table) => w.db.q(`SELECT COUNT(*) AS n FROM ${table}`)[0].n;

for (const [label, env] of [
  ['dry run', { CV_STORAGE: 'r2' }],
  ['live', { CV_STORAGE: 'r2', DRY_RUN: '0', LIVE_CONFIRM: 'send-applications' }],
]) {
  test(`R2 CV put throws (${label}): apply answers 5xx JSON, zero application rows, no mail`, async () => {
    const w = await makeWorld(env);
    let puts = 0;
    w.env.CVS = {
      put: async () => { puts++; throw new Error('R2 down'); },
      get: async () => null,
      delete: async () => {},
    };
    seedJob(w, { id: 'ie:strat:1' });
    const r = await w.fetch(applyRequest({ job_id: 'ie:strat:1' }, { cv: PDF_BYTES }));
    assert.equal(puts, 1, 'the fault must be on the apply path (CVS.put called)');
    assert.ok(r.status >= 500 && r.status < 600, `want 5xx, got ${r.status}`);
    assert.match(r.headers.get('content-type') || '', /application\/json/);
    const body = await r.json();
    assert.equal(typeof body.error, 'string');
    assert.doesNotMatch(JSON.stringify(body), /R2 down|at .*\.js/); // no internals leaked
    assert.equal(count(w, 'applications'), 0);
    assert.equal(w.mail.calls.length, 0);
  });
}

test('control: the same apply with a working R2 binding is a 201 with one row (the fault, not the fixture, drives the 5xx)', async () => {
  const w = await makeWorld({ CV_STORAGE: 'r2' });
  seedJob(w, { id: 'ie:strat:1' });
  const r = await w.fetch(applyRequest({ job_id: 'ie:strat:1' }, { cv: PDF_BYTES }));
  assert.equal(r.status, 201);
  assert.equal(count(w, 'applications'), 1);
  assert.equal(w.r2.objects.size, 1);
});
