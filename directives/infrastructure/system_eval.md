# System Evaluation (10-day self-audit of built systems)

## Goal
Every 10 days, score each registered system on six measurable lenses plus its behavioural targets, compare with the previous run, flag degradation, and hand the operator a report readable in under 2 minutes (audience: CTO/CIO/CDO/chief system designer). The script measures and writes; it never sends mail and never changes a system.

## Inputs
- `config/system_eval.json` — the registry (systems, code globs, directive, tests, ops source, secrets allow-list, behavioural targets).
- `--facts facts.json` — `{system: {fact: value}}` for things the script cannot measure (scheduled-task state, Drive snapshot dates, per-day counts). Missing facts score as "unknown", never as failures. Optional `fixes: [{situation, task, action, result}]` per system adds a STAR block.
- env `GITHUB_TOKEN` (or `GH_TOKEN`) — GitHub REST reads of workflow runs; `GITHUB_REPOSITORY` optional (else from `git remote`). `--no-network` skips it.
- CLI: `run [--systems a,b] [--facts f] [--no-network] [--timeout 600] [--date YYYY-MM-DD] [--email-body]`, `report [--date] [--email-body]`, `compare [--systems]`.
- Cadence evidence (read only, never triggered): GitHub workflow runs already fetched by the ops lens; `.tmp/job_search_v2/run_log.jsonl` (local runs); `data/linkedin_connect/drive/ledger_*.csv` (Drive snapshots, when downloaded); `docs/reference/system_eval/<system>/history/*.json` (past reviews). Facts it accepts per system: `run_dates` (list of ISO datetimes or `{at, ok, unattended, note}`), `last_drive_snapshot`, `alert_dates` (dates a failure alert was raised: GitHub issue comment, lc-fail email).
- Tools used if present (fail soft to n/a): `ruff`, `pytest`, `pip-audit`, `git`.

## Tools / Scripts
- `execution/infrastructure/system_eval.py`

## Outputs
- `docs/reference/system_eval/<system>/latest.json` (baseline: scores, evidence, raw metrics, targets), `previous.json`, `history/<date>.json`.
- `docs/reference/system_eval/<system>/REPORT_<date>.md` and combined `docs/reference/system_eval/REPORT_<date>.md` (≤ 350 words for two systems).
- `--email-body` prints the combined report as plain text (headings unmarked, table separator rows dropped) for the caller to email.
- Each `latest.json` target of kind `cadence` carries `checks.{D1..D5,N5}` = `{label, level 0/1/3/5, status, evidence[]}`; the report shows one bullet per system listing only the failing ids with a ≤ 40-char evidence phrase (note ≤ 160 chars), and every system whose cadence is `unknown` collapses into one line `- cadence: unknown (no run data)`. The ops lens metrics also keep `run_records` (dated GitHub runs, up to `ops.cadence_runs`, cap 100) and `run_records_truncated`; the lens's own formula still uses only the newest `ops.runs`.
- Exit code 0 always unless the script itself crashes. Degradation is a word in the report, not an exit code.

## Steps
1. Build the facts file (`.tmp/system_eval_facts.json`) for systems whose ops are not observable from code: for `linkedin_connect`, read the three slot tasks + the 20:00 report task and the newest Drive `ledger_*.csv` date; omit what you cannot verify.
2. `python3 execution/infrastructure/system_eval.py run --facts .tmp/system_eval_facts.json` (add `--no-network` when `GITHUB_TOKEN` is absent).
3. Read the combined `REPORT_<date>.md`; for every DEGRADED line decide: real regression (open a fix) or measurement drift (adjust the registry and say so in the commit).
4. `python3 execution/infrastructure/system_eval.py report --email-body` → email body to the operator (cadence section below).
5. Commit and push `docs/reference/system_eval/**` (and any registry change) to `main`.

## Report shape (contract — do not add prose)
Title `System evaluation — <date>`; one line per system `<system>: <overall x/5> — no degradation | DEGRADED (names)`; a 6-row table per system (lens, score, prev, delta, one-phrase evidence); `Behavioural targets` bullets (met/unmet/unknown); a STAR block (Situation/Task/Action/Result, ≤ 25 words each) only when a lens moved or a fix was supplied; `Next check: <date+10>`.

