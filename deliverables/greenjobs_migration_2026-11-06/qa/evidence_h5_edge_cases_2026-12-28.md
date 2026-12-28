# H5: edge, boundary and negative cases (company, logo, job)

**H5 is not done.** Its condition is "run on staging". No staging write was made. The cases below ran against the same release (b8b27b56) inside a local test copy, not on staging.

## 1. Staging (28 Dec 2026, 10:22-10:28 UTC): reads only

| Case | Expected | Got | Result |
|---|---|---|---|
| /api/health, 4 staging hosts | 200 and says it is staging | 200, ok, release b8b27b56, D1 migrated; no environment field | FAIL (precondition of the brief) |
| 3 staff paths without a session, 2 pages.dev boards (6 GETs) | refused | 302 to the Access login | PASS |
| the same, 2 workers.dev hosts (6 GETs) | refused | 401 unauthenticated | PASS |
| every company, logo and job write | see section 3 | not run | NOT RUN |

Why not run: health does not name the environment; GREENJOBS_STAGING_GJ_ACCESS_CLIENT_SECRET is not set here (its ID is); and a service token gets 403 on company create, edit, disable, enable and logo by design (index.js:152, 347-361), so those need a signed-in staff person.

Created on staging: nothing. Left on staging: nothing. Mail sent: none.

## 2. Failures, local run (all repeat on repo HEAD fb1d2c76)

| # | Severity | Defect | Exact answer | Where |
|---|---|---|---|---|
| 1 | High | A disabled company's job can be put live again by editing the job. New jobs are refused (409 company_disabled), edits are not | PUT status live: 200, version 2, public page 200 | routes/admin.js:331 (no employer_status check; createJob has it at routes/admin.js:310) |
| 2 | Medium | Double click on Save in the job form posts the job twice, both boards | "Saved. It is on the public board within 5 minutes."; 2 job rows | routes/console.js:546-592 (button not disabled, new key per request); the company form does this right |
| 3 | Medium | Two staff edit one company: the later save silently puts back the first person's old value | 200 + 200; second told "Saved. Changed for ...: contact name, phone." | accounts/companies.js:61-101 (no version check; jobs answer 409 stale_version) |
| 4 | Low | Create form with a 0-byte logo: company created, nothing said about the logo | empty logo message | accounts/admin.js:419-420 (logo.size skips it) |
| 5 | Low | A cut-off PNG (first 40 bytes) is stored as the logo | 200 status stored | routes/logos.js:36-39 (reads the header only) |
| 6 | Low | Salary 0 to 0 is shown publicly as a tag with a zero amount | tag "€0" | render/lib.js:110 |
| 7 | Low, API only | Description with empty HTML and no words is accepted | 201 | validate.js:189 (length counts the markup). The form refuses blank text |
| 8 | Low, API only | sal_min of spaces, or true, is accepted | 201 | validate.js:176 (Number of spaces is 0, of true is 1) |
| 9 | Low, API only | Word tag o:p shows as text on the page | &lt;o:p>Word text pasted here&lt;/o:p> | render/sanitise.js. Pasting into the form is clean |

For 3 to 9 the expected result is my reading of sensible behaviour; the code states no rule. For 1 the rule is in the code comment "a disabled company cannot post" (routes/admin.js:309).

## 3. Local run, release b8b27b56, NOT staging

Real Worker code, SQLite as the database, a memory store for files, a recording mail stub, test keys, clock fixed at 7 Nov 2026. It does not cover the real Access login, D1, R2, the CDN or live rate limits. "At the same time" means parallel requests in one process.

API: 271 rows, 262 PASS, 9 FAIL. Chromium forms, both boards: 56 rows, 50 PASS, 6 FAIL. The 15 failing rows are the 9 defects above. API rows ran on the IE board except those marked UK or both boards.

### API

