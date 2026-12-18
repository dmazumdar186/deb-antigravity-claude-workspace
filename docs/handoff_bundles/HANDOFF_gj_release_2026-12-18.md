Continue the work handed off from a previous context window (branch claude/admiring-albattani-8ooel1). Handoff:

# Handoff: GreenJobs Monday client presentation release (18 Dec 2026, 21:45 CET)

## Goal
Ship the genuine client-agreed presentation changes to PRODUCTION, verified live on IE, UK and the domains, before Monday.
Scope: correct LinkedIn link; B Corp logo/size/position/link INCLUDING the new BCORP_NOTE sentence; both approved texts
(Rashieda requests 1, 5, 6, 7); specialist board logos + correct domain destinations; typography harmonisation; Diana's
footer corrections; Quick Match privacy rewrite. Peacock is OUT of scope (operator, 18 Dec). No scope cuts without
the operator's word. Success = verified client changes in production, not more tests, PRs or infra.

## Done (shas)
- Security PR #96 MERGED to main: merge sha 8f7d79128ee37b5b26e5d2310636b76b0659ae2c (head 60792709d). All 7 checks green. Unsubscribed.
- Session branch claude/admiring-albattani-8ooel1 merged with main and pushed (8e3c1dc8d).
- Gate-and-pin PR #97 (draft, branch claude/gj-impact-scope, head 6ab3ecbc5, worktree S/wt_gate): mergeable; CI was
  in progress at 21:37 CET (worker-vitest, sast, Pages green; tests, python-pytest, security-tenant-isolation, journeys running).
  It pins release/2026-12-18-client-presentation at b40983aa (now stale, see below). Subscribed to its activity.
- Candidate b40983aa116c404fe5607e10926064d111b49bbc (worktree .claude/worktrees/agent-a13f70f451bf1dd8a) = prod 78e60434 +
  deliverables. Impact gate PASS (20 required, 15 baseline). Push BLOCKED by pre-push SAST (23 HIGH in prod-era workspace files).
- SAST-ported candidate copy S/wt_cand2 head 924cfaa4e: impact FAIL (S/cand6_impact.json): 14 unmapped + ci_config.
S = /tmp/claude-0/-home-user-deb-antigravity-claude-workspace/e6967b22-bf0c-5c2f-a85d-5e7edd0f75f5/scratchpad (may be lost on container reclaim;
the candidate worktrees are local only, NOT pushed: if lost, rebuild from 78e60434 + the deliverable commits listed in `git log 78e60434..b40983aa` of that worktree).

## Findings (do not re-derive)
1. Why requirements-greenjobs.txt appears in the port: the port included 82eb05a92 (11 Dec, defusedxml for
   gaia_feed_sync load_board). It is on main BEFORE #96, so it is absent from #96's diff, but NOT in prod 78e60434.
   It adds defusedxml to requirements-greenjobs.txt -> capability ci_config (blocking by design).
2. gaia_feed_sync.py is release-run payload (greenjobs_cd_staging.yml:417, greenjobs_promote.yml:152), so it is runtime,
   NOT non_runtime. capture_live_brand.py must be checked the same way.
