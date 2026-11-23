# greenjobs.ie at Hosting Ireland: your two steps

Hi Diana,

This guide moves greenjobs.ie to the new site in two steps. You do both on your own, in your own Hosting Ireland login. I will never ask for your password, so please don't send it to anyone, me included.

**Step 1** you can do today. **Step 2** waits until I email you "go ahead".

If a screen ever looks different from what is described here, stop, take a screenshot, and reply to my email with it. Nothing is lost by stopping.

## Step 1: send me a copy of the current settings (you can do this now)

These settings (called "DNS records") tell the internet where the website and the email for greenjobs.ie live. I copy every one of them into the new system first, so your email keeps working when the site moves.

1. Log in to your Hosting Ireland client area as usual.
   You should see your Hosting Ireland client area.
2. In the top menu, click **Domain**, then **My Domains**.
   You should see a list that includes greenjobs.ie.
3. Next to greenjobs.ie, click **Manage Domain**.
   You should see a page about greenjobs.ie.
4. Under **Management Tools**, click **DNS Manager**.
   You should see a list of records (lines with names such as MX, TXT or A).
5. If you see a button to export or download the list, click it and save the file.
   If there is no such button, take screenshots of the whole list instead, scrolling down until you reach the end.
6. Email the file (or the screenshots) to debanjan@prodcraft.fyi.
7. In the same email, tell me whether anyone uses an email address ending in @greenjobs.ie (for example yours or Keith's), and which addresses. If you're not sure, just say so.

That's Step 1 done. Please don't change anything on these screens.

## Step 2: change the nameservers (only after my "go ahead" email)

Please wait for my email that says "go ahead". It will contain two names. I'll send it once the records from Step 1 are copied across. Please do Step 2 within one working day of that email.

1. Log in, click **Domain**, then **My Domains**, then **Manage Domain** next to greenjobs.ie.
2. Find the nameservers on this page. Hosting Ireland's help says they are changed "from the same location" but does not name the button, so look for the word "Nameservers" in the DNS or Domains section.
   You should see four names, ending in webhostingireland.ie or webhostingireland.eu.
3. Take a screenshot of this page before changing anything.
4. Replace them with the two names from my go-ahead email:
   - first box: the first name in my go-ahead email
   - second box: the second name in my go-ahead email
   - delete the names in the third and fourth boxes, so only the two new names remain.
5. Click save.
   You should see the two new names on the page.
6. If instead you see a message that the domain is locked: turn the lock off, do points 4 and 5, then turn the lock back on.
7. Reply to my go-ahead email with "done", a screenshot of the page and, if you used point 6, a screenshot showing the lock is back on.

The change takes some time to show everywhere. I'll email you when I can see it working.

**Please don't touch:** email or MX settings, renewal settings, transfer settings, hosting or mailbox settings. Leave the domain lock on unless point 6 applies.

## The site's own emails

The new site sends its own emails (job applications, job alerts). You don't need to set anything up for that; I add it myself.

## If something goes wrong

Reply to me with a screenshot. If I ask you to undo Step 2, go back to the same page and put the four old names back:
- ns1.webhostingireland.ie
- ns2.webhostingireland.ie
- ns3.webhostingireland.ie
- ns4.webhostingireland.eu

Thanks,
Debanjan, Founder, ProdCraft, debanjan@prodcraft.fyi
