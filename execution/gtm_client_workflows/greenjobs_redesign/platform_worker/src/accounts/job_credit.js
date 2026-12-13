// Job credits: spent only when a job goes live (DECISION 1, 2026-12-11). Used inside one D1 batch: the spend statements
// run before the job write, and the job write is gated on the ledger row that the spend creates, so no state changes
// unless the credit was taken. Ledger rows are UNIQUE (employer, kind, ref): a replay or a retry never double-charges.

import { nowIso } from '../util.js';

/**
 * The two statements that spend one job credit for `jobId`, to be put in a batch BEFORE the job write:
 *   1. the ledger row (a no-op on replay, or when `guard` or the balance fails);
 *   2. the decrement, which runs only when step 1 just inserted its row.
 * `guard` is a SQL condition on the job: ?3 is the job id, ?5 is guardBinds[0]. A stale or refused publish spends
 * nothing. An employer with no balance row, or a NULL job_credits, is not metered and spends nothing.
 */
export function jobCreditSpend(db, { employerId, jobId, actor, now, guard, guardBinds = [] }) {
  const ts = nowIso(now);
  return [
    db.prepare(`INSERT INTO employer_entitlement_ledger (employer_id, kind, ref, delta, actor, created_at)
      SELECT ?1, 'job_credit', ?3, -1, ?4, ?2 WHERE ${guard}
        AND EXISTS (SELECT 1 FROM employer_entitlements WHERE employer_id = ?1 AND job_credits > 0)
      ON CONFLICT (employer_id, kind, ref) DO NOTHING`).bind(employerId, ts, jobId, actor, ...guardBinds),
    db.prepare(`UPDATE employer_entitlements SET job_credits = job_credits - 1, updated_at = ?2
      WHERE employer_id = ?1 AND job_credits > 0 AND (SELECT changes()) = 1`).bind(employerId, ts),
  ];
}

/**
 * SQL condition for the job write, true when the job may be written: the employer is not metered (no balance row, or
 * NULL job_credits), or the job's own ledger row exists (the spend above took it). Use after jobCreditSpend in the batch.
 */
export function jobCreditGate(employerSql, jobSql) {
  return `(NOT EXISTS (SELECT 1 FROM employer_entitlements g WHERE g.employer_id = ${employerSql} AND g.job_credits IS NOT NULL)
    OR EXISTS (SELECT 1 FROM employer_entitlement_ledger l WHERE l.employer_id = ${employerSql} AND l.kind = 'job_credit' AND l.ref = ${jobSql}))`;
}
