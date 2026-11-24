# greenjobs.co.uk at LetsHost: your two steps

Hi Diana,

This guide gets greenjobs.co.uk ready for the new site in two steps. You do both on your own, in your own LetsHost login. I will never ask for your password, so please don't send it to anyone, me included. **DNS records** are the settings that tell the internet where the website and the email for greenjobs.co.uk live. **Nameservers** are the setting that says which company keeps those DNS records; changing it in Step 2 hands the records to the new system but does not move the site, which keeps working until I switch it, planned for Thu 3 Dec.

**Step 1** you can do today. It changes nothing. Please do it by **Fri 27 Nov** if you can. **Step 2** waits until I email you "go ahead".

If a screen ever looks different from what is described here, or you can't find a button, stop, take a screenshot, and reply to my email with it.

## Step 1: send me a copy of the current settings (you can do this now)

I copy every DNS record into the new system first, so your email and the website keep working after Step 2. In this step you only look and copy; please don't change anything.

1. Go to **https://billing.letshost.ie/clientarea.php**
   You should see the LetsHost client area login page.
2. Log in with your usual LetsHost details.
3. In the menu along the top, click **Domains**.
4. In the list that opens under it, click **Managed DNS**.
   You should see a page listing the domains whose DNS LetsHost manages, and a button called **Add New Zone**. Please don't click **Add New Zone**.
   If you can't find **Managed DNS**, go straight to point 9.
5. If greenjobs.co.uk is in that list, click it. You should see a list of lines, each with a type such as A, CNAME, MX or TXT. Then go to point 6. If it is not in the list, go straight to point 9.
6. Please don't change anything on this page.
7. If you see an export or download button, use it. Then go to point 13.
8. If there is no such button, take screenshots covering every line of the list, with the domain name visible. Then go to point 13.
9. If greenjobs.co.uk was not in the Managed DNS list, or you couldn't find **Managed DNS**, ask LetsHost support to send the settings instead: go to **https://billing.letshost.ie/submitticket.php**
10. If it asks you to choose a department, choose the one closest to support or technical help. If you're not sure which, stop, take a screenshot, and send it to me.
   If the form has other boxes (for example a related service or a priority), choose greenjobs.co.uk if it is offered and leave the rest as they are.
11. As the subject, type: DNS zone file for greenjobs.co.uk
12. As the message, type: "Please email me the full DNS zone file (every DNS record) for greenjobs.co.uk. Please don't change anything." Then submit the ticket.
   LetsHost replies by email. When they reply, forward their reply to me. Please don't wait for their reply before doing point 13.
13. Reply to my email that came with the guides, attaching the file or screenshots (or saying that you have opened a ticket with LetsHost), and tell me which email addresses ending in @greenjobs.co.uk people use. In your email of 19 Nov you mentioned info@greenjobs.co.uk. Please add any others, or write "that's all". One reply for all three guides is fine.

That's Step 1 done.

## Step 2: change the nameservers (only after my "go ahead" email)

Please wait for my email that says "go ahead". I can only send it once I have your Step 1 reply and the records are copied across. It will contain two names.

Please do Step 2 within one working day of that email, and by **12:00 on Tue 1 Dec** at the latest. If you can't do it by then, reply to the go-ahead email straight away and tell me.

1. In a new tab, go to **https://billing.letshost.ie/clientarea.php** and log in as in Step 1.
2. In the top menu, click **Domains**.
3. In the list that opens under it, click **My Domains**.
   You should see a list of your domains that includes greenjobs.co.uk.
   If greenjobs.co.uk is not in the list, it may be in a different login. Stop, take a screenshot, and send it to me.
4. On the greenjobs.co.uk line, click the green **Active** button on the right.
   If there is no green button, open the blue drop-down menu (or blue spanner icon) on the right of the same line instead.
5. Click **Nameservers** in the menu on the left (in the blue drop-down it is called **Manage Nameservers**).
   You should see three names: ns5.dnsireland.com, ns6.dnsireland.com and ns7.dnsireland.ie.
   If you can't find **Nameservers**, stop, take a screenshot, and send it to me.
6. Take a screenshot of this page before changing anything.
7. Make sure the choice **use custom nameservers** is selected.
8. In the first box, replace the name with the first name from my go-ahead email.
9. In the second box, replace the name with the second name from my go-ahead email.
10. Empty the third box and any other boxes, so only the two new names remain, with no spaces before or after.
11. Click **Change Nameservers** (on some screens the button says **Save**).
   If you see a message such as "Nameserver Change Failed - Domain Locked", follow the section **If the domain is locked** below, then come back here.
   Otherwise, you should see the two new names in the first two boxes. If you don't, stop, take a screenshot, and send it to me. Please don't click the button again.
12. Take a screenshot of this page.
13. Reply "done" to my go-ahead email, attaching the screenshots from points 6 and 12 (and the one from the locked section, if you used it).

LetsHost says changes usually take 24 to 48 hours to show everywhere, rarely up to 72 hours. Nothing changes for visitors: the old site keeps working until I switch it, planned for Thu 3 Dec. I'll email you when I have checked that the change worked.

## If the domain is locked

A "registrar lock" is a safety switch that stops changes to the domain. Only do this if LetsHost shows you a message that the domain is locked.

1. In the top menu, click **Domains**.
2. In the list that opens under it, click **My Domains**.
3. Click the green **Active** button (or the blue spanner icon) on the greenjobs.co.uk line.
4. Under the **Manage** tab on the left, click **Registrar Lock**.
   If you don't see **Registrar Lock**, stop, take a screenshot, and send it to me.
5. Click the **Disable Registrar Lock** button.
6. Do points 2 to 12 of Step 2 again.
7. Come back to **Registrar Lock** (points 1 to 4 of this section) and click **Enable Registrar Lock**.
8. Take a screenshot showing the lock is back on, and add it to your "done" reply.

## Please don't touch

1. Email or MX settings (MX is the record that sends email to your inboxes).
2. Renewal settings.
3. Transfer codes. Please don't transfer the domain anywhere.
4. **Add New Zone** on the Managed DNS page.
5. The Registrar Lock, unless the locked-domain section above applies.

## The site's own emails

The new site sends its own emails (job applications, job alerts). You don't need to set anything up for that; I add it myself.

## If something goes wrong

Reply to me with a screenshot. If you already clicked **Change Nameservers** or **Save**, tell me that first.

If I ask you to undo Step 2:
1. Go back to the nameservers page (points 1 to 5 of Step 2).
2. Put the old names back, one per box, as many as fit. If there are fewer boxes than names, stop, take a screenshot, and send it to me.
3. Click **Change Nameservers** (or **Save**). If a message says the domain is locked, use **If the domain is locked** first (points 1 to 5), then come back to this point, and afterwards do points 7 and 8 of that section.

The old names are:
1. ns5.dnsireland.com
2. ns6.dnsireland.com
3. ns7.dnsireland.ie

Thanks,
Debanjan, Founder, ProdCraft, debanjan@prodcraft.fyi
