// The ONE definition of a live job (eye review 2026-11-20 B1): status 'live' AND the closing date has not
// passed, compared on the full UTC instant since B5.3 (a date-only closing keeps its whole day). Every public reader uses it:
// the board list, filters, sector pages, the jobs sitemap, /api/jobs (both views), /api/stats, the job page,
// /api/apply and the alert digests. build_site.is_live() and lib.js isLive() are the same rule for the static
// boards; tests/greenjobs_redesign/platform/live_consistency.test.mjs proves each reader agrees with it.

/** SQL predicate for table alias `a` (or none) with the instant bound at parameter `p`.
 * B5.3 (S3, 3 Dec 2026): bind the full UTC instant (util.nowIso, YYYY-MM-DDTHH:MM:SSZ). A timestamped closing_at
 * is compared in full (a job closing 02:00 leaves the board at 02:00, not at midnight; the importer's rule is the
 * same: live iff closing_at > import instant). A date-only closing_at (YYYY-MM-DD) keeps the whole closing day.
 * A date-only bind (YYYY-MM-DD, legacy callers) compares calendar days as before. */
export function liveWhere(a, p) {
  const c = a ? `${a}.` : '';
  return `${c}status = 'live' AND ${closingOpenWhere(a, p)}`;
}

/** The closing-date half of liveWhere: NULL, or not yet passed at instant `p`. Also used by the feed reopen rule
 * (sql_0003.js FEED_REOPEN_AUTO_CLOSED), so a reopened job is live by exactly the same test as a listed one. */
export function closingOpenWhere(a, p) {
  const c = a ? `${a}.` : '';
  return `(${c}closing_at IS NULL OR CASE WHEN length(${c}closing_at) <= 10 OR length(${p}) <= 10 THEN substr(${c}closing_at, 1, 10) >= substr(${p}, 1, 10) ELSE ${c}closing_at > ${p} END)`;
}

/** The same rule in JS, for a D1 row ({status, closing_at}) or a board job ({status, closing}); `at` is the
 * full instant (nowIso) or, for date-only callers, YYYY-MM-DD. */
export function isLive(row, at) {
  if (!row || row.status !== 'live') return false;
  const c = String(row.closing_at ?? row.closing ?? '');
  if (!c) return true;
  const t = String(at);
  if (c.length <= 10 || t.length <= 10) return c.slice(0, 10) >= t.slice(0, 10);
  return c > t;
}
