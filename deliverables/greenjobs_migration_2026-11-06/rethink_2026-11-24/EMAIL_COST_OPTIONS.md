# Email cost options for the GreenJobs boards (2026-11-24)

Scope: the cheapest reliable way to send sign-in links, application notices and daily job-alert digests from the
Cloudflare Workers platform. Prices in USD, excluding VAT, read from public price pages on 2026-11-24. Paths:
W = `execution/gtm_client_workflows/greenjobs_redesign/`, ENV = `W/deploy/ENVIRONMENTS.md`, WT = `W/platform_worker/wrangler.toml`.

## 1. Bottom line

1. The ~2.3M alert emails a month in ENV:240 is a worst case built on two guesses stacked together. A realistic
   month is about **20k to 150k emails**, with a high case of about 1.4M.
2. Recommended setup: **Resend Pro $20 for sign-in and application mail, plus Amazon SES (Ireland, eu-west-1) for
   alert digests at $0.10 per 1,000.** That costs about **$22/month (low), $35 (mid), $160 (high), $250 (ENV worst
   case)**. Resend alone at the worst case would be $1,150.
3. The number that settles it is the **count of Jobs By Email rows with Consent = 1, per site**. Then run one week of
   digests in dry run on the real import. The ledger already records `dry_run` versus `empty` per alert, so it gives
   the real monthly volume before anything is spent.

## 2. Volume: what the estimate assumes and a realistic range

How ENV:223-243 gets 2,285,730 a month:

