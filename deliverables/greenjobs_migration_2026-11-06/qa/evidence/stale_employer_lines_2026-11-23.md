# Stale "employer posting / logins OFF" lines corrected, 2026-11-23

Ruling: operator 2026-11-21 (commit fa37ec2a), employer logins and self-posting ON at the switch. Checklist P11 PASS
(`wrangler.toml` staging :155, staging-uk :237, production :355: `EMPLOYER_POSTING_ENABLED = "1"`). The notices
(gate-passed, unchanged) already say so: `keith_pack_2026-11-20/NOTICE_CHM.txt:5,7`, `NOTICE_MATTINSON.txt:5,7`.

| Line | Was | Now |
|---|---|---|
| handover/RUNBOOK.md:199 | employer logins phase 2 and off (`="0"`) | ON at the switch (`="1"`), ruling cited |
| qa/USER_IMPACT_DIFF_2026-11-21.md:64 (A1) | built but off; staff post for them; CHANGED-ON-PURPOSE | ON; they keep posting; KEPT (was CHANGED-ON-PURPOSE before the ruling) |
| keith_pack_2026-11-20/SOURCES.md:64 (row 67) | staff post for them from 3 Dec | they keep posting their own jobs (superseded wording named) |
| keith_pack_2026-11-20/SOURCES.md:72 (rows 1, 5) | staff post their jobs | they keep posting their own jobs |
| keith_pack_2026-11-20/SOURCES.md:73 (row 6, same claim, not in the brief) | they stop posting themselves | sign in and post, edit, close |
| handover/TEST_REGISTER.md:962 and :23 (summary row, same text) | P11 "phase 2, flag off" | "ON at the switch" with the ruling |
| ops/test_register.py:52 (generator of that heading, else a regeneration reverts it) | same | same |

Follow-up (same day, commit 9496fbbd): `ops/test_register.py:46,54` P4 job alerts and P15 newsletter headings no longer say
"flag off" (production has `ALERTS_ENABLED = "1"` and `NEWSLETTER_ENABLED = "1"`), and `handover/TEST_REGISTER.md` was
regenerated with `python3 execution/gtm_client_workflows/greenjobs_redesign/ops/test_register.py --run --out ...`: 942 tests in
72 files, suite PASS (exit 0, ALL GREEN); its rows 17 (P4), 25 (P15) and the P11 heading come from the generator.

Check: `grep -n 'EMPLOYER_POSTING_ENABLED="0"\|phase 2, flag off\|staff post for them\|staff post their jobs' <files>` returns
nothing in the five corrected places.

## Diff

