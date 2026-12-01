# Web sources fetched 1 Dec 2026 (verbatim quotes)

## https://resend[.]com/pricing (fetched 2026-12-01)
- Transactional Pro: "$20/mo", 50,000 emails/mo.
- Plan comparison, Daily limit for Pro: "No limit". Free: "100 emails a day".
- FAQ: "With pay-as-you-go pricing, you can continue sending beyond your monthly quota and only pay for what you use." Overages are "billed in buckets of 1,000 emails at your plan's overage rate", enabled under "Transactional Overages" in team settings. Pro overage $0.90 per 1,000. If pay-as-you-go is not enabled, you "will be notified and given the option to upgrade."

## AWS Price List API, https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/current/eu-west-1/index.json (publicationDate 2026-11-29T21:33:00Z)
- EU-TimedStorage-ByteHrs, S3 Standard, location "EU (Ireland)", 0-51200 GB: USD 0.0230000000 per GB-Mo.

## Production D1 export size (rehearsal, 28 Nov): .tmp/gj_audit_2026-12-01/data.md:66
- "Row 6: `d1 export` 103 s (1.99 GB)" (source evidence import_rehearsal_remote_2026-11-28.json).

## Operator's stated positions (1 Dec 2026, this session)
- "As for the AWS copy, ask them to create a bucket, explain why, explain our fallbacks, make sure you explain it non technically from a business perspective, don't make it childish, they have been doing this for over 30 years."
- "inform them on the Resend cap, they will obviously ask why did we then choose resend? if there was no cap earlier, this hampers their reputation or incurs them an additional cost"
- "Rashieda is fine with 3.1"
- Daily ceilings (production wrangler.toml, 1 Dec): MAIL_DAILY_CAP 1300, APPLY_MAIL_RESERVE 200, OPS_ALERT_MAIL_RESERVE 50 -> applications up to 1,250/day; LIST_MAIL_DAILY_CAP 300; 31 x 1,600 = 49,600 <= 50,000.
- Alerts domains alerts.greenjobs.ie / alerts.greenjobs.co.uk verified in Resend 1 Dec; Diana to create RESEND_ALERTS_API_KEY (CHROME_PROMPTS_2026-12-01.md prompt 3).
- Sector redirects: ops/sector_redirects.py, runbook rows 7b/7c (8 sector domains -> greenjobs.co.uk jobs pages).
- Continuity: application retry 48 h (worker cron), rollback < 5 min (acceptance Q-RB PASS), Vercel read-only mirror ready (docs/continuity/greenjobs.json public_boards b1), hourly monitor with Telegram (ops runner).
