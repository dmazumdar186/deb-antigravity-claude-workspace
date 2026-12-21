# GreenJobs: release audit, root cause analysis and retrospective (21 Dec 2026)

Inputs: the two ChatGPT audits (20 Dec), the repo, GitHub Actions history since 10 Dec, and a live browser probe run on 21 Dec, about 09:50–09:55 CET.
Evidence files:
- Live probe: `/tmp/claude-0/s/910916146874/scratchpad/live48/result.json`.
- Repo fact check: `/tmp/claude-0/s/910916146874/scratchpad/audit_verify.md`.
- Run lists: `/tmp/claude-0/s/910916146874/scratchpad/greenjobs_*.yml.txt`.

Scratch files are temporary. The numbers below are copied from them.

## 1. Audit: each ChatGPT claim checked

| # | ChatGPT claim | Verdict | Evidence |
|---|---|---|---|
| 1 | Broken CSS on first visit or refresh. Audit 1: 4 of 16 hosts. Audit 2: 5 of 48 states. | **Not reproduced** | 144 live observations: 16 hosts × 3 states × 3 fresh browsers. Font, styles, logo and B Corp logo were right in **144 of 144**. Header height was 73px in all 144. Of the stylesheet loads, 96 were 304 (cache revalidation) and 48 were 200, with 0 failures. Statistically, this sample puts the failure rate below about 2.1% (95% upper bound, 3/144). It does not prove the rate is 0. |
| 2 | The PR #56 fix for refresh responses is on main but not live | **Verified** | Merge commit 14c5e739 is on main and absent from live 0257fcc4 and from base 78e6043. It is the most likely cause if the intermittent failure ChatGPT saw is real. |
| 3 | The candidate has 8 commits and 46 files | **Verified** | BASE→LIVE: 8 commits, 46 files, +685/−233 lines. |
| 4 | 15 Dec email: A on 21 Dec, B on 23 Dec, C on 7 Jan | **Not checked this turn** | I did not re-read the Gmail thread today. The plan below uses those dates. |
| 5 | The new application email, copy-email, multi-region and the 304 fix are "on main" | **Corrected** | On main: the HTML application email (e23037d7), multi-region (a4f67275) and #56. **Not on main:** the ticket 176 wording (b8331791), the copy-email button (ae11dd07) and the GRE-5 editor fixes (1a202ebc, 127640ca, 72bddd51, da71e0cb). Those exist only on an abandoned release branch. |
| 6 | #65 erasure was removed; #87 no-CV is not on main or live; #105 is a draft | **Verified** | erase.js (221 lines) and its test (335 lines) were deleted between b7f2b434 and 08ee303a. No erase route exists on main or live. #87 is absent from both. #105 was never merged. |
| 7 | PRs #65, #69, #87, #89, #92 and #93 went into an old release branch | **Verified** | All 6 targeted `release/2026-12-15-small-fixes`. 0 of 6 reached main or live. |
| 8 | The scope gate checks text, not what the page looks like | **Verified** | `release_scope_gate.py` checks text patterns and 200 responses. On staging it does not follow redirects. Its only browser step is a console-error check, and that check can be switched off. No screenshot is taken. |
| 9 | Promote timeline | **Corrected** | ChatGPT missed promote **50667647925**, which succeeded on 20 Dec at about 19:18 UTC. Both sites report release 0257fcc4. |

**Logos (your condition for the release):** on 21 Dec, all 8 boards × 2 hosts showed the correct board logo file and alt text, 16 of 16, and kept it after reload and after going to Sectors. Not covered by this probe:
- the white rectangle behind the logo (defect 1 below), which needs a visual check;
- mobile width.

## 2. KPIs, measured from GitHub since 10 Dec

| KPI | Value | What good looks like |
|---|---|---|
| CI runs | 282: 199 passed (70.6%), 33 failed, 50 cancelled | >90% passed |
| Staging runs | 78: **3 passed (3.8%)**, 50 failed, 25 skipped | >80% |
| Promote runs | 6: 2 passed (33%) | 1 attempt per release |
| PRs merged to a dead branch | 6 of 6 release-branch PRs (0% reached customers) | 0 |
| Fixed features stranded off main | 3 (ticket 176 email, copy-email, GRE-5 editor) plus no-CV and erasure | 0 |
| Live visual pass rate, 21 Dec | 144 of 144 (100%) | 100% |
| Known live defects still open | 5 visual items plus 1 heading-wrap item (list in section 6) | 0 |
| Console error on every page | 1: the analytics beacon is blocked by the security policy | 0 |

## 3. Root cause analysis

The analogy: a workshop repaired customers' cars on a spare chassis. The spare was scrapped, the repairs went with it, and the cars we delivered came off a different line.

