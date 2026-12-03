# GreenJobs handoff, Thu 3 Dec 2026 night (supersedes the evening handoff for next steps)

Token rule: weekly limit nearly used; minimal tokens, one worker per job, no polling. Promotes/prod writes only on the operator's word.

## Live
1. Production = B5.4 `67a8d435` on both boards (rollback record: evidence/b54_release/deploy_record.json; rollback to a774da1).
2. RSSB job uk:gj:d3de8c87 moved to employer uk:strat:80977 (before-row .tmp/rssb/before_job.json, container-local).
3. Evening email SENT by the operator: outbound_2026-12-03/EMAIL_EVENING_UPDATE_SENT.txt. Prod check: all claims PASS except "Gaia Talent's Jobs list" (Diana/accounts@ has no company account; admin list has no company filter) -> fixed in B5.4.1.

## Tomorrow, in order
1. B5.4.1 `d1afccf6` (branch greenjobs/commit-b541, from 67a8d435): admin Company filter, server-side paging + default Live (rate-limit fix), live.js stats fetch restored (build_site publish_text stripped it), employer console fits 390px. Tests pass; deployed to staging-gj, smoke 54 PASS / 1 FAIL (export_auth: build token not set; check). Staging admin is behind operator-only Access PIN. Next: one combined review, staging admin browser check (operator PIN or Access), ask "promote B5.4.1". After promote: rebuild Pages, prod smoke incl. home sector cards update from /api/stats.
2. B5.5 `f5168311` (greenjobs/commit-b55, from 67a8d435): all 12 items built and locally browser-tested; staging deploy NOT done (redteam hook refuses wrangler deploys from worktrees; deploy from the main checkout). Staging D1 has migration 0015; empty R2 greenjobs-media-staging exists. MUST FIX before promote: (a) prod MEDIA binding reuses greenjobs-cvs (CVs) -> separate public media bucket; (b) static boards would hold 0 jobs (fallback) -> build from a current live export. Then merge B5.4.1, one combined review, staging, ask "promote B5.5".
3. Client asks outstanding: G payment provider (Keith); 12-month ticket CSV (sent ask). Rashieda conversation on A tomorrow (operator).
4. Data note for Gaia: two "Senior Energy Engineer" jobs (11519522 EUR50-75k, 11518564 EUR60-75k); ie 11509962 sal_min 80.
5. Admin Access PIN to debanjan@prodcraft.fyi did not arrive (policy allows it; PIN or Cloudflare login offered). Check spam/other login.
