// The job reference: the employer's own code for a job (client, 3 Dec 2026). One store for every job, imported or
// posted here: job_strategies_meta.job_ref (migration 0009), which the application mail and the employer's
// applications page already read. Optional, plain text, at most 60 characters (imported ones may be up to 80 and are
// kept as they are until someone edits them).

import { cleanText } from './validate.js';

export const MAX_REFERENCE = 60;

/** {ok, value}: value is the cleaned text, or null for blank. */
export const parseReference = (raw) => cleanText(raw, { max: MAX_REFERENCE, required: false });

const UPSERT = `INSERT INTO job_strategies_meta (job_id, site, job_ref, imported_at) SELECT ?1, ?2, ?3, ?4 %WHERE%
ON CONFLICT (job_id) DO UPDATE SET job_ref = excluded.job_ref`;

/** Store the reference of a job created in the same batch. */
export const referenceStmt = (db, { id, site, value, ts }) => db.prepare(UPSERT.replace('%WHERE%', 'WHERE EXISTS (SELECT 1 FROM jobs WHERE id = ?1)')).bind(id, site, value, ts);

/** Same for an edit: written only when the job UPDATE before it in the batch landed (its new version + time). */
export const referenceEditStmt = (db, { id, site, value, ts, version }) =>
  db.prepare(UPSERT.replace('%WHERE%', 'WHERE (SELECT version FROM jobs WHERE id = ?1) = ?5 AND (SELECT updated_at FROM jobs WHERE id = ?1) = ?4')).bind(id, site, value, ts, version);
