// Release E (23 Dec 2026): Cloudflare Web Analytics' injected beacon script was blocked by the CSP on every page load.
// Script elements may load from exactly https://static.cloudflareinsights.com (script-src-elem); nothing else is widened.
import test from 'node:test';
import assert from 'node:assert/strict';
import { workerModule } from './helpers.mjs';

const { htmlCsp, GA4_CSP } = await workerModule('security_headers.js');

test('Release E: CSP lets script elements load the Cloudflare beacon from its exact origin, and nothing else changes', async () => {
  const CF = 'https://static.cloudflareinsights.com';
  const csp = await htmlCsp('<script>a()</script>');
  const d = Object.fromEntries(csp.split('; ').map((x) => [x.split(' ')[0], x.split(' ').slice(1)]));
  assert.deepEqual(d['script-src-elem'], ["'self'", ...GA4_CSP['script-src'], CF]);
  assert.deepEqual(d['script-src'], ["'self'", ...GA4_CSP['script-src']], 'script-src itself is not widened');
  assert.equal(csp.split(CF).length - 1, 1, 'the origin is in exactly one directive');
  assert.doesNotMatch(csp, /\*|cloudflareinsights\.com\/|'unsafe-(inline|eval)'[^;]*; style-src/, 'no wildcard, no path');
  assert.doesNotMatch(d['script-src-elem'].join(' '), /unsafe|\*|data:|https:(\s|$)/);
  assert.deepEqual(d['connect-src'], ["'self'", ...GA4_CSP['connect-src']], 'the beacon reports same-origin: connect-src untouched');
  // an inline template script's hash is in both, so an allowed inline <script> still runs under script-src-elem
  const body = /<script>([\s\S]*?)<\/script>/.exec((await workerModule('site_assets.gen.js')).TEMPLATES._shell)[1];
  const withInline = await htmlCsp(`<script>${body}</script>`);
  const hash = /script-src [^;]*('sha256-[^']+')/.exec(withInline)[1];
  assert.ok(/script-src-elem [^;]*/.exec(withInline)[0].includes(hash));
});
