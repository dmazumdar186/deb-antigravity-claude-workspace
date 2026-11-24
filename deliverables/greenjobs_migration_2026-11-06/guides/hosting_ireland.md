# greenjobs.ie at Hosting Ireland: your two steps

Hi Diana,

This guide moves greenjobs.ie to the new site in two steps. You do both on your own, in your own Hosting Ireland login. I will never ask for your password, so please don't send it to anyone, me included.

**Step 1** you can do today. It changes nothing. **Step 2** waits until I email you "go ahead".

Two words you will see below:
1. **DNS records**: the settings that tell the internet where the website and the email for greenjobs.ie live.
2. **Nameservers**: the setting that says which company keeps those DNS records. Changing it in Step 2 is what moves the site.

If a screen ever looks different from what is described here, or you can't find a button, stop, take a screenshot, and reply to my email with it. Nothing is lost by stopping.

## Step 1: send me a copy of the current settings (you can do this now)

I copy every DNS record into the new system first, so your email keeps working when the site moves. In this step you only look and copy; please don't change anything.

1. Open your web browser and go to **https://clients.hostingireland.ie/clientarea.php**
   You should see the Hosting Ireland Client Area login page.
2. Type the email address and password you normally use for Hosting Ireland, then click **Login**.
   If you have forgotten the password, click **Forgot Password?** on the same page.
   You should now see your Client Area dashboard.
3. In the menu along the top of the page, click **My Domains**.
   On some screens this menu is called **Domain**. Either is fine.
4. In the list that opens under it, click **DNS Manager**.
   You should see a page with a drop-down list of your domains and a **Continue** button.
5. In the drop-down list, choose **greenjobs.ie**, then click **Continue**.
   You should now see the DNS page for greenjobs.ie: a list of lines, each with a type such as A, CNAME, MX or TXT, and below it a section called **Add New Record**.
6. If you don't see that page: click **My Domains** in the top menu, find greenjobs.ie in the list, click **Manage Domain** (or the spanner icon) next to it, and under **Management Tools** click **DNS Manager**.
   If you still can't find the list, take a screenshot of what you see and go to point 10.
7. Look on this page for a button that says export or download. Hosting Ireland's help does not mention one, so there probably isn't one. If you do see it, click it and save the file.
8. If there is no such button, take screenshots of the whole list. Start at the top, then scroll down and take another, until you reach the end. Every line should appear in at least one screenshot.
9. Please don't click **Add**, **Save** or **Delete** anywhere on this page.
10. Go to your email and open my email that came with this guide. Reply to it, and attach the file or the screenshots.
11. In the same reply, tell me which email addresses ending in @greenjobs.ie people use. In your email of 19 Nov you mentioned info@greenjobs.ie, rashieda.ely@greenjobs.ie and diana@greenjobs.ie. Please add any others, or write "that's all". If you're not sure, just say so.
12. Send the reply.

That's Step 1 done.

## Step 2: change the nameservers (only after my "go ahead" email)

Please wait for my email that says "go ahead". I'll send it once the records from Step 1 are copied across. It will contain two names, for example in a short list.

Please do Step 2 within one working day of that email, and by **12:00 on Tue 1 Dec** at the latest. If you can't do it by then, reply to the go-ahead email straight away and tell me.

1. Open my go-ahead email and leave it open. You will copy the two names from it.
2. Open a new tab in your web browser and go to **https://clients.hostingireland.ie/clientarea.php**
3. Log in as in Step 1.
   You should see your Client Area dashboard.
4. Click **My Domains** in the top menu (or the **Domains** box on the dashboard).
   You should see a list of your domains that includes greenjobs.ie.
5. On the greenjobs.ie line, click the small drop-down arrow beside the spanner icon.
6. In the menu that opens, click **Manage Nameservers**.
   You should see a page with two choices, **Use default nameservers** and **Use custom nameservers (enter below)**, and boxes holding four names:
   ns1.webhostingireland.ie, ns2.webhostingireland.ie, ns3.webhostingireland.ie and ns4.webhostingireland.eu.
   If there is no **Manage Nameservers** in that menu: click the spanner icon itself, then look in the **Manage** menu on the left for **Nameservers**.
7. Take a screenshot of this page before changing anything.
8. Click **Use custom nameservers (enter below)**.
9. In the **Nameserver 1** box, delete the name that is there. Copy the first name from my go-ahead email and paste it in.
10. In the **Nameserver 2** box, delete the name that is there. Copy the second name from my go-ahead email and paste it in.
11. Delete the names in all the other boxes, so they are empty. Only the two new names remain.
12. Check that there are no spaces before or after either name.
13. Click **Change Nameservers**.
   You should see a message that the change was made, and the two new names in the first two boxes.
14. Take a screenshot of this page.
15. If, instead of point 13 working, you see a message that the domain is locked, follow the section **If the domain is locked** below, then come back here.
16. Go back to my go-ahead email, reply to it, write "done", attach the screenshots from points 7 and 14 (and the one from the locked section, if you used it), and send it.

Hosting Ireland says the change often starts working within a few hours and can take up to 24 hours. During that time some visitors still see the old site; that is expected, and the old site keeps working. I'll email you when I can see the new one working.

## If the domain is locked

A "registrar lock" is a safety switch that stops changes to the domain. Only do this if Hosting Ireland shows you a message that the domain is locked.

1. Click **My Domains** in the top menu.
2. Click the spanner icon next to greenjobs.ie.
3. In the **Manage** menu on the left, click **Registrar Lock**.
   You should see the **Registrar Lock Status**.
4. Click **Disable Registrar Lock**.
5. Do points 4 to 14 of Step 2 again.
6. Come back to **Registrar Lock** (points 1 to 3 of this section) and click **Enable Registrar Lock**.
7. Take a screenshot showing the lock is back on, and add it to your "done" reply.

## Please don't touch

1. Email or MX settings (MX is the record that sends email to your inboxes).
2. Renewal or auto-renew settings.
3. Transfer settings. Please don't transfer the domain anywhere.
4. Hosting or mailbox settings.
5. The domain lock, unless the locked-domain section above applies.

## The site's own emails

The new site sends its own emails (job applications, job alerts). You don't need to set anything up for that; I add it myself.

## If something goes wrong

Reply to me with a screenshot. If I ask you to undo Step 2, go back to **Manage Nameservers** (points 2 to 6 of Step 2), choose **Use custom nameservers (enter below)**, put the four old names back, one per box, and click **Change Nameservers**:
1. ns1.webhostingireland.ie
2. ns2.webhostingireland.ie
3. ns3.webhostingireland.ie
4. ns4.webhostingireland.eu

You can also ring Hosting Ireland support on 01 9020020 at any point.

Thanks,
Debanjan, Founder, ProdCraft, debanjan@prodcraft.fyi