3. The other 12 unmapped files are workspace tools (brain.py, context_handoff.py, system_eval.py, answer_map.py,
   tracker_to_tickets.py, cv_optimizer_local/*, job_digest/job_search_v2 wttj_algolia.py, remotion_render.py,
   gemini_live_dental_fr/app.py, gaia_sourcing/tests/test_recruit_crm.py): the existing policy has a `non_runtime` list
   (release_impact.json:591, rationale line 602). Mapping them there is the operator-authorised route
   ("Resolve genuinely unmapped files through the existing reviewed impact policy").

## Shortest compliant path (operator authorised 18 Dec, 21:37 msg)
1. Smallest SAST-remediated candidate: from b40983aa, port ONLY the fixes that clear the pre-push HIGHs on the candidate's
   own tree. Run the pre-push scan on that tree (push attempt from the candidate worktree is the scan; hook blocks
   manual workspace_sast.py runs). Keep the deliverable diffs byte-identical.
2. For gaia_feed_sync: prefer a fix that needs no requirements change only if it clears the HIGH without nosemgrep;
   otherwise keep defusedxml and let ci_config run its required capability cases (never weaken the gate).
3. Policy PR on main: add the 12 workspace files (globs if the policy uses them) to `non_runtime`; nothing else.
   Fold into #97 only if its CI has not finished; else a separate small PR. Reuse completed reviews where inputs are identical.
4. Update the exact SHA pin to the new candidate sha; merge after CI; record tooling sha P.
5. Push candidate branch from its own worktree (normal hook), one trusted staging dispatch: sha X, release_branch
   release/2026-12-18-client-presentation, baseline 78e6043442f9cbf7f1006c4da947539b3171d960, tooling P. 15 baseline cases must pass.
6. Production approval package (lkg R2 greenjobs-backups/release/production/lkg.json = 78e60434 / worker e8e2b26b as rollback),
   operator approves, promote, live-verify every item IE + UK + domains, then Cloudflare redirect change (S/redirect_*.json).
Fallback if the policy PR or ported candidate fails CI by Sat 18:00 CET: tell the operator at once; option = release from
a candidate rebased on current main tooling-only files is NOT allowed (scope); the only fallback is an operator-reviewed
policy decision, so raise it the moment it is known.

## Go-approved (verbatim, 18 Dec)
- "Complete and merge PR #96 once all required checks pass." (done)
- "Construct the smallest security-remediated presentation candidate, preserving the exact genuine client-agreed presentation changes."
- "Resolve genuinely unmapped files through the existing reviewed impact policy, without reducing security or regression coverage. Scan the actual candidate's own tree, update its exact SHA pin, and proceed through trusted CI and staging."
- "Prepare the rollback and production approval package concurrently."
- "Then execute autonomously within existing authorisations." (21:39 msg)
- Standing: hourly monitor trig_018DZQWcu9rX7B65ibMGK4u8 (:41), weekday inbox trig_01Lxx5JHV7WicEqgsa3tihLJ (:09), PR check-in trig_01DHZxDHTNXq2bE4paPUyaRD (21:14 UTC). Do not delete.

## Waiting on operator
- Production environment approval after staging passes.
- Live Cloudflare redirect change (board= forwards) after release.
- A redteam waiver only if PR text needs a round beyond the cap.

## Forbidden (operator)
- "I do not authorise pushing the candidate from a different checkout to circumvent the security scan."
- No --no-verify, no direct push to main, no force push, no hand-written verdicts, no unauthorised Workflow/parallel review
  workflows, no duplicate audits on unchanged inputs, no re-asking granted approvals, no client email, no DNS write without OK.

## Ideas (not approved, do not act)
- Windows backslash refusal fix in system_eval; generic ctx-read MEDIUM in gate; deferring BCORP_NOTE.

## Restore the local-only candidates (new container)
`git fetch docs/handoff_bundles/gj_candidates_2026-12-18.bundle 'refs/heads/handoff/*:refs/heads/handoff/*'` gives
handoff/cand-b40983aa (b40983aa, impact PASS) and handoff/cand-924cfaa4e (SAST-ported, impact FAIL). Needs 78e60434 (on origin).
Do NOT push either as a release branch until its own tree passes the normal pre-push hook.

Do only its Go-approved steps, never its Ideas, and re-run nothing listed as running.

## 18 Dec ~23:30 CET update
1. Tenant isolation 124/124 on the exact candidate 853fb49 (git checkout + 6c55b07d tooling overlay): docs/handoff_bundles/security_853fb49.tap.
2. BLOCKER: the PR text for claude/gj-impact-release-line (gate patch 1409a04 + pin 853fb49) hit the red-team 2-round cap. All round-1 findings are fixed in draft sha12 be9d35767d83 (.tmp/redteam/drafts/gj-pin-853.txt). The gate refuses round 3, and only the operator can waive it: `redteam waive be9d35767d83 <reason>`.
3. Everything downstream waits on that merge: main pin, the single staging run (sha 853fb49, baseline 78e60434, tooling = new main), promote, redirects, live verification.
