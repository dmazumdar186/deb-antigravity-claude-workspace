#!/usr/bin/env python3
"""GreenJobs H5: run the edge, boundary and negative cases of the staff screens on STAGING and record the results.

description: company create / edit / disable / enable, logo upload and job create, the access rules in front of them,
    three browser-form cases and one regression case for each of the 9 defects of 2026-12-28
    (qa/evidence_h5_edge_cases_2026-12-28.md). Each case is one row with an expected answer written down beforehand;
    PASS means the answer was exactly that. Requests go only to the two staging boards in STAGING_BOARDS. Test data is
    named "ZZ H5 <tag> ..." and is always closed and disabled at the end, also after an error or a stop signal; the next
    run also clears what a killed run left.
    The signed-in sessions, their checks, the redaction and the file wipe are matrix_signin's.
inputs: (default) dry run, lists the cases and sends nothing | --execute, run them
    --out DIR (default .tmp/h5_staging), --release SHA (optional: stop unless staging serves this commit)
    env GJ_MATRIX_STAFF_SESSION_FILE, GJ_MATRIX_NONSTAFF_SESSION_FILE (paths; ops/mint_staging_sessions.py makes them),
    GREENJOBS_SMOKE_ACCESS_CLIENT_ID / _SECRET (service token, for the "service token is refused" case)
    Contact addresses are plus-addresses of the staging test mailbox named in platform_worker/wrangler.toml.
outputs: DIR/h5_results.json and DIR/h5_results.md (case, expected, got, result; no personal data)
    exit 0 = every case ran and passed and the clean-up is complete, 1 = a FAIL or a case that did not run
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import signal
import struct
import subprocess
import sys
import threading
import time
import tomllib
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import matrix_signin as ms  # noqa: E402

# Pinned here on purpose (a test compares them with deploy/environments.json): an edit there can never aim this script,
# which writes, at another host.
PREFIX = "ZZ H5 "  # every test company and test job; the clean-up covers all of it, also what a killed run left behind
STAGING_BOARDS = {
    "ie": "https://greenjobs-gj-stg-ie.pages.dev",
    "uk": "https://greenjobs-gj-stg-uk.pages.dev",
}
FORMS_JS = HERE / "h5_staging_forms.mjs"
GAP_S = 1.1  # the Worker allows 60 admin requests a minute per address: at most 55 are sent
PUBLIC_WAIT_S, POLL_S = 45, 3  # a public page may lag a write by the edge cache
FORM_SLOTS = 9  # admin requests one browser case can make (page, assets, lists, writes)
CREATE, JOBS = "/api/admin/accounts/create-company", "/api/admin/jobs"
IE, UK, BOTH = ("ie",), ("uk",), ("ie", "uk")
ALL7 = "company_name,contact_email,contact_name,job_credits,phone,ticket,website"
REFUSED5 = "create {0}; edit {0}; disable {0}; enable {0}; logo {0}"


def bad(fields: str) -> str:
    return f"400 invalid_input [{fields}]"


def png(w: int, h: int, size: int | None = None) -> bytes:
    """A valid grey PNG; `size` pads it to exactly that many bytes with a text chunk."""
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))

    head = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
    tail = chunk(b"IDAT", zlib.compress((b"\0" + b"\x80" * w) * h)) + chunk(b"IEND", b"")
    if size is None:
        return head + tail
    return head + chunk(b"tEXt", b"pad\0" + b"x" * (size - len(head) - len(tail) - 16)) + tail


def day(n: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=n)).strftime("%Y-%m-%d")


# ------------------------------------------------------------------ cases that are one request with bad input
# id: (title, fields changed in an otherwise valid create, expected answer)
_LONG_EMAIL = "a" * 64 + "@" + ".".join(["b" * 60] * 3) + "." + "c" * 7  # 255 characters
CREATE_BAD = {
    "create.empty": ("every field empty", dict.fromkeys(ALL7.split(","), ""), bad(ALL7)),
    "create.spaces": ("every field only spaces", dict.fromkeys(ALL7.split(","), "   "), bad(ALL7)),
    "create.missing": ("every field missing", None, bad(ALL7)),
    "create.wrong_type": ("a number in each text field, credits as text",
                          {**dict.fromkeys(ALL7.split(","), 12345678), "job_credits": "5"}, bad(ALL7)),
    "create.over_limit": ("one over each limit: name 201, website 201, contact 121, email 255, phone 21, ticket 65, credits 1001",
                          {"company_name": "N" * 201, "website": "https://h5-over.example/" + "p" * 177,
                           "contact_name": "A" * 60 + " " + "B" * 60, "contact_email": _LONG_EMAIL,
                           "phone": "+353 1 234 5678 901234"[:21], "ticket": "T" * 65, "job_credits": 1001}, bad(ALL7)),
    "create.under_limit": ("one under each minimum: name 1, phone 6 digits, ticket 2, credits -1",
                           {"company_name": "N", "phone": "123456", "ticket": "T1", "job_credits": -1},
                           bad("company_name,job_credits,phone,ticket")),
    "create.format_1": ("ftp website, email without @, letters in phone, credits 1.5",
                        {"website": "ftp://h5.example", "contact_email": "no-at.example", "phone": "phone12345", "job_credits": 1.5},
                        bad("contact_email,job_credits,phone,website")),
    "create.format_2": ("website without a dot, email with two dots, phone of dashes, credits empty",
                        {"website": "https://nodot", "contact_email": "a..b@h5.example", "phone": "-------", "job_credits": None},
                        bad("contact_email,job_credits,phone,website")),
    "create.format_3": ("website with a password, email a@b, phone with an extension",
                        {"website": "https://user:pass@h5.example", "contact_email": "a@b", "phone": "+353 21x123"},
                        bad("contact_email,phone,website")),
    "create.format_4": ("website that is not an address, two emails in one field",
                        {"website": "not a url", "contact_email": "a@h5.example,b@h5.example"}, bad("contact_email,website")),
    "create.hostile_1": ("script tag in the name, javascript: website, entity code in the contact",
                         {"company_name": "ZZ H5 <script>h5()</script>", "website": "javascript:h5()", "contact_name": "Test &#60;b&#62;"},
                         bad("company_name,contact_name,website")),
    "create.hostile_2": ("right-to-left mark in the name, new line plus Bcc in contact, email and ticket",
                         {"company_name": "ZZ H5 \u202eabc", "contact_name": "Test\nBcc: x@h5.example",
                          "contact_email": "a@h5.example\nBcc: x@h5.example", "ticket": "T-1\nBcc"},
                         bad("company_name,contact_email,contact_name,ticket")),
}
EDIT_BAD = {
    "edit.empty": ("every field empty", "", bad("company_name,contact_email,contact_name,phone,website")),
    "edit.spaces": ("every field only spaces", "   ", bad("company_name,contact_email,contact_name,phone,website")),
    "edit.html": ("markup in every field", "<b>x</b>", bad("company_name,contact_email,contact_name,phone,website")),
}
# id: (title, fields changed in an otherwise valid job, expected answer). REGIONS11 / OTHER_REGION are filled per board.
R11, R_OTHER, R_FIRST = "@eleven", "@other-board", "@first"
JOB_BAD = {
    "job.empty": ("title, employer, location and description empty",
                  {"title": "", "employer": "", "location": "", "description": ""}, bad("description,employer,location,title")),
    "job.under_limit": ("title 2 characters, description 19, employer and location spaces",
                        {"title": "ab", "description": "d" * 19, "employer": "  ", "location": "  "},
                        bad("description,employer,location,title")),
    "job.over_limit": ("title 161, employer 201, location 121, description 20001, summary 301, salary text 121",
                       {"title": "T" * 161, "employer": "E" * 201, "location": "L" * 121, "description": "word " * 4000 + "x",
                        "summary": "s" * 301, "sal_text": "s" * 121}, bad("description,employer,location,sal_text,summary,title")),
    "job.too_big": ("a request over 64 KB", {"description": "word " * 14000}, "413 payload_too_large"),
    "job.closing_past": ("closing date yesterday", {"closing": day(-1)}, bad("closing")),
    "job.closing_far": ("closing date 366 days ahead", {"closing": day(366)}, bad("closing")),
    "job.closing_no_day": ("closing date 30 February", {"closing": "2027-02-30"}, bad("closing")),
    "job.closing_text": ("closing date 'soon'", {"closing": "soon"}, bad("closing")),
    "job.salary_order": ("salary from above salary to", {"sal_min": 50000, "sal_max": 40000}, bad("sal_max")),
    "job.salary_values": ("salary -1 and 'abc'", {"sal_min": -1, "sal_max": "abc"}, bad("sal_max,sal_min")),
    "job.salary_limit": ("salary 1.5 and 10000001", {"sal_min": 1.5, "sal_max": 10000001}, bad("sal_max,sal_min")),
    "job.salary_units": ("currency USD, period week", {"currency": "USD", "period": "week"}, bad("currency,period")),
    "job.regions_none": ("no region", {"regions": []}, bad("regions")),
    "job.regions_eleven": ("11 regions", {"regions": R11}, bad("regions")),
    "job.regions_twice": ("the same region twice", {"regions": [R_FIRST, R_FIRST]}, bad("regions")),
    "job.sectors_none": ("no sector", {"sectors": []}, bad("sectors")),
    "job.sectors_four": ("4 sectors", {"sectors": ["Wind energy", "Solar energy", "Water & flood", "Climate & carbon"]}, bad("sectors")),
    "job.unknown_field": ("a field the site does not know", {"h5_unknown": "x"}, "400 unknown_field [h5_unknown]"),
    "job.sites_bad": ("boards: none", {"sites": []}, bad("sites")),
    "job.sites_unknown": ("boards: one that does not exist", {"sites": ["fr"]}, bad("sites")),
    "job.apply_bad_email": ("apply email 'bad@'", {"apply_email": "bad@"}, bad("apply_email")),
    "job.link_missing": ("external apply without a link", {"apply_mode": "link", "apply_email": None}, bad("apply_url")),
    "job.link_http": ("external apply with an http link",
                      {"apply_mode": "link", "apply_email": None, "apply_url": "http://h5.example/a"}, bad("apply_url")),
    "job.link_script": ("external apply with a javascript link",
                        {"apply_mode": "link", "apply_email": None, "apply_url": "javascript:h5()"}, bad("apply_url")),
    "defect7.empty_html": ("description of empty HTML tags", {"description": "<p></p>" * 5 + "<p>&nbsp;</p>"}, bad("description")),
    "defect8.salary_spaces": ("salary from is spaces", {"sal_min": "  "}, bad("sal_min")),
    "defect8.salary_true": ("salary from is true", {"sal_min": True}, bad("sal_min")),
}
JOB_BAD_BOTH = {"job.region_other_board": ("a region of the other board", {"regions": [R_OTHER]}, bad("regions"))}
_P = png(64, 64)
LOGO_BAD = {
    "logo.over_limit": ("1 byte over 1 MB", png(64, 64, 1048577), "400 logo_too_large"),
    "logo.empty": ("0 bytes", b"", bad("image_b64")),
    "logo.svg": ("an SVG", b'<svg xmlns="http://www.w3.org/2000/svg"><script>h5()</script></svg>', "400 unsupported_image"),
    "logo.gif": ("a GIF", b"GIF89a\x10\x00\x10\x00\x00\x00\x00;", "400 unsupported_image"),
    "logo.html": ("an HTML page", b"<!doctype html><script>h5()</script>", "400 unsupported_image"),
    "logo.too_small": ("15 x 15 pixels", png(15, 15), "400 invalid_dimensions"),
    "logo.too_wide": ("4097 x 16 pixels", png(4097, 16), "400 invalid_dimensions"),
    "defect5.cut_off_png": ("a PNG cut off half way", _P[: len(_P) // 2 + 8], "400 unsupported_image"),
}
LOGO_OK = {
    "logo.limit": ("exactly 1 MB", png(64, 64, 1048576)),
    "logo.smallest": ("16 x 16 pixels", png(16, 16)),
    "logo.widest": ("4096 x 16 pixels", png(4096, 16)),
}
STORED = "200 stored"
_4 = "200 200 409 409"

# id: (boards, title, expected). The order is the order in the report.
CASES: dict[str, tuple] = {
    **{k: (IE, "create: " + t, e) for k, (t, _, e) in CREATE_BAD.items()},
    "create.ok": (BOTH, "create: valid, 0 credits, accents and & in the name", "201 created; credits=0; name kept"),
    "create.at_limit": (IE, "create: every field at its limit (credits 1000)", "201 created; credits=1000"),
    "create.replay": (BOTH, "create: the same request again", "200 created replayed; same company"),
    "create.twice_same_key": (IE, "create: the same request twice at once", "companies=1"),
    "create.twice_new_key": (IE, "create: two requests for one company at once", "201 409; companies=1"),
    "create.same_name": (IE, "create: the same name in other case, with spaces and Ltd.", "409 company_exists match=name"),
    "create.same_website": (IE, "create: the same website in capitals with www", "409 company_exists match=domain"),
    "create.email_in_use": (IE, "create: contact email of another company on this board", "409 email_in_use"),
    "create.email_other_board": (UK, "create: contact email of a company on the other board", "409 email_in_use linkable"),
    "create.other_board_name": (UK, "create: a name that exists on the other board", "201 created"),
    "create.mail": (BOTH, "create: emails sent by all creates of this run", "sent=0"),
    "access.no_session": (IE, "the 5 company writes without signing in", REFUSED5.format("refused")),
    "access.nonstaff": (IE, "the 5 company writes signed in as a non-staff person", REFUSED5.format("403 forbidden")),
    "access.service_token": (IE, "the 5 company writes with a service token", REFUSED5.format("403 forbidden")),
    "access.foreign_origin": (IE, "create sent from another website", "403 csrf"),
    "access.no_origin": (IE, "create without an Origin", "403 csrf"),
    "access.not_json": (IE, "create that is not JSON", "415 unsupported_media_type"),
    "access.no_key": (IE, "create without an Idempotency-Key", "400 idempotency_key_required"),
    "access.other_board": (UK, "edit, disable and logo of the other board's company", "404 not_found; 404 not_found; 400 invalid_employer_id"),
    **{k: (IE, "edit: " + t, e) for k, (t, _, e) in EDIT_BAD.items()},
    "edit.no_change": (BOTH, "edit: nothing changed", "200 saved changed=[]"),
    "edit.phone": (BOTH, "edit: new phone", "200 saved changed=[phone]"),
    "edit.own_name_case": (IE, "edit: own name in capitals", "200 saved changed=[name]"),
    "edit.other_name": (IE, "edit: the name of another company", "409 company_exists match=name"),
    "edit.unknown": (IE, "edit: a company that does not exist", "404 not_found"),
    "defect3.two_editors": (BOTH, "edit: two staff edit one company, the second from an old page", "200 saved changed=[phone]; 409 stale_version"),
    **{k: (IE, "job: " + t, e) for k, (t, _, e) in JOB_BAD.items()},
    **{k: (BOTH, "job: " + t, e) for k, (t, _, e) in JOB_BAD_BOTH.items()},
    "job.at_limit": (BOTH, "job: every field at its limit, 10 regions, 3 sectors, closing in 365 days", "201; page 200"),
    "job.link_today": (IE, "job: external https link, closing today", "201"),
    "job.html_text": (BOTH, "job: HTML in the title, description and summary", "201; page 200; raw markup on page=0"),
    "job.both_boards": (IE, "job: posted to both boards", "201; ids=ie,uk"),
    "job.twice_same_key": (IE, "job: the same post twice at once", "jobs=1"),
    "job.other_board": (UK, "job: open a job of the other board", "404 not_found"),
    "job.two_edits": (IE, "job: two edits of one version at once", "200 409"),
    "defect6.salary_zero": (BOTH, "job: salary 0 to 0 is not shown as a zero amount", "201; page 200; zero amount on page=0"),
    "defect9.word_tags": (IE, "job: text pasted from Word shows no Word tags", "201; page 200; Word tags on page=0"),
    "logo.ok": (BOTH, "logo: valid 64 x 64 PNG, then read back", STORED + "; served 200 image/png nosniff"),
    **{k: (IE, "logo: " + t, STORED) for k, (t, _) in LOGO_OK.items()},
    **{k: (IE, "logo: " + t, e) for k, (t, _, e) in LOGO_BAD.items()},
    "logo.unknown": (IE, "logo: a company that does not exist", "404 not_found"),
    "disable.closes_job": (BOTH, "disable: the open job closes and its page is gone", "200 disabled closed=1; page 410"),
    "disable.again": (IE, "disable: a second time", "200 disabled already"),
    "disable.new_job": (BOTH, "disable: new job for the disabled company", "409 company_disabled"),
    "disable.both_boards": (IE, "disable: a post to both boards with one company disabled writes nothing", "409 company_disabled; new jobs=0"),
    "disable.edit": (IE, "disable: the details can still be edited", "200 saved changed=[phone]"),
    "disable.unknown": (IE, "disable: a company that does not exist", "404 not_found"),
    "disable.twice": (IE, "disable: two requests at once", "200 200"),
    "defect1.job_live": (BOTH, "disable: a closed job of the company set live by a job edit", "409 company_disabled"),
    "enable.no_choice": (IE, "enable: without saying whether to reopen", bad("reopen")),
    "enable.bad_choice": (IE, "enable: reopen 'yes'", bad("reopen")),
    "enable.reopen": (BOTH, "enable: reopen the job", "200 enabled reopened=1; page 200"),
    "enable.again": (IE, "enable: a second time", "200 enabled already"),
    "enable.keep_closed": (IE, "enable: leave the job closed", "200 enabled reopened=0; page 410"),
    "enable.new_job": (IE, "enable: new job afterwards", "201"),
    "form.create_logo": (IE, "form: create a company with a logo", "created; logo saved"),
    "defect4.form_empty_logo": (IE, "form: create a company with an empty logo file", "created; the page says the logo was not saved"),
    "defect2.form_double_click": (IE, "form: double click on Save of a new job", "saved; jobs=1"),
    "cleanup": (BOTH, "clean-up: test jobs closed, test companies disabled", "open jobs=0; enabled companies=0"),
}
ROWS = [(c, s) for c, (sites, _, _) in CASES.items() for s in sites]


class StagingOnly(RuntimeError):
    """A request for a host that is not one of the two staging boards."""


def check_url(url: str) -> str:
    p = urlsplit(url)
    if p.scheme != "https" or p.netloc not in {urlsplit(u).netloc for u in STAGING_BOARDS.values()}:
        raise StagingOnly(f"refused: {p.netloc or '(no host)'} is not a GreenJobs staging board")
    return url


def test_mailbox() -> tuple[str, str]:
    """(local part, domain) of the staging test mailbox: the one address that is in both lists of staging-gj."""
    v = tomllib.loads(ms.WRANGLER.read_text(encoding="utf-8"))["env"][ms.RELEASE_TARGET]["vars"]
    lists = [{a.strip().lower() for a in re.split(r"[,\s]+", v[k]) if "@" in a} for k in ("STAFF_EMAILS", "MAIL_RECIPIENT_ALLOWLIST")]
    both = sorted(lists[0] & lists[1])
    if len(both) != 1:
        raise RuntimeError(f"wrangler.toml names {len(both)} staging test mailboxes, expected 1")
    local, domain = both[0].split("@")
    return local, domain


def obj(r) -> dict:
    j = r.json()
    return j if isinstance(j, dict) else {}


def sig(r) -> str:
    """The answer in one short line: status, error code, field names. Never a value that was sent."""
    if ms.is_access_wall(r):
        return "refused"
    j = obj(r)
    if r.status < 400:
        return str(r.status)
    out = f"{r.status} {j.get('error') or '(no error code)'}"
    if j.get("fields"):
        out += " [" + ",".join(sorted(str(f) for f in j["fields"])) + "]"
    if j.get("match"):
        out += f" match={j['match']}"
    return out + (" linkable" if j.get("linkable") else "")


def sig_edit(r) -> str:
    return f"200 {obj(r).get('status')} changed=[{','.join(obj(r).get('changed') or [])}]" if r.status == 200 else sig(r)


def statuses(rs) -> str:
    return " ".join(str(s) for s in sorted(r.status for r in rs))


def run_forms(spec: dict) -> dict:
    """One browser case in Chromium. The session travels on stdin, never on the command line."""
    keep = {k: v for k, v in os.environ.items() if k in ms.NODE_TEST_ENV_KEEP or k in ("PLAYWRIGHT_BROWSERS_PATH", "NODE_PATH")}
    p = subprocess.run(["node", str(FORMS_JS)], input=json.dumps(spec), capture_output=True, text=True, timeout=150, env=keep)
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"error": f"the browser helper gave no answer (exit {p.returncode})"}


class Runner:
    def __init__(self, sessions: dict, service: dict, mailbox: tuple[str, str], transport=None, gap: float = GAP_S,
                 forms=run_forms, tag: str | None = None, wait: float = PUBLIC_WAIT_S):
        self.sessions, self.service, self.mailbox = sessions, service, mailbox
        self.transport = transport or ms.Net._requests
        self.gap, self.forms, self.wait = gap, forms, wait
        self.tag = tag or uuid.uuid4().hex[:8]
        self.got: dict[tuple, str] = {}
        self.notes: list[str] = []
        self.created: set[tuple] = set()  # (site, company id) of every create that was answered with success
        self.sent = {"ie": 0, "uk": 0}
        self.count, self._next, self._lock = 0, 0.0, threading.Lock()
        self.co: dict[tuple, dict] = {}
        tax = json.loads((ms.WORKER_SRC / "taxonomy.json").read_text(encoding="utf-8"))["sites"]
        self.regions = {s: tax[s]["regions"] for s in BOTH}

    # -------------------------------------------------------------- requests
    def reserve(self, n: int = 1) -> None:
        """Wait for a slot, and keep the next n-1 slots free too."""
        with self._lock:
            now = time.monotonic()
            at = max(now, self._next)
            self._next = at + n * self.gap
        if at > now:
            time.sleep(at - now)

    def send(self, site: str, method: str, path: str, body=None, *, as_="staff", key: str | None = None, slot=True, **hdr):
        url = check_url(STAGING_BOARDS[site] + path)
        admin = path.startswith(("/admin", "/api/admin"))
        h = {"Accept": "application/json", "User-Agent": "greenjobs-h5-staging/1"}
        data = None
        if method != "GET":
            h |= {"Origin": STAGING_BOARDS[site], "Content-Type": "application/json", "Idempotency-Key": key or str(uuid.uuid4())}
            data = json.dumps(body if body is not None else {}).encode()
        if admin and as_ in ("staff", "nonstaff"):
            h["Cookie"] = self.sessions[as_].cookie()
        elif admin and as_ == "service":
            h |= self.service
        h |= {k.replace("_", "-"): v for k, v in hdr.items()}
        h = {k: v for k, v in h.items() if v is not None}
        for attempt in (1, 2):
            if admin and slot:
                self.reserve()
            self.count += 1
            r = self.transport(method, url, h, data)
            if r.status != 429 or attempt == 2:  # a 429 is refused before anything is done, so one repeat is safe
                break
            time.sleep(min(65.0, ms._retry_after_s(r) or 60.0))
        j = obj(r)
        if path == CREATE and r.status in (200, 201) and j.get("employer_id"):
            self.created.add((site, j["employer_id"]))
            self.sent[site] += (j.get("mail") == "sent") + int((j.get("staff_mail") or {}).get("sent") or 0)
        return r

    def at_once(self, *calls) -> list:
        """Two requests in the same moment: both slots are reserved first."""
        self.reserve(len(calls))
        with ThreadPoolExecutor(len(calls)) as ex:
            return [f.result() for f in [ex.submit(self.send, *a, slot=False, **k) for a, k in calls]]

    def page(self, site: str, path: str, want: int):
        """A public page, asked again until it answers `want` or the edge cache had time to expire."""
        end = time.monotonic() + self.wait
        while True:
            r = self.send(site, "GET", path)
            if r.status == want or time.monotonic() >= end:
                return r
            time.sleep(POLL_S)

    # -------------------------------------------------------------- results and test data
    def put(self, case: str, site: str, got: str) -> None:
        if (case, site) not in ROWS or (case, site) in self.got:
            raise RuntimeError(f"case {case} [{site}] is not declared, or was recorded twice")
        self.got[(case, site)] = self.clean(got)

    def clean(self, text: str) -> str:
        text = ms.scrub_env_values(ms.scrub(str(text)))
        return re.sub(r"[^\s@<>\"']+@[^\s@<>\"']+", "(address)", text)[:240]

    def name(self, label: str) -> str:
        return f"{PREFIX}{self.tag} {label}"

    def company(self, site: str, label: str, **over) -> dict:
        slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
        return {"company_name": self.name(label), "website": f"https://h5-{self.tag}-{slug}-{site}.example",
                "contact_name": "Test Contact", "contact_email": f"{self.mailbox[0]}+h5{self.tag}{slug}{site}@{self.mailbox[1]}",
                "phone": "+353 1 234 5678", "job_credits": 0, "ticket": f"H5-{self.tag}", **over}

    def make(self, site: str, label: str, **over) -> dict:
        """A company the next cases need. Returns {id, **what was sent}; raises when it is refused."""
        body = self.company(site, label, **over)
        r = self.send(site, "POST", CREATE, body)
        if r.status != 201:
            raise RuntimeError(f"the test company '{label}' was not created: {sig(r)}")
        c = self.co[(site, label)] = {**body, "id": obj(r)["employer_id"]}
        return c

    def details(self, c: dict, **over) -> dict:
        return {k: c[k] for k in ("company_name", "website", "contact_name", "contact_email", "phone")} | over

    def edit(self, site: str, c: dict, cid: str | None = None, **over):
        r = self.send(site, "PUT", f"/api/admin/companies/{quote(cid or c['id'], safe='')}", self.details(c, **over))
        if r.status == 200:
            c.update({k: v for k, v in over.items() if k in c})
        return r

    def switch(self, site: str, cid: str, what: str, body=None, **kw):
        return self.send(site, "POST", f"/api/admin/companies/{quote(cid, safe='')}/{what}", body or {}, **kw)

    def logo(self, site: str, cid: str, image: bytes, **kw):
        return self.send(site, "POST", f"/api/admin/employers/{quote(cid, safe='')}/logo",
                         {"image_b64": base64.b64encode(image).decode()}, **kw)

    def job(self, site: str, company: str, **over) -> dict:
        reg = self.regions[site]
        other = self.regions["uk" if site == "ie" else "ie"]
        fill = {R11: reg[:11], R_FIRST: reg[0], R_OTHER: other[0]}
        body = {"title": self.name("job"), "employer": company, "location": "Test Town", "sites": [site], "sectors": ["Solar energy"],
                "description": "This is an automated test advert on the staging site. Please ignore it.", "summary": "Automated test.",
                "apply_mode": "email", "apply_email": f"{self.mailbox[0]}+h5{self.tag}@{self.mailbox[1]}", "status": "live", **over}
        if isinstance(body.get("regions"), str):
            body["regions"] = fill[body["regions"]]
        elif body.get("regions"):
            body["regions"] = [fill.get(x, x) for x in body["regions"]]
        return {k: v for k, v in body.items() if v is not None}

    def post(self, site: str, company: str, **over):
        return self.send(site, "POST", JOBS, self.job(site, company, **over))

    def post_page(self, site: str, company: str, **over) -> tuple[str, str, str]:
        """Post a job and read its public page: (answer so far, page text, page path)."""
        r = self.post(site, company, **over)
        if r.status != 201:
            return sig(r), "", ""
        path = urlsplit(obj(r)["urls"][0]).path
        p = self.page(site, path, 200)
        return f"201; page {p.status}", p.text, path

    def total(self, site: str, path: str, **q) -> int:
        r = self.send(site, "GET", f"{path}?{urlencode(q)}")
        if r.status != 200:
            raise RuntimeError(f"the list could not be read: {sig(r)}")
        return int(obj(r)["total"])

    def stored(self, site: str, label: str) -> dict:
        rows = obj(self.send(site, "GET", "/api/admin/companies?" + urlencode({"q": self.name(label)}))).get("companies") or []
        cid = self.co[(site, label)]["id"]
        return next(c for c in rows if c["id"] == cid)

    # -------------------------------------------------------------- the cases
    def s_create(self) -> None:
        for case, (_, over, _) in CREATE_BAD.items():
            self.put(case, "ie", sig(self.send("ie", "POST", CREATE, {} if over is None else self.company("ie", "bad", **over))))
        for s in BOTH:
            key, body = str(uuid.uuid4()), self.company(s, "main", company_name=self.name("main Énergie & Søn"))
            r = self.send(s, "POST", CREATE, body, key=key)
            j = obj(r)
            if r.status != 201:
                self.put("create.ok", s, sig(r))
                raise RuntimeError(f"no test company on {s}: {sig(r)}")
            self.co[(s, "main")] = {**body, "id": j["employer_id"]}
            kept = self.stored(s, "main")["name"] == body["company_name"]
            self.put("create.ok", s, f"201 {j.get('status')}; credits={j.get('job_credits')}; name {'kept' if kept else 'changed'}")
            r2 = self.send(s, "POST", CREATE, body, key=key)
            j2 = obj(r2)
            self.put("create.replay", s, f"{r2.status} {j2.get('status')}{' replayed' if j2.get('replayed') else ''}; "
                                         f"{'same' if j2.get('employer_id') == j['employer_id'] else 'another'} company")
        c = self.co[("ie", "main")]

        top = self.company("ie", "top", job_credits=1000, phone="+353 (01) 234 567 89", ticket="H5-" + "T" * 61,
                           contact_name="A" * 60 + " " + "B" * 59)
        top["company_name"] = top["company_name"].ljust(200, "n")
        top["website"] = (top["website"] + "/").ljust(200, "p")
        r = self.send("ie", "POST", CREATE, top)
        self.put("create.at_limit", "ie", f"201 {obj(r).get('status')}; credits={obj(r).get('job_credits')}" if r.status == 201 else sig(r))
        self.co[("ie", "top")] = top

        both = [(("ie", "POST", CREATE, self.company("ie", "same key")), {"key": str(uuid.uuid4())})] * 2
        self.at_once(*both)
        self.put("create.twice_same_key", "ie", f"companies={self.total('ie', '/api/admin/companies', q=self.name('same key'))}")
        rs = self.at_once(*[(("ie", "POST", CREATE, self.company("ie", "new key")), {}) for _ in range(2)])
        self.put("create.twice_new_key", "ie", f"{statuses(rs)}; companies={self.total('ie', '/api/admin/companies', q=self.name('new key'))}")

        def refused(case, site, label, **over):
            self.put(case, site, sig(self.send(site, "POST", CREATE, self.company(site, label, **over))))

        refused("create.same_name", "ie", "dup", company_name="  " + c["company_name"].upper().replace(" ", "  ") + "  Ltd. ")
        refused("create.same_website", "ie", "dup", website="https://WWW." + c["website"][8:].upper() + "/about")
        refused("create.email_in_use", "ie", "dup", contact_email=c["contact_email"])
        refused("create.email_other_board", "uk", "dup", contact_email=c["contact_email"])
        r = self.send("uk", "POST", CREATE, self.company("uk", "same key"))
        self.put("create.other_board_name", "uk", f"201 {obj(r).get('status')}" if r.status == 201 else sig(r))
        self.make("ie", "life")
        self.make("uk", "life")

    def s_access(self) -> None:
        c = self.co[("ie", "main")]

        def five(as_: str) -> str:
            k = {"as_": as_}
            edit = self.send("ie", "PUT", f"/api/admin/companies/{quote(c['id'], safe='')}", self.details(c), **k)
            new = self.send("ie", "POST", CREATE, self.company("ie", "refused"), **k)
            rs = [new, edit, self.switch("ie", c["id"], "disable", **k), self.switch("ie", c["id"], "enable", {"reopen": False}, **k),
                  self.logo("ie", c["id"], _P, **k)]
            # without a session either Cloudflare Access or the Worker answers: both are a refusal
            words = ["refused" if as_ == "nobody" and r.status in (302, 401, 403) else sig(r) for r in rs]
            return "; ".join(f"{n} {w}" for n, w in zip(("create", "edit", "disable", "enable", "logo"), words))

        def gate(case: str, **hdr) -> None:
            self.put(case, "ie", sig(self.send("ie", "POST", CREATE, self.company("ie", "refused"), **hdr)))

        gate("access.foreign_origin", Origin="https://h5-other.example")
        gate("access.no_origin", Origin=None)
        gate("access.not_json", Content_Type="text/plain")
        gate("access.no_key", Idempotency_Key=None)
        rs = [self.edit("uk", dict(c)), self.switch("uk", c["id"], "disable"), self.logo("uk", c["id"], _P)]
        self.put("access.other_board", "uk", "; ".join(sig(r) for r in rs))
        self.put("access.no_session", "ie", five("nobody"))
        if self.service:
            self.put("access.service_token", "ie", five("service"))
        else:
            self.notes.append("access.service_token did not run: no service token in the environment")
        if self.sessions["nonstaff"].error:
            self.notes.append(f"access.nonstaff did not run: {self.sessions['nonstaff'].error}")
        else:
            self.put("access.nonstaff", "ie", five("nonstaff"))

    def s_edit(self) -> None:
        for case, (_, v, _) in EDIT_BAD.items():
            c = self.co[("ie", "main")]
            self.put(case, "ie", sig(self.edit("ie", c, **dict.fromkeys(self.details(c), v))))
        for s in BOTH:
            c = self.co[(s, "main")]
            self.put("edit.no_change", s, sig_edit(self.edit(s, c)))
            self.put("edit.phone", s, sig_edit(self.edit(s, c, phone="+353 1 234 5679")))
            seen = self.stored(s, "main")["updated_at"]
            first = self.edit(s, c, phone="+353 1 234 5680", updated_at=seen)
            second = self.edit(s, c, phone="+353 1 234 5681", updated_at=seen)
            self.put("defect3.two_editors", s, f"{sig_edit(first)}; {sig_edit(second)}")
        life = self.co[("ie", "life")]
        self.put("edit.own_name_case", "ie", sig_edit(self.edit("ie", life, company_name=life["company_name"].upper())))
        self.put("edit.other_name", "ie", sig_edit(self.edit("ie", life, company_name=self.co[("ie", "main")]["company_name"])))
        self.put("edit.unknown", "ie", sig_edit(self.edit("ie", self.company("ie", "none"), "ie:gj:" + str(uuid.uuid4()))))

    def s_job_refused(self) -> None:
        for s, table in (("ie", {**JOB_BAD, **JOB_BAD_BOTH}), ("uk", JOB_BAD_BOTH)):
            for case, (_, over, _) in table.items():
                self.put(case, s, sig(self.post(s, self.co[(s, "main")]["company_name"], **over)))

    def s_job(self) -> None:
        # salary from is not 0 in the limit job: the page defect6 reads also lists similar jobs with their salary
        for s in BOTH:
            emp = self.co[(s, "main")]["company_name"]
            full = dict(title=self.name("limit ").ljust(160, "t"), location="L" * 120, summary="s" * 300, sal_text="s" * 120,
                        description=("word " * 4000)[:19999] + ".", regions=self.regions[s][:10], sal_min=10000000, sal_max=10000000,
                        sectors=["Wind energy", "Solar energy", "Water & flood"], closing=day(365))
            self.put("job.at_limit", s, self.post_page(s, self.co[("ie", "top")]["company_name"] if s == "ie" else emp, **full)[0])
            mark = f"h5x{self.tag}"
            got, text, _ = self.post_page(s, emp, title=self.name("html") + f" <img src=x onerror={mark}()>",
                                          summary=f"<script>{mark}()</script> summary",
                                          description=f"A long enough advert text.<script>{mark}()</script><img src=x onerror={mark}()> The end of it.")
            raw = len(re.findall(rf"<script[^>]*>{mark}|<img[^>]+onerror", text, re.I))
            self.put("job.html_text", s, f"{got}; raw markup on page={raw}")
            got, text, _ = self.post_page(s, emp, title=self.name("zero pay"), sal_min=0, sal_max=0)
            zeros = len(re.findall(r'(?:€|£|&euro;|&pound;|EUR |GBP )0(?![\d.,])', text))
            self.put("defect6.salary_zero", s, f"{got}; zero amount on page={zeros}")
        emp = self.co[("ie", "main")]["company_name"]
        got, text, _ = self.post_page("ie", emp, title=self.name("word"),
                                      description='<p class="MsoNormal">Pasted from Word, long enough.<o:p></o:p></p><w:sdt>More text here.</w:sdt>')
        self.put("defect9.word_tags", "ie", f"{got}; Word tags on page={len(re.findall(r'(?:<|&lt;)/?[ow]:', text))}")
        self.put("job.link_today", "ie", sig(self.post("ie", emp, title=self.name("link"), apply_mode="link", apply_email=None,
                                                       apply_url="https://h5.example/apply", closing=day(0))))
        r = self.post("ie", self.name("life"), title=self.name("two boards"), sites=["ie", "uk"])
        ids = obj(r).get("ids") or []
        self.put("job.both_boards", "ie", f"201; ids={','.join(i.split(':')[0] for i in ids)}" if r.status == 201 else sig(r))
        body = self.job("ie", emp, title=self.name("once"))
        self.at_once(*[(("ie", "POST", JOBS, body), {"key": str(uuid.uuid4())})] * 2)
        rows = obj(self.send("ie", "GET", f"{JOBS}?" + urlencode({"q": body["title"], "limit": 200}))).get("jobs") or []
        self.put("job.twice_same_key", "ie", f"jobs={len(rows)}")
        jid = quote(rows[0]["id"], safe="")
        self.put("job.other_board", "uk", sig(self.send("uk", "GET", f"{JOBS}/{jid}")))
        rs = self.at_once(*[(("ie", "PUT", f"{JOBS}/{jid}", {"version": 1, "title": self.name(f"once edit {n}")}), {}) for n in (1, 2)])
        self.put("job.two_edits", "ie", statuses(rs))

    def s_logo(self) -> None:
        for s in BOTH:
            r = self.logo(s, self.co[(s, "main")]["id"], _P)
            got = sig(r)
            if r.status == 200:
                p = self.send(s, "GET", obj(r)["logo_url"])
                got = f"200 {obj(r).get('status')}; served {p.status} {p.headers.get('content-type')} {p.headers.get('x-content-type-options')}"
            self.put("logo.ok", s, got)
        cid = self.co[("ie", "main")]["id"]
        for case, (_, image) in LOGO_OK.items():
            r = self.logo("ie", cid, image)
            self.put(case, "ie", f"200 {obj(r).get('status')}" if r.status == 200 else sig(r))
        for case, (_, image, _) in LOGO_BAD.items():
            self.put(case, "ie", sig(self.logo("ie", cid, image)))
        self.put("logo.unknown", "ie", sig(self.logo("ie", "ie:gj:" + str(uuid.uuid4()), _P)))

    def s_lifecycle(self) -> None:
        def off(r) -> str:
            j = obj(r)
            return f"200 {j.get('status')} " + ("already" if j.get("already_disabled") else f"closed={j.get('jobs_closed')}") if r.status == 200 else sig(r)

        def on(r) -> str:
            j = obj(r)
            return f"200 {j.get('status')} " + ("already" if j.get("already_enabled") else f"reopened={j.get('reopened')}") if r.status == 200 else sig(r)

        paths = {}
        for s in BOTH:
            c = self.make(s, "switch")
            emp, cid = c["company_name"], c["id"]
            r = self.post(s, emp, title=self.name("open"))
            if r.status != 201:
                raise RuntimeError(f"the test job was not created: {sig(r)}")
            jid, path = quote(obj(r)["id"], safe=""), urlsplit(obj(r)["urls"][0]).path
            paths[s] = path
            self.page(s, path, 200)
            r = self.switch(s, cid, "disable")
            self.put("disable.closes_job", s, f"{off(r)}; page {self.page(s, path, 410).status}")
            self.put("disable.new_job", s, sig(self.post(s, emp)))
            version = obj(self.send(s, "GET", f"{JOBS}/{jid}"))
            version = (version.get("job") or version).get("version")
            self.put("defect1.job_live", s, sig(self.send(s, "PUT", f"{JOBS}/{jid}", {"version": version, "status": "live"})))
            if s == "ie":
                self.put("disable.again", s, off(self.switch(s, cid, "disable")))
                self.put("disable.unknown", s, sig(self.switch(s, "ie:gj:" + str(uuid.uuid4()), "disable")))
                self.put("disable.edit", s, sig_edit(self.edit(s, c, phone="+353 1 234 5690")))
                title = self.name("half")
                r = self.post(s, emp, title=title, sites=["ie", "uk"])
                n = sum(self.total(x, JOBS, q=title) for x in BOTH)
                self.put("disable.both_boards", s, f"{sig(r)}; new jobs={n}")
                self.put("enable.no_choice", s, sig(self.switch(s, cid, "enable")))
                self.put("enable.bad_choice", s, sig(self.switch(s, cid, "enable", {"reopen": "yes"})))
            r = self.switch(s, cid, "enable", {"reopen": True})
            self.put("enable.reopen", s, f"{on(r)}; page {self.page(s, path, 200).status}")
        s, cid, emp = "ie", self.co[("ie", "switch")]["id"], self.co[("ie", "switch")]["company_name"]
        self.put("enable.again", s, on(self.switch(s, cid, "enable", {"reopen": True})))
        turn_off = ((s, "POST", f"/api/admin/companies/{quote(cid, safe='')}/disable", {}), {})
        self.put("disable.twice", s, statuses(self.at_once(turn_off, turn_off)))
        r = self.switch(s, cid, "enable", {"reopen": False})
        self.put("enable.keep_closed", s, f"{on(r)}; page {self.page(s, paths[s], 410).status}")
        self.put("enable.new_job", s, sig(self.post(s, emp, title=self.name("after"))))

    def s_forms(self) -> None:
        cookie = ms.pw_cookie(STAGING_BOARDS["ie"], self.sessions["staff"].cookie())

        def form(task: str, **kw) -> dict:
            self.reserve(FORM_SLOTS)
            return self.forms({"task": task, "board": STAGING_BOARDS["ie"], "cookie": cookie, **kw})

        def created(a: dict, body: dict) -> str:
            n = self.total("ie", "/api/admin/companies", q=body["company_name"])
            return "created" if n == 1 and "has been created" in a.get("result", "") else f"companies={n}; page: {a.get('error') or a.get('result')}"

        body = self.company("ie", "form logo")
        a = form("create", company=body, logo_b64=base64.b64encode(_P).decode())
        said = a.get("logo", "")
        self.put("form.create_logo", "ie", f"{created(a, body)}; {'logo saved' if re.search(r'saved', said, re.I) and 'not saved' not in said.lower() else 'page: ' + (said or '(nothing)')}")
        body = self.company("ie", "form empty")
        a = form("create", company=body, logo_b64="")
        said = a.get("logo", "")
        told = bool(re.search(r"no logo file|not saved", said, re.I))
        self.put("defect4.form_empty_logo", "ie", f"{created(a, body)}; {'the page says the logo was not saved' if told else 'page: ' + (said or '(nothing)')}")
        title = self.name("double click")
        a = form("job", job=self.job("ie", self.co[("ie", "main")]["company_name"], title=title))
        n = self.total("ie", JOBS, q=title)
        self.put("defect2.form_double_click", "ie", f"{'saved' if a.get('result', '').startswith('Saved') else 'page: ' + str(a.get('error') or a.get('result'))}; jobs={n}")

    # -------------------------------------------------------------- clean-up
    def _open_jobs(self, site: str) -> list[str]:
        ids: set[str] = set()
        for q in ({"employer": PREFIX.strip()}, {"q": PREFIX.strip()}):
            r = self.send(site, "GET", f"{JOBS}?" + urlencode({**q, "status": "live", "limit": 200}))
            if r.status != 200:
                raise RuntimeError(f"the job list could not be read: {sig(r)}")
            ids |= {j["id"] for j in obj(r)["jobs"]}
        return sorted(ids)

    def _companies(self, site: str) -> dict[str, bool]:
        """{company id: disabled} of every H5 test company on one board."""
        out, off = {}, 0
        while off is not None:
            r = self.send(site, "GET", "/api/admin/companies?" + urlencode({"q": PREFIX.strip(), "offset": off}))
            if r.status != 200:
                raise RuntimeError(f"the company list could not be read: {sig(r)}")
            out |= {c["id"]: bool(c["disabled"]) for c in obj(r)["companies"]}
            off = obj(r).get("next_offset")
        return out

    def cleanup(self) -> None:
        """Disable every H5 test company (which closes its jobs), close what is left, then count again. A stop signal
        waits until this is done; each board gets a second try, and one board's failure does not skip the other."""
        old = {n: signal.signal(n, signal.SIG_IGN) for n in (signal.SIGINT, signal.SIGTERM)}
        try:
            for s in BOTH:
                for attempt in (1, 2):
                    try:
                        self.put("cleanup", s, self._clean_board(s))
                        break
                    except Exception as e:  # noqa: BLE001
                        self.notes.append(f"clean-up on {s}, try {attempt}, stopped: {type(e).__name__}: {self.clean(e)}")
        finally:
            for n, h in old.items():
                signal.signal(n, h)

    def _clean_board(self, s: str) -> str:
        found = self._companies(s)
        # a company saved under an unexpected name is not found by the prefix: its id was kept at creation
        stray = {cid for x, cid in self.created if x == s} - set(found)
        stray_left = 0
        for cid in sorted(stray | {k for k, disabled in found.items() if not disabled}):
            stray_left += self.switch(s, cid, "disable").status != 200 and cid in stray
        for jid in self._open_jobs(s):
            self.send(s, "POST", f"{JOBS}/{quote(jid, safe='')}/close", {})
        enabled = sum(not d for d in self._companies(s).values()) + stray_left
        return f"open jobs={len(self._open_jobs(s))}; enabled companies={enabled}"

    # -------------------------------------------------------------- the run
    def health(self, release: str = "") -> dict:
        out = {}
        for s in BOTH:
            r = self.send(s, "GET", "/api/health")
            j = obj(r)
            d1 = j.get("d1") or {}
            if not (r.status == 200 and j.get("ok") is True and j.get("service") == "greenjobs-platform" and d1.get("migrated")):
                raise RuntimeError(f"/api/health on the {s} staging board is not healthy (HTTP {r.status})")
            sha = str((j.get("version") or {}).get("release") or "")
            if release and not (sha and release.startswith(sha)):
                raise RuntimeError(f"the {s} staging board serves {sha or 'an unknown commit'}, not {release}")
            out[s] = sha
        return out

    def run(self) -> None:
        try:
            for step in (self.s_create, self.s_access, self.s_edit, self.s_job_refused, self.s_job, self.s_logo, self.s_lifecycle, self.s_forms):
                try:
                    step()
                except Exception as e:  # noqa: BLE001 - the cases it did not reach stay "NOT RUN", which fails the run
                    self.notes.append(f"{step.__name__[2:]} stopped: {type(e).__name__}: {self.clean(e)}")
            if self.created:
                for s in BOTH:
                    self.put("create.mail", s, f"sent={self.sent[s]}")
        finally:
            self.cleanup()

    def rows(self) -> list[dict]:
        out = []
        for case, site in ROWS:
            _, title, want = CASES[case]
            got = self.got.get((case, site))
            out.append({"case": case, "site": site, "title": title, "expected": want, "got": got if got is not None else "(not run)",
                        "result": "NOT RUN" if got is None else "PASS" if got == want else "FAIL"})
        return out


