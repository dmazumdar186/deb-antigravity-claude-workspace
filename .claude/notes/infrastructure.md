- [fact-register] replay scoring: shared fix commits inflate catch rates (16/20 claimed vs 4/20 real); score per labelled fact. Negation guard + withdrawal marker needed to keep sent retraction sentences at 0 false alarms. (2026-11-25)

- [learned] cloud env tokens: env vars load at container start, so a token created mid-session (GREENJOBS_CF_TOKEN, 2026-11-26) is stale in the running container ("Invalid API Token" 1000); compare sha8 of env vs the new value before calling a fresh token bad.
- [learned] cloudflare R2: API returns 10042 "Please enable R2 through the Cloudflare Dashboard" for bucket list and create; enabling is a dashboard checkout (Storage & databases > R2 > Overview), not scriptable, even for an Administrator token.
- [learned] cf_zone_copy: resolver inventories record CNAME-chain answers (A behind www) under the queried name; an independent checker must ignore same-name A/MX when a CNAME exists, and compare long TXT after joining the 255-char strings.
