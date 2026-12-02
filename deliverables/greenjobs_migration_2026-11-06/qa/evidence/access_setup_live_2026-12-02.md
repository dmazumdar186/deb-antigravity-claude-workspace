# Access policy update, 2 Dec 2026 (operator instruction: add keith@gaiatalent.com, accounts@gaiatalent.com)

Script: `execution/gtm_client_workflows/greenjobs_redesign/ops/access_setup.py` (no evidence flag; lines copied from stdout,
ACCESS_AUD omitted). Source list: production `STAFF_EMAILS` in `platform_worker/wrangler.toml` (commit c1e5516, = B2 d6cde83).
Spend: 0.00 (Zero Trust Free plan, up to 50 users).

1. Before (read-only API read): policy "GreenJobs staff" = 3 emails.
2. Dry run: `policy 'GreenJobs staff': update -> 5 staff email(s)`; `app 'GreenJobs staff console': ok (8 paths)`; exit 1 (1 change needed).
3. Live (`--live`): `policy 'GreenJobs staff': update -> 5 staff email(s)`; app ok (8 paths); exit 0.
4. Dry run again: `policy 'GreenJobs staff': ok (5 staff email(s))`; app ok (8 paths); exit 0 (no change).