def write_results(out: Path, rows: list[dict], meta: dict) -> dict:
    counts = {k: sum(r["result"] == k for r in rows) for k in ("PASS", "FAIL", "NOT RUN")}
    out.mkdir(parents=True, exist_ok=True)
    (out / "h5_results.json").write_text(json.dumps({**meta, "counts": counts, "rows": rows}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    def cell(v) -> str:
        return str(v).replace("|", "\\|").replace("<", "&lt;").replace("\n", " ")

    md = ["# H5 edge, boundary and negative cases on staging", "",
          f"Started {meta['started']}, {meta['seconds']} seconds, {meta['requests']} requests, run tag `{meta['tag']}`.",
          f"Staging commit: IE `{meta['release'].get('ie') or 'unknown'}`, UK `{meta['release'].get('uk') or 'unknown'}`.", "",
          f"**{counts['PASS']} of {len(rows)} passed, {counts['FAIL']} failed, {counts['NOT RUN']} not run.**", ""]
    md += [f"- {cell(n)}" for n in meta["notes"]] + ([""] if meta["notes"] else [])
    md += ["| Case | Board | What | Expected | Got | Result |", "|---|---|---|---|---|---|"]
    md += ["| " + " | ".join(cell(r[k]) for k in ("case", "site", "title", "expected", "got", "result")) + " |" for r in rows]
    (out / "h5_results.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return counts


def main(argv=None, transport=None, forms=run_forms, gap: float = GAP_S, wait: float = PUBLIC_WAIT_S) -> int:
    ap = argparse.ArgumentParser(description="GreenJobs H5 cases on staging (default: list them, send nothing)")
    ap.add_argument("--execute", action="store_true", help="run the cases on the staging boards")
    ap.add_argument("--out", default=str(ms.ROOT / ".tmp" / "h5_staging"))
    ap.add_argument("--release", default="", help="stop unless staging serves this commit")
    a = ap.parse_args(argv)
    if not a.execute:
        for case, site in ROWS:
            print(f"{case} [{site}]: {CASES[case][1]} -> {CASES[case][2]}")
        print(f"dry run: {len(ROWS)} cases ({len(CASES)} different), nothing sent. Add --execute to run them on staging.")
        return 0
    if a.release and not re.fullmatch(r"[0-9a-f]{40}", a.release):
        ap.error("--release must be a full 40-character commit sha")

    signal.signal(signal.SIGTERM, ms._on_sigterm)
    sessions = ms.load_session_inputs()
    for role, var in ms.SESSION_VARS.items():
        sessions.setdefault(role, ms.SessionInput(role, var, None, f"no {role} session: {var} is not set"))
    ident = {k: os.environ.get(v, "") for k, v in (("CF-Access-Client-Id", "GREENJOBS_SMOKE_ACCESS_CLIENT_ID"),
                                                   ("CF-Access-Client-Secret", "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET"))}
    started, t0 = datetime.now(timezone.utc), time.monotonic()
    r = Runner(sessions, ident if all(ident.values()) else {}, test_mailbox(), transport, gap, forms, wait=wait)
    release: dict = {}
    try:
        try:
            release = r.health(a.release)
            why = next((e for s in BOTH if (e := sessions["staff"].error or sessions["staff"].claims_error(s))), None)
            if not why:
                probe = r.send("ie", "GET", "/api/admin/list-measures")
                why = None if probe.status == 200 and "measures" in obj(probe) else f"the board does not accept it as staff ({sig(probe)})"
            if why:
                raise RuntimeError(f"no usable staff session: {why}")
        except Exception as e:  # noqa: BLE001 - nothing was written yet: every case is "NOT RUN"
            r.notes.append(f"stopped before the first case: {r.clean(e)}")
        else:
            r.run()
    finally:
        left = ms.wipe_session_files({k: v for k, v in sessions.items() if v.path})
        if left:
            r.notes.append("a session file could not be removed: " + ", ".join(left))
        rows = r.rows()
        counts = write_results(Path(a.out), rows, {
            "started": started.strftime("%Y-%m-%dT%H:%M:%SZ"), "seconds": round(time.monotonic() - t0), "requests": r.count,
            "tag": r.tag, "release": release, "notes": r.notes})
    for x in rows:
        if x["result"] != "PASS":
            print(f"{x['result']}: {x['case']} [{x['site']}] expected {x['expected']!r}, got {x['got']!r}")
    for n in r.notes:
        print("note:", n)
    print(f"{counts['PASS']} of {len(rows)} passed, {counts['FAIL']} failed, {counts['NOT RUN']} not run; {r.count} requests; results in {a.out}")
    return 0 if counts["PASS"] == len(rows) and not left else 1


if __name__ == "__main__":
    sys.exit(main())
