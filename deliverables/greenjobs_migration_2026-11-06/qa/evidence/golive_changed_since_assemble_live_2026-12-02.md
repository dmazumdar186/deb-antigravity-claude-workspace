# Flow 18: `assemble_import_inputs.py --changed-since` over the real R2 pulls, 2 Dec 2026 ~18:03 UTC

Verdict: **PASS** (first run of `--changed-since` on real pulls; plan and execute both exit 0), with one data finding.

Inputs (R2, read-only): `--prefix strategies_export/delta_2026-12-02` (Wednesday's delta pull) against
`--changed-since strategies_export` (the 27 Nov archive). No D1 write, no importer run. Spend 0.00.

1. Plan mode (manifests only): `python3 $GJ/ops/assemble_import_inputs.py --prefix strategies_export/delta_2026-12-02
   --changed-since strategies_export --sites ie --suffix _cu` and the same for `--sites uk --reports
   recruiters,candidates,jobs,applications,alerts` -> exit 0 both.
2. Execute, inside the DPA guard (marker `.tmp/greenjobs_dpa_signed.json` present):
   `python3 $GJ/dpa_guard.py run -- bash f18_exec.sh` (the two commands above with `--execute --out-dir $GJ_RUN_DIR`,
   UK suffix `_cu2`) -> exit 0. Member data existed only in the run folder; `.tmp/gj_deletion_log.jsonl` run
   `20261202T180353Z-f53949f2`: 20 files, 179,566 bytes, `deleted: true`.

Result (rows in -> kept): every report with a stable id kept its new/changed rows; UK registration 35 -> 32 (3 rows
identical to their latest archive copy dropped: the filter works on real data); reports without an id
(applications, alerts) pass through whole, as designed; `_full.csv` copies written for the reconcile.

## Finding

The delta pull `strategies_export/delta_2026-12-02` has **no `uk/profiles` file**: the default six-report assembly
exits 3 (`DATA: no current file for uk/profiles`). Consistent with the 9c profiles window refusal seen 2 Dec 17:05.
Effect tomorrow: none on the runbook's own chain (row 5 pulls profiles first into its own cut-off prefix; 9c pulls
profiles again), but any re-assembly that includes this delta for all reports must pass `--reports` without
`profiles` for UK, or the cut-off/9c pull must supply UK profiles.

## Output (verbatim, counts only)

```
plan ie_alerts_cu.csv: 1 file(s), 18 rows in the manifest
plan ie_profiles_cu.csv: 1 file(s), 5 rows in the manifest (changed rows only; full copy alongside)
plan ie_applications_cu.csv: 1 file(s), 17 rows in the manifest
plan ie_registration_cu.csv: 1 file(s), 9 rows in the manifest (changed rows only; full copy alongside)
plan ie_jobs_cu.csv: 1 file(s), 7 rows in the manifest (changed rows only; full copy alongside)
plan ie_recruiters_cu.csv: 1 file(s), 0 rows in the manifest (changed rows only; full copy alongside)
dry run: manifests read only; add --execute inside the run folder to download
plan ie EXIT=0
plan uk_alerts_cu.csv: 1 file(s), 89 rows in the manifest
plan uk_applications_cu.csv: 1 file(s), 28 rows in the manifest
plan uk_registration_cu.csv: 1 file(s), 35 rows in the manifest (changed rows only; full copy alongside)
plan uk_jobs_cu.csv: 1 file(s), 9 rows in the manifest (changed rows only; full copy alongside)
plan uk_recruiters_cu.csv: 1 file(s), 0 rows in the manifest (changed rows only; full copy alongside)
dry run: manifests read only; add --execute inside the run folder to download
plan uk EXIT=0
# execute (inside dpa_guard)
[dpa] run folder ready (GJ_RUN_DIR); it is deleted when the command ends
wrote ie_alerts_cu.csv: 18 rows in, 18 kept
wrote ie_profiles_cu.csv: 5 rows in, 5 kept (+ ie_profiles_cu_full.csv)
wrote ie_applications_cu.csv: 17 rows in, 17 kept
wrote ie_registration_cu.csv: 9 rows in, 9 kept (+ ie_registration_cu_full.csv)
wrote ie_jobs_cu.csv: 7 rows in, 7 kept (+ ie_jobs_cu_full.csv)
wrote ie_recruiters_cu.csv: 0 rows in, 0 kept (+ ie_recruiters_cu_full.csv)
ie exit=0
wrote uk_alerts_cu2.csv: 89 rows in, 89 kept
wrote uk_applications_cu2.csv: 28 rows in, 28 kept
wrote uk_registration_cu2.csv: 35 rows in, 32 kept (+ uk_registration_cu2_full.csv)
wrote uk_jobs_cu2.csv: 9 rows in, 9 kept (+ uk_jobs_cu2_full.csv)
wrote uk_recruiters_cu2.csv: 0 rows in, 0 kept (+ uk_recruiters_cu2_full.csv)
uk exit=0
inputs_cu.json ie_alerts_cu.csv {'rows_in': 18}
inputs_cu.json ie_profiles_cu.csv {'rows_in': 5}
inputs_cu.json ie_applications_cu.csv {'rows_in': 17}
inputs_cu.json ie_registration_cu.csv {'rows_in': 9}
inputs_cu.json ie_jobs_cu.csv {'rows_in': 7}
inputs_cu.json ie_recruiters_cu.csv {'rows_in': 0}
inputs_cu2.json uk_alerts_cu2.csv {'rows_in': 89}
inputs_cu2.json uk_applications_cu2.csv {'rows_in': 28}
inputs_cu2.json uk_registration_cu2.csv {'rows_in': 35}
inputs_cu2.json uk_jobs_cu2.csv {'rows_in': 9}
inputs_cu2.json uk_recruiters_cu2.csv {'rows_in': 0}
files in run dir: 21
[dpa] run folder deleted; command exit 0
dpa_guard EXIT=0
```
