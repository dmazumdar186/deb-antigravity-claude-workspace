# GreenJobs access invariants: production evidence 2026-12-09

Run (UTC): 2026-12-09T20:03:51.000Z | target: production | accounts: 171534 | R2 objects listed: 90909 | read-only, 0 writes, 0 LLM calls, spend 0.00

Verdict: **FAIL** (I1, I2, I3)

Counts and internal ids only; no names, emails or CV text. Ids capped at 100 per cell (count is complete).

| Invariant | Site | Total | Pass | Fail |
|---|---|---:|---:|---:|
| I1 | ie | 30435 | 30387 | 48 |
| I1 | uk | 149388 | 149343 | 45 |
| I2 | ie | 369 | 361 | 8 |
| I2 | uk | 1590 | 1587 | 3 |
| I3 | ie | 30188 | 30186 | 2 |
| I3 | uk | 147847 | 147842 | 5 |
| I4 | ie | 17142 | 17142 | 0 |
| I4 | uk | 81682 | 81682 | 0 |
| I4 | none | 4 | 4 | 0 |
| I5 | ie | 1 | 1 | 0 |
| I5 | uk | 0 | 0 | 0 |
| X1 | ie | 400 | 400 | 0 |
| X1 | uk | 1621 | 1621 | 0 |
| X2 | ie | 419 | 419 | 0 |
| X2 | uk | 1621 | 1621 | 0 |
| X3 | ie | 19512 | 19512 | 0 |
| X3 | uk | 53724 | 53724 | 0 |

## I1: Every login owning a profile resolves to >=1 scope on each site where that profile exists (CHM class)

Reason needed: Worker EMPLOYER_SCOPE filters employers.site = session site; a login scoped only to the other board shows a candidate page.

- ie: total 30435, pass 30387, fail 48; reasons {"company_has_jobs_here_login_has_no_scope_here": 48}
  - failing ids (48 of 48): acct:028d67e61d8c6c6725485388, acct:05bfb5689647fc6825b979ed, acct:0a0e279e96a19b119a8bae77, acct:0ae09a4a82c496ea016523f2, acct:130debadcfb2547c7bb81eb2, acct:138af601046fbdc69fb8ad18, acct:2332fd9562af306ca8cadc6d, acct:271eada246f35fe1d8fe40aa, acct:2c4cfa8cb929e53fac71d14b, acct:3abb36663236811f52d61f03, acct:3ddce12e46d1294bcd53a885, acct:3f42947e550ebaefddc9b014, acct:3f42cd70d9d493850ed25fd9, acct:417b0e630f99a97f86e61fdf, acct:4fe23c15b499c9efef3c54bb, acct:51299a5092327e1847c082a4, acct:55856caaf8696a75c8386dae, acct:5656d59107ac4e99c6b6dedc, acct:5d5d706ba4c690fb9db9231c, acct:642f6e41520a15791ed4e18a, acct:6d550eb3a9b18868363da2d8, acct:70ccae18ea1e05ec5a5699d2, acct:7182515a62d8986ac79eaa92, acct:789652c812ab6c171cdbedf0, acct:7d22f9fcc05025bcee394a71, acct:831a39bd3c95f129960bd2d6, acct:8648e0eaf374ed74a048aeef, acct:88dd1dccd8af51e9538a1906, acct:89405ff893098e7c35f9d6bb, acct:8b3c0dc041f065802fa70a92, acct:8b839d1ab0c9cbaedd508bf9, acct:8e48bd74a9c7aee6d8e1c872, acct:918b476493b7e7ae715fb4a5, acct:93c2ae388ed28571b5c6de50, acct:970cb387e12c505e04e66fb7, acct:986b1c7daa6d82d4c1d2e58b, acct:a9a32d6dac25c945898ed9fc, acct:b6339394017bb551942c9c5a, acct:bddc8e74a46d350ef14c1442, acct:c0e840f96a75f0cc11488fe1, acct:c89bf2aded4db512f50b960c, acct:cac8a470f524c44bd4492750, acct:e17c54a1ef73225ad16bcd79, acct:e1fc5fc63bb1c31d747e4455, acct:e5175eb4dba1460fda980e5a, acct:f2e18965e963d4c7c96dc6a9, acct:f3a9fa5a5be1623043e3c63c, acct:f6bb05d03f21b838007fa60e
