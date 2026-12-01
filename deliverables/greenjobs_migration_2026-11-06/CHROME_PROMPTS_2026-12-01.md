# Claude in Chrome prompts (Tue 1 Dec 2026)

Paste each block into Claude in Chrome as-is. You type every password, MFA code and SMS code yourself; the prompts
tell Claude to stop and hand over at those points.

---

## Prompt 1: lower the TTL on the GreenJobs web records (do today)

```
Task: in the Cloudflare dashboard, change ONLY the TTL of 4 DNS records to 5 minutes. Nothing else.

1. Open https://dash.cloudflare.com in a new tab. If a login page shows, stop and ask me to sign in; do not type
   any password yourself.
2. Choose the account "Accounts@greenjobs.ie's Account".
3. Open the zone greenjobs.ie, then DNS > Records. Find these 2 records and check they match exactly:
   - Type A, Name greenjobs.ie (shown as "@" or "greenjobs.ie"), Content 212.250.3.80, Proxy status DNS only,
     TTL 4 hr
   - Type CNAME, Name www, Content www-greenjobs-ie.cname.strategiesuk.net, Proxy status DNS only, TTL 4 hr
   If either one differs (different content, proxied, missing, or a second apex A/AAAA record), stop and tell me
   what you see. Do not edit anything.
4. For each of the 2 records: click Edit, change TTL from "4 hr" to "5 min", leave Type, Name, Content and Proxy
   status exactly as they are, click Save.
5. Open the zone greenjobs.co.uk and do the same for:
   - Type A, Name greenjobs.co.uk, Content 212.250.3.80, DNS only, TTL 4 hr
   - Type CNAME, Name www, Content www-greenjobs-co-uk.cname.strategiesuk.net, DNS only, TTL 4 hr
6. Never touch MX, TXT, mail, webmail, send, rsend, _domainkey, _dmarc or any other record. Never delete a
   record. Never switch a proxy status on.
7. When done, reload each zone's DNS page and report a table: zone, type, name, content, proxy status, TTL,
   for the 4 records, so I can check they all show TTL 5 min with content unchanged.
```

After it reports, tell me "TTL done" and I will verify it from the API (read-only).

---

## Prompt 2: AWS Support case 179605169600442 (root sign-in, account 078018112520)

What AWS asked (Jean C., 30 Nov 18:44 UTC): (1) reset the root password; (2) at the MFA step use "Trouble signing in?"
> "Sign in using alternative factors" (email link, then a code to the phone on file); (3) if you still cannot sign in,
reply to the case with the days and hours, in your time zone, when they can call you, and an alternate number with
its international code. No reply within 7-10 days closes the case.

```
Task: follow AWS Support's recovery steps for my AWS root user. I type every password and code myself; you
navigate, read the screen to me and stop whenever input of a secret is needed.

Facts: root email debolshop@gmail.com, account 078018112520, AWS case 179605169600442. The phone on file ends
2230 and I no longer have it.

Step 1, password reset:
1. Open https://aws.amazon.com/ in a new tab, click "Sign in to console", then "Sign in using root user email".
2. Enter debolshop@gmail.com, click Next. On the password page click "Forgot password?" (do not try a password).
3. If a captcha shows, ask me to solve it. Then open Gmail (debolshop@gmail.com) in another tab, find the newest
   email from password-reset-no-reply@verify.signin.aws and open its reset link. Stop and let me type the new
   password twice. Do not read, store or repeat it.
4. Go back and sign in with the root email and the new password (I type it).

Step 2, MFA:
5. At the MFA step, if I say I still have the authenticator app, let me type two consecutive codes under
   "Trouble signing in?" > "Re-sync with AWS servers".
6. Otherwise click "Trouble signing in?" > "Sign in using alternative factors". (If a passkey pop-up appears
   instead: Cancel, then "Trouble signing in?" > "Continue to sign in".) Open the verification email in Gmail
   and click its link.
7. The next screen asks to verify the phone on file (ending 2230). I cannot receive that SMS or call, so stop
   here and tell me exactly what the screen offers.

Step 3, only if sign-in still fails:
8. In Gmail (debolshop@gmail.com), open the thread "RE:[CASE 179605169600442] [AWS MFA Support Form Submission]"
   and click Reply (reply to aws-cs-mfa-form@support.aws.com, keep the case number in the subject). Write this,
   filling the availability with what I tell you (ask me first; my time zone is Paris, CET, UTC+1):

   Hello Jean,

   Thank you. I completed the steps: the password reset worked, but I cannot finish "Sign in using alternative
   factors" because I no longer have the phone ending 2230.

   I am available for a call on <days> between <start> and <end> CET (UTC+1).
   Please call me on +33 7 55 80 76 58.

   Case 179605169600442, account 078018112520.

   Leave it as a draft and show it to me. Do not send it; I send it myself.

Never change any other account setting, never create or show access keys, never enter payment details.
```

### Once you are back in the AWS console (later, after AWS restores access)

Tell me in this session. I will then give you a third prompt for the S3 bucket and a narrowly scoped IAM user.

1. Bucket `greenjobs-d1-offsite-eu` in eu-west-1: public access blocked, versioning on, SSE-S3 encryption, and a
   35-day expiry rule so storage stays at a few cents a month. The code already uses these values
   (`ops/d1_backup.py:107-108`).
2. An IAM user allowed only PutObject, GetObject and ListBucket on that bucket.
3. Its access key goes into this cloud environment's variables `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` by you
   in Settings, never in chat.

DPA limit: this AWS account is yours, not GreenJobs'. The signed DPA lists only Google (your mailbox) as a
sub-processor (Schedule 2). Schedule 3 keeps backup exports in GreenJobs' own R2, and clause 4 needs 10 days' written
notice before adding a sub-processor. Until Keith agrees a change, the bucket holds staging or test dumps only, for the
drill. The real member-data copy goes there only after that agreement, from about 11 Dec if notice is given this week.
The alternative is a bucket in an account GreenJobs owns.
