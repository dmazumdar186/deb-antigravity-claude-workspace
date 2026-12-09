"""
description: Guardrail for the Strategies CV import: a sample of imported current CVs must name their own account
  holder (email, or first + last name, in the CV text), far more often than they name a random other account. Catches
  a CV linked to the wrong person (an off-by-one or wrong-site mapping), which size and sha checks cannot see.
inputs: --site ie|uk, --target staging|production, --sample N (default 200), --report FILE, --min-match (default
  0.80 of CVs with readable text), --max-baseline (default 0.05), --max-wrong (default 0: sampled CVs that miss
  their owner but carry another account's email), --max-ambiguous (default 0.01 of readable: the same, but the owner
  account has no first or last name, or every other account the CV names shares the owner's first name with a
  different surname (a second sign-up after a surname change); the legacy site may hold one person under two
  sign-ups. Counted per reason and listed, never silently passed. A mapping error pairs CVs with strangers, whose
  first names differ, so it still lands in wrong_person), --single-site (staging only: skip accounts that also hold a CV-bearing source on the other
  site, whose current CV may come from that site). Env: the strategies_cv_link Cloudflare token vars.
outputs: --report JSON (counts and account ids only; never names, emails or CV text); stdout the same counts and
  IDENTITY PASS|FAIL. Exit 0 pass, 1 fail. Reads only: no writes to D1 or R2.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import strategies_cv_link as link  # noqa: E402  (CF client, TARGETS, SQL literal helper)
import strategies_export_bot as bot  # noqa: E402

EMAIL = re.compile(r"[a-z0-9._+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+")
FLOOR_TEXT = 20  # fewer readable CVs than this in the sample: the gate cannot judge -> FAIL loud


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9@._+-]+", " ", s)


def text_of(b: bytes) -> str:
    """Plain text of a PDF / DOCX / DOC; '' when unreadable (scanned image PDF, corrupt file)."""
    try:
        if b[:5] == b"%PDF-":
            with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
                f.write(b)
                f.flush()
                r = subprocess.run(["pdftotext", "-q", "-l", "3", f.name, "-"], capture_output=True, timeout=60)
                return r.stdout.decode("utf-8", "replace")
        if b[:2] == b"PK":
            with zipfile.ZipFile(BytesIO(b)) as z:
                xml = z.read("word/document.xml").decode("utf-8", "replace")
            return re.sub(r"<[^>]+>", " ", xml)
        if b[:4] == b"\xd0\xcf\x11\xe0":  # legacy .doc: UTF-16LE and 8-bit runs both carry the body text
            return b.decode("utf-16le", "ignore") + " " + b.decode("latin-1", "ignore")
    except (subprocess.SubprocessError, zipfile.BadZipFile, KeyError, OSError) as e:
        print(f"text extraction failed ({type(e).__name__}); counted as no_text")
    return ""


def names_person(text: str, acct: dict) -> bool:
    email = (acct.get("email_norm") or "").lower()
    if email and email in text:
        return True
    first, last = fold(acct.get("first_name") or "").split(), fold(acct.get("last_name") or "").split()
    words = set(text.split())
    if last and first and all(w in words for w in last) and first[0] in words:
        return True
    local = email.split("@")[0] if email else ""
    return len(local) >= 6 and local in text  # address written with a different domain


def same_person(x: dict, y: dict) -> bool:
    """Two accounts of one person (a second sign-up address): both first names present and equal; last names equal,
    or one of them blank (a sign-up that skipped the surname). A blank first name never excuses a wrong-person hit."""
    fx, fy = fold(x.get("first_name") or "").split(), fold(y.get("first_name") or "").split()
    lx, ly = fold(x.get("last_name") or "").split(), fold(y.get("last_name") or "").split()
    return bool(fx) and fx == fy and (not lx or not ly or lx == ly)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--site", choices=["ie", "uk"], required=True)
    ap.add_argument("--target", choices=sorted(link.TARGETS), required=True)
    ap.add_argument("--sample", type=int, default=200)
    ap.add_argument("--min-match", type=float, default=0.80)
    ap.add_argument("--max-baseline", type=float, default=0.05)
    ap.add_argument("--max-wrong", type=int, default=0)
    ap.add_argument("--max-ambiguous", type=float, default=0.01)
    ap.add_argument("--single-site", action="store_true")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--report", required=True)
    a = ap.parse_args()
    link.DB_ID, link.CV_BUCKET = link.TARGETS[a.target]
    cf = link.CF(bot.Out())
    rows = cf.rows(
        "SELECT c.account_id, c.store_key, a.email_norm, a.first_name, a.last_name FROM account_cvs c "
        "JOIN accounts a ON a.id = c.account_id WHERE c.origin = 'import' AND c.status = 'current' "
        f"AND c.account_id IN (SELECT account_id FROM account_sources WHERE site = {link.L(a.site)} "
        "AND kind = 'candidate') "
        + (f"AND c.account_id NOT IN (SELECT account_id FROM account_sources WHERE site <> {link.L(a.site)} "
           "AND kind = 'candidate' AND cv_filename IS NOT NULL AND cv_filename <> '') " if a.single_site else "")
        + "ORDER BY c.account_id"
    )
    owner_of = {
        r["email_norm"]: r
        for r in cf.rows(
            "SELECT id, email_norm, first_name, last_name FROM accounts WHERE email_norm IS NOT NULL ORDER BY id"
        )
    }
    rng = random.Random(a.seed)
    sample = rng.sample(rows, min(a.sample, len(rows)))
    readable = match = baseline = 0
    no_text, mismatch, wrong, ambiguous = [], [], [], []
    for r in sample:
        b = cf.get(r["store_key"])
        t = fold(text_of(b or b""))
        if len(t.split()) < 30:
            no_text.append(r["account_id"])
            continue
        readable += 1
        if names_person(t, r):
            match += 1
        else:
            mismatch.append(r["account_id"])
            others = [
                o for o in (owner_of.get(e) for e in set(EMAIL.findall(t)))
                if o and o["id"] != r["account_id"] and not same_person(o, r)
            ]
            own_first = fold(r.get("first_name") or "").split()
            if others and not own_first and not fold(r.get("last_name") or "").split():
                ambiguous.append((r["account_id"], "blank_owner"))  # cannot tell a second sign-up from a stranger
            elif others and own_first and all(fold(o.get("first_name") or "").split() == own_first for o in others):
                ambiguous.append((r["account_id"], "same_first_name"))  # e.g. a surname change between sign-ups
            elif others:  # the CV carries another member's address and not its owner's name or email
                wrong.append(r["account_id"])
        other = rng.choice(rows)
        while other["account_id"] == r["account_id"] and len(rows) > 1:
            other = rng.choice(rows)
        baseline += names_person(t, other)  # same test against a stranger: proves the check discriminates
    rate = match / readable if readable else 0.0
    base = baseline / readable if readable else 1.0
    ok = (readable >= FLOOR_TEXT and rate >= a.min_match and base <= a.max_baseline
          and len(wrong) <= a.max_wrong and len(ambiguous) <= a.max_ambiguous * max(readable, 1))
    rep = {
        "site": a.site, "target": a.target, "current_import_cvs": len(rows), "sampled": len(sample),
        "readable": readable, "no_text": len(no_text), "match": match, "match_rate": round(rate, 4),
        "baseline_match": baseline, "baseline_rate": round(base, 4), "min_match": a.min_match,
        "max_baseline": a.max_baseline, "wrong_person": len(wrong), "max_wrong": a.max_wrong,
        "ambiguous": len(ambiguous),
        "ambiguous_by_reason": {k: sum(1 for _, x in ambiguous if x == k) for k in ("blank_owner", "same_first_name")}, "max_ambiguous": a.max_ambiguous, "single_site": a.single_site,
        "wrong_person_account_ids": wrong, "ambiguous_account_ids": [i for i, _ in ambiguous], "mismatch_account_ids": mismatch, "pass": ok,
    }
    Path(a.report).write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: v for k, v in rep.items() if not k.endswith("_ids")}))
    print("IDENTITY", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