- uk: total 149388, pass 149343, fail 45; reasons {"company_has_jobs_here_login_has_no_scope_here": 45}
  - failing ids (45 of 45): acct:04951f91efbdcf362c2e5034, acct:105d3c6f579699cd1e8fa84b, acct:1f7a2516b99b271bb916bacd, acct:26423c9ec84559db10e2be2a, acct:2c45e86efa0c66b3c5ebbdb9, acct:2e876279132468247303f915, acct:35adccba37997518270c84ba, acct:3a7c471dc8239836383915a4, acct:3e280836ac893833aa40bcf5, acct:40261cabc4c8967cf20a6754, acct:411bbd838d2d09f08191df07, acct:474ba6d5df1208897206012d, acct:47bcb2d2cb0407f7936fb191, acct:4ac0a1363fa1620c5c78c2f5, acct:4b8df570604b3038aa47d8b8, acct:6b9fa9db4b62e2ec8d416074, acct:70f65283c4b4440f133b9153, acct:71eb08bfe17d279b3a0dd18d, acct:7264f0371c542ca053bc1a57, acct:74da35815eec4e589a49e4c5, acct:76fcc97ffb117ddc22db159f, acct:806d32205580950d9c2c0056, acct:885cf408362a0f235e724174, acct:92562303495194dd4844d556, acct:928ae83df8dad8db7a17fafa, acct:a116d5daf232f1feb98b87a0, acct:a9c2ccf11807fd7d9258717a, acct:b0c57d6ff14041eaffeb6d72, acct:b868caee6be148327284bf4a, acct:bf7e1c49c0867838b0d62bf9, acct:c161e73b0932bf67c40009a2, acct:c227d24f175b9538541345a7, acct:c682301ef3b33f66cebd9755, acct:d2d2a175431b9f62d0f1e516, acct:d51416635201df96e955534d, acct:de6cd266724d380413f93c16, acct:e0c557cb968c4e488346826b, acct:e5d3d7cf920f27da0f7f900e, acct:ebede229b1fa540a1c994cf7, acct:eea0e860eadc37b4ffa26fbb, acct:ef8be13bcf79556181c8c22a, acct:f1ec09da45c4fa582bdcb896, acct:f3519a87994439a8e5fa653a, acct:f43b10ef3638005ca9c9c5e3, acct:f9d856ec59b5e8ef04aa10d6

