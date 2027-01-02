# GreenJobs' backup storage at Amazon (AWS): how to set it up

Hi Diana,

Every night the GreenJobs database is exported to a backup file. This guide sets up a second home for that file, with a different company from the one that runs the site. If anything ever happened to the main account, GreenJobs would still have its own copy. It covers the database: accounts, adverts and applications. The CV files people upload are stored separately and are not in this copy.

The storage is at Amazon Web Services (AWS). The account belongs to GreenJobs, so the copies stay yours whoever looks after the website.

You do it all in your own login. I will never ask for your password, so please don't send it to anyone, me included. At the end you give me one limited key, which can only reach this one storage space and cannot delete anything.

**What is in the file.** The export holds personal data from the site, so please treat access to this account with care. The copies are stored in Ireland.

**What it costs.** Amazon charges for the space used: $0.023 per GB a month in Ireland, before tax. One nightly file is about 0.29 GB today. Each copy is kept for about seven weeks (section 9), so the copies cost about $0.33 a month. The cost grows if the database grows.

**You will need:**

1. A GreenJobs email address that the company will always be able to open (a shared mailbox is best, not a personal one).
2. A GreenJobs payment card and the company's billing address.
3. A phone that can receive a text message, ideally on a company number.
4. An authenticator app on your phone, such as Google Authenticator or Microsoft Authenticator.
5. Somewhere safe to keep a password, such as the company's password manager.

If a screen ever looks different from what is described here, stop, take a screenshot, and reply to my email with it. Cover any password, key or card number first. Nothing is lost by stopping.

## 1. Open the account

1. Go to https://signin.aws.amazon.com/signup?request_type=register
2. Enter the GreenJobs email address and an account name, for example **GreenJobs**. Click **Verify email address**.
3. Amazon emails you a code. Type it in and click **Verify**.
4. Choose a long password that you use nowhere else, save it in the password manager, and click **Continue**.
5. When asked to choose an account plan, pick the **paid** plan. The free plan closes the account after six months, or sooner if its credit runs out, and the backups would be lost after that. On the paid plan you pay only for what is used.
6. Fill in the contact details with the company's name, address and phone number. Read and accept the customer agreement.
7. Enter the company card and billing address.
8. If you are asked to confirm the phone number: choose the country code, type the number, click **Send SMS**, type in the code you receive and click **Continue**.
9. When asked about a support plan, choose the free one. We don't need paid support.
10. Click **Complete sign up**. Amazon emails you when the account is ready. This usually takes a few minutes but can take up to 24 hours.

If the page offers only a Google login or a "Builder ID" instead of asking for an email address and account name, stop and send me a screenshot. That is a different kind of account, and it does not let you choose Ireland.

## 2. Protect the login with your phone

The login you just made can do everything in the account, so it needs a second lock.

1. Go to https://console.aws.amazon.com/ and sign in as the **Root user** with the details from section 1.
2. Click the account name at the top right, then **Security credentials**.
3. Find **Multi-Factor Authentication (MFA)** and click **Assign MFA device**.
4. Type a device name, for example **Work phone**. Choose **Authenticator app** and click **Next**.
5. Click **Show QR code** and scan it with the authenticator app.
6. Type the code the app shows into **MFA code 1**. Wait for the app to show a new code (up to 30 seconds) and type that into **MFA code 2**.
7. Click **Add MFA**.

If you can, repeat these steps with a second company phone, so that one lost phone does not lock GreenJobs out.

## 3. Ask Amazon to warn you about cost

1. Go to https://console.aws.amazon.com/cost-management/ and click **Budgets** on the left.
2. Click **Create budget**.
3. Choose **Use a template (simplified)**, then **Monthly cost budget**.
4. Set the amount to **5** US dollars and enter the email address that should get the warning.
5. Click **Create budget**.

Amazon then emails you if the month's cost goes over $5 or looks likely to. It is a warning only: it does not stop the spending. The warning itself is free.

## 4. Create the storage space

Amazon calls a storage space a "bucket".

1. Go to https://console.aws.amazon.com/s3/
2. Look at the region name in the bar at the top. Click it and choose **Europe (Ireland)**, also shown as **eu-west-1**. Please check this one twice, because it cannot be changed afterwards.
3. Click **General purpose buckets** on the left, then **Create bucket**.
4. If you are asked about a namespace, choose the **global** one.
5. For **Bucket name**, copy and paste this:

   ```
   greenjobs-d1-offsite-eu
   ```

   If Amazon says the name is taken, add a hyphen and a few numbers to the end, and write down the exact name. You will need it in section 5.
6. Leave **Bucket owner enforced** selected.
7. Under **Block Public Access**, make sure all four boxes stay ticked. This keeps the bucket private.
8. Under **Bucket Versioning**, choose **Enable**. If a file is ever overwritten, Amazon then keeps the earlier one.
9. Under encryption, leave **Server-side encryption with Amazon S3 managed keys (SSE-S3)** selected.
10. Click **Create bucket**.

## 5. Write the rule that limits my key

