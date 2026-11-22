# greenjobs.ie at Hosting Ireland: your two steps

Hi Diana,

This guide moves greenjobs.ie to the new site in two steps. You do both on your own, in your own Hosting Ireland login. I will never ask for your password, so please don't send it to anyone, me included.

**Step 1** you can do today. **Step 2** waits until I email you "go ahead".

If a screen ever looks different from what is described here, stop, take a screenshot, and reply to my email with it. Nothing is lost by stopping.

## Step 1: send me a copy of the current settings (you can do this now)

These settings (called "DNS records") tell the internet where the website and the email for greenjobs.ie live. I copy every one of them into the new system first, so your email keeps working when the site moves.

1. Go to https://clients.hostingireland.ie/clientarea.php and log in as usual.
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

Please wait for my email that says "go ahead". It will contain two names, which this guide calls **NS1** and **NS2**: they are the two names in my go-ahead email. I'll send it once the records from Step 1 are copied across. The aim is to have this done by **Mon 30 Nov**.

1. Before you start, take a screenshot of the page in point 3 below, so we have the old settings.
2. Log in, click **Domain**, then **My Domains**, then **Manage Domain** next to greenjobs.ie.
3. Find the nameservers on this page. Hosting Ireland's help says they are changed "from the same location" but does not name the button, so look for the word "Nameservers" in the DNS or Domains section.
   You should see four names, ending in webhostingireland.ie or webhostingireland.eu.
4. Replace them with the two names from my go-ahead email:
   - first box: {NS1} (the first name in my go-ahead email)
   - second box: {NS2} (the second name in my go-ahead email)
   - leave any other boxes empty.
5. Click save.
   You should see the two new names on the page.
6. Reply to my go-ahead email with "done" and a screenshot of the page.

The change can take a day or two to show everywhere. I'll email you when I can see it working.

**Please don't touch:** email or MX settings, renewal settings, domain lock or transfer settings, hosting or mailbox settings.

## The site's own emails

The new site sends its emails (job applications, job alerts) from send.greenjobs.ie. You don't need to set anything up for that; I add it myself.

## If something goes wrong

Reply to me with a screenshot. If I ask you to undo Step 2, go back to the same page and put the four old names back:
- ns1.webhostingireland.ie
- ns2.webhostingireland.ie
- ns3.webhostingireland.ie
- ns4.webhostingireland.eu

Thanks,
Debanjan, Founder, ProdCraft, debanjan@prodcraft.fyi

<!--
Sources (read 2026-11-22):
- https://clients.hostingireland.ie/index.php/knowledgebase/2231/DNS-Record-and-Nameserver-Amendments.html : Domain > My Domains > Manage Domain > Management Tools > DNS Manager; nameservers amended "from the same location" (no button name, no export option documented).
- Old nameservers: build/dns/ZONE_INVENTORY_2026-11-20.md.
- Plan: rethink_2026-11-20/DECISION.md; keith_pack_2026-11-20/QUESTIONS_FOR_KEITH.txt line 24; qa/ACCEPTANCE_CHECKLIST.md P1-DNS.
-->
