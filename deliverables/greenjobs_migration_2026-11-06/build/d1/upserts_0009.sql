-- Statements for the migration-0009 tables (jobs + applications history, files, answers, account links).
-- Each block is `-- name: key` then one statement; strategies_import.load_named() reads them. Every statement is
-- idempotent: a re-run of the same SQL file changes nothing.

-- name: source_row_upsert
INSERT INTO strategies_source_rows (site, source_table, source_id, entity, target_id, disposition, row_sha256, row_json, imported_at)
VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9)
ON CONFLICT (site, source_table, source_id) DO UPDATE SET
  entity = excluded.entity, target_id = excluded.target_id, disposition = excluded.disposition,
  row_sha256 = excluded.row_sha256, row_json = excluded.row_json, imported_at = excluded.imported_at
WHERE strategies_source_rows.row_sha256 IS NOT excluded.row_sha256
   OR strategies_source_rows.disposition IS NOT excluded.disposition
   OR strategies_source_rows.target_id IS NOT excluded.target_id;

-- name: job_meta_upsert
INSERT INTO job_strategies_meta (job_id, site, job_ref, source_status, no_applications, no_views, no_searches, last_change_at, edited_by, imported_at)
SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10 WHERE EXISTS (SELECT 1 FROM jobs WHERE id = ?1)
ON CONFLICT (job_id) DO UPDATE SET
  job_ref = excluded.job_ref, source_status = excluded.source_status, no_applications = excluded.no_applications,
  no_views = excluded.no_views, no_searches = excluded.no_searches, last_change_at = excluded.last_change_at,
  edited_by = excluded.edited_by, imported_at = excluded.imported_at
WHERE job_strategies_meta.job_ref IS NOT excluded.job_ref OR job_strategies_meta.source_status IS NOT excluded.source_status
   OR job_strategies_meta.no_applications IS NOT excluded.no_applications OR job_strategies_meta.no_views IS NOT excluded.no_views
   OR job_strategies_meta.no_searches IS NOT excluded.no_searches OR job_strategies_meta.last_change_at IS NOT excluded.last_change_at
   OR job_strategies_meta.edited_by IS NOT excluded.edited_by;

-- name: job_history_insert
INSERT INTO job_history (id, site, job_id, action, actor, at, origin, detail_json, imported_at)
VALUES (?1, ?2, ?3, ?4, ?5, ?6, 'import', ?7, ?8)
ON CONFLICT (id) DO NOTHING;

-- name: application_file_upsert
INSERT INTO application_files (application_id, kind, source_path, file_name, store_key, bytes, sha256, content_type, imported_at)
SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9 WHERE EXISTS (SELECT 1 FROM applications WHERE id = ?1)
ON CONFLICT (application_id, kind, source_path) DO UPDATE SET
  file_name = excluded.file_name, store_key = excluded.store_key, bytes = excluded.bytes, sha256 = excluded.sha256,
  content_type = excluded.content_type, imported_at = excluded.imported_at
WHERE application_files.store_key IS NOT excluded.store_key OR application_files.sha256 IS NOT excluded.sha256
   OR application_files.bytes IS NOT excluded.bytes OR application_files.file_name IS NOT excluded.file_name;

-- name: application_answer_upsert
INSERT INTO application_answers (application_id, question_key, position, question, answer, imported_at)
SELECT ?1, ?2, ?3, ?4, ?5, ?6 WHERE EXISTS (SELECT 1 FROM applications WHERE id = ?1)
ON CONFLICT (application_id, question_key) DO UPDATE SET
  position = excluded.position, question = excluded.question, answer = excluded.answer, imported_at = excluded.imported_at
WHERE application_answers.question IS NOT excluded.question OR application_answers.answer IS NOT excluded.answer
   OR application_answers.position IS NOT excluded.position;

-- name: application_link_candidate
INSERT OR IGNORE INTO application_accounts (application_id, account_id, linked_by, linked_at)
SELECT ?1, s.account_id, 'candidate_id', ?4 FROM account_sources s
 WHERE s.site = ?2 AND s.kind = 'candidate' AND s.source_id = ?3 AND EXISTS (SELECT 1 FROM applications WHERE id = ?1);

-- name: application_link_email
INSERT OR IGNORE INTO application_accounts (application_id, account_id, linked_by, linked_at)
SELECT ?1, a.id, 'email', ?3 FROM accounts a
 WHERE a.email_norm = ?2 AND a.status <> 'deleted' AND EXISTS (SELECT 1 FROM applications WHERE id = ?1);
