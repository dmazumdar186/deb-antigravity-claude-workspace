# greenjobs.ie at Hosting Ireland: your two steps

Hi Diana,

This guide gets greenjobs.ie ready for the new site in two steps. You do both on your own, in your own Hosting Ireland login. I will never ask for your password, so please don't send it to anyone, me included.

**Step 1** you can do today. It changes nothing. Please do it by **Fri 27 Nov** if you can. **Step 2** waits until I email you "go ahead".

Two words you will see below:
1. **DNS records**: the settings that tell the internet where the website and the email for greenjobs.ie live.
2. **Nameservers**: the setting that says which company keeps those DNS records. Changing it in Step 2 hands the DNS records to the new system. It does not move the site: the old site keeps working until I switch it, planned for Thu 3 Dec.

If a screen ever looks different from what is described here, or you can't find a button, stop, take a screenshot, and reply to my email with it. Nothing is lost by stopping.

If you're not sure how to take a screenshot, a clear photo of the screen taken with your phone is fine too.

## Step 1: send me a copy of the current settings (you can do this now)

I copy every DNS record into the new system first, so your email and the website keep working after Step 2. In this step you only look and copy; please don't change anything.

1. Open your web browser and go to **https://clients.hostingireland.ie/clientarea.php**
   You should see the Hosting Ireland Client Area login page.
2. Type the email address and password you normally use for Hosting Ireland, then click **Login**.
   If you have forgotten the password, click **Forgot Password?** on the same page.
   You should now see your Client Area dashboard.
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
8. If you see an export or download button, click it and save the file. The file usually goes into the downloads folder on your computer.
9. If there is no such button, take screenshots of the whole list. Start at the top, then scroll down and take another, until you reach the end. Every line should appear in at least one screenshot.
10. Go to your email, open my email that came with this guide, and reply to it. One reply for all three guides is fine.
11. Attach the file or the screenshots.
12. In the same reply, tell me which email addresses ending in @greenjobs.ie people use. In your email of 19 Nov you mentioned info@greenjobs.ie, rashieda.ely@greenjobs.ie and diana@greenjobs.ie. Please add any others, or write "that's all". If you're not sure, just say so.
13. Send the reply.

That's Step 1 done.

## Step 2: change the nameservers (only after my "go ahead" email)

Please wait for my email that says "go ahead". I can only send it once I have your Step 1 reply and the records are copied across. It will contain two names.

Please do Step 2 within one working day of that email, and by **12:00 on Tue 1 Dec** at the latest. If you can't do it by then, reply to the go-ahead email straight away and tell me.

To copy a name, select it with your mouse, right-click and choose copy; to paste, right-click in the box and choose paste. Typing it carefully is fine too.

1. Open my go-ahead email and leave it open. You will copy the two names from it.
2. Open a new tab in your web browser and go to **https://clients.hostingireland.ie/clientarea.php**
3. Log in as in Step 1.
   You should see your Client Area dashboard.
4. Click **My Domains** in the top menu.
   (Or click the **Domains** box on the dashboard and go straight to point 6.)
5. In the list that opens under it, click **My Domains** again (if there is no such entry, the list you already see is fine).
   You should see a list of your domains that includes greenjobs.ie.
   If greenjobs.ie is not in the list, it may be in a different login. Stop, take a screenshot, and send it to me.
6. On the greenjobs.ie line, click the small drop-down arrow beside the spanner icon.
7. In the menu that opens, click **Manage Nameservers**.
   You should see a page with two choices, **Use default nameservers** and **Use custom nameservers (enter below)**, and boxes with the current names, such as ns1.webhostingireland.ie.
   If there is no **Manage Nameservers** in that menu: click the spanner icon itself, then look in the **Manage** menu on the left for **Nameservers**. If you can't find that either, stop, take a screenshot, and send it to me.
8. Take a screenshot of this page before changing anything.
9. Click **Use custom nameservers (enter below)**.
10. In the **Nameserver 1** box, delete the name that is there, then paste in the first name from my go-ahead email.
11. In the **Nameserver 2** box, delete the name that is there, then paste in the second name from my go-ahead email.
12. Delete the names in all the other boxes, so they are empty. Only the two new names remain.
13. Check that there are no spaces before or after either name.
14. Click **Change Nameservers**.
   If you see a message that the domain is locked, follow the section **If the domain is locked** below, then come back here.
   Otherwise, you should see the two new names in the first two boxes. If you don't, stop, take a screenshot, and send it to me. Please don't click **Change Nameservers** again.
15. Take a screenshot of this page.
16. Go back to my go-ahead email, reply to it, write "done", attach the screenshots from points 8 and 15 (and the one from the locked section, if you used it), and send it.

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
6. Do points 4 to 15 of Step 2 again.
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
1. Go back to **Manage Nameservers** (points 2 to 7 of Step 2).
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