Population SQL (?1 = site, ?2 = now):
```sql
WITH links AS (SELECT ea.email_norm AS email_norm, ea.employer_id AS employer_id FROM employer_accounts ea UNION SELECT a.email_norm, s.employer_id FROM account_sources s JOIN accounts a ON a.id = s.account_id WHERE s.kind = 'employer' AND s.employer_id IS NOT NULL AND a.email_norm IS NOT NULL)
SELECT a.id AS id FROM accounts a WHERE a.status = 'active' AND a.email_norm IS NOT NULL
  AND EXISTS (SELECT 1 FROM account_sources s WHERE s.account_id = a.id AND s.site = ?1)
UNION
SELECT a.id FROM accounts a WHERE a.status = 'active' AND a.email_norm IS NOT NULL AND ?2 IS NOT NULL
  AND EXISTS (SELECT 1 FROM links l JOIN employers o ON o.id = l.employer_id
              JOIN employers h ON h.site = ?1 AND h.name_norm = o.name_norm AND o.site <> ?1
              WHERE l.email_norm = a.email_norm AND h.id IN (SELECT employer_id FROM jobs))
```
Failure SQL:
```sql
WITH links AS (SELECT ea.email_norm AS email_norm, ea.employer_id AS employer_id FROM employer_accounts ea UNION SELECT a.email_norm, s.employer_id FROM account_sources s JOIN accounts a ON a.id = s.account_id WHERE s.kind = 'employer' AND s.employer_id IS NOT NULL AND a.email_norm IS NOT NULL)
SELECT a.id AS id, 'employer_profile_no_scope_on_site' AS why FROM accounts a WHERE a.status = 'active' AND a.email_norm IS NOT NULL
  AND EXISTS (SELECT 1 FROM account_sources s WHERE s.account_id = a.id AND s.site = ?1 AND s.kind = 'employer')
  AND NOT EXISTS (SELECT 1 FROM employer_accounts ea JOIN employers e ON e.id = ea.employer_id WHERE ea.email_norm = a.email_norm AND ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > ?2) AND e.site = ?1)
UNION ALL
SELECT a.id, 'company_has_jobs_here_login_has_no_scope_here' FROM accounts a WHERE a.status = 'active' AND a.email_norm IS NOT NULL
  AND EXISTS (SELECT 1 FROM links l JOIN employers o ON o.id = l.employer_id
              JOIN employers h ON h.site = ?1 AND h.name_norm = o.name_norm AND o.site <> ?1
              WHERE l.email_norm = a.email_norm AND h.id IN (SELECT employer_id FROM jobs))
  AND NOT EXISTS (SELECT 1 FROM employer_accounts ea JOIN employers e ON e.id = ea.employer_id WHERE ea.email_norm = a.email_norm AND ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > ?2) AND e.site = ?1)
UNION ALL
SELECT s.account_id, 'profile_owner_account_missing' FROM account_sources s WHERE s.site = ?1
  AND NOT EXISTS (SELECT 1 FROM accounts a WHERE a.id = s.account_id) AND ?2 IS NOT NULL
ORDER BY 1, 2
```

## I2: Every employer with jobs (live or past) has >=1 login that can reach it

Reason needed: Employer console lists only employers in the login's active, unexpired scope.

- ie: total 369, pass 361, fail 8; reasons {"no_login_can_reach_employer": 8}
  - failing ids (8 of 8): ie:gj:61dd209d-eac9-4832-8e04-cfe1070699f7, ie:gj:6209b532-761d-46ae-a387-c3df537f5f84, ie:gj:eaaedf1c-db4b-4a50-8bfc-e0c7cdccdb82, ie:strat:18056, ie:strat:18093, ie:strat:18165, ie:strat:18178, ie:strat:18186
- uk: total 1590, pass 1587, fail 3; reasons {"no_login_can_reach_employer": 3}
  - failing ids (3 of 3): uk:gj:805e01c4-4231-4fa0-885e-c4985a8fb681, uk:gj:bda246fc-6709-4802-8950-a370134d8532, uk:strat:76330

Population SQL (?1 = site, ?2 = now):
```sql
SELECT e.id AS id FROM employers e WHERE e.site = ?1 AND ?2 IS NOT NULL AND e.id IN (SELECT employer_id FROM jobs) ORDER BY 1
```
Failure SQL:
```sql
SELECT e.id AS id, 'no_login_can_reach_employer' AS why FROM employers e WHERE e.site = ?1 AND e.id IN (SELECT employer_id FROM jobs)
  AND NOT EXISTS (SELECT 1 FROM employer_accounts ea JOIN accounts a ON a.email_norm = ea.email_norm
                  WHERE ea.employer_id = e.id AND ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > ?2)
                  AND a.status = 'active')
ORDER BY 1
```

## I3: Every candidate profile has exactly one owning login that exists and can sign in

Reason needed: account_sources PK gives one owner per profile; many:1 or a missing/dead owner means a customer sees the wrong data or none.

- ie: total 30188, pass 30186, fail 2; reasons {"owner_login_cannot_sign_in": 2}
  - failing ids (2 of 2): 4576812, 6120241
- uk: total 147847, pass 147842, fail 5; reasons {"owner_login_cannot_sign_in": 5}
  - failing ids (5 of 5): 3962275, 5026369, 5172268, 5970940, 6118250

