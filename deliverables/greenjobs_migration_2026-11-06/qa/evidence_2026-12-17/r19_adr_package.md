# GJ-ADR-R19-V1.0.0 package (17 Dec 2026)

Tags: [S] verified-by-source, [X] verified-by-execution, [I] inferred, [N] not-verified.
Paths: ENT = platform_worker/src/accounts/entitlements.js, EMP = platform_worker/src/routes/employer.js (under execution/gtm_client_workflows/greenjobs_redesign/).

## Branches (pushed 17 Dec, about 09:55 CET)

1. r19/release-folder-explicit at c40ed6d2ab58e417d2dc4a167a9986af4952c498, based on 11216ec (origin/release/2026-12-15-small-fixes). 3 files, +146/-23.
2. r19/main-folder-explicit at bb0c26000ba7a72b6ced171825ba77bd017aa2f1, based on origin/main 9df6b658. 5 files, +589/-42.
3. ENT and EMP changes are identical on both branches [S].

## A. Impact trace

1. Before the change [S]:
   1. Release candidate: cvVisible ENT:180; candidateCvVisible ENT:192/194; cvSearch ENT:214; cvView ENT:234; EMP:46 import, EMP:584 folder add.
   2. origin/main: ENT:187 (strict ANON_NO rule from c5c2cdb), 199/201, 221, 241; EMP:46 and 607; parity_gaps.test.mjs:19, 283-290.
2. After the change (r19main) [S]: cvVisible ENT:187 (production rule) used by search ENT:242 and view/download ENT:262; cvVisibilityExplicit ENT:202; cvFolderAddAllowed ENT:208; candidateFolderAddAllowed ENT:213 used at EMP:618; folderVisibleIds ENT:219 used by getFolder EMP:512.
3. Stored value of anonymous, per path [S][X]:
   1. Search/view/download: hidden if truthy (1,-1,true,yes,y,t,on); visible if missing, '', '0' or any other value.
   2. Folder add: allowed only if trimmed lower-case value is 0,false,no,n,f,off. Missing, blank, whitespace or malformed: 404 not_found, nothing written.
   3. active: hidden if non-empty and not truthy, on every path.

## Truth table [X: platform suites]

| State | Search | Download/view | Folder add | Folder read |
|---|---|---|---|---|
| anonymous '0'/no, active, current CV, entitled | listed | 200 | 200 | shown |
| anonymous missing or '' | listed | 200 | 404 | shown if already saved |
| anonymous whitespace/malformed (maybe, 2) | listed | 200 | 404 | shown if already saved |
| anonymous truthy (hidden) | not listed | 404 | 404 | masked |
| inactive | not listed | 404 | 404 | masked |
| no current CV | not listed | 404 | 404 | masked |
| account deleted | not listed | 404 | 404 | masked |
| employer CV access expired/missing | 403 | 403 | 403 | all masked |
| other org's folder or other country | denied | denied | 403/404 | 403 |

Masked = account_id null, name and headline blank, available false; item_key, note, added_at, origin kept. No row is deleted.

## Gaps found

1. Folder read kept showing name and headline after hide, inactive, CV removal and CV-access expiry [X: probe on unpatched 11216ec, scratch probe_r19_before_fix.txt]. Fixed on both branches [X].
2. Already correct before: membership removed gives 403; deletion masked; view after hide 404; replay add after hide 404 [X].
3. Whether new sign-ups get an account_sources candidate row is open [I].

## C. Tests

