# Live CV check, run 3 (Word CVs), www.greenjobs.co.uk (4 Dec 2026)

Verdict: **PASS**. Detail: `results.json` and the step JSON files in this folder.
.docx (python-docx; `file`: Microsoft Word 2007+): 36,664 B, sha256 f392993f2309505d4aa9d2e7f587380465d8dc6d12173117cd7f35baf8051c88.
.doc (LibreOffice MS Word 97 filter; `file`: Composite Document File V2): 18,432 B, sha256 902f8505509be632fb5d942ede5e345c3ac58b8e0faa0d56fa2d3f1152b93000.

| # | Step | Result |
|---|---|---|
| 1 | Staff sign-in, "GreenJobs email code" | PASS (code email 1a241ffee7a295e6) |
| 2 | Post "ZZ TEST – please ignore", UK only, closes 2026-12-05 | PASS: 201, uk:gj:9599bf0d-1d84-4c4e-9080-60f3ed887880 |
| 3 | Apply as GreenJobs QA with the .docx | PASS: 201, uk:apply:1b92dd33-86c3-4774-9d75-77e89a5ec193 |
| 4a | Employer email | PASS: Gmail 1a242010539ac9ca, cv.docx, application/vnd.openxmlformats-officedocument.wordprocessingml.document, sha256 matches |
| 4b | Employer Download CV | PASS: cv.docx, same content type, `attachment; filename="cv.docx"`, sha256 matches |
| D2 | Second ZZ TEST job for the .doc (apply dedupes per applicant per job) | PASS: 201, uk:gj:35072729-2b1b-4526-b79c-ac826984ed2c |
| D3 | Apply with the .doc | PASS: 201, uk:apply:4e186f34-f2b0-4625-96a5-95ecfcf0220f |
| D4a | Employer email | PASS: Gmail 1a24204710c38050, cv.doc, application/msword, sha256 matches |
| D4b | Employer Download CV | PASS: cv.doc, application/msword, sha256 matches |
| 5 | Close both via admin "Close selected"; 410; search | PASS: both close 200; both pages 410; "ZZ TEST" search 0 roles of 81 at 17:13:07Z (search HTML is edge-cached s-maxage=300, so it showed the .doc job for about 5 min after close) |

Left in prod: the two closed jobs and their applications, with CVs in R2.