## Scoring formulas (each lens 0–5; overall = mean of scored lenses, n/a lenses excluded)
1. **Architecture** — +1 directive exists; +1 directive's last commit is within 30 days of the newest code commit; +2 × (env keys read by the code that appear in the directive's `## Inputs`, `/`-shorthand such as `X_ID/SECRET` expanded) / total keys; +1 no `json.dumps(` or ```` ```ledger ```` inside functions named `*email*|*report*|*digest*` in `deliverable_files`.
2. **Data** — checks = `schema_grep` (constants present) + each `data.commands` entry passes (rc 0). Score = 5 × passed / known checks.
3. **Code health** — start at 5; ruff (`E9,F63,F7,F82,F401,F841,B`; `py_compile` fallback) findings: −1, −2 if ≥ 10; bare `except:` / `except Exception: pass`: −1, −2 if > 5; any function > 120 lines: −1; TODO/FIXME > 10: −1.
4. **Operations** — `github_workflow`: last N runs: success rate ≥ 0.9 → +2 (≥ 0.7 → +1); last success ≤ 36 h → +2 (≤ 72 h → +1); median duration ≤ 60 min → +1. `facts`: Drive snapshot age ≤ 1 d → +2 (≤ 3 d → +1); report-email age ≤ 1 d → +2 (≤ 2 d → +1); last-day sent/quota ≥ 0.9 → +1. Unknown items are dropped from the denominator and listed as gaps; nothing known → n/a.
5. **Algorithm** — `algorithm.command` (ranker/filter/verifier/cap tests or the system's eval): 5 × passed / total parsed from the output; no parse → 5 if rc 0 else 0.
6. **Security** — 5 − 2 per secret finding (AKIA, `sk-`, `gh?_`, AIza, private keys, long hex/base64 assigned to `*KEY*|*SECRET*|*TOKEN*|*PASSWORD*`, minus allow-listed literals with a reason); −1 if `pip-audit` reports any vulnerability (n/a when not installed or `--no-network`). Env keys and connectors are listed as exposure, not scored.

**Degradation** = any lens delta ≤ −1 vs `latest.json` of the previous run, or any behavioural target `unmet` (advisory `cadence` targets excluded). First run has no deltas.

## Cadence target (D1-D5 + N5)
Ported from AIS-OS by Nate Herk (MIT): audit rubric rows N5 and Cadence D1-D5, rubric scoring only (their skill is not installed).
Principle: **config is not a run.** A trigger config earns level 1 at most; every level ≥ 3 needs at least one dated successful run from a readable source, otherwise each check is capped at 1 and cites `config is not a run: 0 dated successful runs (<sources>)`. A check passes at `min_level` (default 3, floor) and the level is clamped 0-5 (ceiling). Every check keeps its evidence: the `path:line "quote"` of the config/doc it matched, or the pattern it did not find, and the source names with record counts.
1. **D1 real trigger** — 1 = `trigger.file` matches `trigger.pattern`; 3 = a dated successful run; 5 = a dated successful unattended run (GitHub `event=schedule`, or a source marked `unattended`).
2. **D2 due executions** — due days = every day (or `due_weekdays`) in the last `window_days` before the eval date, starting at `since` if set (the only grace for a new routine; fewer records never shrink the due set). 1 = any dated attempt; 3 = ≥ 1 due day with an unattended success; 5 = ≥ 2 and no missed due day. Missed days are quoted.
3. **D3 observability** — 1 = failure-reporting path present (`alerts.file`/`pattern`); 3 = window runs have timestamps and known outcomes; 5 = a failed run was followed within `window_hours` (48) by an alert record and later by a success.
4. **D4 control and recovery** — 1 = stop/recovery doc (`controls.doc_file`/`doc_pattern`); 3 = plus duplicate guard (`guard_file`/`guard_pattern`); 5 = plus a run record whose note matches `evidence_regex` (guard seen acting).
5. **D5 maintenance loop** — 1 = review sources configured (cadence `cadence_days`); 3 = ≥ 1 dated review before the eval date; 5 = ≥ 2 and the newest within 2 × `cadence_days`. Today's own history file is excluded, so re-runs converge.
6. **N5 freshness and failure visibility** — 1 = `expected_interval_hours` set; 3 = newest success ≤ interval × `stale_factor` (1.5) and outcomes known; 5 = plus ≥ 1 alert record surfaced.
**Advisory (output contract):** an `unmet` cadence target never flips the headline verdict to DEGRADED and is not in `comparison.unmet`; it is one bullet under Behavioural targets. Making it degrade the verdict needs the operator's word.
Only runs dated inside the window (eval date included) count; an old success outside it does not lift the level-1 cap. D2 needs ≥ 2 due days to reach 5. When the GitHub fetch hits its limit, due days start at the oldest fetched run and D2 says so (`due days cut at oldest fetched run …`). An authenticated fetch that returns zero runs is evidence (`unmet`), not `unknown`.
Target status: `unknown` when no run source could be read (network off, file/dir absent, fact not supplied); else `unmet` if any check is below `min_level`, else `met`. Registered for `job_search_v2` (GitHub runs, `ops.cadence_runs` 40 = 10 days × 2 fires × 2, + local run_log; alerts = failure-issue step) and `linkedin_connect` (Drive ledger snapshots via file or facts; alerts = 20:00 no-snapshot report). Other systems (GreenJobs, Instantly, Accessory Masters crons) are not in this registry and get no cadence target until they are.

## Behavioural targets (from the registry)
- `job_search_v2`: email body is one table (table header present, no "Top 5" in the email builder); daily workflow success ≥ 90 % over the last 10 runs; ≥ 1 WTTJ job per day (fact `wttj_jobs_last_day`).
- Both: `cadence` (D1-D5 + N5, section above), advisory only.
- `linkedin_connect`: report is one table (`| # | First name | Name | Company | Position | LinkedIn ID |`, no ledger block); slots/day = 3 (fact `slots_per_day`); one email/day at 20:00 (fact `report_email_time`).

