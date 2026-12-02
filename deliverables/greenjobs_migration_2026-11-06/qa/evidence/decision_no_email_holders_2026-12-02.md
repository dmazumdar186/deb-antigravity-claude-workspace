# Operator exception: account holders with no usable email (CUTOVER_RUNBOOK §1 T-1 hard gate)

- Date: 2026-12-02 (operator, in session). Effective 2 Dec 17:00 UTC unless Keith replies otherwise.
- Basis: follow-up email to Keith (outbound_2026-12-01/EMAIL_KEITH_FOLLOWUP.txt, point 2) sent by the operator;
  default "move them as they are; staff re-attach to a new verified email if the member gets in touch";
  deadline Wed 2 Dec 17:00; no reply received.
- Scope (30 Nov rehearsal counts): IE email_absent 20, email_invalid 170; UK email_invalid 8 (198).
- Gate run with: --accept-recovery-reason cv_not_in_export --accept-recovery-reason email_absent
  --accept-recovery-reason email_invalid (rows 6 and 9c on switch day too).