| Step | Assumption | Check |
|---|---|---|
| Alerts per member | 3 alerts / 7 members (0.4286), from the REAL_HEADERS fixture | 7 rows is a header sample, not a statistical sample. Panel A L1.1 calls it unmeasured. |
| Member base | 177,778 (147,681 UK + 30,097 IE, Keith's figures, FACTS.md:17) | Includes every account back to 2005 (PLAN_CONTINUITY_v2:101). Most are dormant. |
| Alerts that get mail | Every alert is mailed | Only rows with recorded consent are imported as active. Rows without consent are 'pending' (W/accounts_import.py:14-16), and Panel A L2.4 says to hold those (`mail_ok=0`). |
| Send days | Every alert has a match **every day** (ENV:233) | The code sends nothing on a day with no new matching job (W/platform_worker/src/listmail/alerts.js:16, 426-430). Each board gets about 15 hand-posted jobs a month plus the Gaia feed, with 78-145 live jobs per board (FACTS.md:16-17). That is a few new jobs a day per board, so a filtered alert (sector, location or keyword) matches on only a fraction of days. |
| Digest unit | One mail per **alert** | Correct for today's code: alerts.js:397-432 loops over subscriptions. An address with 3 alerts gets 3 mails. Up to 10 alerts per address are allowed (accounts_import.py:16). |

Realistic range for alert digests (A = active consented alerts, f = share of days with at least one new match):

| Scenario | A (active alerts, both boards) | f | Digests a month | Basis |
|---|---|---|---|---|
| Low | 5,000 | 0.10 | ~15,000 | Mostly dormant list; filtered alerts; ~4 new jobs a day per board |
| Mid | 20,000 | 0.25 | ~150,000 | About 11% of members hold a consented alert; some broad alerts |
| High | 76,000 (fixture ratio holds) | 0.60 | ~1,370,000 | Fixture ratio is right and most alerts are broad |
| ENV worst case | 76,191 | 1.00 | 2,285,730 | Every alert matches every day |

Transactional mail:

| Type | Normal month | Switch month | Basis |
|---|---|---|---|
| Sign-in links | 2k-10k | up to ~62k (ENV:240, if every member uses the link) | Production has `PASSWORD_SIGNIN_ENABLED = "1"` (WT:361), so a link is only the fallback once `LEGACY_PASSWORD_SCHEMES` is known. Until then everyone uses links. A realistic switch month is 15k-40k (10-25% of members sign in). |
| Application notices (recruiter, plus retries using the same Idempotency-Key, so no double sends) | 1k-5k | same | ~225 live jobs across both boards. Application counts per job are not measured (exec_CEO_CPO.md:17). |
| Expiry reminders, confirmations, staff alerts | < 1k | < 1k | |

So transactional mail is about **3k-15k a month**, rising to **20k-65k in the switch month**. It fits Resend Pro
(50k) except in the worst switch month. That month is covered by overage, below.

What settles it:
1. **Jobs By Email rows per site, split by Consent = 1.** Diana can count rows without sending us any data
   (Panel A L1.1 fix 1). That gives A.
2. Distinct email addresses among those rows. That tells us what merging per subscriber saves.
3. After the Sat 28 import: one week of `--dry-run` digests. The `list_mail_ledger` counts of `dry_run` versus
   `empty` give f directly. Multiply by 30 for the monthly figure.

## 3. Provider prices (read 2026-11-24)

| Provider | What you get | Overage / unit price | EU/UK location | Notes |
|---|---|---|---|---|
| **Resend** ([pricing](https://resend.com/pricing)) | Free 3k/month (100/day). **Pro $20 = 50k/month**, **Pro $35 = 100k/month**, no daily limit. Scale $90/100k, $160/200k, $350/500k, $650/1M, $825/1.5M, $1,150/2.5M | $0.90 per 1k on Pro (Scale $0.80-0.46). Billed in 1,000-email blocks, **only if pay-as-you-go is enabled**. Otherwise "notified and offered an upgrade". Marketing plans are priced by contacts ($40 for 5k contacts, $450 for 100k). Rate limit is the same on every plan. Dedicated IP $30/month on Scale. | Sends from Ireland (eu-west-1) on paid plans, but **account data stays in the US** ([regions](https://resend.com/docs/dashboard/domains/regions)) | Already integrated (W/platform_worker/src/mail.js). Supports several domains (`send.` and `alerts.`). |
| **Amazon SES** ([pricing](https://aws.amazon.com/ses/pricing/)) | Pay per use. Up to $200 in AWS free-tier credits for new accounts | **$0.10 per 1k** à la carte (the page also lists plan rates of $0.16-0.23 per 1k: choose à la carte). Attachments $0.12/GB. Dedicated IP $24.95/month (not needed). VDM $0.07 per 1k (optional) | Regions eu-west-1 (Ireland) and eu-west-2 (London) | Sandbox: 200/day, 1/s until production access is granted ([quotas](https://docs.aws.amazon.com/ses/latest/dg/manage-sending-quotas.html)). Under review at 5% bounces or 0.1% complaints; may pause at 10% or 0.5% ([enforcement FAQ](https://docs.aws.amazon.com/ses/latest/dg/faqs-enforcement.html)). Needs SigV4 signing from the Worker and SNS for bounce events. |
| **Cloudflare Email Service** ([pricing](https://developers.cloudflare.com/email-service/platform/pricing/), [limits](https://developers.cloudflare.com/email-service/platform/limits/), [changelog](https://developers.cloudflare.com/changelog/product/email-service/)) | Workers Paid ($5/month, already required, ENV:200-203): 3,000 included a month | **$0.35 per 1k** | Not stated | **Public beta since 16 Apr 2026.** New accounts start on a "conservative daily quota" with no published figure; sends past it are rejected (429 / `E_DAILY_LIMIT_EXCEEDED`). Native Workers binding. Automatic bounce and complaint suppression (25 Sep 2026). |
| Postmark ([pricing](https://postmarkapp.com/pricing)) | 10k: $15-18/month | $1.20-1.80 per 1k. Above ~10k it is a sales quote | Not stated | Best known for transactional deliverability. Separate broadcast streams. Expensive for bulk. |
| Mailgun ([pricing](https://www.mailgun.com/pricing/)) | Basic $15/10k, Foundation $35/50k, Scale $90/100k | $1.80 / $1.30 / $1.10 per 1k | US or EU region | No cheaper than Resend at these volumes. |
| SMTP2GO ([pricing](https://www.smtp2go.com/pricing/)) | Free 1k; Starter $10/10k; Professional $75/100k | $1.00 / $0.85 per 1k | Not stated | Fine for small transactional volumes. |
| Mailjet ([pricing](https://www.mailjet.com/pricing/)) | Free 6k (200/day); Essential $17.10 / Premium $26.10 for 15k (annual) | Quote above that | EU company (not stated on the page) | |
| Brevo ([pricing](https://www.brevo.com/pricing/), [help](https://help.brevo.com/hc/en-us/articles/208589409)) | Starter from $9 (5k); about $29 for 20k (third-party figure, [emailtooltester](https://www.emailtooltester.com/en/reviews/sendinblue/pricing/)) | Volume tiers | EU (French company) | Marketing-suite pricing. Could not read the exact prices from the page. |
| Zoho ZeptoMail ([pricing](https://www.zoho.com/zeptomail/pricing.html)) | $2.50 per 10k credits, valid 6 months (listings; the page amounts did not render) | $0.25 per 1k | EU data centre available | **Transactional only, no bulk.** An alternative to Resend for sign-in mail, not for alerts. |

Rules that apply whichever provider is chosen (Gmail/Yahoo, [Google FAQ](https://support.google.com/a/answer/14229414)):
SPF and DKIM on both sending subdomains; DMARC at least `p=none` with `rua` (already planned, PLAN_CONTINUITY_v2:125);
one-click `List-Unsubscribe` and `List-Unsubscribe-Post` on alert digests (Google's rule applies above 5,000 a day);
spam rate under 0.1%, never 0.3%. Bounces and complaints must flow back into `mail_suppression`: the Resend webhook
(C11) on one side, an SES SNS topic posting to the same Worker endpoint on the other.

## 4. Levers that cut volume without harming anyone

| Lever | Status in code | Effect | Harm? |
|---|---|---|---|
| Skip days with no new matching job | **Built** (alerts.js:426-430, ledger 'empty') | Already in the low and mid figures; the ENV figure ignores it | None |
| One digest per alert per day | **Built** (daily, as live) | | None |
| **Merge alerts into one digest per address per day** | Not built: today the unit is the subscription (alerts.js:397) | Cuts 0-60%, depending on alerts per address (fixture: 1.5 per subscriber, so about 33% at most) | None. One email listing "matches for alert A / alert B" is arguably better. Unsubscribe links stay per alert. |
| Send only to consented rows; hold 'pending' rows | **Built** for consent (accounts_import.py:14-16). Holding pending rows is Panel A L2.4 | Removes every row with no consent | None (it is the legal position) |
| Ramp, newest `LastLoggedIn` first, stop on bounces ≥ 2% or complaints ≥ 0.1% | Planned (C11) | Protects reputation; stale addresses are found before they cost anything | None |
| Weekly option | `frequency = 'weekly'` exists in code; imports are daily "as live" | Offer weekly in the digest footer and in settings. **Do not switch people to weekly**: that changes the product people signed up for | None if opt-in |
| Drop dormant subscribers (no sign-in or alert click for N months) | Not built. The dormant rule is deferred to the week of 7 Dec (PLAN_CONTINUITY_v2:101) | Likely the largest cut on a 2005-era list | Needs Keith's retention ruling; that is not ours to decide |
| Daily cap | **Built** (`LIST_MAIL_DAILY_CAP`; the watermark carries skipped jobs to the next day, ENV:245) | A hard ceiling on spend | Mild (a late digest), only when the cap bites |
| Monthly quota guard (list mail stops at 80% of the plan) | Planned (T5) | Keeps sign-in mail safe on a shared plan | None |

## 5. Cheapest sound setup per scenario (monthly)

| Scenario (normal month) | Resend only | **Resend Pro + SES (recommended)** | Cloudflare Email only | Note |
|---|---|---|---|---|
| Low: 15k alerts + 5k transactional | **$20** (Pro, fits) | $20 + $1.50 = $22 | $5 included + ~$6 | Resend alone is fine here |
| Mid: 150k + 10k | $35 + 60k x $0.90 = $89 | **$20 + $15 = $35** | ~$55 | With merging and dormant pruning: ~80k alerts, about $28 |
| High: 1.37M + 20k | $825 (Scale 1.5M) | **$20 + $137 = $157** | ~$486 | |
| ENV worst case: 2.29M + 20k | $1,150 (Scale 2.5M) | **$20 + $229 = $249** | ~$800 | |
| Switch month, extra | up to 62k sign-in links | Pro overage: up to ~$20 extra once (needs pay-as-you-go on) | | Or Pro $35 for that one month |

Why this split survives the objections:
1. **Claim:** put everything on Resend Pro to keep one vendor. **Objection:** at mid volume it costs $89, and a
   bounce spike from stale alert addresses can suspend the same account that sends sign-in links (Panel A L3.2).
   **Resolution:** amend. Keep Resend only if A turns out low (under ~35k digests a month). Otherwise split.
2. **Claim:** use Cloudflare's own sender, since it is the same vendor and needs no new account. **Objection:** it is
   in public beta, the new-account daily quota is unpublished and "conservative", and it costs 3.5 times SES.
   **Resolution:** drop it for 3 Dec. Re-check after it reaches general availability.
3. **Claim:** SES is the cheapest option. **Objection:** it needs an AWS account (billing owner), production access
   (granted after a request, often in about a day, and refused for a cold list), a SigV4 transport and SNS bounce
   intake (roughly a day of build). **Resolution:** keep it. Alerts are held until the ramp anyway (after 7 Dec), so
   there is time. Request production access with the consent and unsubscribe description, and ramp from the newest
   `LastLoggedIn`.

Turn on Resend pay-as-you-go. Without it, Pro stops at 50k and sign-in links stop with it (Panel A L1.1). The overage
is $0.90 per 1,000, so a 10k overrun costs $9. Set `MAIL_DAILY_CAP` for transactional mail at about 3,000 a day,
not the current 106,350 (WT:336).

**When cost rises:**
1. Transactional mail above 50k in a month: Resend overage at $0.90 per 1k, or Pro $35 at 100k.
2. Alerts above 150k a month: SES passes $15. Every extra 100k costs $10.
3. Total crosses about $50/month only if alerts exceed ~300k a month. That is the point to review the dormant rule
   with Keith.

Data protection: SES in eu-west-1 keeps sending in Ireland; Resend sends from Ireland but holds account data in the
US, so its DPA and SCCs belong in the processor list. Both are sub-processors under the DPA gate (Panel A L2.1).

## 6. Do we need anything from Keith before the counts?

1. No new decision. The existing Keith (a) item (PLAN_CONTINUITY_v2:96, 131) becomes one line with a default and a
   ceiling: "Resend Pro $20 plus Amazon SES pay-per-use for alerts, expected $20-40/month, never above $X without
   asking you."
2. Only Keith or GreenJobs can provide two things: a billing owner for an AWS account (GreenJobs' card, or ProdCraft
   pays and re-bills), and later the dormant-subscriber rule (week of 7 Dec, as planned).
3. The row-count ask to Diana (Jobs By Email per site, Consent = 1) is the single input that removes the guess, and it
   can go today.
