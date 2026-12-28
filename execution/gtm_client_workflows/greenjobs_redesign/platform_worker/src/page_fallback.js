// H28 (28 Dec): four job pages on both boards answered {"error":"internal"} 500 for under two minutes. A public page
// that is not in the edge cache is rendered from D1, and one failed D1 read became that 500. Now: the read is tried
// again (retryRead), then the last good copy is served (edge_cache.js), then this 503 page. Every step logs one line.
import { shellCtx, shellPage } from './render/pages.js';
import { esc } from './render/lib.js';
import { SECURITY_HEADERS, err, todayUtc } from './util.js';
import { TimeLimit } from './within.js';

export const RETRY_WAITS_MS = [100, 300];
export const RETRY_BUDGET_MS = 1000; // everything after the first failure, waits and reads together

/** Name and, for D1's own errors (they carry no bound values), the message: what a log line may show of an error. */
export const errorText = (e) => [e && e.name ? e.name : 'Error', e && typeof e.message === 'string' && e.message.startsWith('D1_') ? e.message.slice(0, 200) : ''].filter(Boolean).join(' ');

/**
 * True when the database did not answer or failed itself; false for a fault in our own code. A wrong SQL statement or
 * a wrong value also comes back as a D1 error ("D1_ERROR: no such column ... SQLITE_ERROR", "D1_TYPE_ERROR"): a bug.
 */
export const isReadFailure = (e) => e instanceof TimeLimit
  || (e instanceof Error && e.message.startsWith('D1_ERROR') && !/SQLITE_(ERROR|MISMATCH|RANGE|CONSTRAINT)|no such (table|column|function)|syntax error/i.test(e.message));

/** Run `read` (reads only: it may run three times); after a failure try again, for at most RETRY_BUDGET_MS more. */
export async function retryRead(read, path) {
  let error;
  try {
    return await read();
  } catch (e) {
    error = e;
  }
  const until = Date.now() + RETRY_BUDGET_MS;
  for (const [i, wait] of RETRY_WAITS_MS.entries()) {
    await new Promise((r) => { setTimeout(r, wait); });
    const left = until - Date.now();
    if (left <= 0) break;
    let timer;
    try {
      const res = await Promise.race([read(), new Promise((_, no) => { timer = setTimeout(() => no(error), left); })]);
      console.error('worker: live page read failed, answered on retry', i + 1, errorText(error), path);
      return res;
    } catch (e) {
      error = e;
    } finally {
      clearTimeout(timer);
    }
  }
  throw error;
}

/** The same last resort for the public JSON reads. */
export const unavailableJson = (cors) => err('unavailable', 503, { ...cors, 'Retry-After': '60' });

/** The last resort: 503 with Retry-After, never cached. A page of a board gets the site's own look, a feed plain text. */
export function unavailable(request, url, now) {
  const headers = { ...SECURITY_HEADERS, 'Cache-Control': 'no-store', 'Retry-After': '60' };
  const head = request.method === 'HEAD';
  // A feed or sitemap under /ie/ or /uk/ (a path that ends in .xml, .json, .txt) is read by machines: plain text, no page.
  const site = /\.[a-z]{2,4}$/.test(url.pathname) ? undefined : (/^\/(ie|uk)\//.exec(url.pathname) || [])[1];
  if (!site) {
    return new Response(head ? null : 'Service temporarily unavailable. Please try again in a minute.', { status: 503, headers: { ...headers, 'Content-Type': 'text/plain; charset=utf-8' } });
  }
  const h = 'This page is not available right now';
  const text = 'We could not load this page. Please try again in a minute.';
  const content = `<div class="wrap pagehead"><h1>${h}</h1><p class="lede" role="alert">${text}</p>`
    + `<p><a class="btn btn--lime" href="${esc(url.pathname + url.search)}">Try again<span class="arw" aria-hidden="true">→</span></a></p></div>`;
  const ctx = shellCtx(site, { page: 'jobs', title: `${h} | GreenJobs`, desc: text, today: todayUtc(now), indexable: false, reqHost: url.hostname });
  // The number of live roles is not known here: the footer must not say "0 live roles".
  const html = shellPage(ctx, content, []).replace(/ <span data-live="n_jobs"[^>]*>0<\/span> live roles on [^<]*(?=<)/, '');
  return new Response(head ? null : html, { status: 503, headers: { ...headers, 'Content-Type': 'text/html; charset=utf-8' } });
}