| Group | Case | Expected (code file:line) | Got | Result |
|---|---|---|---|---|
| create | valid | 201/200 created (register.js:637) | 201 {"status":"created","replayed":false,"employer_id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f","account_id":"acct:2e6527192367c8cc576af26c","linked_existing":false,"job_ | PASS |
| create | company_name empty | 400 [company_name] (register.js:598) | 400 {"error":"invalid_input","fields":["company_name"]} | PASS |
| create | company_name whitespace | 400 [company_name] (register.js:598) | 400 {"error":"invalid_input","fields":["company_name"]} | PASS |
| create | company_name missing | 400 [company_name] (register.js:598) | 400 {"error":"invalid_input","fields":["company_name"]} | PASS |
| create | company_name number | 400 [company_name] (register.js:598) | 400 {"error":"invalid_input","fields":["company_name"]} | PASS |
| create | website empty | 400 [website] (register.js:598) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| create | website whitespace | 400 [website] (register.js:598) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| create | website missing | 400 [website] (register.js:598) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| create | website number | 400 [website] (register.js:598) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| create | contact_name empty | 400 [contact_name] (register.js:598) | 400 {"error":"invalid_input","fields":["contact_name"]} | PASS |
| create | contact_name whitespace | 400 [contact_name] (register.js:598) | 400 {"error":"invalid_input","fields":["contact_name"]} | PASS |
| create | contact_name missing | 400 [contact_name] (register.js:598) | 400 {"error":"invalid_input","fields":["contact_name"]} | PASS |
| create | contact_name number | 400 [contact_name] (register.js:598) | 400 {"error":"invalid_input","fields":["contact_name"]} | PASS |
| create | contact_email empty | 400 [contact_email] (register.js:598) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | contact_email whitespace | 400 [contact_email] (register.js:598) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | contact_email missing | 400 [contact_email] (register.js:598) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | contact_email number | 400 [contact_email] (register.js:598) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | phone empty | 400 [phone] (register.js:598) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| create | phone whitespace | 400 [phone] (register.js:598) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| create | phone missing | 400 [phone] (register.js:598) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| create | phone number | 400 [phone] (register.js:598) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| create | ticket empty | 400 [ticket] (register.js:598) | 400 {"error":"invalid_input","fields":["ticket"]} | PASS |
| create | ticket whitespace | 400 [ticket] (register.js:598) | 400 {"error":"invalid_input","fields":["ticket"]} | PASS |
| create | ticket missing | 400 [ticket] (register.js:598) | 400 {"error":"invalid_input","fields":["ticket"]} | PASS |
| create | ticket number | 400 [ticket] (register.js:598) | 400 {"error":"invalid_input","fields":["ticket"]} | PASS |
| create | company_name = "&lt;script>alert(1)&lt;/script>" | 400 [company_name] (register.js:527,598) | 400 {"error":"invalid_input","fields":["company_name"]} | PASS |
| create | company_name = "&lt;b&gt;" | 400 [company_name] (register.js:527,598) | 400 {"error":"invalid_input","fields":["company_name"]} | PASS |
| create | company_name = "javascript:alert(1)" | 400 [company_name] (register.js:527,598) | 400 {"error":"invalid_input","fields":["company_name"]} | PASS |
| create | company_name = "a‮b" | 400 [company_name] (register.js:527,598) | 400 {"error":"invalid_input","fields":["company_name"]} | PASS |
| create | company_name = "a\nBcc: x@y.z" | 400 [company_name] (register.js:527,598) | 400 {"error":"invalid_input","fields":["company_name"]} | PASS |
| create | website = "&lt;script>alert(1)&lt;/script>" | 400 [website] (register.js:527,598) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| create | website = "&lt;b&gt;" | 400 [website] (register.js:527,598) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| create | website = "javascript:alert(1)" | 400 [website] (register.js:527,598) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| create | website = "a‮b" | 400 [website] (register.js:527,598) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| create | website = "a\nBcc: x@y.z" | 400 [website] (register.js:527,598) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| create | contact_name = "&lt;script>alert(1)&lt;/script>" | 400 [contact_name] (register.js:527,598) | 400 {"error":"invalid_input","fields":["contact_name"]} | PASS |
| create | contact_name = "&lt;b&gt;" | 400 [contact_name] (register.js:527,598) | 400 {"error":"invalid_input","fields":["contact_name"]} | PASS |
| create | contact_name = "javascript:alert(1)" | 400 [contact_name] (register.js:527,598) | 400 {"error":"invalid_input","fields":["contact_name"]} | PASS |
| create | contact_name = "a‮b" | 400 [contact_name] (register.js:527,598) | 400 {"error":"invalid_input","fields":["contact_name"]} | PASS |
| create | contact_name = "a\nBcc: x@y.z" | 400 [contact_name] (register.js:527,598) | 400 {"error":"invalid_input","fields":["contact_name"]} | PASS |
| create | contact_email = "&lt;script>alert(1)&lt;/script>" | 400 [contact_email] (register.js:527,598) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | contact_email = "&lt;b&gt;" | 400 [contact_email] (register.js:527,598) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | contact_email = "javascript:alert(1)" | 400 [contact_email] (register.js:527,598) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | contact_email = "a‮b" | 400 [contact_email] (register.js:527,598) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | contact_email = "a\nBcc: x@y.z" | 400 [contact_email] (register.js:527,598) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | phone = "&lt;script>alert(1)&lt;/script>" | 400 [phone] (register.js:527,598) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| create | phone = "&lt;b&gt;" | 400 [phone] (register.js:527,598) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| create | phone = "javascript:alert(1)" | 400 [phone] (register.js:527,598) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| create | phone = "a‮b" | 400 [phone] (register.js:527,598) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| create | phone = "a\nBcc: x@y.z" | 400 [phone] (register.js:527,598) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| create | ticket = "&lt;script>alert(1)&lt;/script>" | 400 [ticket] (register.js:527,598) | 400 {"error":"invalid_input","fields":["ticket"]} | PASS |
| create | ticket = "&lt;b&gt;" | 400 [ticket] (register.js:527,598) | 400 {"error":"invalid_input","fields":["ticket"]} | PASS |
| create | ticket = "javascript:alert(1)" | 400 [ticket] (register.js:527,598) | 400 {"error":"invalid_input","fields":["ticket"]} | PASS |
| create | ticket = "a‮b" | 400 [ticket] (register.js:527,598) | 400 {"error":"invalid_input","fields":["ticket"]} | PASS |
| create | ticket = "a\nBcc: x@y.z" | 400 [ticket] (register.js:527,598) | 400 {"error":"invalid_input","fields":["ticket"]} | PASS |
| create | company_name at max 200 | created (register.js:517) | 201 {"status":"created","replayed":false,"employer_id":"ie:gj:1ff64abe-0c4b-48f0-a4cc-f05b0ff5578f","account_id":"acct:a0c4d0ea701716cddecc3e2a","linked_existing":false,"job_ | PASS |
| create | company_name at 201 | 400 [company_name] (register.js:517) | 400 {"error":"invalid_input","fields":["company_name"]} | PASS |
| create | website at max 200 | created (register.js:183,517) | 201 {"status":"created","replayed":false,"employer_id":"ie:gj:43e57f27-9641-45a1-8ac5-031215dec0b2","account_id":"acct:fb15649a957daf2d0c5bdf46","linked_existing":false,"job_ | PASS |
| create | website at 201 | 400 [website] (register.js:183,517) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| create | contact_name at max 120 | created (register.js:191,517) | 201 {"status":"created","replayed":false,"employer_id":"ie:gj:f5dfc784-0ead-4a8f-9cae-7187fb227577","account_id":"acct:562cc307a7ce7d6b8902f4eb","linked_existing":false,"job_ | PASS |
| create | contact_name at 121 | 400 [contact_name] (register.js:191,517) | 400 {"error":"invalid_input","fields":["contact_name"]} | PASS |
| create | ticket at max 64 | created (accounts/admin.js:28) | 201 {"status":"created","replayed":false,"employer_id":"ie:gj:2bcd8682-292f-4008-a1fd-0a0c9d7d6557","account_id":"acct:c113322cb7c039e37773b5cc","linked_existing":false,"job_ | PASS |
| create | ticket at 65 | 400 [ticket] (accounts/admin.js:28) | 400 {"error":"invalid_input","fields":["ticket"]} | PASS |
| create | phone at max 20 | created (register.js:520) | 201 {"status":"created","replayed":false,"employer_id":"ie:gj:8fb3bc24-576d-4837-abad-36b7343501f4","account_id":"acct:cc97ebc55a8ce73afe18a1b6","linked_existing":false,"job_ | PASS |
| create | phone at 21 | 400 [phone] (register.js:520) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| create | contact_email 254 chars | created (validate.js:50) | 201 {"status":"created","replayed":false,"employer_id":"ie:gj:e203b89d-7abb-401e-b468-a339a4dc634f","account_id":"acct:7e714000c56a229e23e5d618","linked_existing":false,"job_ | PASS |
| create | contact_email 255 chars | 400 [contact_email] (validate.js:50) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | company_name 1 char | 400 (register.js:601) | 400 {"error":"invalid_input","fields":["company_name"]} | PASS |
| create | contact_email a@b | 400 (validate.js:40) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | contact_email no-at.example | 400 (validate.js:40) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | contact_email a..b@x.example | 400 (validate.js:40) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | contact_email a b@x.example | 400 (validate.js:40) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | contact_email a@x.example,b@y.example | 400 (validate.js:40) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| create | phone 123456 | 400 (register.js:520) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| create | phone phone12345 | 400 (register.js:520) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| create | phone ------- | 400 (register.js:520) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| create | phone +353 21x123 | 400 (register.js:520) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| create | website ftp://x.example | 400 (validate.js:113) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| create | website https://nodot | 400 (validate.js:113) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| create | website https://u:p@x.example | 400 (validate.js:113) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| create | website not a url | 400 (validate.js:113) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| create | job_credits -1 | 400 (register.js:648) | 400 {"error":"invalid_input","fields":["job_credits"]} | PASS |
| create | job_credits 1001 | 400 (register.js:648) | 400 {"error":"invalid_input","fields":["job_credits"]} | PASS |
| create | job_credits 1.5 | 400 (register.js:648) | 400 {"error":"invalid_input","fields":["job_credits"]} | PASS |
| create | job_credits "5" | 400 (register.js:648) | 400 {"error":"invalid_input","fields":["job_credits"]} | PASS |
| create | job_credits null | 400 (register.js:648) | 400 {"error":"invalid_input","fields":["job_credits"]} | PASS |
| create | job_credits 0 | created (register.js:648) | 201 {"status":"created","replayed":false,"employer_id":"ie:gj:dcd138c0-dc6e-4056-a7b3-13384c12291b","account_id":"acct:06a0823969873f520c6e9dc2","linked_existing":false,"job_ | PASS |
| create | job_credits 1000 | created (register.js:648) | 201 {"status":"created","replayed":false,"employer_id":"ie:gj:c920a9ff-9c75-42ab-b448-de2ed3b772a8","account_id":"acct:8de2967f22f9a75efb135ee6","linked_existing":false,"job_ | PASS |
| create | unicode name kept exactly | created, stored as sent (register.js:601) | 201 {"status":"created","replayed":false,"employer_id":"ie:gj:0d516b04-bdef-4d9a-ae57-e9cf8e8bdb81","account_id":"acct:4c0eab4e37478c67b4bc50e0","linked_existing":false,"job_ stored=ZZ H5 test Éire Ænergy 風力 🌱 | PASS |
| create | duplicate name "ZZ H5 TEST COMPANY 1" | 409 company_exists (register.js:618) | 409 {"error":"company_exists","match":"name","employer":{"id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f","name":"ZZ H5 test Company 1","website":"https://zz-h5-1.example/"} | PASS |
| create | duplicate name "  ZZ H5 test Company 1  " | 409 company_exists (register.js:618) | 409 {"error":"company_exists","match":"name","employer":{"id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f","name":"ZZ H5 test Company 1","website":"https://zz-h5-1.example/"} | PASS |
| create | duplicate name "ZZ H5 test Company 1 Ltd." | 409 company_exists (register.js:618) | 409 {"error":"company_exists","match":"name","employer":{"id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f","name":"ZZ H5 test Company 1","website":"https://zz-h5-1.example/"} | PASS |
| create | duplicate website host, other case/www | 409 company_exists (register.js:561,620) | 409 {"error":"company_exists","match":"domain","employer":{"id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f","name":"ZZ H5 test Company 1","website":"https://zz-h5-1.example/ | PASS |
| create | contact email already in use, same board | 409 email_in_use (register.js:687) | 409 {"error":"email_in_use","employer_id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f"} | PASS |
| create | double submit, same key, at the same time | 1 row; second replayed or refused (register.js:655,725) | 409 {"error":"email_in_use","employer_id":"ie:gj:567111ba-e55c-45bf-be80-0eeb8deb87bf"} \| 201 {"status":"created","replayed":false,"employer_id":"ie:gj:567111ba-e55c-45bf-be80-0eeb8deb87bf","account_id":"acct:f2d57c886971a04ff260 | PASS |
| create | later resend, same key | 200 replayed, no row (register.js:657) | 200 {"status":"created","replayed":true,"employer_id":"ie:gj:567111ba-e55c-45bf-be80-0eeb8deb87bf","account_id":"acct:f2d57c886971a04ff2605675","job_credits":1,"mail":null} | PASS |
| create | double submit, different keys, at the same time | 1 row, other 409 (register.js:699,726) | 201 {"status":"created","replayed":false,"employer_id":"ie:gj:57ec25fb-df91-48b7-9f28-5c41b75d2e40","account_id":"acct:17e2aeed2be3c00624e38d6a","linked_existing":false,"job_ \| 409 {"error":"company_exists","match":"name","employ | PASS |
| create | same name on the UK board | created (duplicate rule is per board) (register.js:618) | 201 {"status":"created","replayed":false,"employer_id":"uk:gj:47f1d3fd-ef30-4416-b61b-59dbaf32f909","account_id":"acct:ea172b87acfcae349df55d66","linked_existing":false,"job_ | PASS |
| access | POST /api/admin/accounts/create-company: no session | 401 unauthenticated, nothing written (index.js:329-334, auth.js) | 401 {"error":"unauthenticated"} | PASS |
| access | POST /api/admin/accounts/create-company: no Origin | 403 csrf, nothing written (index.js:329-334, auth.js) | 403 {"error":"csrf"} | PASS |
| access | POST /api/admin/accounts/create-company: foreign Origin | 403 csrf, nothing written (index.js:329-334, auth.js) | 403 {"error":"csrf"} | PASS |
| access | POST /api/admin/accounts/create-company: text/plain | 415 unsupported_media_type, nothing written (index.js:329-334, auth.js) | 415 {"error":"unsupported_media_type"} | PASS |
| access | POST /api/admin/accounts/create-company: no Idempotency-Key | 400 idempotency_key_required, nothing written (index.js:329-334, auth.js) | 400 {"error":"idempotency_key_required"} | PASS |
| access | POST /api/admin/accounts/create-company: non-staff email | 403 , nothing written (index.js:329-334, auth.js) | 403 {"error":"forbidden"} | PASS |
| access | PUT /api/admin/companies/&lt;id>: no session | 401 unauthenticated, nothing written (index.js:329-334, auth.js) | 401 {"error":"unauthenticated"} | PASS |
| access | PUT /api/admin/companies/&lt;id>: no Origin | 403 csrf, nothing written (index.js:329-334, auth.js) | 403 {"error":"csrf"} | PASS |
| access | PUT /api/admin/companies/&lt;id>: foreign Origin | 403 csrf, nothing written (index.js:329-334, auth.js) | 403 {"error":"csrf"} | PASS |
| access | PUT /api/admin/companies/&lt;id>: text/plain | 415 unsupported_media_type, nothing written (index.js:329-334, auth.js) | 415 {"error":"unsupported_media_type"} | PASS |
| access | PUT /api/admin/companies/&lt;id>: no Idempotency-Key | 400 idempotency_key_required, nothing written (index.js:329-334, auth.js) | 400 {"error":"idempotency_key_required"} | PASS |
| access | PUT /api/admin/companies/&lt;id>: non-staff email | 403 , nothing written (index.js:329-334, auth.js) | 403 {"error":"forbidden"} | PASS |
| access | POST /api/admin/companies/&lt;id>/disable: no session | 401 unauthenticated, nothing written (index.js:329-334, auth.js) | 401 {"error":"unauthenticated"} | PASS |
| access | POST /api/admin/companies/&lt;id>/disable: no Origin | 403 csrf, nothing written (index.js:329-334, auth.js) | 403 {"error":"csrf"} | PASS |
| access | POST /api/admin/companies/&lt;id>/disable: foreign Origin | 403 csrf, nothing written (index.js:329-334, auth.js) | 403 {"error":"csrf"} | PASS |
| access | POST /api/admin/companies/&lt;id>/disable: text/plain | 415 unsupported_media_type, nothing written (index.js:329-334, auth.js) | 415 {"error":"unsupported_media_type"} | PASS |
| access | POST /api/admin/companies/&lt;id>/disable: no Idempotency-Key | 400 idempotency_key_required, nothing written (index.js:329-334, auth.js) | 400 {"error":"idempotency_key_required"} | PASS |
| access | POST /api/admin/companies/&lt;id>/disable: non-staff email | 403 , nothing written (index.js:329-334, auth.js) | 403 {"error":"forbidden"} | PASS |
| access | POST /api/admin/companies/&lt;id>/enable: no session | 401 unauthenticated, nothing written (index.js:329-334, auth.js) | 401 {"error":"unauthenticated"} | PASS |
| access | POST /api/admin/companies/&lt;id>/enable: no Origin | 403 csrf, nothing written (index.js:329-334, auth.js) | 403 {"error":"csrf"} | PASS |
| access | POST /api/admin/companies/&lt;id>/enable: foreign Origin | 403 csrf, nothing written (index.js:329-334, auth.js) | 403 {"error":"csrf"} | PASS |
| access | POST /api/admin/companies/&lt;id>/enable: text/plain | 415 unsupported_media_type, nothing written (index.js:329-334, auth.js) | 415 {"error":"unsupported_media_type"} | PASS |
| access | POST /api/admin/companies/&lt;id>/enable: no Idempotency-Key | 400 idempotency_key_required, nothing written (index.js:329-334, auth.js) | 400 {"error":"idempotency_key_required"} | PASS |
| access | POST /api/admin/companies/&lt;id>/enable: non-staff email | 403 , nothing written (index.js:329-334, auth.js) | 403 {"error":"forbidden"} | PASS |
| access | POST /api/admin/employers/&lt;id>/logo: no session | 401 unauthenticated, nothing written (index.js:329-334, auth.js) | 401 {"error":"unauthenticated"} | PASS |
| access | POST /api/admin/employers/&lt;id>/logo: no Origin | 403 csrf, nothing written (index.js:329-334, auth.js) | 403 {"error":"csrf"} | PASS |
| access | POST /api/admin/employers/&lt;id>/logo: foreign Origin | 403 csrf, nothing written (index.js:329-334, auth.js) | 403 {"error":"csrf"} | PASS |
| access | POST /api/admin/employers/&lt;id>/logo: text/plain | 415 unsupported_media_type, nothing written (index.js:329-334, auth.js) | 415 {"error":"unsupported_media_type"} | PASS |
| access | POST /api/admin/employers/&lt;id>/logo: no Idempotency-Key | 400 idempotency_key_required, nothing written (index.js:329-334, auth.js) | 400 {"error":"idempotency_key_required"} | PASS |
| access | POST /api/admin/employers/&lt;id>/logo: non-staff email | 403 , nothing written (index.js:329-334, auth.js) | 403 {"error":"forbidden"} | PASS |
| access | POST /api/admin/jobs: no session | 401 unauthenticated, nothing written (index.js:329-334, auth.js) | 401 {"error":"unauthenticated"} | PASS |
| access | POST /api/admin/jobs: no Origin | 403 csrf, nothing written (index.js:329-334, auth.js) | 403 {"error":"csrf"} | PASS |
| access | POST /api/admin/jobs: foreign Origin | 403 csrf, nothing written (index.js:329-334, auth.js) | 403 {"error":"csrf"} | PASS |
| access | POST /api/admin/jobs: text/plain | 415 unsupported_media_type, nothing written (index.js:329-334, auth.js) | 415 {"error":"unsupported_media_type"} | PASS |
| access | POST /api/admin/jobs: no Idempotency-Key | 400 idempotency_key_required, nothing written (index.js:329-334, auth.js) | 400 {"error":"idempotency_key_required"} | PASS |
| access | POST /api/admin/jobs: non-staff email | 403 , nothing written (index.js:329-334, auth.js) | 403 {"error":"forbidden"} | PASS |
| access | POST /api/admin/accounts/create-company: service token | 403 (index.js:152,347-361) | 403 {"error":"forbidden"} | PASS |
| access | PUT /api/admin/companies/&lt;id>: service token | 403 (index.js:152,347-361) | 403 {"error":"forbidden"} | PASS |
| access | POST /api/admin/companies/&lt;id>/disable: service token | 403 (index.js:152,347-361) | 403 {"error":"forbidden"} | PASS |
| access | POST /api/admin/companies/&lt;id>/enable: service token | 403 (index.js:152,347-361) | 403 {"error":"forbidden"} | PASS |
| access | POST /api/admin/employers/&lt;id>/logo: service token | 403 (index.js:152,347-361) | 403 {"error":"forbidden"} | PASS |
| access | IE company on the UK board: PUT /api/admin/companies/&lt;id> | 404 (logo: 400 invalid_employer_id) (index.js:362, logos.js:117) | 404 {"error":"not_found"} | PASS |
| access | IE company on the UK board: POST /api/admin/companies/&lt;id>/disable | 404 (logo: 400 invalid_employer_id) (index.js:362, logos.js:117) | 404 {"error":"not_found"} | PASS |
| access | IE company on the UK board: POST /api/admin/companies/&lt;id>/enable | 404 (logo: 400 invalid_employer_id) (index.js:362, logos.js:117) | 404 {"error":"not_found"} | PASS |
| access | IE company on the UK board: POST /api/admin/employers/&lt;id>/logo | 404 (logo: 400 invalid_employer_id) (index.js:362, logos.js:117) | 400 {"error":"invalid_employer_id"} | PASS |
| edit | save with no change | saved, changed [] (companies.js:78) | 200 {"status":"saved","replayed":false,"changed":[],"company":{"id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f","name":"ZZ H5 test Company 1","website":"https://zz-h5-1.exam | PASS |
| edit | change contact | saved (companies.js:87) | 200 {"status":"saved","replayed":false,"changed":["contact_name"],"company":{"id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f","name":"ZZ H5 test Company 1","website":"https: | PASS |
| edit | company_name = "" | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["company_name"]} | PASS |
| edit | company_name = "   " | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["company_name"]} | PASS |
| edit | company_name = "&lt;img src=x onerror=1>" | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["company_name"]} | PASS |
| edit | website = "" | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| edit | website = "   " | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| edit | website = "&lt;img src=x onerror=1>" | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["website"]} | PASS |
| edit | contact_name = "" | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["contact_name"]} | PASS |
| edit | contact_name = "   " | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["contact_name"]} | PASS |
| edit | contact_name = "&lt;img src=x onerror=1>" | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["contact_name"]} | PASS |
| edit | contact_email = "" | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| edit | contact_email = "   " | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| edit | contact_email = "&lt;img src=x onerror=1>" | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["contact_email"]} | PASS |
| edit | phone = "" | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| edit | phone = "   " | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| edit | phone = "&lt;img src=x onerror=1>" | 400 (companies.js:66) | 400 {"error":"invalid_input","fields":["phone"]} | PASS |
| edit | another company's name, other case | 409 (companies.js:74) | 409 {"error":"company_exists","match":"name","employer":{"id":"ie:gj:0d516b04-bdef-4d9a-ae57-e9cf8e8bdb81","name":"ZZ H5 test Éire Ænergy 風力 🌱","website":"https://zz-h5-89.e | PASS |
| edit | own name, other case | saved (register.js:618) | 200 {"status":"saved","replayed":false,"changed":["name","contact_name"],"company":{"id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f","name":"ZZ H5 TEST COMPANY 1","website": | PASS |
| edit | unknown company | 404 (companies.js:70) | 404 {"error":"not_found"} | PASS |
| edit | two staff edits at the same time, different fields | no silent loss: both kept, or one answered 409 (companies.js:61-101 (no version check; jobs have one at routes/admin.js:331)) | 200+200; stored {"contact_name":"Test Person","phone":"+353219999999"} | FAIL |
| job | valid, live, on the public page | 201 and page 200 (routes/admin.js:258) | 201, page 200 | PASS |
| job | title "" | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["title"]} | PASS |
| job | title "  " | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["title"]} | PASS |
| job | title "xx" | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["title"]} | PASS |
| job | title at max 160 | 201 (validate.js:189) | 201 {"id":"ie:gj:8507e60b-f5ac-408a-9a17-89f180fad3ef","ids":["ie:gj:8507e60b-f5ac-408a-9a17-89f180fad3ef"],"urls":["/ie/jobs/gj-8507e60b-f5ac-408a-9a17-89f180fad3ef/"],"vers | PASS |
| job | title at 161 | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["title"]} | PASS |
| job | employer "" | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["employer"]} | PASS |
| job | employer "  " | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["employer"]} | PASS |
| job | employer at max 200 | 201 (validate.js:189) | 201 {"id":"ie:gj:05b409e9-0ec1-4cd2-a474-321f2c3ff006","ids":["ie:gj:05b409e9-0ec1-4cd2-a474-321f2c3ff006"],"urls":["/ie/jobs/gj-05b409e9-0ec1-4cd2-a474-321f2c3ff006/"],"vers | PASS |
| job | employer at 201 | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["employer"]} | PASS |
| job | location "" | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["location"]} | PASS |
| job | location "  " | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["location"]} | PASS |
| job | location at max 120 | 201 (validate.js:189) | 201 {"id":"ie:gj:a5740f23-880a-452d-83eb-e86a1d42d947","ids":["ie:gj:a5740f23-880a-452d-83eb-e86a1d42d947"],"urls":["/ie/jobs/gj-a5740f23-880a-452d-83eb-e86a1d42d947/"],"vers | PASS |
| job | location at 121 | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["location"]} | PASS |
| job | description "" | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["description"]} | PASS |
| job | description "  " | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["description"]} | PASS |
| job | description "xxxxxxxxxxxxxxxxxxx" | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["description"]} | PASS |
| job | description at max 20000 | 201 (validate.js:189) | 201 {"id":"ie:gj:1cc17452-6980-4c27-aac5-889ec1f98f72","ids":["ie:gj:1cc17452-6980-4c27-aac5-889ec1f98f72"],"urls":["/ie/jobs/gj-1cc17452-6980-4c27-aac5-889ec1f98f72/"],"vers | PASS |
| job | description at 20001 | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["description"]} | PASS |
| job | summary at max 300 | 201 (validate.js:189) | 201 {"id":"ie:gj:1598a72b-62e6-4fc0-afed-0e2d57f50c00","ids":["ie:gj:1598a72b-62e6-4fc0-afed-0e2d57f50c00"],"urls":["/ie/jobs/gj-1598a72b-62e6-4fc0-afed-0e2d57f50c00/"],"vers | PASS |
| job | summary at 301 | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["summary"]} | PASS |
| job | sal_text at max 120 | 201 (validate.js:189) | 201 {"id":"ie:gj:a15ee449-c95d-4a6e-b81c-81e3d14e7e43","ids":["ie:gj:a15ee449-c95d-4a6e-b81c-81e3d14e7e43"],"urls":["/ie/jobs/gj-a15ee449-c95d-4a6e-b81c-81e3d14e7e43/"],"vers | PASS |
| job | sal_text at 121 | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["sal_text"]} | PASS |
| job | body over 64 KB | 413 (admin.js:17) | 413 {"error":"payload_too_large"} | PASS |
| job | HTML/script in title | accepted, never raw on job page or list (validate.js escapeHtml) | 201; raw on page false, raw on list false, page 200, list 200 | PASS |
| job | HTML/script in employer | accepted, never raw on job page or list (validate.js escapeHtml) | 201; raw on page false, raw on list false, page 200, list 200 | PASS |
| job | HTML/script in location | accepted, never raw on job page or list (validate.js escapeHtml) | 201; raw on page false, raw on list false, page 200, list 200 | PASS |
| job | HTML/script in summary | accepted, never raw on job page or list (validate.js escapeHtml) | 201; raw on page false, raw on list false, page 200, list 200 | PASS |
| job | HTML/script in sal_text | accepted, never raw on job page or list (validate.js escapeHtml) | 201; raw on page false, raw on list false, page 200, list 200 | PASS |
| job | HTML/script in description | accepted, never raw on job page or list (validate.js escapeHtml) | 201; raw on page false, raw on list false, page 200, list 200 | PASS |
| job | pasted Word markup | 201; words kept, no Mso/xml on page (render/sanitise.js) | 201; Mso true, words true; seen: me="description" content="&lt;o:p&gt;Word text pasted here&lt;/o:p&gt; Se \|\| "og:description" content="&lt;o:p&gt;Word text pasted here&lt;/o:p&gt; Se \|\| b","description":"\u003cp>&lt;o:p>Word  | FAIL |
| job | description of empty HTML only | 400 (no visible text) (validate.js:189 min 20 counts markup) | 201 {"id":"ie:gj:865746d9-aecc-458f-b101-2de3e341823f","ids":["ie:gj:865746d9-aecc-458f-b101-2de3e341823f"],"urls":["/ie/jobs/gj-865746d9-aecc-458f-b101-2de3e341823f/"],"vers | FAIL |
| job | closing "2026-11-06" (today 2026-11-07) | 400 (validate.js:189 closing) | 400 {"error":"invalid_input","fields":["closing"]} | PASS |
| job | closing "2026-11-07" (today 2026-11-07) | 201 (validate.js:189 closing) | 201 {"id":"ie:gj:c9daa5a4-b5e5-477f-9ab7-c469dbcf5ac1","ids":["ie:gj:c9daa5a4-b5e5-477f-9ab7-c469dbcf5ac1"],"urls":["/ie/jobs/gj-c9daa5a4-b5e5-477f-9ab7-c469dbcf5ac1/"],"vers | PASS |
| job | closing today is still public today | 200 (live.js) | 200 | PASS |
| job | closing "" (today 2026-11-07) | 201 (validate.js:189 closing) | 201 {"id":"ie:gj:d5f6ac37-db59-4d1e-a72c-14567b909fdf","ids":["ie:gj:d5f6ac37-db59-4d1e-a72c-14567b909fdf"],"urls":["/ie/jobs/gj-d5f6ac37-db59-4d1e-a72c-14567b909fdf/"],"vers | PASS |
| job | closing undefined (today 2026-11-07) | 201 (validate.js:189 closing) | 201 {"id":"ie:gj:9a7301f1-6b3a-4931-9de5-74f363f6b5dc","ids":["ie:gj:9a7301f1-6b3a-4931-9de5-74f363f6b5dc"],"urls":["/ie/jobs/gj-9a7301f1-6b3a-4931-9de5-74f363f6b5dc/"],"vers | PASS |
| job | closing "2027-11-07" (today 2026-11-07) | 201 (validate.js:189 closing) | 201 {"id":"ie:gj:c01cbdb6-1e76-4f66-9fab-e0264fa00434","ids":["ie:gj:c01cbdb6-1e76-4f66-9fab-e0264fa00434"],"urls":["/ie/jobs/gj-c01cbdb6-1e76-4f66-9fab-e0264fa00434/"],"vers | PASS |
| job | closing "2027-11-08" (today 2026-11-07) | 400 (validate.js:189 closing) | 400 {"error":"invalid_input","fields":["closing"]} | PASS |
| job | closing "2026-02-30" (today 2026-11-07) | 400 (validate.js:189 closing) | 400 {"error":"invalid_input","fields":["closing"]} | PASS |
| job | closing "soon" (today 2026-11-07) | 400 (validate.js:189 closing) | 400 {"error":"invalid_input","fields":["closing"]} | PASS |
| job | {"sal_min":50000,"sal_max":40000} | 400 (validate.js:176, validate.js:189) | 400 {"error":"invalid_input","fields":["sal_max"]} | PASS |
| job | {"sal_min":-1} | 400 (validate.js:176, validate.js:189) | 400 {"error":"invalid_input","fields":["sal_min"]} | PASS |
| job | {"sal_min":0,"sal_max":0} | 201 (validate.js:176, validate.js:189) | 201 {"id":"ie:gj:ce60b7ad-b9d4-408c-9934-732db2b5a2f0","ids":["ie:gj:ce60b7ad-b9d4-408c-9934-732db2b5a2f0"],"urls":["/ie/jobs/gj-ce60b7ad-b9d4-408c-9934-732db2b5a2f0/"],"vers | PASS |
| job | salary 0/0 shown on page | no "0" salary shown (render/lib.js:110) | loc" data-loc="ie">Ireland&lt;/span>&lt;span class="tag tag--sal">€0&lt;/span>&lt;/div> | FAIL |
| job | {"sal_max":10000000} | 201 (validate.js:176, validate.js:189) | 201 {"id":"ie:gj:be800480-a8c8-4c9d-acf1-f6eb451a512a","ids":["ie:gj:be800480-a8c8-4c9d-acf1-f6eb451a512a"],"urls":["/ie/jobs/gj-be800480-a8c8-4c9d-acf1-f6eb451a512a/"],"vers | PASS |
| job | {"sal_max":10000001} | 400 (validate.js:176, validate.js:189) | 400 {"error":"invalid_input","fields":["sal_max"]} | PASS |
| job | {"sal_min":1.5} | 400 (validate.js:176, validate.js:189) | 400 {"error":"invalid_input","fields":["sal_min"]} | PASS |
| job | {"sal_min":"abc"} | 400 (validate.js:176, validate.js:189) | 400 {"error":"invalid_input","fields":["sal_min"]} | PASS |
| job | {"sal_min":"   "} | 400 (validate.js:176, validate.js:189) | 201 {"id":"ie:gj:f0b05c03-4373-4a1c-b55e-45f386afdf6d","ids":["ie:gj:f0b05c03-4373-4a1c-b55e-45f386afdf6d"],"urls":["/ie/jobs/gj-f0b05c03-4373-4a1c-b55e-45f386afdf6d/"],"vers | FAIL |
| job | {"sal_min":true} | 400 (validate.js:176, validate.js:189) | 201 {"id":"ie:gj:ce84dcdc-7514-47d1-8ca5-e639e003af18","ids":["ie:gj:ce84dcdc-7514-47d1-8ca5-e639e003af18"],"urls":["/ie/jobs/gj-ce84dcdc-7514-47d1-8ca5-e639e003af18/"],"vers | FAIL |
| job | {"currency":"USD"} | 400 (validate.js:176, validate.js:189) | 400 {"error":"invalid_input","fields":["currency"]} | PASS |
| job | {"period":"week"} | 400 (validate.js:176, validate.js:189) | 400 {"error":"invalid_input","fields":["period"]} | PASS |
| job | regions [] | 400 (facets.js:33) | 400 {"error":"invalid_input","fields":["regions"]} | PASS |
| job | no region sent | 201 (facets.js:33) | 201 {"id":"ie:gj:8421a2bf-21e7-4c18-9045-e147f7c9d162","ids":["ie:gj:8421a2bf-21e7-4c18-9045-e147f7c9d162"],"urls":["/ie/jobs/gj-8421a2bf-21e7-4c18-9045-e147f7c9d162/"],"vers | PASS |
| job | 10 regions | 201 (facets.js:33) | 201 {"id":"ie:gj:d0231577-d6f3-4f50-8c15-1ffe660a76eb","ids":["ie:gj:d0231577-d6f3-4f50-8c15-1ffe660a76eb"],"urls":["/ie/jobs/gj-d0231577-d6f3-4f50-8c15-1ffe660a76eb/"],"vers | PASS |
| job | 11 regions | 400 (facets.js:33) | 400 {"error":"invalid_input","fields":["regions"]} | PASS |
| job | same region twice | 400 (facets.js:33) | 400 {"error":"invalid_input","fields":["regions"]} | PASS |
| job | unknown region | 400 (facets.js:33) | 400 {"error":"invalid_input","fields":["regions"]} | PASS |
| job | UK region on IE | 400 (facets.js:33) | 400 {"error":"invalid_input","fields":["regions"]} | PASS |
| job | no sector | 400 (facets.js:33) | 400 {"error":"invalid_input","fields":["sectors"]} | PASS |
| job | 4 sectors | 400 (facets.js:33) | 400 {"error":"invalid_input","fields":["sectors"]} | PASS |
| job | unknown field | 400 (facets.js:33) | 400 {"error":"unknown_field","fields":["hacker"]} | PASS |
| job | both boards at once | 201, 2 ids, both public (routes/admin.js:258) | 201 {"id":"ie:gj:b5671ceb-dc70-474c-8247-48674d7921b7","ids":["ie:gj:b5671ceb-dc70-474c-8247-48674d7921b7","uk:gj:b5671ceb-dc70-474c-8247-48674d7921b7"],"urls":["/ie/jobs/gj-; pages 200,200 | PASS |
| job | sites [] | 400 (routes/admin.js:258) | 400 {"error":"invalid_input","fields":["sites"]} | PASS |
| job | sites ["ie","ie"] | 400 (routes/admin.js:258) | 400 {"error":"invalid_input","fields":["sites"]} | PASS |
| job | sites ["fr"] | 400 (routes/admin.js:258) | 400 {"error":"invalid_input","fields":["sites"]} | PASS |
| job | sites "ie" | 400 (routes/admin.js:258) | 400 {"error":"invalid_input","fields":["sites"]} | PASS |
| job | double submit, same key | 1 row (routes/admin.js:258) | 201 {"id":"ie:gj:c1ebb8f8-450d-4cd8-833e-410142bee1e7","ids":["ie:gj:c1ebb8f8-450d-4cd8-833e-410142bee1e7"],"urls":["/ie/jobs/gj-c1ebb8f8-450d-4cd8-833e-410142bee1e7/"],"vers \| 201 {"id":"ie:gj:c1ebb8f8-450d-4cd8-833e-410142bee1e | PASS |
| job | IE job read on the UK board | 404 (admin.js parseJobId) | 404 {"error":"not_found"} | PASS |
| job | two job edits at the same time | one 200, one 409 stale_version (routes/admin.js:331) | 200 {"id":"ie:gj:645e8891-18cd-401c-9823-4ba31b9c0f3f","version":2,"url":"/ie/jobs/gj-645e8891-18cd-401c-9823-4ba31b9c0f3f/","urls":["/ie/jobs/gj-645e8891-18cd-401c-9823-4ba3 \| 409 {"error":"stale_version","version":2} | PASS |
| job | {"apply_email":"bad@"} | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["apply_email"]} | PASS |
| job | {"apply_mode":"link","apply_url":"http://x.example"} | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["apply_url"]} | PASS |
| job | {"apply_mode":"link"} | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["apply_url"]} | PASS |
| job | {"apply_mode":"link","apply_url":"javascript:alert(1)"} | 400 (validate.js:189) | 400 {"error":"invalid_input","fields":["apply_url"]} | PASS |
| job | {"apply_mode":"link","apply_url":"https://x.example/a"} | 201 (validate.js:189) | 201 {"id":"ie:gj:e5704003-6632-4b47-b776-f2bdc3a9274f","ids":["ie:gj:e5704003-6632-4b47-b776-f2bdc3a9274f"],"urls":["/ie/jobs/gj-e5704003-6632-4b47-b776-f2bdc3a9274f/"],"vers | PASS |
| disable | disable with 27 live jobs | all closed (companies.js:117) | 200 {"status":"disabled","replayed":false,"already_disabled":false,"jobs_closed":27} | PASS |
| disable | job of a disabled company, public | no longer live (not 200 with an apply form) (live.js) | 410 | PASS |
| disable | disable twice | already_disabled (companies.js:111) | 200 {"status":"disabled","replayed":false,"already_disabled":true,"jobs_closed":0} | PASS |
| disable | new job while disabled | 409 company_disabled (routes/admin.js:258) | 409 {"error":"company_disabled","employer_id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f"} | PASS |
| disable | both boards, disabled on IE only | 409, nothing written (routes/admin.js:258) | 409 {"error":"company_disabled","employer_id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f"} | PASS |
| disable | edit while disabled | saved, still disabled (companies.js:61) | 200 {"status":"saved","replayed":false,"changed":["contact_name"],"company":{"id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f","name":"ZZ H5 test Company 1","website":"https: | PASS |
| disable | draft job of a disabled company set live by job edit | refused: "a disabled company cannot post" (admin.js createJob, companies.js:9) (routes/admin.js:331 (no employer_status check)) | 200 {"id":"ie:gj:ee3506d1-b08a-4d05-9d29-d3527631bbe6","version":2,"url":"/ie/jobs/gj-ee3506d1-b08a-4d05-9d29-d3527631bbe6/","urls":["/ie/jobs/gj-ee3506d1-b08a-4d05-9d29-d352; public page 200; live jobs 1 | FAIL |
| disable | job closed by the disable, reopened by job edit while disabled | refused, as above (routes/admin.js:331) | 200 {"id":"ie:gj:645e8891-18cd-401c-9823-4ba31b9c0f3f","version":4,"url":"/ie/jobs/gj-645e8891-18cd-401c-9823-4ba31b9c0f3f/","urls":["/ie/jobs/gj-645e8891-18cd-401c-9823-4ba3; live jobs 2 | FAIL |
| enable | reopen missing | 400 (companies.js:142) | 400 {"error":"invalid_input","fields":["reopen"]} | PASS |
| enable | enable with reopen, 3 days later | reopens, skips past closing date (companies.js:153-162) | 200 {"status":"enabled","replayed":false,"already_enabled":false,"reopen":true,"reopened":24,"skipped_expired":2,"skipped_changed":1,"not_reopened":0}; expired job closed | PASS |
| enable | enable twice | already_enabled (companies.js:147) | 200 {"status":"enabled","replayed":false,"already_enabled":true,"reopened":0,"skipped_expired":0,"skipped_changed":0} | PASS |
| enable | post after enable | 201 (routes/admin.js:258) | 201 {"id":"ie:gj:f9b405b9-d39b-4e01-b370-54d9c644b75e","ids":["ie:gj:f9b405b9-d39b-4e01-b370-54d9c644b75e"],"urls":["/ie/jobs/gj-f9b405b9-d39b-4e01-b370-54d9c644b75e/"],"vers | PASS |
| disable | two disables at the same time | both 200, company disabled, 0 live (companies.js:117) | 200 {"status":"disabled","replayed":false,"already_disabled":false,"jobs_closed":27} \| 200 {"status":"disabled","replayed":false,"already_disabled":true,"jobs_closed":0} | PASS |
| enable | enable without reopen | 0 reopened (companies.js:157) | 200 {"status":"enabled","replayed":false,"already_enabled":false,"reopen":false,"reopened":0,"skipped_expired":0,"skipped_changed":0,"not_reopened":27} | PASS |
| logo | valid PNG 64x64 | accepted (logos.js:21,117-134) | 200 {"status":"stored","employer_id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f","logo_key":"employer-logos/ie/ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f-7373d93c0cc4bf54-64 | PASS |
| logo | exactly 1 MB | accepted (logos.js:21,117-134) | 200 {"status":"stored","employer_id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f","logo_key":"employer-logos/ie/ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f-5a50f4349b6fd144-64 | PASS |
| logo | 1 MB + 1 byte | 400 logo_too_large, old logo kept (logos.js:21,117-134) | 400 {"error":"logo_too_large"} | PASS |
| logo | 1.5 MB | 400 logo_too_large, old logo kept (logos.js:21,117-134) | 400 {"error":"logo_too_large"} | PASS |
| logo | 0 bytes | 400 invalid_input, old logo kept (logos.js:21,117-134) | 400 {"error":"invalid_input","fields":["image_b64"]} | PASS |
| logo | SVG with script | 400 unsupported_image, old logo kept (logos.js:21,117-134) | 400 {"error":"unsupported_image"} | PASS |
| logo | GIF | 400 unsupported_image, old logo kept (logos.js:21,117-134) | 400 {"error":"unsupported_image"} | PASS |
| logo | HTML named .png | 400 unsupported_image, old logo kept (logos.js:21,117-134) | 400 {"error":"unsupported_image"} | PASS |
| logo | PDF named .png | 400 unsupported_image, old logo kept (logos.js:21,117-134) | 400 {"error":"unsupported_image"} | PASS |
| logo | 15x15 | 400 invalid_dimensions, old logo kept (logos.js:21,117-134) | 400 {"error":"invalid_dimensions","width":15,"height":15,"min":16,"max":4096} | PASS |
| logo | 16x16 | accepted (logos.js:21,117-134) | 200 {"status":"stored","employer_id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f","logo_key":"employer-logos/ie/ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f-3552bb8bf493ba63-16 | PASS |
| logo | 4096x16 | accepted (logos.js:21,117-134) | 200 {"status":"stored","employer_id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f","logo_key":"employer-logos/ie/ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f-3c6df4ef4e5079a1-40 | PASS |
| logo | 4097x16 | 400 invalid_dimensions, old logo kept (logos.js:21,117-134) | 400 {"error":"invalid_dimensions","width":4097,"height":16,"min":16,"max":4096} | PASS |
| logo | PNG header only, cut off | 400 (image cannot be displayed) (logos.js:36-39 (header only is read)) | 200 {"status":"stored","employer_id":"ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f","logo_key":"employer-logos/ie/ie:gj:0be0dedf-efcb-445f-b9fc-b9d37d5d783f-9ff33b16ed661769-64 | FAIL |
| logo | served to the public | 200 image/png, nosniff (logos.js serve) | 200 image/png nosniff | PASS |
| logo | unknown company | 404 (logos.js:120) | 404 {"error":"not_found"} | PASS |
| access | 61st request in a minute from one address | 429 (index.js admin()) | 429 {"error":"rate_limited"} | PASS |

### Chromium

| Group | Case | Expected (code file:line) | Got | Result |
|---|---|---|---|---|
| browser uk | create form: empty form | stopped in the browser, nothing written (accounts/admin.js:280-286, 392-424) | invalid: company_name,website,contact_name,contact_email,phone,job_credits,ticket; rows +0 | PASS |
| browser ie | create form: empty form | stopped in the browser, nothing written (accounts/admin.js:280-286, 392-424) | invalid: company_name,website,contact_name,contact_email,phone,job_credits,ticket; rows +0 | PASS |
| browser uk | create form: script in name | stopped in the browser, nothing written (accounts/admin.js:280-286, 392-424) | invalid: company_name; rows +0 | PASS |
| browser ie | create form: script in name | stopped in the browser, nothing written (accounts/admin.js:280-286, 392-424) | invalid: company_name; rows +0 | PASS |
| browser ie | create form: bad email | stopped in the browser, nothing written (accounts/admin.js:280-286, 392-424) | invalid: contact_email; rows +0 | PASS |
| browser uk | create form: bad email | stopped in the browser, nothing written (accounts/admin.js:280-286, 392-424) | invalid: contact_email; rows +0 | PASS |
| browser ie | create form: bad phone | stopped in the browser, nothing written (accounts/admin.js:280-286, 392-424) | invalid: phone; rows +0 | PASS |
| browser uk | create form: bad phone | stopped in the browser, nothing written (accounts/admin.js:280-286, 392-424) | invalid: phone; rows +0 | PASS |
| browser uk | create form: whitespace-only name | refused with a plain message, nothing written (accounts/admin.js:280-286, 392-424) | Not done: please check these fields (every field is needed, without &lt; > or HTML codes): Company name; rows +0 | PASS |
| browser ie | create form: whitespace-only name | refused with a plain message, nothing written (accounts/admin.js:280-286, 392-424) | Not done: please check these fields (every field is needed, without &lt; > or HTML codes): Company name; rows +0 | PASS |
| browser uk | create form: 250 characters typed in name | field stops at 200 (accounts/admin.js:280-286, 392-424) | 200 | PASS |
| browser ie | create form: 250 characters typed in name | field stops at 200 (accounts/admin.js:280-286, 392-424) | 200 | PASS |
| browser uk | create form: double click on Create | 1 company, plain result (accounts/admin.js:280-286, 392-424) | ZZ H5 test Form has been created with 1 job credit. This is the test site, so no email was sent to the contact. No notification was sent to the GreenJobs team either.; rows +1 | PASS |
| browser ie | create form: double click on Create | 1 company, plain result (accounts/admin.js:280-286, 392-424) | ZZ H5 test Form has been created with 1 job credit. This is the test site, so no email was sent to the contact. No notification was sent to the GreenJobs team either.; rows +1 | PASS |
| browser ie | create form: same name, other case | refused, plain message (accounts/admin.js:280-286, 392-424) | Not done: this company (same name or website) is already on this board, nothing was created. Use Add a colleague: ZZ H5 test Form (ie:gj:70873e8a-cdbf-40c3-9181-0eb30c4c49ad, https://zz-h5-form.example/); rows +0 | PASS |
| browser uk | create form: same name, other case | refused, plain message (accounts/admin.js:280-286, 392-424) | Not done: this company (same name or website) is already on this board, nothing was created. Use Add a colleague: ZZ H5 test Form (uk:gj:0df94dc1-347d-44c5-9914-013ad604e4cf, https://zz-h5-form.example/); rows +0 | PASS |
| browser ie | create form with logo: SVG with script renamed .png | company created, logo refused, both said plainly (accounts/admin.js:280-286, 392-424) | ZZ H5 test Logo 1 has been created with 1 job credit. This is the test site, so no email w \| logo: Logo not saved: that file is not a PNG, JPEG or WebP image. | PASS |
| browser uk | create form with logo: SVG with script renamed .png | company created, logo refused, both said plainly (accounts/admin.js:280-286, 392-424) | ZZ H5 test Logo 1 has been created with 1 job credit. This is the test site, so no email w \| logo: Logo not saved: that file is not a PNG, JPEG or WebP image. | PASS |
| browser ie | create form with logo: 0-byte .png | company created, logo refused, both said plainly (accounts/admin.js:280-286, 392-424) | ZZ H5 test Logo 2 has been created with 1 job credit. This is the test site, so no email w \| logo:  | FAIL |
| browser uk | create form with logo: 0-byte .png | company created, logo refused, both said plainly (accounts/admin.js:280-286, 392-424) | ZZ H5 test Logo 2 has been created with 1 job credit. This is the test site, so no email w \| logo:  | FAIL |
| browser uk | create form with logo: 1x1 PNG | company created, logo refused, both said plainly (accounts/admin.js:280-286, 392-424) | ZZ H5 test Logo 3 has been created with 1 job credit. This is the test site, so no email w \| logo: Logo not saved: the image must be 16 to 4096 pixels a side. | PASS |
| browser ie | create form with logo: 1x1 PNG | company created, logo refused, both said plainly (accounts/admin.js:280-286, 392-424) | ZZ H5 test Logo 3 has been created with 1 job credit. This is the test site, so no email w \| logo: Logo not saved: the image must be 16 to 4096 pixels a side. | PASS |
| browser uk | create form with logo: 1 MB + 1 byte .png | company created, logo refused, both said plainly (accounts/admin.js:280-286, 392-424) | ZZ H5 test Logo 4 has been created with 1 job credit. This is the test site, so no email w \| logo: Logo not saved: the file is over 1 MB. | PASS |
| browser ie | create form with logo: 1 MB + 1 byte .png | company created, logo refused, both said plainly (accounts/admin.js:280-286, 392-424) | ZZ H5 test Logo 4 has been created with 1 job credit. This is the test site, so no email w \| logo: Logo not saved: the file is over 1 MB. | PASS |
| browser uk | edit form: name emptied / bad email | stopped, nothing saved (accounts/companies.js:61-101, 196-200) | company_name,contact_email | PASS |
| browser ie | edit form: name emptied / bad email | stopped, nothing saved (accounts/companies.js:61-101, 196-200) | company_name,contact_email | PASS |
| browser ie | edit form: script in name | refused, plain message, nothing saved (accounts/companies.js:61-101, 196-200) | Not done: please check these fields (every field is needed, without &lt; > or HTML codes): Company name | PASS |
| browser uk | edit form: script in name | refused, plain message, nothing saved (accounts/companies.js:61-101, 196-200) | Not done: please check these fields (every field is needed, without &lt; > or HTML codes): Company name | PASS |
| browser uk | edit form: two staff open it, each changes another field, both save | no silent loss of the first change (accounts/companies.js:61-101, 196-200) | second editor told: Saved. Changed for ZZ H5 test Form: contact name, phone.; stored {"contact_name":"Test Person","phone":"+353219999999"} | FAIL |
| browser ie | edit form: two staff open it, each changes another field, both save | no silent loss of the first change (accounts/companies.js:61-101, 196-200) | second editor told: Saved. Changed for ZZ H5 test Form: contact name, phone.; stored {"contact_name":"Test Person","phone":"+353219999999"} | FAIL |
| browser uk | job form: valid | 1 job row(s) (routes/console.js:221-249, 546-592) | msg: Saved. It is on the public board within 5 minutes.; invalid: title,employer,location,sector1; rows +1 | PASS |
| browser ie | job form: valid | 1 job row(s) (routes/console.js:221-249, 546-592) | msg: Saved. It is on the public board within 5 minutes.; invalid: title,employer,location,sector1; rows +1 | PASS |
| browser uk | job form: title empty | refused, no job row (routes/console.js:221-249, 546-592) | msg: ; invalid: title; rows +0 | PASS |
| browser ie | job form: title empty | refused, no job row (routes/console.js:221-249, 546-592) | msg: ; invalid: title; rows +0 | PASS |
| browser uk | job form: title whitespace | refused, no job row (routes/console.js:221-249, 546-592) | msg: Not saved. Please check: enter a job title of 3 to 160 characters.; invalid: ; rows +0 | PASS |
| browser ie | job form: title whitespace | refused, no job row (routes/console.js:221-249, 546-592) | msg: Not saved. Please check: enter a job title of 3 to 160 characters.; invalid: ; rows +0 | PASS |
| browser uk | job form: description empty | refused, no job row (routes/console.js:221-249, 546-592) | msg: Not saved: write a description.; invalid: ; rows +0 | PASS |
| browser ie | job form: description empty | refused, no job row (routes/console.js:221-249, 546-592) | msg: Not saved: write a description.; invalid: ; rows +0 | PASS |
| browser uk | job form: description of spaces only | refused, no job row (routes/console.js:221-249, 546-592) | msg: Not saved: write a description.; invalid: ; rows +0 | PASS |
| browser ie | job form: description of spaces only | refused, no job row (routes/console.js:221-249, 546-592) | msg: Not saved: write a description.; invalid: ; rows +0 | PASS |
| browser uk | job form: salary min over max | refused, no job row (routes/console.js:221-249, 546-592) | msg: Not saved. Please check: the maximum salary must be a whole number that is not lower than the minimum salary.; invalid: ; rows +0 | PASS |
| browser ie | job form: salary min over max | refused, no job row (routes/console.js:221-249, 546-592) | msg: Not saved. Please check: the maximum salary must be a whole number that is not lower than the minimum salary.; invalid: ; rows +0 | PASS |
| browser uk | job form: salary negative | refused, no job row (routes/console.js:221-249, 546-592) | msg: ; invalid: sal_min; rows +0 | PASS |
| browser ie | job form: salary negative | refused, no job row (routes/console.js:221-249, 546-592) | msg: ; invalid: sal_min; rows +0 | PASS |
| browser uk | job form: closing yesterday | refused, no job row (routes/console.js:221-249, 546-592) | msg: Not saved. Please check: choose a closing date that is today or later and within the allowed period.; invalid: ; rows +0 | PASS |
| browser ie | job form: closing yesterday | refused, no job row (routes/console.js:221-249, 546-592) | msg: Not saved. Please check: choose a closing date that is today or later and within the allowed period.; invalid: ; rows +0 | PASS |
| browser uk | job form: closing today | 1 job row(s) (routes/console.js:221-249, 546-592) | msg: Saved. It is on the public board within 5 minutes.; invalid: title,employer,location,sector1; rows +1 | PASS |
| browser ie | job form: closing today | 1 job row(s) (routes/console.js:221-249, 546-592) | msg: Saved. It is on the public board within 5 minutes.; invalid: title,employer,location,sector1; rows +1 | PASS |
| browser uk | job form: both boards ticked | 2 job row(s) (routes/console.js:221-249, 546-592) | msg: Saved. It is on the public board within 5 minutes.; invalid: title,employer,location,sector1; rows +2 | PASS |
| browser ie | job form: both boards ticked | 2 job row(s) (routes/console.js:221-249, 546-592) | msg: Saved. It is on the public board within 5 minutes.; invalid: title,employer,location,sector1; rows +2 | PASS |
| browser uk | job form: double click on Save | 1 job (routes/console.js:221-249, 546-592) | Saved. It is on the public board within 5 minutes.; rows +2 | FAIL |
| browser ie | job form: double click on Save | 1 job (routes/console.js:221-249, 546-592) | Saved. It is on the public board within 5 minutes.; rows +2 | FAIL |
| browser uk | job form: script in title and description, public page opened | text only, nothing runs (routes/console.js:221-249, 546-592) | rows +1; window.H5=undefined, injected img 0, h1 ZZ H5 &lt;img src=x onerror="window.H5=1"> | PASS |
| browser ie | job form: script in title and description, public page opened | text only, nothing runs (routes/console.js:221-249, 546-592) | rows +1; window.H5=undefined, injected img 0, h1 ZZ H5 &lt;img src=x onerror="window.H5=1"> | PASS |
| browser uk | job form: Word HTML pasted into the editor | words kept, no Word markup visible (routes/console.js:221-249, 546-592) | rows +1; Bold word text pasted here//Second paragraph of text//Posted 7 November 2026/Description  | PASS |
| browser ie | job form: Word HTML pasted into the editor | words kept, no Word markup visible (routes/console.js:221-249, 546-592) | rows +1; Bold word text pasted here//Second paragraph of text//Posted 7 November 2026/Description  | PASS |

## 4. Not tested

1. Every write on staging (section 1).
2. JPEG and WebP logos at the limits; only PNG was used.
3. The logo replace form, and the employer's own posting form.
4. Screen layout of long names; only text and rows were checked.
