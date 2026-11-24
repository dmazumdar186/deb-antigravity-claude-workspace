# Diana walkthrough of the three domain guides (internal, never sent, not committed)

Read as Diana Lupu (finance administrator, has never changed DNS), step by step, against the providers' help pages re-fetched on 2026-11-24 (URLs in `guides/SOURCES.md`). Files read: `outbound_2026-11-24/EMAIL_DIANA_GUIDES.txt`, `guides/hosting_ireland.md`, `guides/letshost.md`, `guides/123reg.md`, `outbound_2026-11-25/EMAIL_DIANA_UPDATE.txt`. The guides were not edited.

## Verdicts

| Guide | Verdict | Blocking reason |
|---|---|---|
| Hosting Ireland (greenjobs.ie) | **FIX** (1 blocking, 3 small) | Step 2 point 4: **My Domains** in the top menu opens a list, not the domain list; she must click **My Domains** a second time (Hosting Ireland article 2461: "Go to My Domains > My Domains"). Same in the lock section. |
| LetsHost (greenjobs.co.uk) | **FIX** (1 blocking, 3 small) | Step 1 point 5 has no "if it is not there" branch, and the ticket form (the likely route, since greenjobs.co.uk uses ns5/ns6/ns7.dnsireland, not the ns9/ns10 that Managed DNS uses per article 39) has boxes the guide does not mention. |
| 123 Reg (8 sector domains) | **FIX** (2 blocking, 3 small) | Step 2 point 5 tells her to expect something she will likely not see (the domaincontrol.com names are 123 Reg's own default, so **123 Reg Nameservers** is probably already selected and the boxes may be empty); Step 1 point 9 does not say how to get back to the domain list. |

None is HOLD: the paths, labels and branches match the providers' current pages, the "stop and screenshot" line catches the unverified parts, and nothing reverses what she was told.

## Consistency checks (all PASS)

1. Cover email: three guides, two steps each, Step 2 waits for "go ahead", 123 Reg also waits for Keith: matches all three guides (hosting_ireland.md:7, letshost.md:7, 123reg.md:17).
2. Update email ask 1: Step 2 of Hosting Ireland and LetsHost "within one working day of that email, and by 12:00 on Tue 1 Dec at the latest": matches hosting_ireland.md:45 and letshost.md:44 word for word. 123reg.md:52 has "within one working day" and no date, which fits "123 Reg waits for Keith".
3. Order: the update email refers to "Step 2 of the ... guides", so the guides email must go before the update email (FINAL_CHECK.md:74, :103 say it is not yet sent).
4. Passwords: "I will never ask for a password" in the cover email; every guide repeats it, 123 Reg adds the verification code. Consistent.
5. Format: numbered steps throughout, no "-" bullets, plain words; jargon (DNS records, nameservers, registrar lock, MX, support ticket) is explained at first use. "Zone file" appears only inside the text she types to LetsHost, which is fine.
6. Old nameservers in each guide match build/dns/ZONE_INVENTORY_2026-11-20.md:11-21.

## Cross-cutting gaps (all three guides)

C1. **No date for Step 1** (blocking in effect, not in wording). Every guide says "you can do this today" but none says by when. The go-ahead needs the Step 1 records first, and the accounts are due by Fri 27 Nov / 09:00 Mon 30 Nov, so a Step 1 that arrives on Mon 30 squeezes the 12:00 Tue 1 Dec deadline. This adds a date and changes nothing she was told. Replace line 7 of hosting_ireland.md and letshost.md with:
> **Step 1** you can do today. It changes nothing. Please do it by **Fri 27 Nov** if you can. **Step 2** waits until I email you "go ahead".

In 123reg.md line 17, insert "Please do it by **Fri 27 Nov** if you can." after "It changes nothing." Add the same sentence to the cover email after "it sends me a copy of the current settings."

C2. **"Take a screenshot" is assumed.** She may not know how. Add to the "If a screen ever looks different" paragraph in each guide (hosting_ireland.md:13, letshost.md:13, 123reg.md:23), as a new paragraph after it:
> To take a screenshot: on a Windows computer, press the Windows key, Shift and S together, then drag across the screen; on a Mac, press Command, Shift and 4 together, then drag. The picture is saved, or copied so you can paste it into your email.

C3. **Where the downloaded file goes.** The export points say "save the file" / "Your browser downloads a file" but not where to find it to attach. Append to hosting_ireland.md Step 1 point 7, letshost.md Step 1 point 6 and 123reg.md Step 1 point 5:
> The file usually goes into your **Downloads** folder.

C4. **Domain not in the list / more than one login.** None of the guides says what to do if the domain is missing (it may sit in a different login, for example Keith's). Add after hosting_ireland.md Step 1 point 5, letshost.md Step 1 point 4, 123reg.md Step 1 point 3 (renumbering is not needed if put as a second line under the point):
> If [the domain] is not in your list at all, it may be in a different login. Don't look further: tell me in your reply which domains you do see.

C5. **The success message is not documented by any provider** (SOURCES.md "NOT VERIFIED"), yet hosting_ireland.md:65 and letshost.md:62 say "You should see a message that the change was made". If no message appears she will think it failed. Replace in both:
> The page may show a message that the change was made. Either way, the two new names should now be in the first two boxes.

C6. **One cover email, three guides.** Each guide says "reply to my email that came with this guide". Fine, but add to the cover email after point 3: "You can send one reply for each guide, or one reply for all three, whichever is easier."

## Hosting Ireland: step by step

Step 1
1. Points 1-2: URL, **Login**, **Forgot Password?** match article 2440. PASS.
2. Points 3-4: **My Domains** > **DNS Manager** match article 2456; "Domain" alternative covers article 2231. PASS.
3. Point 5: drop-down + **Continue** match 2456. PASS. Add C4.
4. Point 6 fallback: matches 2231. PASS.
5. Points 7-9: no export (2456 confirms), screenshots, don't click **Add/Save/Delete**. PASS. Add C3.
6. Points 10-12: clear what to send and how. PASS.

Step 2
1. Points 1-3: PASS.
2. **Point 4 (blocking).** Clicking **My Domains** in the top menu opens a short list (Step 1 point 4 already relies on this); the domain list is one more click. Replace with:
> 4. Click **My Domains** in the top menu, then click **My Domains** again in the list that opens under it. (Or click the **Domains** box on the dashboard.)
>    You should see a list of your domains that includes greenjobs.ie.
3. Points 5-6: drop-down beside the spanner > **Manage Nameservers**, the two choices: match article 2455. The article shows three boxes; the guide's "delete the names in all the other boxes" covers any number. PASS.
4. Points 7-12: PASS. A tip for copy and paste would help someone non-technical; advice only: "To copy, select the name with your mouse, right-click and choose Copy; to paste, right-click in the box and choose Paste. Typing it carefully is fine too."
5. Point 13: **Change Nameservers** matches 2455. Apply C5.
6. Points 14-16: PASS.

Lock section
1. **Point 1 (blocking, same cause as Step 2 point 4).** Replace with:
> 1. Click **My Domains** in the top menu, then **My Domains** again in the list that opens.
2. Points 2-7: match article 2461 (spanner > **Manage** > **Registrar Lock** > **Disable/Enable Registrar Lock**). Article 2461 lists the lock only for .com/.net/.org/.info/.biz, so for greenjobs.ie this section will most likely never be used; the "Only do this if" line is right.

Don't touch, undo, support line: clear. PASS.

## LetsHost: step by step

Step 1
1. Points 1-4: URL, **Domains** > **Managed DNS**, don't click **Add New Zone**: match article 39. PASS.
2. **Point 5 (blocking).** She is told what to do if the domain is there but not what to do if it isn't until point 8, three points later; a literal reader does points 6-7 on an empty page. Replace with:
> 5. If greenjobs.co.uk is in that list, click it and carry on with point 6.
>    If it is not in the list (this is quite likely), go straight to point 8.
>    You should see a list of lines, each with a type such as A, CNAME, MX or TXT.
3. Points 6-7: PASS. Add C3 to point 6.
4. **Points 9-11 (blocking with point 5).** The support form usually also has boxes such as a related service and a priority, which the guide does not mention, and she is not told she is waiting for an email. Replace point 9 with:
> 9. If it asks you to choose a department, choose the one for support or technical help. If the form has other boxes (for example a related service or a priority), choose greenjobs.co.uk if it is offered and leave the rest as they are.

and append to point 11:
> LetsHost replies by email, usually within a day. Please don't wait for their reply before doing points 12 to 14.
5. Points 12-14: PASS.

Step 2
1. Points 4-6: **Domains** > **My Domains** > green **Active** > **Nameservers**, with the blue drop-down > **Manage Nameservers** alternative: match articles 315 and 47. PASS.
2. Points 8-12: "use custom nameservers" matches 39 and 47. PASS.
3. Point 13: **Change Nameservers** (315) / **Save** (47) both given. PASS. Apply C5.
4. Point 15: error text matches article 42. PASS.

Lock section: matches article 45 (spanner > **Manage** > **Registrar Lock**; the site shows the buttons in capitals, which she will still recognise). Article 45 lists .com/.net/.org/.info/.biz, not .co.uk, so likely unused. PASS.

Undo, small fix: "click **Change Nameservers**" should read "click **Change Nameservers** (or **Save**)", to match Step 2 point 13.

## 123 Reg: step by step

Step 1
1. Points 1-2: URL and the two landing pages (My Products / Domain Portfolio) match both help sets. Small fix: 123 Reg may ask for a code at login too. Append to point 2:
> If 123 Reg asks for a code sent by text message or email, type it in. Please don't send it to anyone.
2. Point 3: **Manage** from My Products (support page) / click the domain (help page 664). PASS. Add C4.
3. Point 4: **DNS** matches both. "Row of tabs" is not described by the new help page, but the stop line covers it. PASS.
4. Point 5: Actions > Export Zone File is GoDaddy's documented path (article 4166), correctly flagged "may not be there". Add C3.
5. Points 6-8: PASS.
6. **Point 9 (blocking).** Eight loops with no way back to the list. Replace with:
> 9. Go back to your list of domains: click your browser's back arrow until you see **My Products** or **Domain Portfolio** again (or go to **https://account.123-reg.co.uk/** again). Then do points 3 to 8 for each of the other 7 domains, in the order listed at the top of this guide. Tick each one off as you go, and make sure the domain's name can be seen in each screenshot.
7. Points 10-12: PASS; the mailbox question is clear and ties to Keith.

Step 2
1. Points 1-4: PASS.
2. **Point 5 (blocking).** All 8 domains use nsXX.domaincontrol.com, which 123 Reg's own page ("What are the 123 Reg nameservers") gives as the current 123 Reg nameservers. So the page will most likely show **123 Reg Nameservers** already chosen, possibly with no names in boxes. Telling her to expect "the domain's two current names" invites a "this isn't what it says" stop on every domain. Replace the "You should see" line with:
> You should see two choices: **123 Reg Nameservers** and **I'll use my own nameservers**. One of them is already chosen, most likely **123 Reg Nameservers**. You may or may not see the current names; either is fine.
3. Points 6-10: PASS.
4. Point 11: **Save**, then **Continue**: matches page 664. PASS.
5. Point 12: verification code: matches page 664. PASS.
6. Point 14, small fix. 123 Reg's support page says to unlock the domain *before* changing nameservers, and all 8 are .com, which are usually locked. The guide's "only if you see a lock message" is safe, but a locked domain may simply refuse to save. Replace with:
> 14. If, instead, you see a message that the domain is locked, or the new names do not stay after you click **Save**, follow the section **If the domain is locked** below for that domain, then come back here.

Lock section: matches the support page ("All Products and Services" > **Manage All** > tick > **Lock** / **More** > **Turn Lock Off** / **Turn Lock On** > **Continue**). Only the older screens are documented; append to point 2: "If you don't see **All Products and Services**, stop, take a screenshot and send it to me."

Undo (advice, not blocking): the old setting is most likely **123 Reg Nameservers**, not typed domaincontrol.com names, and "Please don't touch" item 4 forbids that option. An undo only happens on Debanjan's instruction, so he can say which option at that time; consider deleting the undo name list and writing "I'll tell you exactly what to choose." Left as is, it still works if typed names are accepted.

Don't touch: clear. PASS.

## After the fixes

Regenerate `outbound_2026-11-25/guides_pdf/` (html + pdf) from the edited .md files; the PDFs are what is attached. Send the guides email before the update email.

---

# Walkthrough 2 (revised guides and cover email, re-read 2026-11-24)

Re-walked as Diana, point by point, against the same provider pages fetched for walkthrough 1 (Hosting Ireland 2440/2455/2456/2461; LetsHost 39/45/47/315; 123 Reg support + help 664/19239, lock page, nameservers page; GoDaddy 4166). Files: `guides/hosting_ireland.md`, `guides/letshost.md`, `guides/123reg.md` (all 15:25:58), `outbound_2026-11-24/EMAIL_DIANA_GUIDES.txt`.

## Verdicts

| Item | Verdict | Note |
|---|---|---|
| Cover email | **SEND** | Numbered, no signature, Step 1 by Fri 27 Nov, one-reply option, 123 Reg waits for Keith. |
| Hosting Ireland | **SEND** | All walkthrough 1 fixes applied; every label and path matches the help pages. |
| LetsHost | **SEND** | All fixes applied; one optional reorder below. |
| 123 Reg | **SEND** | All fixes applied; the undo now follows her own "before" screenshot, which settles the 123 Reg Nameservers question. |

## Walkthrough 1 fixes: check

1. HI double **My Domains** click: Step 2 points 4-5, lock points 1-2, Step 1 point 6 fallback. Applied.
2. LH "not in Managed DNS" branch (points 4, 5 → 9) and ticket form boxes (point 10), "don't wait for their reply" (point 12). Applied.
3. 123 Step 2 point 7 expects either option chosen, names optional. Applied. Step 1 point 9 says how to get back to the list. Applied. Login code (point 2), "names don't stay" lock trigger (point 15), "All Products and Services" stop (lock point 2). Applied.
4. Cross-cutting: Step 1 date (all three + cover), screenshot help (phone photo is a simpler fix than key combinations, good), downloads folder, "not in your list / different login", success message softened to "you should see the two new names", one reply for all three. Applied.

## Consistency (PASS)

1. Update email: HI and LH Step 2 "within one working day ... by 12:00 on Tue 1 Dec" matches verbatim; 123 Reg has no date and waits for Keith.
2. New line "Step 2 ... does not move the site; the old site keeps working until the switch on Thu 3 Dec" agrees with the update email ("nothing changes on the live sites until then"; "the switch on Thu 3 Dec is fixed") and with the accounts email ("Neither guide touches the domains"). No reversal: the earlier guides email was never sent.
3. Every branch target (go to point N) points at the right point in all three guides; the lock sections' "do points X to Y of Step 2 again" and the undo sections' lock references match the renumbered points.
4. Old names: HI 4 and LH 3 match ZONE_INVENTORY_2026-11-20.md:11-12.

## Advice only (not blocking; send as is if not wanted)

1. letshost.md Step 1 point 5: the "You should see a list of lines" line comes after the "go straight to point 9" branch. A literal reader still gets it, but it reads more clearly as:
> 5. If greenjobs.co.uk is in that list, click it. You should see a list of lines, each with a type such as A, CNAME, MX or TXT. Carry on with point 6.
>    If it is not in the list (this is quite likely), go straight to point 9.
2. 123reg.md lock section point 7 says "Do points 4 to 16 of Step 2 for that domain again", and Step 2 point 4 says "Open the first domain listed". Clear enough in context; optional: change Step 2 point 4 to "Open the domain you are changing (start with the first one listed in my go-ahead email), as in point 3 of Step 1."

## Before sending

The PDFs/HTML in `outbound_2026-11-25/guides_pdf/` are from 12:21:06, older than the revised guides (15:25:58). Regenerate them before attaching, or the old text goes out. Send the guides email before the update email.