Population SQL (?1 = site, ?2 = now):
```sql
SELECT s.source_id AS id FROM account_sources s WHERE s.site = ?1 AND s.kind = 'candidate' AND ?2 IS NOT NULL ORDER BY 1
```
Failure SQL:
```sql
SELECT s.source_id AS id, 'owner_account_missing' AS why FROM account_sources s WHERE s.site = ?1 AND s.kind = 'candidate'
  AND NOT EXISTS (SELECT 1 FROM accounts a WHERE a.id = s.account_id) AND ?2 IS NOT NULL
UNION ALL
SELECT s.source_id, 'owner_login_holds_several_profiles_on_site' FROM account_sources s WHERE s.site = ?1 AND s.kind = 'candidate'
  AND s.account_id IN (SELECT account_id FROM account_sources WHERE site = ?1 AND kind = 'candidate' GROUP BY account_id HAVING COUNT(*) > 1) AND ?2 IS NOT NULL
UNION ALL
SELECT s.source_id, 'owner_login_cannot_sign_in' FROM account_sources s JOIN accounts a ON a.id = s.account_id
  WHERE s.site = ?1 AND s.kind = 'candidate' AND NOT (a.status = 'active' AND a.email_norm IS NOT NULL)
  AND NOT (a.status = 'needs_recovery' AND a.recovery_reason IS NOT NULL) AND ?2 IS NOT NULL
ORDER BY 1, 2
```

## I4: Every CV row points to an R2 object that exists (size matches) and to exactly one owner; one current CV per account

Reason needed: Worker currentCv reads R2 by store_key; a missing object is a 404 on the customer's own CV.

- ie: total 17142, pass 17142, fail 0
- uk: total 81682, pass 81682, fail 0
- none: total 4, pass 4, fail 0

Rows SQL:
```sql
SELECT c.account_id AS account_id, c.version AS version, c.store_key AS store_key, c.bytes AS bytes, c.status AS status,
  (SELECT group_concat(DISTINCT s.site) FROM account_sources s WHERE s.account_id = c.account_id AND s.kind = 'candidate') AS sites,
  EXISTS (SELECT 1 FROM accounts a WHERE a.id = c.account_id) AS owner_ok
FROM account_cvs c WHERE c.status <> 'deleted' ORDER BY c.account_id, c.version
```
R2: full paginated listing of prefix `accounts/` in the CV bucket (all objects, per_page 1000, cursor), compared by key and size; any key absent from the listing is re-checked by an exact-prefix list before it counts as missing. Listing replaces one HEAD per row: 100% of rows covered in ~100 calls instead of ~90k.

## I5: No login is left on a dead (expired/disabled) employer as its only scope while a live counterpart exists

Reason needed: The 9 Dec failure mode: expired .ie scope, live company on .co.uk.

- ie: total 1, pass 1, fail 0
- uk: total 0, pass 0, fail 0

Population SQL (?1 = site, ?2 = now):
```sql
SELECT a.id AS id FROM accounts a WHERE a.status = 'active' AND a.email_norm IS NOT NULL AND EXISTS (SELECT 1 FROM employer_accounts d WHERE d.email_norm = a.email_norm) AND NOT EXISTS (SELECT 1 FROM employer_accounts ea WHERE ea.email_norm = a.email_norm AND ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > ?2))
  AND EXISTS (SELECT 1 FROM employer_accounts d JOIN employers o ON o.id = d.employer_id WHERE d.email_norm = a.email_norm AND o.site = ?1) ORDER BY 1
```
Failure SQL:
```sql
SELECT a.id AS id, 'only_scope_dead_while_live_counterpart_exists' AS why FROM accounts a WHERE a.status = 'active' AND a.email_norm IS NOT NULL AND EXISTS (SELECT 1 FROM employer_accounts d WHERE d.email_norm = a.email_norm) AND NOT EXISTS (SELECT 1 FROM employer_accounts ea WHERE ea.email_norm = a.email_norm AND ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > ?2)) AND EXISTS (SELECT 1 FROM employer_accounts d JOIN employers o ON o.id = d.employer_id JOIN employers h ON h.name_norm = o.name_norm AND h.id <> o.id WHERE d.email_norm = a.email_norm AND o.site = ?1 AND (h.id IN (SELECT employer_id FROM jobs WHERE status = 'live') OR EXISTS (SELECT 1 FROM employer_accounts x WHERE x.employer_id = h.id AND x.status = 'active' AND (x.expires_at IS NULL OR x.expires_at > ?2)))) ORDER BY 1
```

