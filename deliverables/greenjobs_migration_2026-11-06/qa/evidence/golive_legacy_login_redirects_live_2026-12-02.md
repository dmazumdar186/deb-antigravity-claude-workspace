# Flow 5: legacy login URL redirects, live on staging-gj, 2 Dec 2026 ~17:50 UTC

Verdict: **PASS** (32/32). Staging-gj boards serve release cf3b67a3 (`/api/health` on both Workers).

Scope: EVERY legacy account/login path the code handles, not a sample: the union of
`ops/redirects.py` `LEGACY_PAGES` entries targeting `account/` (the list `platform_worker/src/accounts/routes.js:13`
points to) and every `ops/generated/bulk_redirects.json` item whose target is `/{ed}/account/` (adds the lowercase
twins). 16 paths per board x 2 boards. Expectation per path: first answer `301` with `Location` ending
`/{ed}/account/`, followed chain ends `200`.

Command (script kept in the session scratchpad; equivalent one-liner per path):
`curl -s -o /dev/null -w '%{http_code} %{redirect_url}' https://greenjobs-gj-stg-{ie,uk}.pages.dev<path>` then the
same with `-L -w '%{http_code}'`. Exit code 0.

Not covered: the production zones' Bulk Redirects (applied only on switch day; production hosts still serve
Strategies). Query strings are preserved by Pages (`candLogin.asp?ref=x` -> `/ie/account/?ref=x`, both boards).

## Output (verbatim)

```
PASS ie /jobboard/cands/candLogin.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /jobboard/cands/candRegister.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /jobboard/cands/candlogin.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /jobboard/cands/candregister.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /jobboard/cands/candregisteredit.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /jobboard/cands/fastCandRegister.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /jobboard/cands/fastCandregister.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /jobboard/cands/fastcandregister.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /jobboard/cands/jobWishList.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /jobboard/cands/jobsbyemail.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /jobboard/cands/jobwishlist.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /jobboard/cands/searchCriteria.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /jobboard/cands/searchcriteria.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /jobboard/clients/clientLogin.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /jobboard/clients/clientlogin.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS ie /membership-cancellation.asp -> 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/ -> final 200
PASS uk /jobboard/cands/candLogin.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /jobboard/cands/candRegister.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /jobboard/cands/candlogin.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /jobboard/cands/candregister.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /jobboard/cands/candregisteredit.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /jobboard/cands/fastCandRegister.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /jobboard/cands/fastCandregister.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /jobboard/cands/fastcandregister.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /jobboard/cands/jobWishList.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /jobboard/cands/jobsbyemail.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /jobboard/cands/jobwishlist.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /jobboard/cands/searchCriteria.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /jobboard/cands/searchcriteria.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /jobboard/clients/clientLogin.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /jobboard/clients/clientlogin.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
PASS uk /membership-cancellation.asp -> 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/ -> final 200
TOTAL pass=32 fail=0
EXIT=0
ie query-variant 301 https://greenjobs-gj-stg-ie.pages.dev/ie/account/?ref=x
uk query-variant 301 https://greenjobs-gj-stg-uk.pages.dev/uk/account/?ref=x
```
