# Sources: reply to Diana 3 Dec 10:17 UTC, "And how will the relevant jobs go on the relevant jobs from our 9 websites? If we choose the sector?"
Thread: Gmail 1a237af6e268d1c0 (to debanjan@prodcraft.fyi, cc keith@gaiatalent.com, rashieda@greenjobs.ie). Our 10:10 reply (sent by the operator) said: each job needs one sector from a list of 15; a second and third sector can be added.

## Live forwards (curl -sI, 3 Dec ~10:40 UTC, after sector_redirects --phase list, commit 4487f2d9): 16/16 hosts OK
conservationjobsuk.com -> https://www.greenjobs.co.uk/uk/jobs/?sector=Ecology%2C%20nature%20recovery%20%26%20biodiversity
ecologyjobsuk.com -> https://www.greenjobs.co.uk/uk/jobs/?sector=Ecology%2C%20nature%20recovery%20%26%20biodiversity
environmentaljobsuk.com -> https://www.greenjobs.co.uk/uk/jobs/?sector=Environmental%20science%20%26%20consulting
renewableenergyjobsuk.com -> https://www.greenjobs.co.uk/uk/jobs/?sector=Renewable%20energy%20%26%20storage
windjobsuk.com -> https://www.greenjobs.co.uk/uk/jobs/?sector=Wind%20energy
solarjobsuk.com -> https://www.greenjobs.co.uk/uk/jobs/?sector=Solar%20energy
wastejobsuk.com -> https://www.greenjobs.co.uk/uk/jobs/?sector=Waste%20%26%20circular%20economy
waterjobsuk.com -> https://www.greenjobs.co.uk/uk/jobs/?sector=Water%20%26%20flood
(www. variants identical.) All forwards go to greenjobs.co.uk only (ops/common.py CANONICAL["uk"], sector_forward_path).

## Live board filter = sector membership (browser, Playwright, 3 Dec): ecology filter 16 roles, renewable energy & storage 7, solar 1;
/api/jobs?site=uk: jobs whose sectors include Ecology = 16 (4 of them multi-sector), Renewable energy & storage = 7 (7 multi-sector), Solar = 1 (multi-sector).
So a job with 2-3 sectors appears under each of its sectors.

## Timing: board list cache-control "public, max-age=60, s-maxage=300" (curl -sI /uk/jobs/?sector=Wind%20energy) -> live within 5 minutes; our 2 Dec email point 7 already told Diana "With Status set to Live, the job is on the site within 5 minutes."
## Console: "Post to" ticks greenjobs.ie, greenjobs.co.uk or both (our 2 Dec email point 7; console.js at 1d5fd927).
## The website count: 2 boards + 8 sector domains = 10 (ops/common.py BOARDS + SECTOR_DOMAINS); Diana said "9"; the draft does not restate her count.
