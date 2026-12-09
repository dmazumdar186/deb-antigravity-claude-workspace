# GRE-4 logo release, 8 Dec 2026 (cloud session): stopped at step 3

1. Step 1, old smoke keys (...cef5702) on staging-gj, GET /api/admin/jobs (18:4xZ): greenjobs-gj-stg-ie.pages.dev 401, greenjobs-gj-stg-uk.pages.dev 401.
2. Step 2: rotated the Access service token 89e14512-6005-4bfa-8f6e-3b243db08595 ("greenjobs-smoke staging-gj (staging only)"). The rotation succeeded at 2026-12-08T18:49:12Z and the client id is unchanged (bf831f2c70d78d55467fdbed3c88cef8.access, which matches wrangler.toml staging-gj / staging-gj-uk ACCESS_SERVICE_TOKEN_IDS). Policy b8bb8e8f includes the token and app_count is 1. The new pair returned 401/401 on the first try (propagation) and 200 on IE and 200 on UK on the second try. The secret was held only in that one shell process and was never stored, so it is now lost. The next run rotates again (free, nothing uses it).
3. Step 3 FAILED: this cloud session's GitHub proxy returns HTTP 403 "Access to this GitHub Actions path is not permitted through this proxy" on repos/.../actions/secrets, actions/secrets/public-key, actions/variables, environments and environments/staging-gj/secrets. The new pair cannot be written to GitHub from a cloud session. Note: greenjobs_cd_staging.yml runs with `environment: ${{ vars.GREENJOBS_STAGING_ENV }}`, so the smoke secrets are read from the GitHub ENVIRONMENT secrets of that name when set; a repo-level write alone may not reach the job.
4. Not run: steps 4-9. main tip 58b27e0 has no greenjobs-ci run (the brain-only commit was path-filtered). The last green CI was 64f2acd; its cd-staging failed at the config preflight (old token suffix).
5. Ways forward (operator's choice): (a) write GREENJOBS_SMOKE_ACCESS_CLIENT_ID/SECRET into the GitHub environment `staging-gj` from a local machine (gh secret set --env staging-gj), after a fresh rotation there; or (b) authorise a single cloud process that rotates, then runs cloud_release.sh stage with the pair exported, with no GitHub storage.

## Release completed, 8 Dec evening (cloud session, sha 33dc73c2cfa7 = origin/main)

1. Gates: HEAD = origin/main = --sha 33dc73c2; tracked tree clean; greenjobs-ci "tests" success on 33dc73c2.
2. Step 1 PASS: after each rotation, the old secret probe returns 401 (staging-gj IE and UK, /api/admin/jobs).
3. Step 2 PASS: token 89e14512-6005-4bfa-8f6e-3b243db08595 was rotated again at 19:22:04Z (client id unchanged, ...c88cef8.access). The new pair returned 200 on greenjobs-gj-stg-ie.pages.dev and greenjobs-gj-stg-uk.pages.dev (probe 2, about 8 s propagation). The pair was held in process memory only, never printed or written. Two earlier runs were stopped by Cloudflare error 971 (account throttle): run 1 at the rotate, run 2 at the staging Worker deploy. Run 2 deployed nothing, and its staging-gj lock was released by hand.
4. Step 3 PARTIAL: the GitHub Actions secrets API is refused by the cloud proxy (403), so the pair is not in GitHub. The non-secret client id was not added to the cloud env vars, because the env pair there still belongs to the previous rotation and a mismatched pair would fail. Permanent fix: deploy/cloud_release.sh stage now rotates the staging-only token at the start of every run (memory only), with 971 backoff, and retries the R2 ledger push and pull.
5. Step 5 PASS: staging-gj smoke, mode full: 64 checks, 64 PASS, 0 FAIL, 0 SKIP, admin write flow included (.tmp/gre4/staging_smoke.json).
6. Step 6 PASS: PROMOTE OK 33dc73c2 at about 19:38Z. The first promote failed at the R2 pull (throttled ledger push), before any deploy; it was retried with backoff. Production lock released.
7. 7a PASS: /assets/logos/Logo_73181.png (Balfour Beatty, 16717 B), Logo_83016.png (Egis, 2340 B), Logo_21531.png (RES, 7418 B) and Logo_64129.png (JBA Consulting, 6390 B) all return 200 image/png on www.greenjobs.co.uk, with byte sizes and sha256 equal to the repo files.
8. 7b PASS: Playwright on 4 live job pages found img Logo_*.png with alt = employer name and naturalWidth 726 / 97 / 261 / 553. A screenshot worker read the 4 screenshots and passed all 4 (JBA marginal: its tagline is tiny). Side finding (F18): the "Apply on ..." button label overflows the green button on the Balfour Beatty and JBA pages.
   - Balfour Beatty https://www.greenjobs.co.uk/uk/jobs/gj-95abb8fc-c07d-47fd-ae39-60f70e4541e9/
   - Egis https://www.greenjobs.co.uk/uk/jobs/gj-25622ed7-5866-4b19-9d6f-d67d967f2958/
   - RES https://www.greenjobs.co.uk/uk/jobs/gj-6c9e0c19-1722-4f41-b46b-4627852e6bdf/
   - JBA Consulting https://www.greenjobs.co.uk/uk/jobs/gj-961fce36-1176-4e50-b647-f53be06b0b4d/
9. 7c PASS with 1 SKIP: production read_only smoke on IE and UK: 36 checks, 35 PASS, 1 SKIP (export_auth: GREENJOBS_SMOKE_BUILD_TOKEN not set for production in this session).
10. 7d NOT PROVEN: no live job routes its applications to a mailbox we read. The only way to create one is the smoke --canary or an admin create, and both need the production Access credential, which the operator ruled out of scope ("production tokens stay untouched"). Applying to a real employer's job would send a test CV to that employer.
11. 7e PASS: production Access apps (sha256 e96e441d...) and policies (ca96dce0...) are byte-identical before and after. GET /api/admin/jobs with no credentials returns 302 on www.greenjobs.ie and on www.greenjobs.co.uk. Staff sign-in NOT PROVEN (needs a human staff login).

## 2026-12-09: JBA Consulting logo replaced (Rashieda, msg 1a2598715c1c5708)

1. Ask: Rashieda 06:39Z said the JBA logo on the website was wrong and attached the correct one (JBA Consulting.jpeg, 200x200).
2. Change: `Logo_64129.png` replaced with the supplied file (PNG, 18,397 B, sha256 30918d4ebb2cb0d1...); logos.json and site_assets.gen.js (dimensions 553x513 -> 200x200) regenerated. Commit 8ce1cb92.
3. Staging-gj full smoke: PASS, 0 SKIP. greenjobs-ci run 48276843937: success.
4. Production: PROMOTE OK 8ce1cb92; read-only smoke PASS (1 SKIP: export_auth, no build token in session).
5. Live check (this session, curl): www.greenjobs.co.uk and www.greenjobs.ie `/assets/logos/Logo_64129.png` HTTP 200, sha256 30918d4ebb2cb0d1 = repo file. JBA job page gj-961fce36 HTTP 200 renders the logo at width 200 height 200.
6. Not proven: staff sign-in on IE/UK and /api/admin/jobs 200 (anonymous gets 302 to Access; needs a human sign-in).
