# greenjobs.ie at Hosting Ireland: your two steps

Hi Diana,

This guide gets greenjobs.ie ready for the new site in two steps. You do both on your own, in your own Hosting Ireland login. I will never ask for your password, so please don't send it to anyone, me included. **DNS records** are the settings that tell the internet where the website and the email for greenjobs.ie live. **Nameservers** are the setting that says which company keeps those DNS records; changing it in Step 2 hands the records to the new system but does not move the site, which keeps working until I switch it, planned for Thu 3 Dec.

**Step 1** you can do today. It changes nothing. Please do it by **Fri 27 Nov** if you can. **Step 2** waits until I email you "go ahead".

If a screen ever looks different from what is described here, or you can't find a button, stop, take a screenshot, and reply to my email with it.

## Step 1: send me a copy of the current settings (you can do this now)

I copy every DNS record into the new system first, so your email and the website keep working after Step 2. In this step you only look and copy; please don't change anything.

1. Go to **https://clients.hostingireland.ie/clientarea.php**
   You should see the Hosting Ireland Client Area login page.
2. Log in with your usual Hosting Ireland details.
3. In the menu along the top of the page, click **My Domains**.
   On some screens this menu is called **Domain**. Either is fine.
4. In the list that opens under it, click **DNS Manager**.
   You should see a page with a drop-down list of your domains and a **Continue** button.
5. In the drop-down list, choose **greenjobs.ie**.
   If greenjobs.ie is not in the list at all, it may be in a different login. Don't look further: take a screenshot of the list, go to point 10, and tell me in your reply which domains you do see.
6. Click **Continue**.
   You should now see the DNS page for greenjobs.ie: a list of lines, each with a type such as A, CNAME, MX or TXT, and below it a section called **Add New Record**.
   If you don't see that page: click **My Domains** in the top menu, then **My Domains** again in the list that opens, find greenjobs.ie, click **Manage Domain** (or the spanner icon) next to it, and under **Management Tools** click **DNS Manager**.
   If you still can't find the list, take a screenshot of what you see and go to point 10.
7. Please don't click **Add**, **Save** or **Delete** anywhere on this page.
8. If you see an export or download button, use it.
9. If there is no such button, take screenshots covering every line of the list, with the domain name visible.
10. Reply to my email that came with the guides, attaching the file or screenshots, and tell me which email addresses ending in @greenjobs.ie people use. In your email of 19 Nov you mentioned info@greenjobs.ie, rashieda.ely@greenjobs.ie and diana@greenjobs.ie. Please add any others, or write "that's all". One reply for all three guides is fine.

That's Step 1 done.

## Step 2: change the nameservers (only after my "go ahead" email)

Please wait for my email that says "go ahead". I can only send it once I have your Step 1 reply and the records are copied across. It will contain two names.

Please do Step 2 within one working day of that email, and by **12:00 on Tue 1 Dec** at the latest. If you can't do it by then, reply to the go-ahead email straight away and tell me.

1. In a new tab, go to **https://clients.hostingireland.ie/clientarea.php** and log in as in Step 1.
2. Click **My Domains** in the top menu.
   (Or click the **Domains** box on the dashboard and go straight to point 4.)
3. In the list that opens under it, click **My Domains** again (if there is no such entry, the list you already see is fine).
   You should see a list of your domains that includes greenjobs.ie.
   If greenjobs.ie is not in the list, it may be in a different login. Stop, take a screenshot, and send it to me.
4. On the greenjobs.ie line, click the small drop-down arrow beside the spanner icon.
5. In the menu that opens, click **Manage Nameservers**.
   You should see a page with two choices, **Use default nameservers** and **Use custom nameservers (enter below)**, and boxes with the current names, such as ns1.webhostingireland.ie.
   If there is no **Manage Nameservers** in that menu: click the spanner icon itself, then look in the **Manage** menu on the left for **Nameservers**. If you can't find that either, stop, take a screenshot, and send it to me.
6. Take a screenshot of this page before changing anything.
7. Click **Use custom nameservers (enter below)**.
8. In the **Nameserver 1** box, replace the name with the first name from my go-ahead email.
9. In the **Nameserver 2** box, replace the name with the second name from my go-ahead email.
10. Empty any other boxes, so only the two new names remain, with no spaces before or after.
11. Click **Change Nameservers**.
   If you see a message that the domain is locked, follow the section **If the domain is locked** below, then come back here.
   Otherwise, you should see the two new names in the first two boxes. If you don't, stop, take a screenshot, and send it to me. Please don't click **Change Nameservers** again.
12. Take a screenshot of this page.
13. Reply "done" to my go-ahead email, attaching the screenshots from points 6 and 12 (and the one from the locked section, if you used it).

Hosting Ireland says the change often starts working within a few hours and can take up to 24 hours. Nothing changes for visitors: the old site keeps working until I switch it, planned for Thu 3 Dec. I'll email you when I have checked that the change worked.

## If the domain is locked

A "registrar lock" is a safety switch that stops changes to the domain. Only do this if Hosting Ireland shows you a message that the domain is locked.

1. Click **My Domains** in the top menu.
2. In the list that opens under it, click **My Domains** again (if there is no such entry, the list you already see is fine).
3. Click the spanner icon next to greenjobs.ie.
4. In the **Manage** menu on the left, click **Registrar Lock**.
   You should see the **Registrar Lock Status**.
   If you don't see **Registrar Lock**, stop, take a screenshot, and send it to me.
5. Click **Disable Registrar Lock**.
6. Do points 2 to 12 of Step 2 again.
7. Come back to **Registrar Lock** (points 1 to 4 of this section) and click **Enable Registrar Lock**.
8. Take a screenshot showing the lock is back on, and add it to your "done" reply.

## Please don't touch

1. Email or MX settings (MX is the record that sends email to your inboxes).
2. Renewal or auto-renew settings.
3. Transfer settings. Please don't transfer the domain anywhere.
4. Hosting or mailbox settings.
5. The domain lock, unless the locked-domain section above applies.

## The site's own emails

The new site sends its own emails (job applications, job alerts). You don't need to set anything up for that; I add it myself.

## If something goes wrong

Reply to me with a screenshot. If you already clicked **Change Nameservers**, tell me that first.

If I ask you to undo Step 2:
1. Go back to **Manage Nameservers** (points 1 to 5 of Step 2).
2. Choose **Use custom nameservers (enter below)**.
3. Put the old names back, one per box, as many as fit. If there are fewer boxes than names, stop, take a screenshot, and send it to me.
4. Click **Change Nameservers**. If a message says the domain is locked, use **If the domain is locked** first (points 1 to 5), then come back to this point, and afterwards do points 7 and 8 of that section.

The old names are:
1. ns1.webhostingireland.ie
2. ns2.webhostingireland.ie
3. ns3.webhostingireland.ie
4. ns4.webhostingireland.eu

If I ask you to, you can also ring Hosting Ireland support on 01 9020020.

Thanks,
Debanjan, Founder, ProdCraft, debanjan@prodcraft.fyi
