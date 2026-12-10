# Evidence: uptime timeout alert 2026-12-09T19:40:54Z (https://www.greenjobs.co.uk/uk/jobs/)

## How the CV serve check fetches
- strategies_cv_serve_check.py: D1 REST (insert/delete a session row) + `requests.get(https://www.greenjobs.co.uk/uk/account/cv)` on the LIVE host, timeout 60s, sequential in the script (per-sample loop).
- Route `www.greenjobs.co.uk/uk/account*` is a greenjobs-platform Worker route, and the CV body is read via the Worker (R2 behind it). So its traffic does hit the zone and the Worker. It does not call the R2 API directly.
- Note: the script as committed is sequential, not 12 parallel; the 12-parallel run was a different/ad hoc invocation (not in this file).

## Uptime monitor
- src/uptime.js, Worker greenjobs-platform, production: UPTIME_ENABLED=1, 4 targets (ie/, ie/jobs/, uk/, uk/jobs/), UPTIME_TIMEOUT_MS unset in wrangler.toml, so default 10000 ms (GET, redirect manual, 2xx/3xx = up).
- One alert per URL per UTC hour (audit_log key url@hour).

## Worker greenjobs-platform, 19:20-20:00Z (workersInvocationsAdaptive)
| 5-min | 12-09 ok reqs | 12-09 clientDisconnected | 12-08 clientDisconnected |
| 19:20 | 1030 | 23 | 2 |
| 19:25 | 1370 | 56 | 0 |
| 19:30 | 1210 | 26 | 0 |
| 19:35 | 1740 | 53 | 1 |
| 19:40 | 1035 | 34 | 1 |
| 19:45 | 1283 | 59 | 0 |
| 19:50 | 1484 | 47 | 1 |
| 19:55 | 1979 | 75 | 0 |
- 12-08 same window: 1758-2217 ok reqs per 5 min, 4 clientDisconnected in total. 12-09 ok volume was equal or lower, not higher.
- Hourly clientDisconnected: 12-09 19:00h = 375 (baseline 1-5 per hour on both days); 20:00h = 9.
- Onset 19:20 (1 in the 19:15 bucket, 23 in 19:20); ended ~20:00 (5 in 20:00 bucket). Onset is 13 min BEFORE the CV check start (~19:33).
- clientDisconnected wall time p50 ~8-11 s, p99 ~29-32 s (12-08: p50 0.0-0.7 s). Clients waited about 10 s then gave up.
- Successful invocations: CPU p99 42-60 ms both days (no change); wall p99 12-32 s on 12-09 vs 0.8-1.3 s on 12-08.
- Worker errors (status=error, `errors` sum): 0 both days.

## Not obtainable
- Zone HTTP analytics (httpRequestsAdaptiveGroups, 5xx per minute, origin response time): token lacks zone.analytics.read (authz error). D1 query-load metrics not pulled.
- Per-path breakdown of the Worker traffic is not in workersInvocationsAdaptive, so the CV requests cannot be separated from the rest.

## Verdict
- Hypothesis NOT proven: the slow/abandoned-request episode (19:20-20:00) began before the CV check, and Worker request volume and CPU did not rise. The CV check only adds <=12-60 requests, which cannot explain +300 disconnects.
- The Worker had a ~40 min latency episode (wall p99 up to 30 s, CPU flat) pointing at a wait outside the Worker CPU: D1/R2/upstream or Cloudflare-side. Cause unknown.