1. r19rel `node --test "tests/greenjobs_redesign/platform/**/*.test.mjs"`: exit 0, 754 tests, 752 pass, 0 fail, 2 skipped [X].
2. r19main same command: exit 0, 819 tests, 817 pass, 0 fail [X].
3. New tests against old code: 8 pass, 7 fail, so they detect the old behaviour [X].
4. Overlay emulation (git archive of c40ed6d plus main's security files and folder_cv_gate): folder_cv_gate exit 0, 15/15 [X]; every security file passes node --check [X].
5. Security suite (security_folder_cv_gate G1-G8, security_routes P2-17/P2-18) not run: needs wrangler dev and d1 execute, forbidden here and not installed [N].
6. trusted_ci.py exists only on the unmerged integ branch 947de70d, so the real overlay was emulated, not run [N].

## D. Read-only aggregate SQL (not executed)

```sql
-- Per edition: candidates with a current CV and active account, by anonymous answer class.
SELECT s.site,
  CASE
    WHEN f.value IS NULL THEN 'missing'
    WHEN TRIM(f.value) = '' THEN 'blank'
    WHEN LOWER(TRIM(f.value)) IN ('0','false','no','n','f','off') THEN 'explicit_no'
    WHEN LOWER(TRIM(f.value)) IN ('1','-1','true','yes','y','t','on') THEN 'hidden'
    ELSE 'malformed'
  END AS anon_class,
  COUNT(DISTINCT a.id) AS candidates
FROM accounts a
JOIN account_sources s ON s.account_id = a.id AND s.kind = 'candidate'
JOIN account_cvs c ON c.account_id = a.id AND c.status = 'current'
LEFT JOIN account_profile_fields f ON f.account_id = a.id AND f.site = s.site AND f.field = 'anonymous'
WHERE a.status = 'active' AND a.email_norm IS NOT NULL
GROUP BY s.site, anon_class ORDER BY s.site, anon_class;

-- Per edition: all saved folder entries (denominator for the masked share; join the first query's hidden set to get the numerator).
SELECT fo.site, COUNT(*) AS saved_entries
FROM employer_cv_folder_items i JOIN employer_cv_folders fo ON fo.id = i.folder_id
GROUP BY fo.site;
```
Checked 17 Dec against build/d1/schema.sql and VISIBLE_SQL: corrected `s.role` to `s.kind` and `a.email` to `a.email_norm`; all other tables and columns exist [S]. Not executed [N].

## E. Notice, default and label

1. PRIVACY_NOTICE_DRAFT.md:111 (marked DRAFT FOR APPROVAL at :1): "the member, as an individual jobseeker user can choose to make their CV searchable for inclusion in our CV database product" [S].
2. Registration default: profile.js@78e6043:58,88 offers Not set / Yes / No, stored as '' / '1' / '0'; accounts_import.py:507-509 writes no row for a blank cell [S].
3. Field label profile_fields.json:700: "Hide my profile and CV from employer CV search" [S].
4. Verdict: production lists candidates who never answered (missing or ''), which contradicts the opt-in wording "can choose to make their CV searchable" but matches the opt-out label. The notice is a draft, so the contradiction is with a draft, not a published text [S][I].

## F. Controller decision request

1. Is CV search opt-in (the notice) or opt-out (the field label and production)?
2. Should candidates who never answered the hide question stay in search and download, as production does today?
3. Do you accept that folder add needs an explicit No to the hide question?
4. Should saved folder entries be masked, kept but not deleted, when the candidate hides, goes inactive or the employer's CV access ends?
5. Which privacy notice wording will be published, and when, for IE and for the UK?
6. Should candidates who never answered be asked to choose at next login?

Sent 17 Dec, Gmail message 1a283348e3942bdc. Wording changed in review: question 2 drops the production clause; question 3 asks "should an employer be able to"; question 4 states the intent (entry stays, name and headline no longer shown) and asks for confirmation or removal instead.

## G. Status after orchestrator review (17 Dec)

1. Candidate identity: the release branch `release/2026-12-15-small-fixes` moved from 11216ec to c40ed6d2ab58e417d2dc4a167a9986af4952c498. The staging authorisation in PR #83 names 11216ec and is obsolete; it must not be merged as it stands.
2. Main-side change: bb0c26000ba7a72b6ced171825ba77bd017aa2f1, draft PR #85, not merged.
3. Verified by execution (orchestrator re-run, exit-code gated, code only): platform suites on c40ed6d2 exit 0, 752 pass, 0 fail, 2 skipped; on bb0c2600 exit 0, 817 pass, 0 fail, 2 skipped.
4. Verified by source: release-side source diff read in full; `cvVisible()` body is the production rule; folder add uses the one named extra condition; folder read re-checks entitlement and visibility server-side.
5. Not verified: the security suite G1-G8 with P2-17 and P2-18 on the new code (first run is CI on c40ed6d2 and PR #85); trusted CI on c40ed6d2; staging on either edition; the aggregate SQL in section D (not executed, column names not checked against the schema); whether a new registration gets an `account_sources` row; IE and UK coverage of the new tests.
6. Defect record (V1.3.0 section 8): folder read disclosed name and headline after access should have ended. Pre-existing (present on production baseline 78e6043). Source: `platform_worker/src/routes/employer.js` getFolder. Missed because tests covered folder add only, not folder read after a change. Release impact: corrected in c40ed6d2. Regression control: `tests/greenjobs_redesign/platform/folder_cv_gate.test.mjs`. Directive: GJ-ADR-R19-V1.0.0 section 4.
7. R19 is not resolved: the controller's policy answer (section F) is open, and section E records that the draft privacy notice reads as opt-in while production behaves as opt-out.
