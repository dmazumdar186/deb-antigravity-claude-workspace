"""No GreenJobs member data in the code repository (DPA 8.4: "No personal data in source code or the code repository").

Scans every tracked file under the GreenJobs paths:
1. data files (.csv / .tsv / .jsonl / .sql): an email in them must be a reserved test address (example.*, *.example,
   *.test, *.invalid) or a business contact of the operator or the client's staff (BUSINESS_DOMAINS). Outside
   tests/**/fixtures/ a data file may not carry a member email at all.
2. CV files: a .pdf / .doc / .docx / .rtf / .odt named like a CV (cv, resume, curriculum) or under a cvs/ folder is
   allowed only as a tiny synthetic file in tests/**/fixtures/.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCOPES = [
    "deliverables/greenjobs_migration_2026-11-06",
    "deliverables/greenjobs_redesign_2026-09-22",
    "execution/gtm_client_workflows/greenjobs_redesign",
    "tests/greenjobs_redesign",
    "directives/gtm_client_workflows",
]
EMAIL = re.compile(r"[A-Za-z0-9._%+'-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
# Business contacts are allowed (operator, client staff, the client's named business partners and vendors).
BUSINESS_DOMAINS = {
    "prodcraft.fyi",
    "teamprodcraft.com",  # the operator
    "greenjobs.ie",
    "greenjobs.co.uk",
    "greenjobs.co",
    "mail.greenjobs.ie",
    "send.greenjobs.ie",  # client staff/system
    "gaiatalent.com",  # the Gaia jobs-feed partner
    "strategies.co.uk",  # the legacy platform vendor (role address jobboard@, switch evidence 3 Dec)
}
RESERVED = re.compile(
    r"(^|\.)(example(\.(com|net|org|ie|co\.uk))?|test|invalid|localhost)$"
)
DATA_EXT = {".csv", ".tsv", ".jsonl", ".sql"}
DOC_EXT = {".pdf", ".doc", ".docx", ".rtf", ".odt"}
CV_NAME = re.compile(r"(^|[^a-z])(cv|cvs|resume|curriculum)([^a-z]|$)", re.I)
MAX_FIXTURE_CV = 8 * 1024


def tracked() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--", *SCOPES],
        cwd=REPO,
        capture_output=True,
        check=True,
    )
    return [REPO / p for p in out.stdout.decode("utf-8", "replace").split("\0") if p]


def is_fixture(p: Path) -> bool:
    parts = p.relative_to(REPO).parts
    return parts[0] == "tests" and "fixtures" in parts


def allowed(domain: str) -> bool:
    d = domain.lower()
    return d in BUSINESS_DOMAINS or bool(RESERVED.search(d))


def test_tracked_files_list_is_not_empty():
    assert len(tracked()) > 100


def test_no_member_email_in_tracked_data_files():
    bad = []
    for p in tracked():
        if p.suffix.lower() not in DATA_EXT or not p.is_file():
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for m in EMAIL.finditer(text):
            if not allowed(m.group(1)):
                bad.append(
                    f"{p.relative_to(REPO)}: an address at {m.group(1)}"
                )  # the domain only, never the address
                break
    assert not bad, "member email in tracked data files:\n" + "\n".join(bad)


def test_no_cv_files_outside_small_synthetic_fixtures():
    bad = []
    for p in tracked():
        rel = p.relative_to(REPO)
        if p.suffix.lower() not in DOC_EXT:
            continue
        cvish = bool(CV_NAME.search(p.stem)) or any(
            part.lower() == "cvs" for part in rel.parts[:-1]
        )
        if not cvish:
            continue
        if not is_fixture(p) or p.stat().st_size > MAX_FIXTURE_CV:
            bad.append(
                str(rel.parent)
            )  # the folder only: a CV file name can carry a member's name
    assert not bad, "CV-like files in the repo:\n" + "\n".join(bad)


def test_the_scan_catches_a_planted_member_row_and_cv(tmp_path):
    row = "CandidatePK,Email\n101,someone.real@gmail.com\n"
    assert any(not allowed(m.group(1)) for m in EMAIL.finditer(row))
    assert all(
        allowed(m.group(1))
        for m in EMAIL.finditer("a@example.com b@x.test c@greenjobs.ie d@acme.example")
    )
    assert (
        CV_NAME.search("Jane Doe CV")
        and CV_NAME.search("resume_2024")
        and not CV_NAME.search("cvent_brochure")
    )