## X1: Every active allow-list row belongs to an email that has an active account

Reason needed: Sessions require an active accounts row (accounts/core.js); an allow-list row alone cannot sign in.

- ie: total 400, pass 400, fail 0
- uk: total 1621, pass 1621, fail 0

Population SQL (?1 = site, ?2 = now):
```sql
SELECT ea.email_norm || '|' || ea.employer_id AS id FROM employer_accounts ea JOIN employers e ON e.id = ea.employer_id WHERE e.site = ?1 AND ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > ?2)
```
Failure SQL:
```sql
SELECT e.id AS id, 'active_scope_row_without_active_account' AS why FROM employer_accounts ea JOIN employers e ON e.id = ea.employer_id
  WHERE e.site = ?1 AND ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > ?2)
  AND NOT EXISTS (SELECT 1 FROM accounts a WHERE a.email_norm = ea.email_norm AND a.status = 'active') ORDER BY 1
```

## X2: Every imported employer profile keeps its allow-list row and points at an existing employer

Reason needed: admin.js carries links forward on re-keying; a dropped row silently removes scope.

- ie: total 419, pass 419, fail 0
- uk: total 1621, pass 1621, fail 0

Population SQL (?1 = site, ?2 = now):
```sql
SELECT s.account_id || '|' || s.source_id AS id FROM account_sources s WHERE s.site = ?1 AND s.kind = 'employer' AND ?2 IS NOT NULL
```
Failure SQL:
```sql
SELECT s.account_id || '#' || s.source_id AS id, 'employer_source_without_allowlist_row' AS why FROM account_sources s JOIN accounts a ON a.id = s.account_id
  WHERE s.site = ?1 AND s.kind = 'employer' AND a.email_norm IS NOT NULL AND ?2 IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM employer_accounts ea WHERE ea.email_norm = a.email_norm AND ea.employer_id = s.employer_id)
UNION ALL
SELECT s.account_id || '#' || s.source_id, 'employer_source_points_at_missing_employer' FROM account_sources s
  WHERE s.site = ?1 AND s.kind = 'employer' AND ?2 IS NOT NULL AND (s.employer_id IS NULL OR NOT EXISTS (SELECT 1 FROM employers e WHERE e.id = s.employer_id))
UNION ALL
SELECT ea.employer_id, 'allowlist_row_points_at_missing_employer' FROM employer_accounts ea
  WHERE ea.employer_id LIKE ?1 || ':%' AND ?2 IS NOT NULL AND NOT EXISTS (SELECT 1 FROM employers e WHERE e.id = ea.employer_id)
ORDER BY 1, 2
```

## X3: Every job belongs to an employer on the same site

Reason needed: EMPLOYER_SCOPE joins employers.site = session site, so a cross-site job is unreachable by its owner.

- ie: total 19512, pass 19512, fail 0
- uk: total 53724, pass 53724, fail 0

Population SQL (?1 = site, ?2 = now):
```sql
SELECT j.id AS id FROM jobs j WHERE j.site = ?1 AND j.employer_id IS NOT NULL AND ?2 IS NOT NULL
```
Failure SQL:
```sql
SELECT j.id AS id, 'job_employer_on_other_site' AS why FROM jobs j JOIN employers e ON e.id = j.employer_id
  WHERE j.site = ?1 AND e.site <> j.site AND ?2 IS NOT NULL ORDER BY 1
```

