# H5 edge, boundary and negative cases on STAGING, 29 Dec 2026

## Run 2: 52510787651, release ee1c89a5c (accent search), 2026-12-29T11:28:37Z, 241 s, 201 requests: 124 PASS, 0 FAIL, 0 not run

Same 124 cases as the table below, on both boards. The four cases that failed in run 1 passed. Not covered: an accepted 254-character email address.

## Run 1: 52505646403, release c8396e519, 10:57:30 UTC, 283 s, 215 requests: 120 PASS, 4 FAIL, 0 not run

Cause of the 4 failures: the staging database gave no answer for about a minute (slowest reads 4,205 ms at 11:00 against 21 ms or less in the other minutes; no audit row between 11:00:04 and 11:01:01). The staff sign-in check then refuses with 503 `auth_unavailable`, as designed. `enable.again` failed only because `enable.reopen` had not run.

| Case | Site | What | Expected | Got | Result |
|---|---|---|---|---|---|
| create.empty | ie | create: every field empty | 400 invalid_input [company_name,contact_email,contact_name,job_credits,phone,ticket,website] | 400 invalid_input [company_name,contact_email,contact_name,job_credits,phone,ticket,website] | PASS |
| create.spaces | ie | create: every field only spaces | 400 invalid_input [company_name,contact_email,contact_name,job_credits,phone,ticket,website] | 400 invalid_input [company_name,contact_email,contact_name,job_credits,phone,ticket,website] | PASS |
| create.missing | ie | create: every field missing | 400 invalid_input [company_name,contact_email,contact_name,job_credits,phone,ticket,website] | 400 invalid_input [company_name,contact_email,contact_name,job_credits,phone,ticket,website] | PASS |
| create.wrong_type | ie | create: a number in each text field, credits as text | 400 invalid_input [company_name,contact_email,contact_name,job_credits,phone,ticket,website] | 400 invalid_input [company_name,contact_email,contact_name,job_credits,phone,ticket,website] | PASS |
| create.over_limit | ie | create: one over each limit: name 201, website 201, contact 121, email 255, phone 21, ticket 65, credits 1001 | 400 invalid_input [company_name,contact_email,contact_name,job_credits,phone,ticket,website] | 400 invalid_input [company_name,contact_email,contact_name,job_credits,phone,ticket,website] | PASS |
| create.under_limit | ie | create: one under each minimum: name 1, phone 6 digits, ticket 2, credits -1 | 400 invalid_input [company_name,job_credits,phone,ticket] | 400 invalid_input [company_name,job_credits,phone,ticket] | PASS |
| create.format_1 | ie | create: ftp website, email without @, letters in phone, credits 1.5 | 400 invalid_input [contact_email,job_credits,phone,website] | 400 invalid_input [contact_email,job_credits,phone,website] | PASS |
| create.format_2 | ie | create: website without a dot, email with two dots, phone of dashes, credits empty | 400 invalid_input [contact_email,job_credits,phone,website] | 400 invalid_input [contact_email,job_credits,phone,website] | PASS |
| create.format_3 | ie | create: website with a password, email a@b, phone with an extension | 400 invalid_input [contact_email,phone,website] | 400 invalid_input [contact_email,phone,website] | PASS |
| create.format_4 | ie | create: website that is not an address, two emails in one field | 400 invalid_input [contact_email,website] | 400 invalid_input [contact_email,website] | PASS |
| create.hostile_1 | ie | create: script tag in the name, javascript: website, entity code in the contact | 400 invalid_input [company_name,contact_name,website] | 400 invalid_input [company_name,contact_name,website] | PASS |
| create.hostile_2 | ie | create: right-to-left mark in the name, new line plus Bcc in contact, email and ticket | 400 invalid_input [company_name,contact_email,contact_name,ticket] | 400 invalid_input [company_name,contact_email,contact_name,ticket] | PASS |
| create.ok | ie | create: valid, 0 credits, accents and & in the name | 201 created; credits=0; name kept | 201 created; credits=0; name kept | PASS |
| create.ok | uk | create: valid, 0 credits, accents and & in the name | 201 created; credits=0; name kept | 201 created; credits=0; name kept | PASS |
| create.at_limit | ie | create: every field at its limit (credits 1000) | 201 created; credits=1000 | 201 created; credits=1000 | PASS |
| create.replay | ie | create: the same request again | 200 created replayed; same company | 200 created replayed; same company | PASS |
| create.replay | uk | create: the same request again | 200 created replayed; same company | 200 created replayed; same company | PASS |
| create.twice_same_key | ie | create: the same request twice at once | companies=1 | companies=1 | PASS |
| create.twice_new_key | ie | create: two requests for one company at once | 201 409; companies=1 | 201 409; companies=1 | PASS |
| create.same_name | ie | create: the same name in other case, with spaces and Ltd. | 409 company_exists match=name | 409 company_exists match=name | PASS |
| create.same_website | ie | create: the same website in capitals with www | 409 company_exists match=domain | 409 company_exists match=domain | PASS |
| create.email_in_use | ie | create: contact email of another company on this board | 409 email_in_use | 409 email_in_use | PASS |
| create.email_other_board | uk | create: contact email of a company on the other board | 409 email_in_use linkable | 409 email_in_use linkable | PASS |
| create.other_board_name | uk | create: a name that exists on the other board | 201 created | 201 created | PASS |
| create.mail | ie | create: emails sent by all creates of this run | sent=0 | sent=0 | PASS |
| create.mail | uk | create: emails sent by all creates of this run | sent=0 | sent=0 | PASS |
| access.no_session | ie | the 5 company writes without signing in | create refused; edit refused; disable refused; enable refused; logo refused | create refused; edit refused; disable refused; enable refused; logo refused | PASS |
| access.nonstaff | ie | the 5 company writes signed in as a non-staff person | create 403 forbidden; edit 403 forbidden; disable 403 forbidden; enable 403 forbidden; logo 403 forbidden | create 403 forbidden; edit 403 forbidden; disable 403 forbidden; enable 403 forbidden; logo 403 forbidden | PASS |
| access.service_token | ie | the 5 company writes with a service token | create 403 forbidden; edit 403 forbidden; disable 403 forbidden; enable 403 forbidden; logo 403 forbidden | create 403 forbidden; edit 403 forbidden; disable 403 forbidden; enable 403 forbidden; logo 403 forbidden | PASS |
| access.foreign_origin | ie | create sent from another website | 403 csrf | 403 csrf | PASS |
| access.no_origin | ie | create without an Origin | 403 csrf | 403 csrf | PASS |
| access.not_json | ie | create that is not JSON | 415 unsupported_media_type | 415 unsupported_media_type | PASS |
| access.no_key | ie | create without an Idempotency-Key | 400 idempotency_key_required | 400 idempotency_key_required | PASS |
| access.other_board | uk | edit, disable and logo of the other board's company | 404 not_found; 404 not_found; 400 invalid_employer_id | 404 not_found; 404 not_found; 400 invalid_employer_id | PASS |
| edit.empty | ie | edit: every field empty | 400 invalid_input [company_name,contact_email,contact_name,phone,website] | 400 invalid_input [company_name,contact_email,contact_name,phone,website] | PASS |
| edit.spaces | ie | edit: every field only spaces | 400 invalid_input [company_name,contact_email,contact_name,phone,website] | 400 invalid_input [company_name,contact_email,contact_name,phone,website] | PASS |
| edit.html | ie | edit: markup in every field | 400 invalid_input [company_name,contact_email,contact_name,phone,website] | 400 invalid_input [company_name,contact_email,contact_name,phone,website] | PASS |
| edit.no_change | ie | edit: nothing changed | 200 saved changed=[] | 200 saved changed=[] | PASS |
| edit.no_change | uk | edit: nothing changed | 200 saved changed=[] | 200 saved changed=[] | PASS |
| edit.phone | ie | edit: new phone | 200 saved changed=[phone] | 200 saved changed=[phone] | PASS |
| edit.phone | uk | edit: new phone | 200 saved changed=[phone] | 200 saved changed=[phone] | PASS |
| edit.own_name_case | ie | edit: own name in capitals | 200 saved changed=[name] | 200 saved changed=[name] | PASS |
| edit.other_name | ie | edit: the name of another company | 409 company_exists match=name | 409 company_exists match=name | PASS |
| edit.unknown | ie | edit: a company that does not exist | 404 not_found | 404 not_found | PASS |
| defect3.two_editors | ie | edit: two staff edit one company, the second from an old page | 200 saved changed=[phone]; 409 stale_version | 200 saved changed=[phone]; 409 stale_version | PASS |
| defect3.two_editors | uk | edit: two staff edit one company, the second from an old page | 200 saved changed=[phone]; 409 stale_version | 200 saved changed=[phone]; 409 stale_version | PASS |
| job.empty | ie | job: title, employer, location and description empty | 400 invalid_input [description,employer,location,title] | 400 invalid_input [description,employer,location,title] | PASS |
| job.under_limit | ie | job: title 2 characters, description 19, employer and location spaces | 400 invalid_input [description,employer,location,title] | 400 invalid_input [description,employer,location,title] | PASS |
| job.over_limit | ie | job: title 161, employer 201, location 121, description 20001, summary 301, salary text 121 | 400 invalid_input [description,employer,location,sal_text,summary,title] | 400 invalid_input [description,employer,location,sal_text,summary,title] | PASS |
| job.too_big | ie | job: a request over 64 KB | 413 payload_too_large | 413 payload_too_large | PASS |
| job.closing_past | ie | job: closing date yesterday | 400 invalid_input [closing] | 400 invalid_input [closing] | PASS |
| job.closing_far | ie | job: closing date 366 days ahead | 400 invalid_input [closing] | 400 invalid_input [closing] | PASS |
| job.closing_no_day | ie | job: closing date 30 February | 400 invalid_input [closing] | 400 invalid_input [closing] | PASS |
| job.closing_text | ie | job: closing date 'soon' | 400 invalid_input [closing] | 400 invalid_input [closing] | PASS |
| job.salary_order | ie | job: salary from above salary to | 400 invalid_input [sal_max] | 400 invalid_input [sal_max] | PASS |
| job.salary_values | ie | job: salary -1 and 'abc' | 400 invalid_input [sal_max,sal_min] | 400 invalid_input [sal_max,sal_min] | PASS |
| job.salary_limit | ie | job: salary 1.5 and 10000001 | 400 invalid_input [sal_max,sal_min] | 400 invalid_input [sal_max,sal_min] | PASS |
| job.salary_units | ie | job: currency USD, period week | 400 invalid_input [currency,period] | 400 invalid_input [currency,period] | PASS |
| job.regions_none | ie | job: no region | 400 invalid_input [regions] | 400 invalid_input [regions] | PASS |
| job.regions_eleven | ie | job: 11 regions | 400 invalid_input [regions] | 400 invalid_input [regions] | PASS |
| job.regions_twice | ie | job: the same region twice | 400 invalid_input [regions] | 400 invalid_input [regions] | PASS |
| job.sectors_none | ie | job: no sector | 400 invalid_input [sectors] | 400 invalid_input [sectors] | PASS |
| job.sectors_four | ie | job: 4 sectors | 400 invalid_input [sectors] | 400 invalid_input [sectors] | PASS |
| job.unknown_field | ie | job: a field the site does not know | 400 unknown_field [h5_unknown] | 400 unknown_field [h5_unknown] | PASS |
| job.sites_bad | ie | job: boards: none | 400 invalid_input [sites] | 400 invalid_input [sites] | PASS |
| job.sites_unknown | ie | job: boards: one that does not exist | 400 invalid_input [sites] | 400 invalid_input [sites] | PASS |
| job.apply_bad_email | ie | job: apply email 'bad@' | 400 invalid_input [apply_email] | 400 invalid_input [apply_email] | PASS |
| job.link_missing | ie | job: external apply without a link | 400 invalid_input [apply_url] | 400 invalid_input [apply_url] | PASS |
| job.link_http | ie | job: external apply with an http link | 400 invalid_input [apply_url] | 400 invalid_input [apply_url] | PASS |
| job.link_script | ie | job: external apply with a javascript link | 400 invalid_input [apply_url] | 400 invalid_input [apply_url] | PASS |
| defect7.empty_html | ie | job: description of empty HTML tags | 400 invalid_input [description] | 400 invalid_input [description] | PASS |
| defect8.salary_spaces | ie | job: salary from is spaces | 400 invalid_input [sal_min] | 400 invalid_input [sal_min] | PASS |
| defect8.salary_true | ie | job: salary from is true | 400 invalid_input [sal_min] | 400 invalid_input [sal_min] | PASS |
| job.region_other_board | ie | job: a region of the other board | 400 invalid_input [regions] | 400 invalid_input [regions] | PASS |
| job.region_other_board | uk | job: a region of the other board | 400 invalid_input [regions] | 400 invalid_input [regions] | PASS |
| job.at_limit | ie | job: every field at its limit, 10 regions, 3 sectors, closing in 365 days | 201; page 200 | 201; page 200 | PASS |
| job.at_limit | uk | job: every field at its limit, 10 regions, 3 sectors, closing in 365 days | 201; page 200 | 201; page 200 | PASS |
| job.link_today | ie | job: external https link, closing today | 201 | 201 | PASS |
| job.html_text | ie | job: HTML in the title, description and summary | 201; page 200; raw markup on page=0 | 201; page 200; raw markup on page=0 | PASS |
| job.html_text | uk | job: HTML in the title, description and summary | 201; page 200; raw markup on page=0 | 201; page 200; raw markup on page=0 | PASS |
| job.both_boards | ie | job: posted to both boards | 201; ids=ie,uk | 201; ids=ie,uk | PASS |
| job.twice_same_key | ie | job: the same post twice at once | jobs=1 | jobs=1 | PASS |
| job.other_board | uk | job: open a job of the other board | 404 not_found | 404 not_found | PASS |
| job.two_edits | ie | job: two edits of one version at once | 200 409 | 200 409 | PASS |
| defect6.salary_zero | ie | job: salary 0 to 0 is not shown as a zero amount | 201; page 200; zero amount on page=0 | 201; page 200; zero amount on page=0 | PASS |
| defect6.salary_zero | uk | job: salary 0 to 0 is not shown as a zero amount | 201; page 200; zero amount on page=0 | 201; page 200; zero amount on page=0 | PASS |
| defect9.word_tags | ie | job: text pasted from Word shows no Word tags | 201; page 200; Word tags on page=0 | 201; page 200; Word tags on page=0 | PASS |
| logo.ok | ie | logo: valid 64 x 64 PNG, then read back | 200 stored; served 200 image/png nosniff | 200 stored; served 200 image/png nosniff | PASS |
| logo.ok | uk | logo: valid 64 x 64 PNG, then read back | 200 stored; served 200 image/png nosniff | 200 stored; served 200 image/png nosniff | PASS |
| logo.limit | ie | logo: exactly 1 MB | 200 stored | 200 stored | PASS |
| logo.smallest | ie | logo: 16 x 16 pixels | 200 stored | 200 stored | PASS |
| logo.widest | ie | logo: 4096 x 16 pixels | 200 stored | 200 stored | PASS |
| logo.over_limit | ie | logo: 1 byte over 1 MB | 400 logo_too_large | 400 logo_too_large | PASS |
| logo.empty | ie | logo: 0 bytes | 400 invalid_input [image_b64] | 400 invalid_input [image_b64] | PASS |
| logo.svg | ie | logo: an SVG | 400 unsupported_image | 400 unsupported_image | PASS |
| logo.gif | ie | logo: a GIF | 400 unsupported_image | 400 unsupported_image | PASS |
| logo.html | ie | logo: an HTML page | 400 unsupported_image | 400 unsupported_image | PASS |
| logo.too_small | ie | logo: 15 x 15 pixels | 400 invalid_dimensions | 400 invalid_dimensions | PASS |
| logo.too_wide | ie | logo: 4097 x 16 pixels | 400 invalid_dimensions | 400 invalid_dimensions | PASS |
| defect5.cut_off_png | ie | logo: a PNG cut off half way | 400 unsupported_image | 400 unsupported_image | PASS |
| logo.unknown | ie | logo: a company that does not exist | 404 not_found | 404 not_found | PASS |
| disable.closes_job | ie | disable: the open job closes and its page is gone | 200 disabled closed=1; page 410 | 200 disabled closed=1; page 410 | PASS |
| disable.closes_job | uk | disable: the open job closes and its page is gone | 200 disabled closed=1; page 410 | 200 disabled closed=1; page 410 | PASS |
| disable.again | ie | disable: a second time | 200 disabled already | 200 disabled already | PASS |
| disable.new_job | ie | disable: new job for the disabled company | 409 company_disabled | 409 company_disabled | PASS |
| disable.new_job | uk | disable: new job for the disabled company | 409 company_disabled | 409 company_disabled | PASS |
| disable.both_boards | ie | disable: a post to both boards with one company disabled writes nothing | 409 company_disabled; new jobs=0 | 409 company_disabled; new jobs=0 | PASS |
| disable.edit | ie | disable: the details can still be edited | 200 saved changed=[phone] | 200 saved changed=[phone] | PASS |
| disable.unknown | ie | disable: a company that does not exist | 404 not_found | 404 not_found | PASS |
| disable.twice | ie | disable: two requests at once | 200 200 | 200 200 | PASS |
| defect1.job_live | ie | disable: a closed job of the company set live by a job edit | 409 company_disabled | 409 company_disabled | PASS |
| defect1.job_live | uk | disable: a closed job of the company set live by a job edit | 409 company_disabled | 409 company_disabled | PASS |
| enable.no_choice | ie | enable: without saying whether to reopen | 400 invalid_input [reopen] | 503 auth_unavailable | FAIL |
| enable.bad_choice | ie | enable: reopen 'yes' | 400 invalid_input [reopen] | 503 auth_unavailable | FAIL |
| enable.reopen | ie | enable: reopen the job | 200 enabled reopened=1; page 200 | 503 auth_unavailable; page 410 | FAIL |
| enable.reopen | uk | enable: reopen the job | 200 enabled reopened=1; page 200 | 200 enabled reopened=1; page 200 | PASS |
| enable.again | ie | enable: a second time | 200 enabled already | 200 enabled reopened=1 | FAIL |
| enable.keep_closed | ie | enable: leave the job closed | 200 enabled reopened=0; page 410 | 200 enabled reopened=0; page 410 | PASS |
| enable.new_job | ie | enable: new job afterwards | 201 | 201 | PASS |
| form.create_logo | ie | form: create a company with a logo | created; logo saved | created; logo saved | PASS |
| defect4.form_empty_logo | ie | form: create a company with an empty logo file | created; the page says the logo was not saved | created; the page says the logo was not saved | PASS |
| defect2.form_double_click | ie | form: double click on Save of a new job | saved; jobs=1 | saved; jobs=1 | PASS |
| cleanup | ie | clean-up: test jobs closed, test companies disabled | open jobs=0; enabled companies=0 | open jobs=0; enabled companies=0 | PASS |
| cleanup | uk | clean-up: test jobs closed, test companies disabled | open jobs=0; enabled companies=0 | open jobs=0; enabled companies=0 | PASS |
