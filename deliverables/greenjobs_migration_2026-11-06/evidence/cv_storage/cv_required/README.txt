CV required on STAGING (staging-gj, deployed sha 8052db86, smoke PASS), 4 Dec 2026, job ie:strat:11501646.
1. Direct POST /api/apply with no CV (bypassing the browser): 400 {"error":"cv_required","message":"Please attach your CV (PDF or Word, up to 5 MB).","fields":["cv"]}.
2. Real browser, form filled without a CV: the CV input carries `required`, label "CV (PDF or Word, up to 5 MB)" (no "optional");
   submit blocked in the page (no POST), status "Please correct the highlighted fields.", CV field error shown.
3. Real browser with a PDF CV: POST /api/apply 201 dry_run, "Application received". (The "validity false" logged after it is
   measured after the success reset clears the form.)
Files: playwright_required.log/.json.
