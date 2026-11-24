"""Writes the synthetic accounts fixtures (REAL Strategies header rows, fake people on example.com / example.org).

description: Regenerates tests/greenjobs_redesign/fixtures/strategies/accounts*/ from REAL_HEADERS_2026-11-19.json.
inputs: none
outputs: CSVs + one tiny PDF under this folder and ../accounts_smoke/ (synthetic data only)
"""

import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
H = json.loads(
    (
        ROOT
        / "deliverables/greenjobs_migration_2026-11-06/build/import/REAL_HEADERS_2026-11-19.json"
    ).read_text()
)["sites"]
REG = "Members registration details"


def write(path: Path, header: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for r in rows:
            assert set(r) <= set(header), set(r) - set(header)
            w.writerow([r.get(h, "") for h in header])


REG_IE = [
    {
        "SiteTag": "IE",
        "CandidatePK": "5001",
        "FullName": "Ana Test",
        "FirstName": "Ana",
        "LastName": "Test",
        "email": "Ana.Test@Example.com",
        "registerDate": "01/02/2019",
        "LastLoggedIn": "10/10/2026 09:15",
        "town": "Cork",
        "Mobile": "+353 87 000 0001",
        "Marketing": "1",
        "HasCV": "1",
        "CVName": "ana_cv.pdf",
        "HasJobsByEmail": "1",
        "Consent": "1",
    },
    {
        "SiteTag": "IE",
        "CandidatePK": "5002",
        "FirstName": "Sam",
        "LastName": "Shared",
        "email": "shared@example.com",
        "registerDate": "05/05/2020",
        "LastLoggedIn": "01/01/2021",
        "Marketing": "0",
        "HasCV": "0",
        "HasJobsByEmail": "1",
        "Consent": "0",
    },
    {
        "SiteTag": "IE",
        "CandidatePK": "5003",
        "FirstName": "No",
        "LastName": "Email",
        "email": "",
        "registerDate": "05/05/2014",
        "Consent": "1",
        "Marketing": "1",
    },
    {
        "SiteTag": "IE",
        "CandidatePK": "5004",
        "FirstName": "Bad",
        "LastName": "Address",
        "email": "not-an-email",
        "registerDate": "03/03/2016",
    },
    {
        "SiteTag": "IE",
        "CandidatePK": "5005",
        "FirstName": '=HYPERLINK("x")',
        "LastName": "Old",
        "anon": "1",
        "email": "old.timer@example.org",
        "registerDate": "01/01/2012",
        "LastLoggedIn": "02/02/2013",
    },
    {
        "SiteTag": "IE",
        "CandidatePK": "5006",
        "FirstName": "Cv",
        "LastName": "Missing",
        "email": "cv.missing@example.com",
        "registerDate": "01/01/2022",
        "HasCV": "1",
        "CVName": "not_supplied.pdf",
        "Consent": "1",
        "Marketing": "1",
    },
]
REG_UK = [
    {
        "SiteTag": "UK",
        "CandidatePK": "7001",
        "FirstName": "Sam",
        "LastName": "Shared",
        "email": "SHARED@example.com",
        "registerDate": "05/05/2020",
        "LastLoggedIn": "01/06/2026",
        "Consent": "1",
        "Marketing": "1",
    },
]


def main() -> None:
    uk_reg = [k for k in H["uk"] if k.startswith(REG)][0]
    write(HERE / "ie_registration.csv", H["ie"][REG], REG_IE)
    write(HERE / "uk_registration.csv", H["uk"][uk_reg], REG_UK)
    write(
        HERE / "ie_profiles.csv",
        H["ie"]["Members profile data (only cand"],
        [
            {
                "CandidatePK": "5001",
                "sEmail": "ana.test@example.com",
                "sCurrentJobTitleDesc": "Ecologist",
                "sPreferredWorkRegionDesc": "Munster",
                "sPreferredIndustrySectorDesc": "Environmental",
                "dLastLoggedIn": "10/10/2026",
                "sCVName": "ana_cv.pdf",
                # the fields the earlier import dropped (data minimisation): an account holder keeps all of them
                "sAddress1": "1 Test Street",
                "sTown": "Cork City",
                "sCounty": "Cork",
                "sPostCode": "T12 TEST",
                "sCountry": "Ireland",
                "nSalaryMin": "40000",
                "nSalaryMax": "50000",
                "nSalaryFrame": "Annual",
                "sSynopsis": "Field ecologist.\nBat and bird surveys, EIA chapters.",
                "sEducationLevelDesc": "Masters",
                "sInstitutionDesc": "University College Cork",
                "sCourseTitleDesc": "MSc Ecological Assessment",
                "sCertification_1Desc": "CIEEM Associate",
                "sAwardingBodyCollege_1Desc": "CIEEM",
                "sDateAwarded_1Desc": "2020",
                "sOrganisationNameDesc": "Test Ecology Ltd",
                "sTimeInCurrentRoleDesc": "3 years",
                "sDesiredJobTitleDesc": "Senior Ecologist",
                "bWillingToRelocateVal": "1",
                "bAnon": "0",
                "bActive": "1",
            }
        ],
    )
    write(
        HERE / "ie_alerts.csv",
        H["ie"]["Jobs By Email (no filtering pos"],
        [
            {
                "CandidatePK": "5001",
                "Email": "ana.test@example.com",
                "Name": "Ana Test",
                "SearchName": "Ecology Cork",
                "Keywords": "ecologist",
                "sRegionDesc": "Cork",
            },
            {
                "CandidatePK": "5001",
                "Email": "ana.test@example.com",
                "SearchName": "Solar",
                "sIndustrySectorDesc": "Solar",
            },
            {
                "CandidatePK": "5002",
                "Email": "shared@example.com",
                "SearchName": "Wind",
            },
        ],
    )
    # saved jobs: NOT a real Strategies report yet (requested format: CandidatePK, JobPK, DateAdded)
    write(
        HERE / "ie_saved_jobs.csv",
        ["CandidatePK", "JobPK", "DateAdded"],
        [
            {"CandidatePK": "5001", "JobPK": "1001", "DateAdded": "01/10/2026"},
            {"CandidatePK": "5001", "JobPK": "1002", "DateAdded": "02/10/2026"},
        ],
    )
    write(
        HERE / "ie_recruiters.csv",
        H["ie"]["Recruiters"],
        [
            {
                "ClientPK": "900",
                "SiteTag": "IE",
                "CompanyName": "Acme Ecology Ltd",
                "email": "jobs@acme-ecology.example",
                "contactName": "Erin Employer",
                "CreateDate": "01/01/2018",
                "LastJobLiveDate": "01/09/2026",
                "address1": "2 Test Road",
                "postcode": "T23 TEST",
                "FeaturedAllowance": "2",
                "JobCredits": "3",
                "CVAccess": "1",
                "CVExpiry": "31/12/2026",
                "CVCredits": "2",
                "AdAccess": "0",
                "featureScore": "1",
                "NoJobs": "12",
            },
            {
                "ClientPK": "901",
                "SiteTag": "IE",
                "CompanyName": "Silent Partners",
                "email": "",
                "CreateDate": "01/01/2015",
            },
        ],
    )
    # CVs are found by (site, CandidatePK), never by the bare CVName (panel D L1.5): <cvs>/<site>/<CandidatePK>/<file>
    (HERE / "cvs" / "ie" / "5001").mkdir(parents=True, exist_ok=True)
    (HERE / "cvs" / "ie" / "5001" / "ana_cv.pdf").write_bytes(
        b"%PDF-1.4\n% synthetic test CV\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
    )
    smoke = HERE.parent / "accounts_smoke"
    smoke.mkdir(exist_ok=True)
    write(
        smoke / "ie_registration.csv",
        H["ie"][REG],
        [
            {
                "SiteTag": "IE",
                "CandidatePK": "990001",
                "FirstName": "Staging",
                "LastName": "Smoke",
                "email": "smoke-account@example.com",
                "registerDate": "01/11/2026",
                "LastLoggedIn": "01/11/2026",
                "Consent": "1",
                "Marketing": "0",
                "Mobile": "+353 1 000 0000",
            }
        ],
    )


if __name__ == "__main__":
    main()
