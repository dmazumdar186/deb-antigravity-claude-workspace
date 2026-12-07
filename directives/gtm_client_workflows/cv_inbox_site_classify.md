# CV inbox site classify (GreenJobs)

**Goal:** sort CVs from Keith's 5104.zip, filed under `cv_inbox/uk/_unmatched/` in R2 bucket `greenjobs-archive`, into Irish vs UK by text signals, and move the Irish ones to `cv_inbox/ie/_unmatched/`.

**Script:** `execution/gtm_client_workflows/greenjobs_redesign/cv_inbox_site_classify.py`

**Inputs:** env `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` (optional `R2_BUCKET`). Extractors: pypdf, python-docx, antiword/catdoc for .doc (printable-run fallback).

**Rule:** count IE signals (+353, 08x mobiles, Eircode, Ireland, Irish cities, "Co. X") and UK signals (+44, 07xxx, UK postcodes, UK/England/Scotland/Wales, UK cities, Northern Ireland). A label wins only if its count beats the other AND is >= 2; else `unclear`. No text = `unreadable`.

**Steps:**
1. `python3 .../cv_inbox_site_classify.py` (dry run, default): writes `.tmp/greenjobs_a1/site_classification.csv` (key,size,label,ie_hits,uk_hits; no text, no PII) and prints counts.
2. Review counts; spot-check a sample of `ie` and `unclear`.
3. `--execute --confirm-count N` (N = ie count from step 1): copies ie objects, HEAD-verifies every size, deletes sources only if all verify. Aborts if the live ie count differs from N.

**Idempotent:** already-copied same-size destinations are skipped; a re-run after a completed move finds no ie sources.

**Edge cases:** UK postcode regex can match Eircode-like tokens and odd caps strings; "Northern Ireland" is subtracted from IE. Scanned PDFs read as unreadable (no OCR).

**Learnings:** 2026-12-06 dry run: 4,044 objects (not ~3,442), ie 2,186 / uk 697 / unclear 1,117 / unreadable 44, 218 s.

## Re-prefix by export evidence (2026-12-07)

`cv_inbox_reprefix.py [--site-map member_site.csv] [--execute --confirm-count N]` moves `cv_inbox/uk/**` to `ie/` only on
evidence: an object header `x-amz-meta-source-site`, or the key's member (`uk/<CandidatePK|email>/`) in a `member,site` CSV
built from the Strategies export. No evidence or conflicting evidence never moves. Dry run by default (counts only);
`--execute` copies, verifies size+ETag of every copy, then deletes sources; any failed verify aborts before a delete.
Tests: `tests/greenjobs_redesign/test_cv_inbox_reprefix.py`.
**Learning 2026-12-07:** every object then sat under `uk/_unmatched/<hash>` with only `x-amz-meta-sha256`: dry run 10,357
objects, move 0 / no_evidence 10,357. Export evidence needs the fetch to key files by member (or record the source site)
or a `member,site` map matched to the zip paths; until then only the text classifier above can sort `_unmatched/`.