1. **Root cause 1: fixes were merged into side branches, not main.** Six PRs went into `release/2026-12-15-small-fixes`, and then the 19 Dec release was cut from the old base. The editor, copy-email, ticket 176 and no-CV fixes were done but never shipped. This is why the bugs "keep coming back": they were never in the shipped code.
2. **Root cause 2: the safety checks read the recipe, not the cake.** The gate confirms the stylesheet text contains the font and that the logo file answers 200. It never looks at the rendered page. On staging it never follows the real redirects, so the dropped `board=` and the logo box passed every check.
3. **Root cause 3: retries without a change.** 75 of 78 staging runs did not pass. Re-running an unchanged input gives the same answer, so every loop cost about 40 minutes and changed nothing.
4. **Root cause 4: steps in the wrong order.** Promote 50664557351 rolled back because the redirects were moved after the check that depended on them.
5. **Root cause 5: scope grew mid-release.** Adding the privacy fix made a cosmetic release subject to the full privacy and acceptance checks.

**Why it took so long:** 3 passes out of 78 staging attempts, with each attempt taking about 40 minutes. Most of the time went on waiting and retrying, not on building.

## 4. Retrospective, scored 0–5

| Area | Score | Evidence |
|---|---|---|
| Live presentation today | 4 | 144 of 144 rendered correctly. 5 cosmetic defects remain. |
| Rollback safety | 4 | The automatic rollback worked: promote 50664557351. |
| Privacy and security | 4 | The privacy fix shipped. The CSP holds; it also blocks the beacon. |
| Branch and scope discipline | 1 | 6 PRs and 3 features stranded |
| Release gate realism | 2 | Text checks, no rendering check |
| Pipeline efficiency | 1 | Staging passed 3.8% of runs; promote 33% |
| Honest status reporting | 2 | Earlier "done" and "nothing running" claims were wrong |
| **Overall** | **2.6 / 5** | |

**What went right:**
1. The rollback worked.
2. Production is live at a known sha.
3. The privacy fix shipped.
4. Today's live rendering checks all pass.

**What went wrong:** root causes 1–5 above.

**What should have been done:**
1. Every PR targets main.
2. A release is a tag on main.
3. Never retry without a diagnosed change.
4. Use a rendered-page check for visual releases.

## 5. Release-management fix (minimal, 3 rules)

1. **One road:** every PR targets `main`. A release is a sha of main. No `release/*` branches for new work. Cost: 0 builds.
2. **No blind retries:** a failed staging or promote run is re-run only with a new commit or a named infrastructure cause. Expected saving: about 40 minutes per avoided loop.
3. **Look at the page:** visual releases add the existing Playwright probe (`live48/run.js`, 144 checks, about 4 minutes) as the after-release check. It runs alongside the gates and does not edit them.

**The 4 stalled items you approved on 20 Dec:**
1. The baseline-aware pre-push scan: branch `claude/prepush-outgoing-scan`.
2. Exact-SHA authorization.
3. Dropping multi-reviewer checks on routine PR wording.
4. Dropping the triple format in routine status messages.

Each is a separate, small PR to main.

## 6. Compartmentalised plan (each unit ships alone, nothing else touched)

| Unit | Content | Source | Touches |
|---|---|---|---|
| A-fix | 5 visual fixes: logo box, cookie banner height, `board=` kept, H1, CSP beacon | worktree `wt_vfix` (built from 0257fcc4) | CSS, HTML, `_headers` only |
| B1 | Copy-email button | port ae11dd07 to main | employer console |
| B2 | Ticket 176 application email | port b8331791 on top of e23037d7 | mail template |
| B3 | GRE-5 job editor | port 1a202ebc, 127640ca, 72bddd51, da71e0cb | editor |
| B4 | Refresh fix #56 | already on main; ship it | security headers |
| P1 | No-CV (#87) and erasure (#65) | port from the dead branch | separate release |
| C1 | Multi-region | on main (a4f67275); prove it on staging | 7 Jan |

Each unit follows the same order:
1. Port it.
2. Run its test.
3. Pass one CI run and one staging run.
4. Promote.
5. Run the live probe.

Unrelated features are untouched by construction: the files are disjoint.

**Continuity:**
1. **Backups:**
   1. live sha 0257fcc4 (rollback target);
   2. the dead-branch commits listed above, kept as they are.
2. **Workarounds:**
   1. ship B units one at a time if a combined run fails;
   2. a cloud-session staging run if Actions stalls.
3. **Fallbacks:**
   1. keep live at 0257fcc4 (it renders 144 of 144);
   2. remove an individual B unit rather than hold the whole release.
