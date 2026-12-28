// Time limits for calls that Cloudflare can leave unanswered.
//
// Found 28 Dec 2026 on staging, and in the live request statistics since at least 23 Dec: now and then one call to a
// Cloudflare service (rate counter, database, cache) never answers and never fails. The visitor then waits until the
// browser gives up, although every service reports normal times. So every call that a page depends on gets a limit
// here, and a read that hit its limit is asked once more. A write is never cut off or repeated: whether it was
// stored would be unknown.

export const READ_MS = 3000; // normal reads answer in milliseconds (P99 32 ms on 28 Dec)
export const READ_AGAIN_MS = 12000; // the second and last try leaves room for a query that is really slow

export class TimeLimit extends Error {
  constructor(label, ms) {
    super(`${label} did not answer in ${ms} ms`);
    this.name = 'TimeLimit';
  }
}

/** The promise's own result, or a TimeLimit error after `ms`. The late answer, if any, is ignored. */
export function within(promise, ms, label) {
  let timer;
  const limit = new Promise((_, no) => { timer = setTimeout(() => no(new TimeLimit(label, ms)), ms); });
  return Promise.race([promise, limit]).finally(() => clearTimeout(timer));
}

/** `fn` with a limit; asked once more only when it did not answer. Any real error passes through untouched. */
export async function askTwice(fn, label, firstMs = READ_MS, secondMs = READ_AGAIN_MS) {
  try {
    return await within(fn(), firstMs, label);
  } catch (e) {
    if (!(e instanceof TimeLimit)) throw e;
    console.error('worker: no answer, asked again', e.message);
    return within(fn(), secondMs, label);
  }
}

// A statement that can only read. "WITH ..." can end in a write, so it counts as a read only without a write word.
const isRead = (sql) => /^\s*SELECT\b/i.test(sql) || (/^\s*WITH\b/i.test(sql) && !/\b(INSERT|UPDATE|DELETE|REPLACE)\b/i.test(sql));

function guardStatement(st, opts) {
  const { bind, first, all } = st;
  // The native statement itself is kept (batch() needs it); only its own read methods are replaced.
  st.bind = (...params) => guardStatement(bind.apply(st, params), opts);
  st.first = (...args) => askTwice(() => first.apply(st, args), 'database read', opts.firstMs, opts.secondMs);
  st.all = (...args) => askTwice(() => all.apply(st, args), 'database read', opts.firstMs, opts.secondMs);
  return st;
}

/**
 * The same env, with a database whose SELECTs have a time limit. Writes and batches go through unchanged.
 * prepareRaw is for a caller with its own, shorter limit and its own fallback (edge_cache.js): asked once only.
 * A read that is slow rather than lost (over 3 s; P99 on 28 Dec: 32 ms) runs twice for a moment.
 */
export function guardReads(env, opts = {}) {
  const db = env && env.DB;
  if (!db || typeof db.prepare !== 'function') return env;
  return {
    ...env,
    DB: {
      prepare: (sql) => (isRead(sql) ? guardStatement(db.prepare(sql), opts) : db.prepare(sql)),
      prepareRaw: (sql) => db.prepare(sql),
      batch: (statements) => db.batch(statements),
    },
  };
}
