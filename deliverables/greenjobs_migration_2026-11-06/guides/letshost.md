# greenjobs.co.uk at LetsHost: your two steps

Hi Diana,

This guide moves greenjobs.co.uk to the new site in two steps. You do both on your own, in your own LetsHost login. I will never ask for your password, so please don't send it to anyone, me included.

**Step 1** you can do today. It changes nothing. **Step 2** waits until I email you "go ahead".

Two words you will see below:
1. **DNS records**: the settings that tell the internet where the website and the email for greenjobs.co.uk live.
2. **Nameservers**: the setting that says which company keeps those DNS records. Changing it in Step 2 is what moves the site.

If a screen ever looks different from what is described here, or you can't find a button, stop, take a screenshot, and reply to my email with it. Nothing is lost by stopping.

## Step 1: send me a copy of the current settings (you can do this now)

I copy every DNS record into the new system first, so your email keeps working when the site moves. In this step you only look and copy; please don't change anything.

1. Open your web browser and go to **https://billing.letshost.ie/clientarea.php**
   You should see the LetsHost client area login page.
2. Log in with the email address and password you normally use for LetsHost.
   You should now see your client area.
3. In the menu along the top, click **Domains**.
4. In the list that opens under it, click **Managed DNS**.
   You should see a page listing the domains whose DNS LetsHost manages, and a button called **Add New Zone**. Please don't click **Add New Zone**.
5. If greenjobs.co.uk is in that list, click it.
   You should see a list of lines, each with a type such as A, CNAME, MX or TXT.
6. Look on this page for a button that says export or download. LetsHost's help does not mention one, so there probably isn't one. If you do see it, click it and save the file.
7. If there is no such button, take screenshots of the whole list. Start at the top, then scroll down and take another, until you reach the end. Every line should appear in at least one screenshot. Then go to point 12.
8. If greenjobs.co.uk is not in the list, or you can't find **Managed DNS**, that's fine: LetsHost support can send the settings instead. Go to **https://billing.letshost.ie/submitticket.php** (this opens a support ticket, a message to LetsHost support).
9. If it asks you to choose a department, choose the one for support or technical help.
10. As the subject, type: DNS zone file for greenjobs.co.uk
11. As the message, type: "Please email me the full DNS zone file (every DNS record) for greenjobs.co.uk. Please don't change anything." Then submit the ticket. When LetsHost replies, forward their reply to me.
12. Go to your email and open my email that came with this guide. Reply to it, and attach the file or the screenshots (or say that you have opened a ticket with LetsHost).
13. In the same reply, tell me which email addresses ending in @greenjobs.co.uk people use. In your email of 19 Nov you mentioned info@greenjobs.co.uk. Please add any others, or write "that's all". If you're not sure, just say so.
14. Send the reply.

That's Step 1 done.

## Step 2: change the nameservers (only after my "go ahead" email)

Please wait for my email that says "go ahead". I'll send it once the records from Step 1 are copied across. It will contain two names.

Please do Step 2 within one working day of that email, and by **12:00 on Tue 1 Dec** at the latest. If you can't do it by then, reply to the go-ahead email straight away and tell me.

1. Open my go-ahead email and leave it open. You will copy the two names from it.
2. Open a new tab in your web browser and go to **https://billing.letshost.ie/clientarea.php**
3. Log in as in Step 1.
4. In the top menu, click **Domains**, then **My Domains**.
   You should see a list of your domains that includes greenjobs.co.uk.
5. On the greenjobs.co.uk line, click the green **Active** button on the right.
   If there is no green button, open the blue drop-down menu (or blue spanner icon) on the right of the same line instead.
6. Click **Nameservers** in the menu on the left (in the blue drop-down it is called **Manage Nameservers**).
   You should see three names: ns5.dnsireland.com, ns6.dnsireland.com and ns7.dnsireland.ie.
7. Take a screenshot of this page before changing anything.
8. Make sure the choice **use custom nameservers** is selected. Click it if it isn't.
9. In the first box, delete the name that is there. Copy the first name from my go-ahead email and paste it in.
10. In the second box, delete the name that is there. Copy the second name from my go-ahead email and paste it in.
11. Delete the name in the third box, and in any other boxes, so they are empty. Only the two new names remain.
12. Check that there are no spaces before or after either name.
13. Click **Change Nameservers** (on some screens the button says **Save**).
   You should see a message that the change was made, and the two new names in the first two boxes.
14. Take a screenshot of this page.
15. If, instead of point 13 working, you see a message such as "Nameserver Change Failed - Domain Locked", follow the section **If the domain is locked** below, then come back here.
16. Go back to my go-ahead email, reply to it, write "done", attach the screenshots from points 7 and 14 (and the one from the locked section, if you used it), and send it.

LetsHost says changes usually take 24 to 48 hours to show everywhere, rarely up to 72 hours. During that time some visitors still see the old site; that is expected, and the old site keeps working. I'll email you when I can see the new one working.

## If the domain is locked

A "registrar lock" is a safety switch that stops changes to the domain. Only do this if LetsHost shows you a message that the domain is locked.

1. In the top menu, click **Domains**, then **My Domains**.
2. Click the green **Active** button (or the blue spanner icon) on the greenjobs.co.uk line.
3. Under the **Manage** tab on the left, click **Registrar Lock**.
4. Click the **Disable Registrar Lock** button.
5. Do points 4 to 14 of Step 2 again.
6. Come back to **Registrar Lock** (points 1 to 3 of this section) and click **Enable Registrar Lock**.
7. Take a screenshot showing the lock is back on, and add it to your "done" reply.

## Please don't touch

1. Email or MX settings (MX is the record that sends email to your inboxes).
2. Renewal settings.
3. Transfer codes. Please don't transfer the domain anywhere.
4. **Add New Zone** on the Managed DNS page.
5. The Registrar Lock, unless the locked-domain section above applies.

## The site's own emails

The new site sends its own emails (job applications, job alerts). You don't need to set anything up for that; I add it myself.

## If something goes wrong

Reply to me with a screenshot. If I ask you to undo Step 2, go back to the nameservers page (points 2 to 6 of Step 2), put the three old names back, one per box, and click **Change Nameservers**:
1. ns5.dnsireland.com
2. ns6.dnsireland.com
3. ns7.dnsireland.ie

Thanks,
Debanjan, Founder, ProdCraft, debanjan@prodcraft.fyi
