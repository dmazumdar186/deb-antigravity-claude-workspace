// B4 (PR #56): a 304 from the edge cache on a browser refresh goes back through the full handler untouched:
// no body-only security headers added, validators kept. Drives the real route, not only withSecurityHeaders.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeWorld } from './helpers.mjs';

test('B4: refresh of a cached board page returns a clean 304 through the full handler', async () => {
  const had = Object.prototype.hasOwnProperty.call(globalThis, 'caches');
  const prev = globalThis.caches;
  const seen = [];
  globalThis.caches = {
    default: {
      match: async (req) => {
        seen.push(req.url);
        return req.headers.get('If-None-Match') ? new Response(null, { status: 304, headers: { ETag: '"b4-etag"' } }) : undefined;
      },
      put: async () => {},
    },
  };
  try {
    const w = await makeWorld();
    const res = await w.fetch(new Request('https://greenjobs.ie/ie/employers/', { headers: { 'If-None-Match': '"b4-etag"' } }));
    assert.ok(seen.length >= 1, 'request reached the edge cache');
    assert.equal(res.status, 304);
    assert.equal(res.headers.get('ETag'), '"b4-etag"');
    assert.equal(res.headers.get('Content-Security-Policy'), null);
    assert.equal(res.headers.get('Referrer-Policy'), null);
    assert.equal(await res.text(), '');
  } finally {
    if (had) globalThis.caches = prev; else delete globalThis.caches;
  }
});