1. Go to https://console.aws.amazon.com/iam/ and click **Policies** on the left.
2. Click **Create policy**, then **JSON**.
3. Delete everything in the box and paste in exactly this:

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Sid": "FindBackups",
         "Effect": "Allow",
         "Action": "s3:ListBucket",
         "Resource": "arn:aws:s3:::greenjobs-d1-offsite-eu"
       },
       {
         "Sid": "SaveAndReadBackups",
         "Effect": "Allow",
         "Action": [
           "s3:PutObject",
           "s3:GetObject"
         ],
         "Resource": "arn:aws:s3:::greenjobs-d1-offsite-eu/*"
       }
     ]
   }
   ```

4. If you had to use a different bucket name, change it in both places. Keep the `/*` at the end of the second one.
5. Click **Next**.
6. For **Policy Name**, type **greenjobs-backup-only** and click **Create policy**.

What this allows, in this one bucket only:

1. **Save a file**, for the nightly copy.
2. **Read a file**, to check that each copy arrived whole and to practise restoring from it.
3. **List the files**, to find the latest copy.

Deleting is not on the list, so Amazon refuses it. Anyone holding the key could still read the copies, which is why sections 7 and 8 matter.

## 6. Create the backup user

This is a login for the backup program, not for a person.

1. On the same site, click **Users** on the left, then **Create user**.
2. For **User name**, type **greenjobs-backup**.
3. If you see an option to give the user access to the AWS Management Console, leave it unticked. Click **Next**.
4. Change nothing on the permissions page. Click **Next**, then **Create user**.
5. Click **Policies** on the left, type **greenjobs-backup-only** in the search box, and select the round button beside it.
6. Click **Actions**, then **Attach**.
7. Select **greenjobs-backup** and click **Attach policy**.

## 7. Create the key and pass it to me

The key has two parts: an access key ID and a secret access key. Together they open the storage, so treat them like a card PIN. **Please never put them in an email, a chat message or a screenshot.** Send them through a link that can be opened only once.

First, create the key:

1. Click **Users** on the left, then **greenjobs-backup**, then the **Security credentials** tab.
2. Under **Access keys**, click **Create access key**.
3. Choose **Other** and click **Next**. You can leave the description empty.
4. Click **Create access key**.
5. Keep this page open. It is the only time Amazon shows the secret part. Click **Show** to see it.

Then make the one-time link:

1. In a new browser tab, go to https://eu.onetimesecret.com/ (you do not need an account there).
2. In the large box, paste the access key ID, the secret access key and the exact bucket name, each on its own line.
3. Add a passphrase: a few random words that you have not used before.
4. Set it to expire in 7 days, or the nearest choice offered.
5. Create the link and copy it. Send me the link with **/secret/** in it. The one with **/receipt/** is yours to keep.
6. Please don't reveal the secret yourself to test the link, because it works only once.
7. Email me the link, and tell me the passphrase by phone. Please don't put the two in the same message.

Once I confirm the key works, close the Amazon page. If you downloaded or saved the key anywhere, delete that copy. If the link is lost or I find it already opened, switch that key off (section 8) and create a new one (section 7).

## 8. How to switch the key off

You can do this at any time without asking me. Do it straight away if you think someone else has seen the key.

1. Go to https://console.aws.amazon.com/iam/ and click **Users**, then **greenjobs-backup**, then the **Security credentials** tab.
2. Under **Access keys**, find the key and click **Actions**, then **Deactivate**, then **Deactivate** again to confirm. The key is now switched off.
3. Let me know, because the nightly copy to Amazon stops until there is a new key. Switching the key off does not remove the copies already there.
4. When you are sure the key is not needed, click **Actions**, then **Delete**, and follow the confirmation. Deleting is final. Deactivating can be undone.

## 9. Clear out old copies automatically

With this rule, Amazon removes each copy after about seven weeks. Without it, every copy would be kept for good and the cost would keep rising.

1. Go to https://console.aws.amazon.com/s3/ and click the bucket name, then the **Management** tab.
2. Click **Create lifecycle rule**.
3. For **Lifecycle rule name**, type **clear-old-copies**.
4. Choose **This rule applies to all objects in the bucket** and tick the box to confirm.
5. Tick **Expire current versions of objects** and **Permanently delete previous versions of objects**. Leave the others unticked.
6. For **Number of days after object creation**, type **35**.
7. For **Days after objects become noncurrent**, type **14**.
8. Click **Create rule**.

This rule keeps deleting old copies even if new ones stop arriving. If you ever switch the key off for more than a few days, tell me, so that we can pause this rule as well.

## 10. Tell me

Reply to my email with:

1. "AWS done".
2. The one-time link (the passphrase goes by phone).
3. A screenshot of the bucket list showing the name and **Europe (Ireland)**.

**What I do next:** I save the key in the backup program's protected settings, send the first copy, and check that it arrived whole. Then I practise restoring from it and tell you the result. After that a copy is sent with each nightly backup, with nothing for you to do.

## Please don't, for now

1. Don't create an access key under your own main login. Only the **greenjobs-backup** user should have one.
2. Don't turn off **Block Public Access** or **Bucket Versioning**.
3. Don't delete the bucket or close the account.
4. Don't remove the company card. If it is replaced, please update it in the account.