## Cadence — cloud scheduled task, days 1/11/21 at 09:00 Europe/Paris
Cron `CRON_TZ=Europe/Paris 0 9 1,11,21 * *`, fresh session each fire, Gmail connector attached. Prompt, in order:
1. `python3 execution/infrastructure/system_eval.py run --facts .tmp/system_eval_facts.json` (build the facts file first from the linkedin_connect scheduled tasks and the latest Drive `ledger_*.csv` snapshot date; omit a fact rather than guess it).
2. Email the output of `python3 execution/infrastructure/system_eval.py report --email-body` to debanjan1cr06@gmail.com, subject `System evaluation — <date>`, body verbatim.
3. Commit `docs/reference/system_eval/**` (latest.json, previous.json, history, REPORTs) to `main` with message `chore(system_eval): <date> — <verdict per system>` and push.
The 10-day gap is the registry's `cadence_days`; `Next check` in the report is date + 10. First baseline: 2026-10-26.

## How to add a system
Add one object under `systems` in `config/system_eval.json`: `code` globs, `directive`, `deliverable_files`, `data.schema_grep` + `data.commands`, `algorithm.command`, `ops` (`github_workflow` with `workflow_file`, or `facts`), `security.allow` (literal + reason) and `security.connectors`, `targets` (kinds `grep`, `ops_success_rate_min`, `fact` with `equals`/`min`, `cadence` with `trigger`, `runs` sources of kind `github_runs`/`jsonl`/`file_dates`/`facts`, `alerts`, `controls`, `reviews`, `expected_interval_hours`, `window_days`, optional `since`/`due_weekdays`/`min_level`). Add a cadence target only with a real dated-run source; no code change needed. Pass its facts under the same key in `--facts`.

## Edge cases / learnings
- `pytest tests -k ...` is interrupted by unrelated collection errors (missing optional deps such as `langdetect`); register explicit test files and `--continue-on-collection-errors` instead (2026-10-26).
- Other workers may be editing a system while it is evaluated; scores reflect the working tree at run time, not the last commit.
- `GMAIL_NOTIFY_TO`, `GITHUB_TOKEN`, `LINKEDIN_CONNECT_DIR` were read by code but absent from the directives' Inputs on the first run; the fix is a directive edit, not an allow-list.
- The WTTJ Algolia search key is public and referer-gated; it is the only allow-listed literal. Any new allow-list entry needs a `reason`.
- GitHub run duration uses `updated_at − run_started_at`; queued time is excluded, so median duration measures the job, not platform lag.
- Cadence (2026-11-26): offline in the cloud both systems read `unknown` (no GitHub token, no local run_log, Drive snapshots not downloaded); pass `run_dates`/`last_drive_snapshot`/`alert_dates` facts or drop `--no-network` to score it. `job_search_v2` D4 sits at 0 until its directive documents how to stop/recover the cron (pattern `recover|re-run|rerun|disable the cron|workflow`). The eval never triggers a job, sends a test alert or disables a schedule to earn a level.
- Local test runs: point `--registry` at a copy with `report_dir` under `.tmp/`, or the run overwrites `docs/reference/system_eval/**` baselines. Tests: `tests/test_system_eval_cadence.py`.
- All subprocesses decode UTF-8 with `errors="replace"`; per-check `--timeout` (default 600 s) turns a hang into an n/a with a note.
