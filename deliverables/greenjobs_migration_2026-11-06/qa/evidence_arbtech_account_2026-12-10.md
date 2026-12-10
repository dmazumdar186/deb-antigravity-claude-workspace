# Arbtech client (employer) record on the live UK board, 10 Dec 2026

Request: GreenJobs staff email, Gmail msg 1a25fdd3070c941a ("create a client account for https://arbtech.co.uk/", logo attached). The operator ordered it on 10 Dec as a priority and authorised one production D1 write.

## Result

1. Pre-check (prod D1 80afd052): no employer on ie or uk matched `arbtech` in name_norm, name or website (`[]`). Employers before the write: console 11, strategies 2040.
2. Employer created: `uk:gj:270aeec7-1d07-4b71-bdd8-d6a0b78354b0`. Values: site uk, source console, source_id 270aeec7-1d07-4b71-bdd8-d6a0b78354b0, name `Arbtech`, name_norm `arbtech`, website `https://arbtech.co.uk/`, contact fields NULL, logo_key NULL, created/updated/last_active 2026-12-10T12:20:48Z. The id comes from the console's own scheme (`uuidFromSeed("employer|uk|arbtech")`). It was cross-checked against `src/util.js` and `routes/admin.js nameNorm` under node, and both give the same id. The SQL is `routes/admin.js` SQL_EMPLOYER_UPSERT, copied verbatim. D1 reported changes 1. Employers after the write: console 12, strategies 2040. No other row changed.
3. Staff console job post: `employerFor()` looks up employers by (site, name_norm), so a UK job with employer "Arbtech" reuses this row and does not create a duplicate.
4. No audit row was written. The console path writes audit rows only for job actions, never when it creates an employer. Nothing else was created: no login, no entitlements or credits, no email.
5. Idempotency: running `create_arbtech.py --live` a second time printed "logo store: unchanged" and "D1: row exists and matches -> no-op". The repo diff stayed the same.

## Logo

1. The file is a real PNG: 417x100 RGBA, 13,197 B, sha256 18a5e60a6cacbcf2.... It was only inspected, never executed.
2. How the board shows logos: `render/brand.js logoFor()` takes them from the Pages static store `assets/logos/` through BRAND in `site_assets.gen.js`. BRAND is built from `logos.json` by name_norm. `employers.logo_key` (R2) is never rendered; it only feeds the has_logo score. All 2,052 prod employers have logo_key NULL, so this one does too.
3. Staged in the repo the same way as the JBA logo (commit 8ce1cb92): `deliverables/greenjobs_redesign_2026-09-22/src/assets/logos/Logo_arbtech.png`, a new `logos.json` entry "Arbtech", and a regenerated `site_assets.gen.js` (BRAND by_name `arbtech` -> Logo_arbtech.png, 417x100, on both sites). `export_site_assets.py --check` returned ok. `logoFor('uk', _, 'arbtech')` returns Logo_arbtech.png. The logo tests passed 15 of 15 (eye_review_r5, brand_featured, logos_*).
4. Live status: `https://www.greenjobs.co.uk/assets/logos/Logo_arbtech.png` returns **404** today. The file is not committed or deployed yet; this task did not cover deploys. After commit, CI and PROMOTE it should return 200 image/png. Then recheck that URL and an Arbtech job page.
5. The board has no public company page, so an employer appears only on its jobs. The logo will show on the first Arbtech job posted after the release. Until then a job shows the "A" monogram.

Script (scratch, not committed): /tmp/claude-0/s/273742970819/scratchpad/arbtech/bin/create_arbtech.py (`--dry-run` by default, `--live`).
