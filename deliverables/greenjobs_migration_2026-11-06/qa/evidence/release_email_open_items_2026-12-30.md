# Open items of the 29 December release email, checked 30 December 2026

## 1. Region of three jobs on greenjobs.co.uk (G81)
Changed on production from "UK-wide" to "Ireland & abroad" through the staff job edit, 08:33-08:36 UTC, version 2 to 3.

| Job | Evidence for Ireland |
|---|---|
| 11513859 Energy Practice Lead - Water & Utilities | advert text: Dublin, Castlebar, Galway, Limerick or Sligo |
| 11513782 Senior Planner | advert text: Dublin, Castlebar, Galway, Limerick, Sligo, Cork or Dundalk |
| 11513832 Senior Quantity Surveyor - Building & Infrastructure | advert names no place; the identical greenjobs.ie advert (11513667) is Dublin |

Checked after the change: the three pages answer 200, the board still lists 167 jobs, region "Ireland & abroad".

Side effects of the edit, and what was done directly in the production database:
1. A staff edit moves the closing time to 23:59:59 on the same day (31 December). That would have sent the employer a second expiry reminder for each job. Three rows were added to `job_expiry_reminders` (status `skipped`, reason `already_reminded_2026-12-28`), so no second mail goes out.
2. The edit changed the country label from "Ireland" to "International" and the country in the Google data from IE to GB. The label was set back on the three rows of `job_facets` (`loc_class` intl to ie). Pages checked: label Ireland, country IE. The cause affects other adverts too: H47.
3. The first attempt at the second job got a 503 (database busy) and changed nothing; the retry succeeded.

## 2. Closing dates 30 December to 1 January (H46)
47 adverts on greenjobs.ie and 59 on greenjobs.co.uk, 101 of them on 31 December.
1. 80 of 80 imported adverts equal the old site's closing date to the second.
2. 26 were entered by greenjobs.ie staff on 7-8 December.
3. No advert text names a later date. None was filled in by default.
No date was changed. Imported adverts leave during 31 December (09:17 to 16:40 UTC), staff-entered ones at the end of the day.

## 3. Employer logo upload (H45)
Being built; not live.