```diff
diff --git a/deliverables/greenjobs_migration_2026-11-06/handover/RUNBOOK.md b/deliverables/greenjobs_migration_2026-11-06/handover/RUNBOOK.md
index d315f56..203de8e 100644
--- a/deliverables/greenjobs_migration_2026-11-06/handover/RUNBOOK.md
+++ b/deliverables/greenjobs_migration_2026-11-06/handover/RUNBOOK.md
@@ -199 +199,2 @@ Two places must agree, or the user is locked out (fail closed):
-Employer logins (CHM Recruit, Mattinson) are phase 2 and off (`EMPLOYER_POSTING_ENABLED="0"`). The grant statement is
+Employer logins and self-posting (CHM Recruit, Mattinson and every other employer account) are ON at the switch
+(`EMPLOYER_POSTING_ENABLED="1"` in staging and production; operator ruling 2026-11-21, commit fa37ec2a; checklist P11 PASS). The grant statement is
diff --git a/deliverables/greenjobs_migration_2026-11-06/handover/TEST_REGISTER.md b/deliverables/greenjobs_migration_2026-11-06/handover/TEST_REGISTER.md
index 3c46172..ddc301c 100644
--- a/deliverables/greenjobs_migration_2026-11-06/handover/TEST_REGISTER.md
+++ b/deliverables/greenjobs_migration_2026-11-06/handover/TEST_REGISTER.md
@@ -962 +962 @@ Primary promise = first in a file's promise list; a file that proves several pro
-## P11: Employer logins (phase 2, flag off)
+## P11: Employer logins and self-posting (ON at the switch: operator ruling 2026-11-21, commit fa37ec2a; checklist P11 PASS)
diff --git a/deliverables/greenjobs_migration_2026-11-06/keith_pack_2026-11-20/SOURCES.md b/deliverables/greenjobs_migration_2026-11-06/keith_pack_2026-11-20/SOURCES.md
index 7638a48..1442387 100644
--- a/deliverables/greenjobs_migration_2026-11-06/keith_pack_2026-11-20/SOURCES.md
+++ b/deliverables/greenjobs_migration_2026-11-06/keith_pack_2026-11-20/SOURCES.md
@@ -64 +64 @@ Path keys:
-| 67 | CHM and Mattinson: staff post for them from 3 Dec | DECISION:21; REVIEW:21; RECORD:55 (P11) |
+| 67 | CHM and Mattinson: keep posting their own jobs from 3 Dec (superseded "staff post for them") | operator ruling 2026-11-21, commit fa37ec2a; checklist P11 PASS; RECORD:55 (P11); wrangler.toml EMPLOYER_POSTING_ENABLED="1" |
@@ -72,2 +72,2 @@ Path keys:
-| 1, 5 | From Thursday 3 December, GreenJobs staff post their jobs | DECISION:21; REVIEW:21, :49; RECORD:55 (P11) |
-| 6 | They stop posting themselves | REVIEW:21 ("Those two lose self-posting on 3 Dec") |
+| 1, 5 | From Thursday 3 December they keep posting their own jobs on the new site (superseded "staff post their jobs"; now NOTICE_CHM.txt / NOTICE_MATTINSON.txt:5) | operator ruling 2026-11-21, commit fa37ec2a; checklist P11 PASS; RECORD:55 (P11) |
+| 6 | Sign in on the new site and post, edit, close (superseded "they stop posting themselves", REVIEW:21) | operator ruling 2026-11-21, commit fa37ec2a; checklist P11 PASS; NOTICE_CHM.txt / NOTICE_MATTINSON.txt:7 |
diff --git a/deliverables/greenjobs_migration_2026-11-06/qa/USER_IMPACT_DIFF_2026-11-21.md b/deliverables/greenjobs_migration_2026-11-06/qa/USER_IMPACT_DIFF_2026-11-21.md
index 2f06225..f7e7d4d 100644
--- a/deliverables/greenjobs_migration_2026-11-06/qa/USER_IMPACT_DIFF_2026-11-21.md
+++ b/deliverables/greenjobs_migration_2026-11-06/qa/USER_IMPACT_DIFF_2026-11-21.md
@@ -64 +64 @@ Live today: **UK 83 jobs, IE 144 jobs** ("83 Jobs found", `www.greenjobs.co.uk/l
-| A1 | Self-posting, editing and recruiter login | `clientLogin.asp` (200). CHM and Mattinson post themselves on contracts to Jan 2027 (REVIEW_2026-11-16:21). | Employer posting built but **off** (`wrangler.toml` `EMPLOYER_POSTING_ENABLED="0"`). Staff post and edit for them; notice drafted (`keith_pack_2026-11-20/NOTICE_MATTINSON.txt:5-8`, `NOTICE_CHM.txt`). | **CHANGED-ON-PURPOSE**: Plan:31; DECISION:21; RECORD P11 (notice by 25 Nov). |
+| A1 | Self-posting, editing and recruiter login | `clientLogin.asp` (200). CHM and Mattinson post themselves on contracts to Jan 2027 (REVIEW_2026-11-16:21). | Employer posting and login **ON at the switch** (`wrangler.toml` `EMPLOYER_POSTING_ENABLED="1"`, staging and production; operator ruling 2026-11-21, commit fa37ec2a; checklist P11 PASS). They keep posting, editing and closing their own jobs; notice (`keith_pack_2026-11-20/NOTICE_MATTINSON.txt:5-7`, `NOTICE_CHM.txt:5-7`) says so. | **KEPT** (was CHANGED-ON-PURPOSE before the 2026-11-21 ruling): RECORD P11; ruling fa37ec2a. |
diff --git a/execution/gtm_client_workflows/greenjobs_redesign/ops/test_register.py b/execution/gtm_client_workflows/greenjobs_redesign/ops/test_register.py
index f956a43..ca7b7e5 100644
--- a/execution/gtm_client_workflows/greenjobs_redesign/ops/test_register.py
+++ b/execution/gtm_client_workflows/greenjobs_redesign/ops/test_register.py
@@ -52 +52 @@ PROMISE_TITLES = OrderedDict(
-        ("P11", "Employer logins (phase 2, flag off)"),
+        ("P11", "Employer logins and self-posting (ON at the switch: operator ruling 2026-11-21, commit fa37ec2a; checklist P11 PASS)"),
```
