# Flow 13: legacy RSS feed URL, live on staging-gj, 2 Dec 2026 ~17:56 UTC

Verdict: **PASS** for the legacy feed URL as published (`/jobboard/xmlfeeds/jobfeed.asp?type=RSS`, the footer link
recorded in `ops/legacy_feeds.json`) and its bare form, on both boards: HTTP 200, `application/rss+xml`, well-formed
XML, `<item>` count = the board's own `/{ed}/data/jobs.json` count (IE 132 / UK 77, the staging seed). The bare
Worker host answers 301 to the board host, then the same feed (canonical host redirect, by design).

Informational (not a contract): a MIXED-CASE path (`/JobBoard/XMLFeeds/...`) answers 404 on both boards. The Worker's
`LEGACY_FEED` regex is case-insensitive, but the board host routes only the lowercase `/jobboard/xmlfeeds/*` to the
Worker (staging `_routes.json` = production `wrangler.toml` route `www.greenjobs.ie/jobboard/xmlfeeds/*`). The live
Strategies link is lowercase, so no published URL is affected. Same behaviour expected on production.

Command: `bash f13.sh` (session scratchpad): per host and path
`curl -s -o /dev/null -w '%{http_code} %{redirect_url}'` then `curl -sL -w '%{http_code}|%{content_type}|%{num_redirects}'`,
`grep -o '<item>' | wc -l`, `xml.dom.minidom.parse`. Script exit 1 only because of the 4 mixed-case probes above.

Not covered: production hosts (not routed until the switch); `?type=Indeed|Jooble|Trovit|JobG8` partner formats (no
equivalent built; `ops/legacy_feeds.json`).

## Output (verbatim, counts only)

```
PASS ie https://greenjobs-gj-stg-ie.pages.dev/jobboard/xmlfeeds/jobfeed.asp?type=RSS -> first 200 ; final HTTP 200 (0 redirects); application/rss+xml; charset=utf-8; items=132; xml_ok; board jobs.json=132
PASS ie https://greenjobs-gj-stg-ie.pages.dev/jobboard/xmlfeeds/jobfeed.asp -> first 200 ; final HTTP 200 (0 redirects); application/rss+xml; charset=utf-8; items=132; xml_ok; board jobs.json=132
FAIL ie https://greenjobs-gj-stg-ie.pages.dev/JobBoard/XMLFeeds/jobfeed.asp?type=RSS -> first 404 ; final HTTP 404 (0 redirects); text/html; charset=utf-8; items=0; xml_BAD; board jobs.json=132
PASS ie https://greenjobs-platform-staging.greenjobs.workers.dev/jobboard/xmlfeeds/jobfeed.asp?type=RSS -> first 301 https://greenjobs-gj-stg-ie.pages.dev/jobboard/xmlfeeds/jobfeed.asp?type=RSS; final HTTP 200 (1 redirects); application/rss+xml; charset=utf-8; items=132; xml_ok; board jobs.json=132
PASS ie https://greenjobs-platform-staging.greenjobs.workers.dev/jobboard/xmlfeeds/jobfeed.asp -> first 301 https://greenjobs-gj-stg-ie.pages.dev/jobboard/xmlfeeds/jobfeed.asp; final HTTP 200 (1 redirects); application/rss+xml; charset=utf-8; items=132; xml_ok; board jobs.json=132
FAIL ie https://greenjobs-platform-staging.greenjobs.workers.dev/JobBoard/XMLFeeds/jobfeed.asp?type=RSS -> first 301 https://greenjobs-gj-stg-ie.pages.dev/JobBoard/XMLFeeds/jobfeed.asp?type=RSS; final HTTP 404 (1 redirects); text/html; charset=utf-8; items=0; xml_BAD; board jobs.json=132
PASS uk https://greenjobs-gj-stg-uk.pages.dev/jobboard/xmlfeeds/jobfeed.asp?type=RSS -> first 200 ; final HTTP 200 (0 redirects); application/rss+xml; charset=utf-8; items=77; xml_ok; board jobs.json=77
PASS uk https://greenjobs-gj-stg-uk.pages.dev/jobboard/xmlfeeds/jobfeed.asp -> first 200 ; final HTTP 200 (0 redirects); application/rss+xml; charset=utf-8; items=77; xml_ok; board jobs.json=77
FAIL uk https://greenjobs-gj-stg-uk.pages.dev/JobBoard/XMLFeeds/jobfeed.asp?type=RSS -> first 404 ; final HTTP 404 (0 redirects); text/html; charset=utf-8; items=0; xml_BAD; board jobs.json=77
PASS uk https://greenjobs-platform-staging-uk.greenjobs.workers.dev/jobboard/xmlfeeds/jobfeed.asp?type=RSS -> first 301 https://greenjobs-gj-stg-uk.pages.dev/jobboard/xmlfeeds/jobfeed.asp?type=RSS; final HTTP 200 (1 redirects); application/rss+xml; charset=utf-8; items=77; xml_ok; board jobs.json=77
PASS uk https://greenjobs-platform-staging-uk.greenjobs.workers.dev/jobboard/xmlfeeds/jobfeed.asp -> first 301 https://greenjobs-gj-stg-uk.pages.dev/jobboard/xmlfeeds/jobfeed.asp; final HTTP 200 (1 redirects); application/rss+xml; charset=utf-8; items=77; xml_ok; board jobs.json=77
FAIL uk https://greenjobs-platform-staging-uk.greenjobs.workers.dev/JobBoard/XMLFeeds/jobfeed.asp?type=RSS -> first 301 https://greenjobs-gj-stg-uk.pages.dev/JobBoard/XMLFeeds/jobfeed.asp?type=RSS; final HTTP 404 (1 redirects); text/html; charset=utf-8; items=0; xml_BAD; board jobs.json=77
FAILED=1
EXIT=1
```
