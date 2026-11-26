---
id: 2026-11-26-afv-email-zoho-mail-take-mx
triggers: afv, axel, zoho, email, mx, spf, dkim, dmarc, domain, dns, mailbox
scope: all
strength: 2
status: active
created: 2026-11-26
confirmed: 2026-11-26
source: 5745b6d7
supersedes:
---
AFV email is Zoho Mail: take MX/SPF/DKIM from Axel's Zoho console (.eu vs .com differs), keep one SPF record, and never touch MX/SPF/DKIM when pointing the site (A/CNAME only); full rules in the AFV directive.

Why: Operator 2026-11-26: Axel chose Zoho; operator doesn't know Zoho and asked us to be sure. Zoho docs: values depend on data centre; multiple SPF records break SPF; old MX loses mail.
