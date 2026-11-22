# greenjobs.co.uk at LetsHost: your two steps

Hi Diana,

This guide moves greenjobs.co.uk to the new site in two steps. You do both on your own, in your own LetsHost login. I will never ask for your password, so please don't send it to anyone, me included.

**Step 1** you can do today. **Step 2** waits until I email you "go ahead".

If a screen ever looks different from what is described here, stop, take a screenshot, and reply to my email with it. Nothing is lost by stopping. (LetsHost's own help pages say some of them are out of date, so menu names may differ a little.)

## Step 1: send me a copy of the current settings (you can do this now)

These settings (called "DNS records") tell the internet where the website and the email for greenjobs.co.uk live. I copy every one of them into the new system first, so your email keeps working when the site moves.

1. Log in to your LetsHost client area as usual.
   You should see your account page.
2. In the **Domains** menu, look for the DNS or Domains section for greenjobs.co.uk (LetsHost's older help calls it **Managed DNS**).
   You should see a list of records (lines with names such as MX, TXT or A).
3. If you see a button to export or download the list, click it and save the file.
   If there is no such button, take screenshots of the whole list instead, scrolling down until you reach the end.
4. If you can't find the list at all, that's fine: open a support ticket at https://www.letshostbilling.com/submitticket.php and ask: "Please email me the full DNS zone file for greenjobs.co.uk." Forward their reply to me.
5. Email the file (or the screenshots) to debanjan@prodcraft.fyi.
6. In the same email, tell me whether anyone uses an email address ending in @greenjobs.co.uk, and which addresses. If you're not sure, just say so.

That's Step 1 done. Please don't change anything on these screens.

## Step 2: change the nameservers (only after my "go ahead" email)

Please wait for my email that says "go ahead". It will contain two names, which this guide calls **NS1** and **NS2**: they are the two names in my go-ahead email. I'll send it once the records from Step 1 are copied across. The aim is to have this done by **Mon 30 Nov**.

1. Log in to your LetsHost client area.
2. Click **Domains**, then **My Domains**.
   You should see greenjobs.co.uk in the list.
3. Open the blue drop-down menu next to greenjobs.co.uk and choose **Manage Nameservers**.
   You should see three names: ns5.dnsireland.com, ns6.dnsireland.com and ns7.dnsireland.ie.
4. Take a screenshot of this page before changing anything.
5. Replace them with the two names from my go-ahead email:
   - first box: {NS1} (the first name in my go-ahead email)
   - second box: {NS2} (the second name in my go-ahead email)
   - clear any other boxes.
6. Click **Save**.
   You should see the two new names on the page.
7. If instead you see a message that the domain is locked: open the **Registrar Lock** tab, click **Disable Registrar Lock**, go back and do points 5 and 6, then turn the lock back on. Only do this if you see that message.
8. Reply to my go-ahead email with "done" and a screenshot of the page.

LetsHost says changes usually take 24 to 48 hours to show everywhere, rarely up to 72 hours. I'll email you when I can see it working.

**Please don't touch:** email or MX settings, renewal settings, transfer codes, and leave the Registrar Lock on unless point 7 applies.

## The site's own emails

The new site sends its emails (job applications, job alerts) from send.greenjobs.co.uk. You don't need to set anything up for that; I add it myself.

## If something goes wrong

Reply to me with a screenshot. If I ask you to undo Step 2, go back to **Manage Nameservers** and put the three old names back:
- ns5.dnsireland.com
- ns6.dnsireland.com
- ns7.dnsireland.ie

Thanks,
Debanjan, Founder, ProdCraft, debanjan@prodcraft.fyi

<!--
Sources (read 2026-11-22):
- https://kb.letshost.ie/how-do-i-change-my-domains-nameservers/ (legacy page; points to https://billing.letshost.ie/index.php?rp=/knowledgebase): Domains > My Domains, blue drop-down, Manage Nameservers, Save; Registrar Lock tab, Disable Registrar Lock; 24-48h, rarely 72h; ticket link.
- https://kb.letshost.ie/how-do-i-edit-the-dns-record-for-my-domain/ (legacy page): Domains > Managed DNS. No export option documented.
- Old nameservers: build/dns/ZONE_INVENTORY_2026-11-20.md.
- Plan: rethink_2026-11-20/DECISION.md; keith_pack_2026-11-20/QUESTIONS_FOR_KEITH.txt line 24; qa/ACCEPTANCE_CHECKLIST.md P1-DNS.
-->
