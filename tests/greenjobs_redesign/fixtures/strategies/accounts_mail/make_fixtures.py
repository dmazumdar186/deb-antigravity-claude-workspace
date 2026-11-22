"""Synthetic fixtures for legacy password sign-in, suppression and alert continuity (migration 0008).

description: Writes the CSVs in this folder from REAL_HEADERS_2026-11-19.json (registration, Jobs By Email,
  Recruiters) plus the formats requested from Strategies (passwords, suppression). Fake people on example.com only.
inputs: none
outputs: ie_registration.csv, ie_alerts.csv, ie_recruiters.csv, ie_passwords_sha1.csv, ie_passwords_bcrypt.csv,
  ie_suppression.csv in this folder
"""

import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
H = json.loads(
    (
        ROOT
        / "deliverables/greenjobs_migration_2026-11-06/build/import/REAL_HEADERS_2026-11-19.json"
    ).read_text()
)["sites"]["ie"]
JBE = next(k for k in H if k.startswith("Jobs By Email"))

# The passwords the tests type (synthetic; only their hashes are in the CSVs).
KEEN_PW = "Keen-pass-1"
BOSS_PW = "Boss-pass-2"
# bcrypt('Many-pass-3', cost 4), made with the reference bcrypt library (pyca/bcrypt 5.0.0) on 2026-11-22.
MANY_BCRYPT = "$2b$04$manymanymanymanymanymuzGccho6/WJm/IvxaF.O8J8F/ITuKNAy"


def write(name: str, header: list[str], rows: list[dict]) -> None:
    with (HERE / name).open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for r in rows:
            assert set(r) <= set(header), set(r) - set(header)
            w.writerow([r.get(h, "") for h in header])


def reg(pk: str, email: str, consent: str, marketing: str, jbe: str = "1") -> dict:
    return {
        "SiteTag": "IE",
        "CandidatePK": pk,
        "FirstName": "Test",
        "LastName": pk,
        "email": email,
        "registerDate": "01/02/2020",
        "LastLoggedIn": "01/10/2026",
        "Consent": consent,
        "Marketing": marketing,
        "HasJobsByEmail": jbe,
    }


REG = [
    reg("6101", "keen@example.com", "1", "1"),
    reg("6102", "quiet@example.com", "", ""),
    reg("6103", "refuser@example.com", "0", ""),
    reg("6104", "gone@example.com", "1", "1"),
    reg("6105", "bounced@example.com", "1", "1"),
    reg("6106", "many@example.com", "1", "1"),
    reg("6107", "nopass@example.com", "1", "1", ""),
]


def alert(pk: str, email: str, kw: str) -> dict:
    return {"CandidatePK": pk, "Email": email, "SearchName": kw, "Keywords": kw}


ALERTS = [
    alert("6101", "keen@example.com", "wind"),
    alert("6101", "keen@example.com", "solar"),
    alert("6102", "quiet@example.com", "wind"),
    alert("6103", "refuser@example.com", "wind"),
    alert("6104", "gone@example.com", "wind"),
    alert("6105", "bounced@example.com", "wind"),
]
ALERTS += [alert("6106", "many@example.com", f"wind{i:02d}") for i in range(11)]

RECRUITERS = [
    {
        "ClientPK": "910",
        "SiteTag": "IE",
        "CompanyName": "GreenCo Test",
        "email": "boss@greenco.example",
        "contactName": "Bo Boss",
        "CreateDate": "01/01/2020",
    }
]

PW_HEADER = ["CandidatePK", "ClientPK", "Username", "Password"]
PW_SHA1 = [
    {"CandidatePK": "6101", "Password": hashlib.sha1(KEEN_PW.encode()).hexdigest()},
    {
        "ClientPK": "910",
        "Username": "GreenBoss",
        "Password": hashlib.sha1(BOSS_PW.encode()).hexdigest().upper(),
    },
    {"CandidatePK": "6102", "Password": "not-a-sha1"},
]
PW_BCRYPT = [{"CandidatePK": "6106", "Password": MANY_BCRYPT}]

SUP_HEADER = ["Email", "Type", "List", "Date"]
SUP = [
    {
        "Email": "gone@example.com",
        "Type": "Unsubscribed",
        "List": "Jobs By Email",
        "Date": "01/09/2026",
    },
    {
        "Email": "bounced@example.com",
        "Type": "Hard bounce",
        "List": "",
        "Date": "02/09/2026",
    },
    {"Email": "soft@example.com", "Type": "Soft bounce", "List": "", "Date": ""},
    {
        "Email": "complainer@example.com",
        "Type": "Spam complaint",
        "List": "Newsletter",
        "Date": "",
    },
    {"Email": "odd@example.com", "Type": "weird-type", "List": "", "Date": ""},
    {"Email": "not an email", "Type": "Unsubscribed", "List": "", "Date": ""},
]

if __name__ == "__main__":
    write("ie_registration.csv", H["Members registration details"], REG)
    write("ie_alerts.csv", H[JBE], ALERTS)
    write("ie_recruiters.csv", H["Recruiters"], RECRUITERS)
    write("ie_passwords_sha1.csv", PW_HEADER, PW_SHA1)
    write("ie_passwords_bcrypt.csv", PW_HEADER, PW_BCRYPT)
    write("ie_suppression.csv", SUP_HEADER, SUP)
