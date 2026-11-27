# Strategies export bot (execution/gtm_client_workflows/greenjobs_redesign/strategies_export_bot.py)
# Behaviour catalogue in plain language. Every scenario carries an id (Sxx) and maps to a pytest test:
#   - "# covered by: <file>::<test>" names an existing test that already proves it, or
#   - the id appears as "BDD Sxx:" in a docstring in test_strategies_export_bdd.py (new tests for the gaps).
# test_strategies_export_bdd.py::test_every_scenario_has_a_mapped_test fails the build if a scenario is unmapped.
# Exit codes: 0 ok, 2 refused, 3 data contract, 4 incomplete, 5 transport, 6 needs a new login code.
# Everything runs against a local mock Strategies admin and a mock R2 on 127.0.0.1; nothing live is contacted.

Feature: Export the Strategies admin reports to the Controller's R2, once, intact and reconciled

  Background:
    Given a verified export config pointing at the mock Strategies admin
    And the DPA-signed marker is present
    And admin credentials are set in the environment

  # --- login ---

  # covered by: test_strategies_export_bot.py::test_login_code_from_env_and_from_code_file
  Scenario: S01 Login waits for the emailed code from the env or a code file
    Given the admin asks for an emailed login code
    When no code source is given
    Then the run is refused with exit 2 and names the code env var
    When the code is in the env or in a code file
    Then the export completes with exit 0 and the code file is deleted after one read

  # covered by: test_strategies_export_bot.py::test_relogin_needing_a_new_code_checkpoints_alerts_and_resumes
  Scenario: S02 A session that needs a new code mid-run stops with a checkpoint
    Given the session expires mid-run and a new code is needed
    When no new code arrives in time
    Then the run exits 6 with an alert and a checkpoint
    And the same command resumes the same pull

  # --- refusals before any download ---

  # covered by: test_strategies_export_bot.py::test_unverified_config_refuses_live_download
  Scenario: S03 An unverified config is refused
    Given the config says verified=false
    When a live export runs
    Then it exits 2 before any request to the admin

  # covered by: test_dpa_guards.py::test_live_run_without_signed_marker_exits_before_any_network_call
  Scenario: S04 No signed DPA marker means no download
    Given the DPA-signed marker is absent or carries personal data
    When a live export runs
    Then it exits 2 before any network call and nothing lands in R2

  # covered by: test_strategies_export_bot.py::test_profiles_time_guard
  Scenario: S05 Member profiles are deferred during working hours
    Given it is 12:00 UTC
    When only profiles are requested
    Then the run is refused with exit 2
    When profiles are requested with other reports
    Then the other reports download, profiles are deferred, and the run exits 4
    And in the evening the same command completes with exit 0

  # --- idempotency ---

  # covered by: test_strategies_export_bot.py::test_full_run_manifest_reconcile_then_noop, test_strategies_export_bot.py::test_r2_only_upload_signed_and_idempotent
  Scenario: S06 A re-run with nothing new is a no-op
    Given a complete export already in R2
    When the same command runs again
    Then nothing is downloaded and no file is rewritten

  # --- header contract ---

  Scenario: S07 A blank-named column in the export is ignored
    Given the admin export carries one extra column with no header name
    When the export runs
    Then it exits 0 and the report reconciles as MATCH

  Scenario: S08 An unknown column fails the data contract without echoing it
    Given the admin export carries an extra column named like a spreadsheet formula
    When the export runs
    Then it exits 3, says "unexpected column", and never prints the column name

  # covered by: test_strategies_export_bot.py::test_header_mismatch_fails_loud
  Scenario: S09 A missing column fails the data contract
    Given the admin export drops an expected column
    When the export runs
    Then it exits 3, names the missing expected column, and keeps no CSV

  # --- transport ---

  Scenario: S10 The admin host refuses connections
    Given the admin host is down
    When the export runs
    Then it exits 5 after the retries

  Scenario: S11 Every admin request times out
    Given every admin request times out
    When the export runs
    Then it exits 5 after exactly 3 tries

  Scenario: S12 The admin answers 5xx on every try
    Given the admin answers 503 with a Retry-After header
    When the export runs
    Then it waits as told, tries 3 times, and exits 5

  Scenario: S13 R2 answers 5xx
    Given R2 answers 503 on every request
    When the export runs
    Then it exits 5 before contacting the admin

  # --- hostile and malformed CSV ---

  Scenario: S14 An empty CSV fails the data contract
    Given the admin returns a download with no header row
    When the export runs
    Then it exits 3 and records nothing in the manifest
    And a header-only CSV counts 0 rows

  Scenario: S15 Formula cells and embedded newlines are archived unchanged and counted once
    Given job cells starting with =, +, -, @ and cells with embedded CR LF and quotes
    When the export runs
    Then it exits 0, the R2 object holds the cells byte for byte, each record counts once
    And no cell value is printed

  Scenario: S16 A BOM and cp1252 bytes are decoded, not fatal
    Given a CSV with a UTF-8 BOM, and a CSV holding cp1252 bytes that are not valid UTF-8
    When the header is checked
    Then both pass and every data row is counted

  # --- reconciliation ---

  # covered by: test_strategies_export_bot.py::test_overlapping_windows_do_not_duplicate_rows
  Scenario: S17 Overlapping windows are not double counted
    Given a 6-month pass and a 12-month pass over the same dates
    When the report reconciles
    Then rows are counted by distinct id and match the admin total

  Scenario: S18 Reconcile grades MATCH, WARN and MISMATCH by tolerance
    Given a count and an expected total
    When they differ by at most 0.5%, by up to 2%, or by more than 2%
    Then the grade is MATCH, WARN or MISMATCH respectively

  # covered by: test_strategies_export_bot.py::test_no_admin_total_is_unmeasured_and_fails_unless_accepted
  Scenario: S19 A report with no admin total is UNMEASURED and fails unless accepted
    Given no admin total and no cross-check
    When the report reconciles
    Then it is UNMEASURED and the run exits 4
    And with --accept-no-total it is UNMEASURED_ACCEPTED and recorded

  # covered by: test_strategies_export_bot.py::test_nojobs_is_a_floor_per_recruiter, test_strategies_export_bot.py::test_cross_checks_from_the_reports_own_counts
  Scenario: S20 Recruiters.NoJobs is a floor per recruiter
    Given recruiters stating a number of jobs
    When a recruiter has fewer job rows than stated
    Then the cross-check is MISMATCH, otherwise MATCH

  # covered by: test_strategies_export_bot.py::test_reconcile_flags_rows_outside_the_windows
  Scenario: S21 Rows outside the planned windows are flagged
    Given the admin total counts records older than the export range
    When the report reconciles
    Then it is MISMATCH and the run exits 4

  # --- R2 integrity ---

  Scenario: S22 An R2 object whose hash no longer matches is downloaded again once
    Given a complete export in R2
    And one object's stored sha256 no longer matches the manifest
    When the same command runs again
    Then exactly that window is downloaded again, the hash is restored, and rows are not double counted

  # --- member data never in the repo ---

  # covered by: test_dpa_guards.py::test_live_r2_run_leaves_no_local_copy, test_strategies_export_bot.py::test_refuses_out_inside_a_checkout_or_tmp, test_repo_member_data.py::test_no_member_email_in_tracked_data_files
  Scenario: S23 No member data is written in the repo
    Given a live export to R2
    When it finishes
    Then no local copy remains, --out inside a checkout or .tmp is refused, and tracked files hold no member email

  # covered by: test_strategies_export_bot.py::test_no_secret_or_cell_value_anywhere
  Scenario: S24 No secret or cell value reaches stdout, stderr or the archive's text files
    Given credentials, an emailed code and member cells
    When a full export runs
    Then none of them appears in any output

  # covered by: test_strategies_export_bot.py::test_full_run_manifest_reconcile_then_noop (fails if the end date is sent inclusive)
  Scenario: S25 A row dated on a window's last day is downloaded
    Given the server treats dtEndDate as exclusive, like the live Strategies admin
    When a window ending 31 March is requested
    Then the bot sends 1 April as dtEndDate and the 31 March row is in the file
