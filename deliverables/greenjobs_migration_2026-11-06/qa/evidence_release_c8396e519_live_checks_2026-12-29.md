# Release 3 (c8396e519) live checks, 29 Dec 2026

LIVE CHECKS AFTER THE SECOND STEP OF THE RELEASE, 29 December 2026 (UTC). Both sites run release c8396e519 since about 09:55 (promotion run 52495194690: success). The first step (release b1d344a53) went live at about 04:43 the same day; its checks are in live_checks_29dec.txt.
1. Job counts beside sectors and regions compared with the live jobs (after 09:56): greenjobs.ie 74 of 74 equal, greenjobs.co.uk 85 of 85 equal, 159 in total, 0 different.
2. All eight UK sector boards opened on their own domains with jobs, at about 10:12: EcologyJobs 30, ConservationJobs 30, WindJobs 6, WaterJobs 39, WasteJobs 18, SolarJobs 10, RenewableEnergyJobs 36, EnvironmentalJobs 76, of 169 live UK jobs.
3. Signed in as staff at 10:10; the staff job list opened on both sites (answer 200). Then pressed "Sign out" once: the same session was refused on both sites (answer 401) and staff pages went to the sign-out page.
4. Test application with a CV on both sites at 10:10: accepted (201). Test jobs closed again (410 on both). The signed-in application with a saved CV was tested after the first step only, on greenjobs.ie; it was not repeated after the second step.
5. Emails for these applications: two employer emails arrived (one per site, 10:10:17 and 10:10:18). One "Application sent" email arrived, for greenjobs.ie (10:10:18). The one for greenjobs.co.uk was NOT seen.
6. Sign-in, candidate sign-up and company sign-up pages open on both sites (200). A request without the hidden form token is refused with "Your request has not been sent yet. Your details are still here: please press the button again." and no email is sent. Too fast (under 3 seconds for sign-up, 2 seconds for sign-in) gets the same answer. Reason for the check: 929 automated UK sign-up emails were sent between 10 and 28 December.
7. Job alerts, measured on live data at 10:01: 75 active alerts (61 brought over from the old sites, 14 made on the new sites), 332 live jobs. Alerts that match none of the live jobs: 48 with the old matching, 29 with the new matching. For those 29 no live job fits today. Cause of the difference: the old sites stored lists and topic names in another form.
8. Daily alert email: on 29 December the run at 07:00 did not happen, because the closing-date reminder emails to employers had used up a shared limit (50 reminders that day). After the release it ran at 09:55:54 for all 75 alerts; no email was due, because no new job matched (last new live job: 21 December). Reminders and alert emails no longer share that limit.
9. Slow database: a page waits 3 seconds, asks once more, stops after about 15 seconds; then the last good copy of the job page or job list is shown if there is one, otherwise a page "This page is not available right now. We could not load this page. Please try again in a minute." Covered by automated tests, not forced on the live sites.
10. Fault on 29 December, before the second step: between 09:47 and 09:48 the greenjobs.ie job list answered with an error (seen at 09:47:42 and 09:47:56; well again from 09:48:11). The home pages and the greenjobs.co.uk job list stayed up. Cause: the daily database backup ran at 09:46 instead of at night and blocks the database while it runs. Its start time was moved on 29 December (merged 10:10) so that it runs at night from now on; the first night run has not happened yet.

## Uptime alert drill on STAGING (H32), 29 Dec 10:50:34-10:54:37 UTC

Staging Worker `greenjobs-platform-staging`, release c8396e519, uptime check switched on with a 1-minute interval.

| Target | Result | Audit rows |
|---|---|---|
| a board page that does not exist (404) | alert raised at the second failed check in a row | `uptime.slow` 10:51:05, 10:52:05, 10:53:05, 10:54:05; `uptime.down` 10:52:05 |
| `/ie/jobs/` (healthy) | no alert | none |

Limit: staging has no alert address and no mail provider, so no email was sent. The three settings were put back; all 85 bindings equal the ones before the drill.
