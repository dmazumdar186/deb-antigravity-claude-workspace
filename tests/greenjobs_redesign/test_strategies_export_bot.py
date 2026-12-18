"""pytest: strategies_export_bot.py against a local mock Strategies admin (classic-ASP-style HTML forms) and a mock R2.

description: login (+ emailed code via env or --code-file), Download Reports form walk per site x report x date
  window, header check against REAL_HEADERS (mismatch -> exit 3), manifest + sha256, skip done windows, resume
  after a crash (.part discarded), open-window supersede, HTML-instead-of-CSV re-login, short-body retry, profile
  time guard, --out refusal inside a git checkout / .tmp, unverified config refusal, --discover structure only,
  R2 upload with SigV4 checked by the mock, M1 reconciliation, and no secret or cell value in stdout/stderr/files.
inputs: deliverables/greenjobs_migration_2026-11-06/build/import/REAL_HEADERS_2026-11-19.json (names only);
  synthetic rows generated in memory. Everything runs on 127.0.0.1; nothing contacts Strategies or R2.
Run: python3 -m pytest -q tests/greenjobs_redesign/test_strategies_export_bot.py
"""

from __future__ import annotations

import csv
import hashlib
from collections import Counter
import importlib.util
import io
import json
import re
import sys
import tempfile
import threading
from datetime import date, datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = (
    REPO
    / "execution"
    / "gtm_client_workflows"
    / "greenjobs_redesign"
    / "strategies_export_bot.py"
)
REAL = json.loads(
    (
        REPO
        / "deliverables"
        / "greenjobs_migration_2026-11-06"
        / "build"
        / "import"
        / "REAL_HEADERS_2026-11-19.json"
    ).read_text(encoding="utf-8")
)["sites"]

spec = importlib.util.spec_from_file_location("strategies_export_bot_t", SCRIPT)
bot = importlib.util.module_from_spec(spec)
sys.modules["strategies_export_bot_t"] = bot
spec.loader.exec_module(bot)

USER, PW, CODE = "admin.user@greenjobs.example", "Pw-s3cret-!Zq9", "771204"
R2_AK, R2_SK = "AKIDTESTKEY0001", "r2-secret-key-NEVER-PRINT-55"
TOKEN = "TOKSECRET123"
SENT_EMAIL, SENT_NAME = "zebedee.quux@example.invalid", "Zebedee Quux"
SINCE, UNTIL = "2024-01-01", "2026-11-20"
EVENING = datetime(2026, 11, 20, 20, 0, tzinfo=timezone.utc)
NOON = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)

LABELS = {  # the radio labels live --discover saw on the UK admin (2026-11-26); the config matches by prefix
    "recruiters": "Recruiters",
    "candidates": "Members registration details (all candidates)",
    "profiles": "Members profile data (only candidates who have saved a profile)",
    "jobs": "Jobs (All jobs only)",
    "alerts": "Jobs By Email (no filtering possible)",
    "applications": "Job Applications",
}
SHEET = {
    "recruiters": "Recruiters",
    "candidates": "Members registration",
    "profiles": "Members profile",
    "jobs": "Jobs (All",
    "alerts": "Jobs By Email",
    "applications": "Job Applications",
}
DATE_COL = {
    "recruiters": "CreateDate",
    "candidates": "registerDate",
    "profiles": "dRegisterDate",
    "jobs": "CreateDate",
    "applications": "ApplicationDate",
}
DATES = [
    date(2024, 1, 15),
    date(2024, 6, 30),
    date(2024, 7, 1),
    date(2025, 2, 28),
    date(2025, 12, 31),
    date(2026, 3, 3),
    date(2026, 11, 10),
    date(2026, 11, 20),
]


def header(site: str, rep: str) -> list[str]:
    return next(h for k, h in REAL[site].items() if k.startswith(SHEET[rep]))


def dataset(
    site: str, rep: str, extra_old: bool
) -> list[tuple[date | None, list[str]]]:
    rows = []
    dates = DATES + ([date(2019, 5, 5)] if extra_old else [])
    n = {
        "recruiters": 3,
        "candidates": 2,
        "profiles": 2,
        "jobs": 3,
        "applications": 1,
        "alerts": 1,
    }[rep]
    for d in dates:
        for i in range(n):
            vals = []
            for col in header(site, rep):
                if col == DATE_COL.get(rep):
                    vals.append(d.strftime("%d/%m/%Y 10:00:00"))
                elif "mail" in col.lower():
                    vals.append(SENT_EMAIL)
                elif "name" in col.lower():
                    vals.append(SENT_NAME)
                elif col in ("ClientPK", "CandidatePK", "JobPK"):
                    vals.append(f"{d:%Y%m%d}{i}")  # a stable id is unique per record (reconcile counts distinct ids)
                elif col in ("JobDescription", "sSynopsis"):
                    vals.append(f'Line one, {SENT_NAME}\nline two "quoted"')
                else:
                    vals.append(f"v{i}")
            rows.append((d if rep in DATE_COL else None, vals))
    return rows


class MockState:
    def __init__(self):
        self.lock = threading.Lock()
        self.requests = 0
        self.downloads = 0
        self.sessions: dict[str, str] = {}
        self.pending_code: set[str] = set()
        self.code_required = False
        self.mismatch: tuple[str, str] | None = None
        self.expire_once = False
        self.short_once = False
        self.extra_old = False
        self.show_totals = True
        self.s3: dict[str, tuple[bytes, dict]] = {}
        self.s3_bad_sig = 0
        self._n = 0

    def new_session(self, site: str) -> str:
        with self.lock:
            self._n += 1
            sid = f"S{self._n}"
            self.sessions[sid] = site
            return sid


VALUES = {"recruiters": "R", "candidates": "C", "profiles": "CA", "jobs": "J", "alerts": "JBE", "applications": "JA"}


def login_page() -> str:
    return (
        "<html><body><h1>Admin login</h1><form method='post' action='adminLogin.asp'>"
        "<input type='text' name='strUsername'><input type='password' name='strPassword'>"
        "<input type='hidden' name='redir' value='home.asp'>"
        "<input type='submit' name='btnLogin' value='Log in'></form></body></html>"
    )


def reports_page(state: MockState, site: str) -> str:
    opts = "".join(
        f"<tr><td><input type='radio' name='radDownloadType' value='{VALUES[r]}' id='rad{VALUES[r]}'></td>"
        f"<td><label for='rad{VALUES[r]}'>{LABELS[r]}</label></td></tr>"
        for r in LABELS
    )
    tot = ""
    if state.show_totals:
        tot = (
            "<p>"
            + " ".join(
                f"{LABELS[r].split(' (')[0]}: {len(dataset(site, r, state.extra_old))} records<br>"
                for r in LABELS
            )
            + "</p>"
        )
    return (
        "<html><body><h1>Download Reports</h1>"
        + tot
        + "<form method='post' action='download.asp' name='frmDownloadPage' id='frmDownloadPage'>"
        f"<input type='hidden' name='t' value='{TOKEN}'>"
        f"<table>{opts}</table>"
        "<select name='lstClients'><option value=''>Any<option value='7'>Acme Ltd</select>"
        "<input type='text' name='strName' maxlength='20'>"
        "<input type='text' name='dtStartDate' value=''><input type='text' name='dtEndDate' value=''>"
        "<input type='checkbox' name='IncludeInactive' value='1' checked>"
        "<input type='submit' name='cmdDownloadCand' value='Download'></form>"
        f"<a href='home.asp'>Home</a> <a href='logout.asp'>Log out</a> <a href='cand.asp?id=9'>{SENT_NAME}</a>"
        "</body></html>"
    )


def make_handler(state: MockState):
    rep_by_value = {v: r for r, v in VALUES.items()}

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):  # keep pytest output clean
            pass

        def _send(
            self, code: int, body: bytes, ctype="text/html", headers=None, length=None
        ):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header(
                "Content-Length", str(len(body) if length is None else length)
            )
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            if length is not None:
                self.close_connection = True

        def _body(self) -> bytes:
            n = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(n) if n else b""

        def _sid(self) -> str | None:
            c = SimpleCookie(self.headers.get("Cookie", ""))
            return c["ASPSESSIONID"].value if "ASPSESSIONID" in c else None

        def do_HEAD(self):
            self._s3()

        def do_PUT(self):
            self._s3()

        def do_GET(self):
            if self.path.startswith("/s3/"):
                return self._s3()
            self._admin("GET")

        def do_POST(self):
            self._admin("POST")

        # ---- mock R2 (path-style S3), SigV4 recomputed with the same signer
        def _s3(self):
            body = self._body() if self.command == "PUT" else b""
            auth = self.headers.get("Authorization", "")
            m = re.search(r"SignedHeaders=([^,]+), Signature=(\w+)", auth)
            ok = bool(m) and R2_AK in auth
            if ok:
                names = m.group(1).split(";")
                hdrs = {
                    n: self.headers[n]
                    for n in names
                    if n not in ("host", "x-amz-date", "x-amz-content-sha256")
                }
                dt = datetime.strptime(
                    self.headers["x-amz-date"], "%Y%m%dT%H%M%SZ"
                ).replace(tzinfo=timezone.utc)
                sign = bot._load_sigv4()
                exp = sign(
                    self.command,
                    f"http://{self.headers['Host']}{self.path}",
                    hdrs,
                    body,
                    R2_AK,
                    R2_SK,
                    "auto",
                    "s3",
                    dt,
                )
                ok = exp["Authorization"] == auth
            if not ok:
                state.s3_bad_sig += 1
                return self._send(403, b"bad signature", "text/plain")
            key = self.path[len("/s3/") :]
            if self.command == "PUT":
                state.s3[key] = (
                    body,
                    {"x-amz-meta-sha256": self.headers.get("x-amz-meta-sha256", "")},
                )
                return self._send(200, b"")
            if (
                "?" in key and "list-type=2" in key
            ):  # ListObjectsV2, paginated (page size state.s3_page)
                bucket, q = key.split("?", 1)
                qs = dict(parse_qsl(q))
                pre = f"{bucket}/"
                with state.lock:
                    snap = {k: v[0] for k, v in state.s3.items() if k.startswith(pre)}
                sizes = {unquote(k[len(pre):]): len(v) for k, v in snap.items()}
                md5s = {unquote(k[len(pre):]): hashlib.md5(v).hexdigest() for k, v in snap.items()}
                names = sorted(n for n in sizes if n.startswith(qs.get("prefix", "")))
                start = int(qs.get("continuation-token", "0"))
                page = names[start : start + getattr(state, "s3_page", 1000)]
                more = start + len(page) < len(names)
                xs = "".join(
                    f"<Contents><Key>{n}</Key><Size>{sizes[n]}</Size><ETag>\"{md5s[n]}\"</ETag></Contents>"
                    for n in page
                )
                tok = (
                    f"<NextContinuationToken>{start + len(page)}</NextContinuationToken>"
                    if more and not getattr(state, "s3_drop_token", False)
                    else ""
                )
                xml = (
                    f'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
                    f"<IsTruncated>{'true' if more else 'false'}</IsTruncated>{tok}{xs}</ListBucketResult>"
                )
                return self._send(200, xml.encode(), "application/xml")
            if key not in state.s3:
                return self._send(404, b"", "text/plain")
            data, meta = state.s3[key]
            self._send(200, data, "application/octet-stream", headers=meta, length=None)

        # ---- mock Strategies admin
        def _admin(self, method: str):
            with state.lock:
                state.requests += 1
            u = urlsplit(self.path)
            parts = u.path.strip("/").split("/")
            site, page = parts[0], parts[-1] if len(parts) > 2 else ""
            form = (
                dict(parse_qsl(self._body().decode(), keep_blank_values=True))
                if method == "POST"
                else dict(parse_qsl(u.query))
            )
            sid = self._sid()
            authed = sid in state.sessions and state.sessions[sid] == site
            if page == "adminLogin.asp" and method == "POST":
                if (
                    form.get("strUsername") == USER
                    and form.get("strPassword") == PW
                    and form.get("btnLogin")
                ):
                    sid = state.new_session("pending")
                    if state.code_required:
                        state.pending_code.add(sid)
                        body = (
                            "<html><body><p>We emailed you a code.</p><form method='post' action='code.asp'>"
                            "<input name='code'><input type='submit' value='Verify'></form></body></html>"
                        )
                    else:
                        state.sessions[sid] = site
                        body = home_page()
                    return self._send(
                        200,
                        body.encode(),
                        headers={"Set-Cookie": f"ASPSESSIONID={sid}; Path=/"},
                    )
                return self._send(200, (login_page() + "<p>Invalid login</p>").encode())
            if page == "code.asp" and method == "POST":
                if sid in state.pending_code and form.get("code") == CODE:
                    state.pending_code.discard(sid)
                    state.sessions[sid] = site
                    return self._send(200, home_page().encode())
                return self._send(200, b"<html><body>bad code</body></html>")
            if not authed:
                return self._send(200, login_page().encode())
            if page == "home.asp":
                return self._send(200, home_page().encode())
            if page == "downloadPage.asp":
                return self._send(200, reports_page(state, site).encode())
            if page == "download.asp" and method == "POST":
                if state.expire_once:
                    state.expire_once = False
                    state.sessions.clear()
                    return self._send(200, login_page().encode())
                if (
                    form.get("t") != TOKEN
                    or form.get("cmdDownloadCand") != "Download"
                    or form.get("lstClients") != ""
                    or form.get("IncludeInactive") != "1"
                ):
                    return self._send(400, b"<html>bad form</html>")
                rep = rep_by_value.get(form.get("radDownloadType", ""))
                if not rep:
                    return self._send(400, b"<html>choose a report</html>")
                head = header(site, rep)
                if state.mismatch == (site, rep):
                    head = [h for h in head if h != head[3]]
                buf = io.StringIO()
                w = csv.writer(buf)
                w.writerow(head)
                lo = (
                    datetime.strptime(form["dtStartDate"], "%d/%m/%Y").date()
                    if form.get("dtStartDate")
                    else None
                )
                hi = (
                    datetime.strptime(form["dtEndDate"], "%d/%m/%Y").date()
                    if form.get("dtEndDate")
                    else None
                )
                for d, vals in dataset(site, rep, state.extra_old):
                    # the live server's dtEndDate is exclusive (2026-11-27: 0 rows on any window's last day)
                    if d is not None and lo and hi and not (lo <= d < hi):
                        continue
                    w.writerow(vals[: len(head)])
                data = ("﻿" + buf.getvalue()).encode("utf-8")
                with state.lock:
                    state.downloads += 1
                if state.short_once:
                    state.short_once = False
                    return self._send(
                        200, data[: len(data) // 2], "text/csv", length=len(data)
                    )
                return self._send(
                    200,
                    data,
                    "text/csv",
                    headers={"Content-Disposition": f"attachment; filename={rep}.csv"},
                )
            self._send(404, b"<html>not found</html>")

    return H


def home_page() -> str:
    return (
        "<html><body><h1>Admin</h1><a href='downloadPage.asp'>Download Reports</a> "
        "<a href='logout.asp'>Log out</a></body></html>"
    )


@pytest.fixture
def mock(tmp_path, monkeypatch):
    # R2-only runs take their RunLock in the system temp dir keyed on the R2 prefix; every test uses the same prefix,
    # so a private temp dir per test keeps concurrent pytest processes on one machine from refusing each other's run.
    systmp = tmp_path / "_systmp"
    systmp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(systmp))
    state = MockState()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(state))
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    root = f"http://127.0.0.1:{srv.server_address[1]}"
    cfg = json.loads(
        (SCRIPT.parent / "strategies_export_config.json").read_text(encoding="utf-8")
    )
    cfg["verified"] = True
    cfg["sites"]["ie"]["base_url"] = f"{root}/ie"
    cfg["sites"]["uk"]["base_url"] = f"{root}/uk"
    for rep in cfg["reports"]:
        cfg["reports"][rep].pop("max_window_months", None)  # the mock grid is uniform; the cap has its own test
        cfg["reports"][rep]["total_regex"] = (
            re.escape(LABELS[rep].split(" (")[0]) + r":\s*([\d,]+)\s+records"
        )
    cfgp = tmp_path / "config.json"
    cfgp.write_text(json.dumps(cfg), encoding="utf-8")
    for s in ("IE", "UK"):
        monkeypatch.setenv(f"STRATEGIES_USER_{s}", USER)
        monkeypatch.setenv(f"STRATEGIES_PASS_{s}", PW)
        monkeypatch.delenv(f"STRATEGIES_CODE_{s}", raising=False)
    monkeypatch.setenv("R2_ENDPOINT", f"{root}/s3")
    monkeypatch.setenv("R2_BUCKET", "greenjobs-archive")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", R2_AK)
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", R2_SK)
    state.root, state.cfgp, state.cfg = root, cfgp, cfg
    yield state
    srv.shutdown()


R2_PREFIX = "greenjobs-archive/strategies_export/"


def mirror(state, out: Path) -> None:
    """Test-side view of the mock R2 as files under `out` (DPA 8.2: the bot itself writes live exports to R2 only).
    Unchanged objects are not rewritten, so mtimes prove a re-run touched nothing."""
    from urllib.parse import unquote

    objs = {unquote(k[len(R2_PREFIX):]): body for k, (body, _) in state.s3.items() if k.startswith(R2_PREFIX)}
    if out.exists():
        for f in [f for f in out.rglob("*") if f.is_file()]:
            if f.relative_to(out).as_posix() not in objs:
                f.unlink()
    for rel, body in objs.items():
        f = out / rel
        if not (f.is_file() and f.read_bytes() == body):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(body)


def run(state, out, *extra, clock=EVENING, live=True):
    extra = [str(x) for x in extra]
    r2_mode = live and out is not None and "--discover" not in extra
    argv = [
        "--config",
        str(state.cfgp),
        "--since",
        SINCE,
        "--until",
        UNTIL,
        "--months",
        "6",
        "--pace",
        "0",
    ]
    if r2_mode:
        argv += [] if "--r2" in extra else ["--r2"]
    elif out is not None:
        argv += ["--out", str(out)]
    if live:
        argv.append("--live")
    try:
        return bot.main(argv + extra, clock=lambda: clock, sleeper=lambda s: None)
    finally:
        if r2_mode:
            mirror(state, out)


def main_r2(state, out, argv) -> int:
    """A raw argv run: --out swapped for --r2 when live, then the R2 objects mirrored under `out`."""
    if "--live" in argv and "--out" in argv:
        i = argv.index("--out")
        argv = argv[:i] + ["--r2"] + argv[i + 2:]
    try:
        return bot.main(argv, clock=lambda: EVENING, sleeper=lambda s: None)
    finally:
        mirror(state, out)


def manifest(out: Path) -> dict:
    return json.loads((out / "manifest.json").read_text(encoding="utf-8"))


def assert_clean(text: str):
    for bad in (USER, PW, CODE, R2_SK, TOKEN, SENT_EMAIL, SENT_NAME, "quux", "Zebedee"):
        assert bad not in text, f"leaked {bad[:3]}..."


PER_SITE = 5 * 6 + 1  # 5 dated reports x 6 windows + Jobs By Email (one undated window)


# --------------------------------------------------------------------------- unit


def test_windows_contiguous_and_clamped():
    ws = bot.windows(date(2024, 1, 31), date(2024, 12, 15), 3)
    assert ws[0] == (date(2024, 1, 31), date(2024, 4, 29))
    assert ws[-1][1] == date(2024, 12, 15)
    for (a, b), (c, _) in zip(ws, ws[1:]):
        assert (c - b).days == 1 and a <= b
    assert bot.windows(date(2026, 11, 20), date(2026, 11, 20), 3) == [
        (date(2026, 11, 20), date(2026, 11, 20))
    ]
    with pytest.raises(bot.Refusal):
        bot.windows(date(2026, 1, 1), date(2025, 1, 1), 3)


def test_quiet_hours_guard():
    rc = {"quiet_hours_utc": [9, 17]}
    at = lambda h, m=0: datetime(2026, 11, 20, h, m, tzinfo=timezone.utc)
    assert (
        bot.quiet_ok(rc, at(8, 0), 15)
        and bot.quiet_ok(rc, at(17, 0), 15)
        and bot.quiet_ok(rc, at(23, 59), 15)
    )
    assert (
        not bot.quiet_ok(rc, at(8, 50), 15)
        and not bot.quiet_ok(rc, at(12), 15)
        and not bot.quiet_ok(rc, at(16, 59), 15)
    )
    assert bot.quiet_ok({}, at(12), 15)


def test_sigv4_matches_aws_documented_example():
    sign = bot._load_sigv4()
    h = sign(
        "GET",
        "https://examplebucket.s3.amazonaws.com/test.txt",
        {"range": "bytes=0-9"},
        b"",
        "AKIAIOSFODNN7EXAMPLE",
        "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        "us-east-1",
        "s3",
        datetime(2013, 5, 24, tzinfo=timezone.utc),
    )
    assert h["Authorization"].endswith(
        "Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41"
    )


def test_header_check_names_only_expected_columns(tmp_path):
    exp = ["CandidatePK", "FullName", "email"]
    p = tmp_path / "x.csv"
    p.write_text(
        f"{SENT_NAME},{SENT_EMAIL}\n1,2\n", encoding="utf-8"
    )  # header row missing: first row is data
    with pytest.raises(bot.DataContractError) as e:
        bot.check_csv(p, exp)
    assert_clean(str(e.value))
    assert "CandidatePK" in str(e.value)
    p.write_text('CandidatePK,FullName,email\n1,"a,\nb",c\n\n2,x,y\n', encoding="utf-8")
    assert bot.check_csv(p, exp) == 2


def test_header_check_ignores_blank_named_columns_only(tmp_path):
    # 2026-11-27 live IE candidates export: one unnamed column inside the named ones
    exp = ["CandidatePK", "FullName", "email"]
    p = tmp_path / "x.csv"
    p.write_text("CandidatePK,FullName, ,email\n1,a,,c\n", encoding="utf-8")
    assert bot.check_csv(p, exp) == 1
    p.write_text("CandidatePK,FullName,Surprise,email\n1,a,z,c\n", encoding="utf-8")
    with pytest.raises(bot.DataContractError):
        bot.check_csv(p, exp)


def test_header_check_order_free_but_names_and_counts_strict(tmp_path):
    # 2026-11-27 live "Members profile" (IE and UK): same names as the client's sheet, a few in another order
    exp = ["CandidatePK", "FullName", "email", "ReferralAmount", "ReferralAmount"]
    p = tmp_path / "x.csv"
    p.write_text(
        "email,CandidatePK,ReferralAmount,FullName,ReferralAmount\n1,2,3,4,5\n",
        encoding="utf-8",
    )
    assert bot.check_csv(p, exp) == 1
    for head in (
        "email,CandidatePK,ReferralAmount,FullName",  # a duplicate dropped
        "email,CandidatePK,ReferralAmount,FullName,ReferralAmount,ReferralAmount",  # one extra copy
        "email,CandidatePK,ReferralAmount,FullName,email",
    ):  # one renamed
        p.write_text(
            head + "\n" + ",".join("1" * (head.count(",") + 1)) + "\n", encoding="utf-8"
        )
        with pytest.raises(bot.DataContractError):
            bot.check_csv(p, exp)


@pytest.mark.parametrize("where", ["repo", "repo_tmp", "other_git", "dot_tmp"])
def test_refuses_out_inside_a_checkout_or_tmp(tmp_path, where, mock, capsys):
    if where == "repo":
        out = REPO / "deliverables" / "x_export"
    elif where == "repo_tmp":
        out = REPO / ".tmp" / "export"
    elif where == "other_git":
        (tmp_path / "clone" / ".git").mkdir(parents=True)
        out = tmp_path / "clone" / "data"
    else:
        out = tmp_path / ".tmp" / "export"
    assert run(mock, out, live=False) == 2
    assert "refused" in capsys.readouterr().out
    assert not out.exists() and mock.requests == 0
    assert bot.main(["--config", str(mock.cfgp), "--out", str(out), "--live", "--r2"]) == 2  # live: never --out
    assert not out.exists() and mock.requests == 0


# --------------------------------------------------------------------------- flows against the mock admin


def test_dry_run_default_contacts_nothing(tmp_path, mock, capsys):
    assert run(mock, tmp_path / "gj", live=False) == 0
    o = capsys.readouterr().out
    assert (
        mock.requests == 0 and "dry run" in o and f"plan: {2 * PER_SITE} window(s)" in o
    )
    assert not (tmp_path / "gj").exists()


def test_unverified_config_refuses_live_download(tmp_path, mock, capsys):
    mock.cfg["verified"] = False
    mock.cfgp.write_text(json.dumps(mock.cfg), encoding="utf-8")
    assert run(mock, tmp_path / "gj") == 2
    assert "verified=false" in capsys.readouterr().out and mock.requests == 0


def test_full_run_manifest_reconcile_then_noop(tmp_path, mock, capsys):
    out = tmp_path / "gj"
    assert run(mock, out) == 0
    m = manifest(out)
    assert len(m["entries"]) == 2 * PER_SITE and mock.downloads == 2 * PER_SITE
    for k, e in m["entries"].items():
        f = out / e["file"]
        assert (
            f.is_file()
            and bot.sha256_file(f) == e["sha256"]
            and f.stat().st_size == e["bytes"]
        )
        assert set(e) >= {
            "site",
            "report",
            "window_start",
            "window_end",
            "rows",
            "sha256",
            "bytes",
            "downloaded_at",
        }
    for site in ("ie", "uk"):
        for rep in LABELS:
            got = sum(
                e["rows"]
                for e in m["entries"].values()
                if e["site"] == site and e["report"] == rep
            )
            assert got == len(dataset(site, rep, False)), (site, rep)
    rec = json.loads((out / "reconciliation.json").read_text(encoding="utf-8"))
    assert {r["status"] for r in rec["lines"]} == {"MATCH"}
    assert not list(out.rglob("*.part"))
    before = {p: p.stat().st_mtime_ns for p in out.rglob("*.csv")}
    capsys.readouterr()
    assert (
        run(mock, out) == 0
    )  # re-run: every window skipped, nothing downloaded, files untouched
    o = capsys.readouterr().out
    assert mock.downloads == 2 * PER_SITE and "skipped" in o
    assert before == {p: p.stat().st_mtime_ns for p in out.rglob("*.csv")}


def test_tampered_file_is_downloaded_again(tmp_path, mock):
    out = tmp_path / "gj"
    assert run(mock, out, "--sites", "ie", "--reports", "jobs") == 0
    e = next(iter(manifest(out)["entries"].values()))
    del mock.s3[R2_PREFIX + e["file"]]  # gone from R2: fetched again
    n = mock.downloads
    assert run(mock, out, "--sites", "ie", "--reports", "jobs") == 0
    assert mock.downloads == n + 1 and bot.sha256_file(out / e["file"]) == e["sha256"]


def test_header_mismatch_fails_loud(tmp_path, mock, capsys):
    mock.mismatch = ("uk", "jobs")
    out = tmp_path / "gj"
    assert run(mock, out, "--sites", "uk", "--reports", "jobs") == 3
    o = capsys.readouterr().out
    assert "header mismatch" in o and "JobTitle" in o
    assert_clean(o)
    assert manifest(out)["entries"] == {} if (out / "manifest.json").exists() else True
    assert not list(out.rglob("*.csv")) and not list(out.rglob("*.part"))


def test_resume_after_crash(tmp_path, mock, monkeypatch):
    out = tmp_path / "gj"
    real = bot.check_csv
    calls = {"n": 0}

    def crash(path, expected):
        calls["n"] += 1
        if calls["n"] == 3:
            raise KeyboardInterrupt(
                "power cut"
            )  # after the .part is written, before it is recorded
        return real(path, expected)

    monkeypatch.setattr(bot, "check_csv", crash)
    with pytest.raises(KeyboardInterrupt):
        run(mock, out, "--sites", "ie", "--reports", "recruiters")
    assert len(manifest(out)["entries"]) == 2 and not list(out.rglob("*.part"))  # .part died with the run folder
    monkeypatch.setattr(bot, "check_csv", real)
    n = mock.downloads
    assert run(mock, out, "--sites", "ie", "--reports", "recruiters") == 0
    assert mock.downloads == n + 4  # windows 3..6 only; 1..2 skipped
    assert len(manifest(out)["entries"]) == 6 and not list(out.rglob("*.part"))


def test_open_window_superseded_next_day(tmp_path, mock):
    out = tmp_path / "gj"
    assert run(mock, out, "--sites", "ie") == 0
    n = mock.downloads
    argv = [
        "--config",
        str(mock.cfgp),
        "--since",
        SINCE,
        "--until",
        "2026-11-21",
        "--months",
        "6",
        "--pace",
        "0",
        "--out",
        str(out),
        "--live",
        "--sites",
        "ie",
    ]
    assert main_r2(mock, out, argv) == 0
    assert (
        mock.downloads == n + 5
    )  # only each dated report's last (open) window; Jobs By Email unchanged
    sup = [e for e in manifest(out)["entries"].values() if e.get("superseded_by")]
    assert len(sup) == 5
    rec = json.loads((out / "reconciliation.json").read_text(encoding="utf-8"))
    assert {r["status"] for r in rec["lines"]} == {
        "MATCH"
    }  # superseded windows are not double counted


def test_profiles_time_guard(tmp_path, mock, capsys):
    out = tmp_path / "gj"
    assert run(mock, out, "--reports", "profiles", clock=NOON) == 2
    assert "outside 09:00-17:00 UTC" in capsys.readouterr().out and mock.downloads == 0
    assert (
        run(mock, out, "--sites", "ie", "--reports", "jobs,profiles", clock=NOON) == 4
    )
    o = capsys.readouterr().out
    ents = manifest(out)["entries"].values()
    assert "deferred" in o and {e["report"] for e in ents} == {"jobs"}
    early = datetime(2026, 11, 20, 8, 50, tzinfo=timezone.utc)
    assert (
        run(mock, out, "--sites", "ie", "--reports", "profiles", clock=early) == 2
    )  # 15 min margin
    assert (
        run(mock, out, "--sites", "ie", "--reports", "jobs,profiles") == 0
    )  # evening: completes
    assert {e["report"] for e in manifest(out)["entries"].values()} == {
        "jobs",
        "profiles",
    }


def test_html_instead_of_csv_relogs_once_and_short_body_retries(tmp_path, mock):
    mock.expire_once = True
    mock.short_once = True
    out = tmp_path / "gj"
    assert run(mock, out, "--sites", "ie", "--reports", "applications") == 0
    assert len(manifest(out)["entries"]) == 6


def test_login_code_from_env_and_from_code_file(tmp_path, mock, monkeypatch, capsys):
    mock.code_required = True
    out = tmp_path / "gj"
    assert (
        run(mock, out, "--sites", "ie", "--reports", "alerts") == 2
    )  # no code source: refuses, names the env var
    assert "STRATEGIES_CODE_IE" in capsys.readouterr().out
    monkeypatch.setenv("STRATEGIES_CODE_IE", CODE)
    assert run(mock, out, "--sites", "ie", "--reports", "alerts") == 0
    monkeypatch.delenv("STRATEGIES_CODE_IE")
    cf = tmp_path / "code.txt"
    cf.write_text(CODE + "\n", encoding="utf-8")
    assert (
        run(mock, out, "--sites", "uk", "--reports", "alerts", "--code-file", cf) == 0
    )
    assert not cf.exists()  # read once, then deleted
    assert_clean(capsys.readouterr().out)


def test_discover_saves_structure_only(tmp_path, mock, capsys):
    mock.cfg["verified"] = False
    mock.cfgp.write_text(json.dumps(mock.cfg), encoding="utf-8")
    out = tmp_path / "gj"
    assert run(mock, out, "--discover", "--sites", "ie") == 0
    d = json.loads((out / "discover_ie.json").read_text(encoding="utf-8"))
    form = d["reports_page"]["forms"][0]
    radios = {f["value"]: f["label"] for f in form["fields"] if f["type"] == "radio"}
    assert radios["JBE"] == "Jobs By Email (no filtering possible)" and len(radios) == 6
    by = {f["name"]: f for f in form["fields"]}
    assert by["lstClients"]["options"][0]["label"] == "Any"
    assert by["strName"]["maxlength"] == "20" and "value" not in by["t"]
    raw = (out / "discover_ie.json").read_text(encoding="utf-8")
    assert_clean(raw)
    assert "records" not in raw and mock.downloads == 0
    assert_clean(capsys.readouterr().out)


def test_r2_only_upload_signed_and_idempotent(tmp_path, mock, capsys):
    assert run(mock, None, "--r2", "--sites", "uk") == 0
    keys = set(mock.s3)
    assert mock.s3_bad_sig == 0
    assert "greenjobs-archive/strategies_export/manifest.json" in keys
    csvs = [k for k in keys if k.endswith(".csv")]
    assert len(csvs) == PER_SITE
    man = json.loads(mock.s3["greenjobs-archive/strategies_export/manifest.json"][0])
    e = man["entries"]["uk/jobs/2024-01-01_2024-06-30"]
    import hashlib

    assert (
        hashlib.sha256(
            mock.s3["greenjobs-archive/strategies_export/" + e["file"]][0]
        ).hexdigest()
        == e["sha256"]
    )
    n = mock.downloads
    assert run(mock, None, "--r2", "--sites", "uk") == 0
    assert mock.downloads == n
    assert_clean(capsys.readouterr().out)


def test_reconcile_flags_rows_outside_the_windows(tmp_path, mock, capsys):
    mock.extra_old = True  # a 2019 record the 2024+ windows never fetch; the admin total still counts it
    out = tmp_path / "gj"
    assert run(mock, out, "--sites", "ie", "--reports", "recruiters,alerts") == 4
    rec = {
        r["report"]: r
        for r in json.loads((out / "reconciliation.json").read_text(encoding="utf-8"))[
            "lines"
        ]
    }
    assert (
        rec["recruiters"]["status"] == "MISMATCH" and rec["recruiters"]["delta"] == -3
    )
    assert rec["alerts"]["status"] == "MATCH"
    totals = tmp_path / "totals.json"
    totals.write_text(json.dumps({"ie": {"recruiters": 24}}), encoding="utf-8")
    capsys.readouterr()
    argv = [
        "--config",
        str(mock.cfgp),
        "--since",
        SINCE,
        "--until",
        UNTIL,
        "--months",
        "6",
        "--out",
        str(out),
        "--sites",
        "ie",
        "--reports",
        "recruiters,alerts",
        "--reconcile",
        "--admin-totals",
        str(totals),
    ]
    assert (
        bot.main(argv, clock=lambda: EVENING) == 0
    )  # offline, operator-typed total wins
    assert "M1 ie/recruiters: 24 rows, admin 24, MATCH" in capsys.readouterr().out


def test_no_secret_or_cell_value_anywhere(tmp_path, mock, capsys, monkeypatch):
    mock.code_required = True
    mock.expire_once = True
    monkeypatch.setenv("STRATEGIES_CODE_IE", CODE)
    monkeypatch.setenv("STRATEGIES_CODE_UK", CODE)
    out = tmp_path / "gj"
    assert run(mock, out, "--r2") == 0
    mock.mismatch = ("ie", "profiles")
    mock.s3.pop(R2_PREFIX + "manifest.json")
    run(mock, out, "--sites", "ie", "--reports", "profiles")
    cap = capsys.readouterr()
    assert_clean(cap.out + cap.err)
    for p in out.rglob("*"):
        if p.is_file() and p.suffix in (".json", ".md"):
            assert_clean(p.read_text(encoding="utf-8"))
    for k, (body, _) in mock.s3.items():
        if k.endswith(".json"):
            assert_clean(body.decode())


# --------------------------------------------------------------------------- panel review 24 Nov 2026


def _lines(out: Path) -> dict:
    return {
        r["report"]: r
        for r in json.loads((out / "reconciliation.json").read_text(encoding="utf-8"))[
            "lines"
        ]
    }


def _no_page_totals(mock):
    for rep in mock.cfg["reports"]:
        mock.cfg["reports"][rep].pop("total_regex", None)
    mock.cfgp.write_text(json.dumps(mock.cfg), encoding="utf-8")


def test_shipped_config_takes_admin_totals_from_the_admin_ui_only():
    """Fix 7: no full export exists; the totals come from the admin UI (typed or page) and every report has a stable id."""
    cfg = json.loads(
        (SCRIPT.parent / "strategies_export_config.json").read_text(encoding="utf-8")
    )
    assert cfg["admin_totals"]["source"] == "admin_ui"
    for rep, rc in cfg["reports"].items():  # the one admin counter seen live (27 Nov landing menu) is read by regex
        assert "total_from_tables" not in rc, rep
        assert rc.get("total_regex") is None or (rep == "applications" and "Site Applications" in rc["total_regex"]), rep
    assert {
        r: cfg["reports"][r].get("id_column")
        for r in ("recruiters", "candidates", "profiles", "jobs")
    } == {
        "recruiters": "ClientPK",
        "candidates": "CandidatePK",
        "profiles": "CandidatePK",
        "jobs": "JobPK",
    }
    assert not hasattr(bot, "totals_from_row_counts")
    with pytest.raises(SystemExit):
        bot.parse_args(["--row-counts", "ie=x.csv"])


def test_no_admin_total_is_unmeasured_and_fails_unless_accepted(tmp_path, mock, capsys):
    """Fix 7: UNMEASURED is not PASS (exit 4); --accept-no-total is recorded, not silently passed; typed totals match."""
    _no_page_totals(mock)
    out = tmp_path / "gj"
    assert run(mock, out, "--sites", "ie", "--reports", "recruiters,alerts") == 4
    lines = _lines(out)
    assert (
        lines["recruiters"]["status"] == "UNMEASURED"
        and lines["alerts"]["status"] == "UNMEASURED"
    )
    assert json.loads((out / "reconciliation.json").read_text())["verdict"] == "FAIL"
    assert (
        run(
            mock,
            out,
            "--sites",
            "ie",
            "--reports",
            "recruiters,alerts",
            "--reconcile",
            "--accept-no-total",
            live=False,
        )
        == 0
    )
    rec = json.loads((out / "reconciliation.json").read_text())
    assert (
        rec["accept_no_total"] is True
        and _lines(out)["recruiters"]["status"] == "UNMEASURED_ACCEPTED"
    )
    totals = tmp_path / "t.json"
    totals.write_text(
        json.dumps(
            {
                "ie": {
                    "recruiters": lines["recruiters"]["rows"],
                    "alerts": lines["alerts"]["rows"],
                }
            }
        )
    )
    assert (
        run(
            mock,
            out,
            "--sites",
            "ie",
            "--reports",
            "recruiters,alerts",
            "--reconcile",
            "--admin-totals",
            totals,
            live=False,
        )
        == 0
    )
    assert {r["admin_total_source"] for r in _lines(out).values()} == {"typed"}


def test_cross_checks_from_the_reports_own_counts(tmp_path, mock, monkeypatch):
    """Fix 7: sum of Recruiters.NoJobs measures Jobs, sum of Jobs.NoApplications measures Applications; > 2% fails."""
    _no_page_totals(mock)
    real = dataset

    def counted(site, rep, extra_old):
        rows = real(site, rep, extra_old)
        if rep in ("recruiters", "jobs"):
            col = "NoJobs" if rep == "recruiters" else "NoApplications"
            i = header(site, rep).index(col)
            per = 1 if rep == "recruiters" else 0
            rows = [(d, [*v[:i], str(per), *v[i + 1 :]]) for d, v in rows]
        if (
            rep == "jobs"
        ):  # job d/i belongs to recruiter d/i (same id pattern), so each recruiter has exactly 1 job
            h = header(site, rep)
            fk, pk = h.index("ClientFK"), h.index("JobPK")
            rows = [(d, [*v[:fk], v[pk], *v[fk + 1 :]]) for d, v in rows]
        return rows

    # 24 recruiter rows x NoJobs 1 = 24 = the jobs rows (8 dates x 3); jobs state 0 applications but 8 rows exist
    monkeypatch.setattr(sys.modules[__name__], "dataset", counted)
    out = tmp_path / "gj"
    rc = run(mock, out, "--sites", "ie", "--reports", "recruiters,jobs,applications")
    rec = json.loads((out / "reconciliation.json").read_text())
    cc = {c["check"]: c for c in rec["cross_checks"]}
    assert (
        cc["recruiters.NoJobs_vs_jobs_rows"]["status"] == "FLOOR_PASS"
        and cc["recruiters.NoJobs_vs_jobs_rows"]["expected"] == 24
    )
    assert (
        _lines(out)["jobs"]["admin_total_source"].startswith("cross_check:")
        and _lines(out)["jobs"]["status"] == "FLOOR_PASS"
    )
    assert (
        cc["jobs.NoApplications_vs_applications_rows"]["status"] == "MISMATCH"
    )  # 0 stated vs 8 rows
    assert rc == 4 and rec["verdict"] == "FAIL"


def test_nojobs_is_a_floor_per_recruiter():
    """Live 2026-11-27: NoJobs undercounts (expired/deleted jobs); only a recruiter with fewer jobs than it fails."""
    recs = {
        "1": {"ClientPK": "1", "NoJobs": "1"},
        "2": {"ClientPK": "2", "NoJobs": "0"},
    }
    jobs = {str(i): {"ClientFK": "1"} for i in range(5)} | {"x": {"ClientFK": "9"}}
    assert bot._floor_grade(recs, jobs, "NoJobs", "ClientPK", "ClientFK") == (
        "FLOOR_PASS",
        0,
    )
    recs["2"]["NoJobs"] = "2"
    assert bot._floor_grade(recs, jobs, "NoJobs", "ClientPK", "ClientFK") == (
        "MISMATCH",
        1,
    )
    recs["2"]["NoJobs"] = "n/a"
    assert (
        bot._floor_grade(recs, jobs, "NoJobs", "ClientPK", "ClientFK")[0]
        == "UNMEASURED"
    )
    assert (
        bot._floor_grade(recs, {}, "NoJobs", "ClientPK", "ClientFK")[0] == "UNMEASURED"
    )


def test_refresh_repulls_and_undated_alerts_refetched_each_pull(tmp_path, mock):
    """Fix 5: a re-pull really re-pulls: --refresh ignores the manifest for those reports, Jobs By Email is fetched
    again on every new pull id, and the same pull re-run stays a no-op."""
    out = tmp_path / "gj"
    assert run(mock, out, "--sites", "ie", "--reports", "recruiters,alerts") == 0
    n = mock.downloads
    assert run(mock, out, "--sites", "ie", "--reports", "recruiters,alerts") == 0
    assert mock.downloads == n  # same pull (same UTC day): nothing again
    assert (
        run(
            mock,
            out,
            "--sites",
            "ie",
            "--reports",
            "recruiters,alerts",
            "--pull-id",
            "pull-2026-12-02",
        )
        == 0
    )
    assert (
        mock.downloads == n + 1
    )  # a new pull: the undated alerts report again; dated windows stay done
    assert (
        run(
            mock,
            out,
            "--sites",
            "ie",
            "--reports",
            "recruiters,alerts",
            "--refresh",
            "recruiters",
            "--pull-id",
            "pull-2026-12-03",
        )
        == 0
    )
    assert (
        mock.downloads == n + 1 + 6 + 1
    )  # every recruiters window again + alerts again
    m = manifest(out)
    active = [e for e in m["entries"].values() if not e.get("superseded_by")]
    assert {e["pull_id"] for e in active} == {"pull-2026-12-03"} and len(active) == 7
    assert {r["status"] for r in _lines(out).values()} == {
        "MATCH"
    }  # superseded pulls are not double counted


def test_overlapping_windows_do_not_duplicate_rows(tmp_path, mock):
    """Fix 6: a 12-month pass over the 6-month grid: rows counted by distinct stable id, not summed."""
    out = tmp_path / "gj"
    assert run(mock, out, "--sites", "ie", "--reports", "recruiters") == 0
    want = _lines(out)["recruiters"]["rows"]
    argv = [
        "--config",
        str(mock.cfgp),
        "--since",
        "2024-04-01",
        "--until",
        UNTIL,
        "--months",
        "12",
        "--pace",
        "0",
        "--out",
        str(out),
        "--live",
        "--sites",
        "ie",
        "--reports",
        "recruiters",
        "--refresh",
        "recruiters",
        "--pull-id",
        "p12",
    ]
    assert main_r2(mock, out, argv) == 0
    line = _lines(out)["recruiters"]
    assert (
        line["rows_downloaded"] > want
        and line["rows"] == want
        and line["status"] == "MATCH"
    )


def test_delta_mode_repulls_registrations_profiles_recruiters_and_applications(
    tmp_path, mock
):
    """Fix 10: --delta-since pulls one window per report (accounts and profiles as well as applications), keyed by
    the pull; a second delta run with the same pull id is a no-op; the baseline window it overlaps is not doubled.
    """
    out = tmp_path / "gj"
    reps = "recruiters,candidates,profiles,applications,alerts"
    assert run(mock, out, "--sites", "ie", "--reports", reps) == 0
    n = mock.downloads
    argv = [
        "--config",
        str(mock.cfgp),
        "--until",
        UNTIL,
        "--pace",
        "0",
        "--out",
        str(out),
        "--live",
        "--sites",
        "ie",
        "--reports",
        reps,
        "--delta-since",
        "2026-11-01",
        "--pull-id",
        "delta-thu",
    ]
    assert main_r2(mock, out, argv) == 0
    assert mock.downloads == n + 5
    keys = [k for k in manifest(out)["entries"] if k.endswith("@delta-thu")]
    assert sorted(k.split("/")[1] for k in keys) == sorted(reps.split(","))
    assert all(manifest(out)["entries"][k]["delta"] for k in keys)
    assert (
        main_r2(mock, out, argv) == 0
        and mock.downloads == n + 5
    )
    assert {r["status"] for r in _lines(out).values()} == {"MATCH"}


def test_relogin_needing_a_new_code_checkpoints_alerts_and_resumes(
    tmp_path, mock, capsys
):
    """Fix 8: a session that expires mid-run asks for a NEW emailed code; with none in time the run does not die
    silently: exit 6, ALERT on stderr, checkpoint.json + alert file; the same command then resumes the same pull.
    """
    mock.code_required = True
    out = tmp_path / "gj"
    cf = tmp_path / "code.txt"
    cf.write_text(CODE, encoding="utf-8")
    assert (
        run(
            mock,
            out,
            "--sites",
            "ie",
            "--reports",
            "jobs",
            "--code-file",
            cf,
            "--code-wait",
            "0",
        )
        == 0
    )
    mock.expire_once = True
    cf.write_text(CODE, encoding="utf-8")
    code = run(
        mock,
        out,
        "--sites",
        "ie",
        "--reports",
        "jobs,alerts",
        "--refresh",
        "jobs",
        "--pull-id",
        "wed-night",
        "--code-file",
        cf,
        "--code-wait",
        "0",
    )
    cap = capsys.readouterr()
    assert code == 6 and "ALERT" in cap.err and "re-run the same command" in cap.err
    assert_clean(cap.out + cap.err)
    cp = json.loads((out / "checkpoint.json").read_text())
    assert (
        cp["status"] == "needs_login_code"
        and cp["pull_id"] == "wed-night"
        and cp["pending"]
    )
    cf.write_text(CODE, encoding="utf-8")
    # resume WITHOUT --pull-id: the checkpoint's pull is continued, not a new one
    assert (
        run(
            mock,
            out,
            "--sites",
            "ie",
            "--reports",
            "jobs,alerts",
            "--refresh",
            "jobs",
            "--code-file",
            cf,
            "--code-wait",
            "0",
        )
        == 0
    )
    assert json.loads((out / "checkpoint.json").read_text())["status"] == "complete"
    ents = manifest(out)["entries"]
    assert (
        sum(1 for k in ents if k.endswith("@wed-night")) == 7
    )  # 6 jobs windows + alerts, one pull


def test_radio_labels_parsed_and_value_drift_fails_loud(tmp_path, mock, capsys):
    page = bot.parse_page(reports_page(mock, "ie"))
    form = bot.find_form(page, "radDownloadType")
    assert bot.option_value(form, "radDownloadType", "Members profile") == "CA"
    mock.cfg["reports"]["alerts"]["option_value"] = "X"  # page no longer matches what --discover saw
    mock.cfgp.write_text(json.dumps(mock.cfg), encoding="utf-8")
    assert run(mock, tmp_path / "gj", "--sites", "ie", "--reports", "alerts") == 3
    assert "config says 'X'" in capsys.readouterr().out and mock.downloads == 0


def test_evidence_is_counts_only_and_refuses_non_labels(tmp_path, mock):
    """--evidence writes the counts-only reconciliation the acceptance checklist scores for P16: whitelisted keys,
    no cell value, email or file path; a non-label string is refused loud and nothing is written.
    """
    out = tmp_path / "gj"
    ev = tmp_path / "evidence" / "export_reconciliation.json"
    assert run(mock, out, "--evidence", str(ev)) == 0
    d = json.loads(ev.read_text(encoding="utf-8"))
    assert d["verdict"] == "PASS" and len(d["lines"]) == 12 and d["source"] == "live"
    assert {line["site"] for line in d["lines"]} == {"ie", "uk"}
    assert all(set(line) == set(bot.EVIDENCE_LINE_KEYS) for line in d["lines"])
    assert {line["status"] for line in d["lines"]} == {"MATCH"}
    blob = ev.read_text(encoding="utf-8")
    assert "@" not in blob and ".csv" not in blob
    rec = json.loads((out / "reconciliation.json").read_text(encoding="utf-8"))
    bad = dict(rec, lines=[dict(rec["lines"][0], status="someone@example.com")])
    try:
        bot.write_evidence(bad, tmp_path / "bad.json", "live")
        raise AssertionError("a non-label value was written to evidence")
    except bot.DataContractError:
        pass
    assert not (tmp_path / "bad.json").exists()


def test_shorter_window_same_start_never_supersedes():
    """Audit 2026-11-27: a shorter re-pull with the same start must not supersede the longer window."""
    long_ = {"window_start": "2026-10-01", "window_end": "2026-10-31"}
    short = {"window_start": "2026-10-01", "window_end": "2026-10-15"}
    assert bot.covers(long_, short) and not bot.covers(short, long_)


def test_run_lock_one_pull_at_a_time(tmp_path):
    """2026-11-28: two runs at once overwrote each other's manifest/checkpoint; the second now refuses."""
    path = tmp_path / ".pull.lock"
    first = bot.RunLock(path)
    first.acquire()
    with pytest.raises(bot.Refusal, match="one pull at a time"):
        bot.RunLock(path).acquire()
    first.release()
    assert not path.exists()
    path.write_text("999999999 2026-01-01T00:00:00+00:00\n", encoding="utf-8")  # a dead process's lock
    taker = bot.RunLock(path)
    taker.acquire()  # stale: taken over
    assert taker.held and path.read_text(encoding="utf-8").split()[0] != "999999999"
    taker.release()


# --------------------------------------------------------------------------- --via-origin / --pin-capture (cut-over day)

import requests  # noqa: E402
from requests.structures import CaseInsensitiveDict  # noqa: E402

BOARD, ORIGIN = "www.greenjobs.ie", "www-greenjobs-ie.cname.strategiesuk.net"
PIN = "ab" * 32


class _Raw:
    def read(self, *a, **k):
        return b""

    def close(self):
        pass

    def release_conn(self):
        pass


def _fake_transport(monkeypatch, script):
    """Replaces the real socket layer under OriginAdapter: records what would go on the wire, answers from `script`
    (list of (status, headers) or an Exception to raise)."""
    wire = []

    def send(self, req, **kw):
        hp, pk = self.build_connection_pool_key_attributes(req, kw.get("verify", True))
        wire.append({"url": req.url, "host": req.headers.get("Host"), "pool": hp, "tls": pk, "body": req.body})
        step = script.pop(0) if script else (200, {})
        if isinstance(step, Exception):
            raise step
        r = requests.Response()
        r.status_code, r.headers = step[0], CaseInsensitiveDict(step[1])
        r._content, r._content_consumed, r.raw = b"<html>ok</html>", True, _Raw()
        r.url, r.request, r.connection = req.url, req, self
        return r

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    return wire


def _origin_session(pin=PIN):
    s = requests.Session()
    ad = bot.OriginAdapter("ie", BOARD, ORIGIN, pin)
    s.mount(f"https://{BOARD}", ad)
    s.mount(f"http://{BOARD}", ad)
    return s


def test_via_origin_host_header_sni_target_and_pin_in_pool_key(monkeypatch):
    wire = _fake_transport(monkeypatch, [(200, {})])
    r = _origin_session().get(f"https://{BOARD}/jobboard/admin/adminLogin.asp?x=1")
    w = wire[0]
    assert w["url"] == f"https://{ORIGIN}/jobboard/admin/adminLogin.asp?x=1"  # TCP/CONNECT/SNI host = origin
    assert w["host"] == BOARD  # the app picks the board by Host header
    assert w["pool"]["host"] == ORIGIN and w["pool"]["scheme"] == "https"
    assert w["tls"]["assert_fingerprint"] == PIN and w["tls"]["cert_reqs"] == "CERT_NONE"
    assert "ssl_context" not in w["tls"]  # the pin is the check, not a CA bundle that might trust anything
    assert r.url == f"https://{BOARD}/jobboard/admin/adminLogin.asp?x=1"  # callers keep board URLs


def test_via_origin_refuses_other_hosts_and_bad_pins():
    with pytest.raises(bot.Refusal):
        bot.OriginAdapter("ie", BOARD, ORIGIN, "not-a-fingerprint")
    ad = bot.OriginAdapter("ie", BOARD, ORIGIN, PIN)
    with pytest.raises(bot.Refusal):
        ad.to_origin(f"https://{BOARD}.evil.example/x")  # prefix-mount look-alike never reaches the origin


def test_via_origin_redirects_stay_on_the_origin_route(monkeypatch):
    wire = _fake_transport(
        monkeypatch,
        [
            (302, {"Location": f"https://{ORIGIN}/jobboard/admin/default.asp"}),  # absolute, naming the origin
            (302, {"Location": f"http://{BOARD}/jobboard/admin/downloadPage.asp"}),  # absolute board, even http
            (302, {"Location": "/jobboard/admin/next.asp"}),  # relative
            (200, {}),
        ],
    )
    r = _origin_session().get(f"https://{BOARD}/jobboard/admin/")
    assert [w["url"] for w in wire] == [
        f"https://{ORIGIN}/jobboard/admin/",
        f"https://{ORIGIN}/jobboard/admin/default.asp",
        f"https://{ORIGIN}/jobboard/admin/downloadPage.asp",
        f"https://{ORIGIN}/jobboard/admin/next.asp",
    ]
    assert all(w["host"] == BOARD and w["tls"]["assert_fingerprint"] == PIN for w in wire)
    assert r.url == f"http://{BOARD}/jobboard/admin/next.asp"  # the caller's view; the wire stayed https+pinned
    assert [h.url.split("/")[2] for h in r.history] == [BOARD] * 3


def _origin_cfg(mock, pin=PIN):
    cfg = json.loads(json.dumps(mock.cfg))
    port = mock.root.rsplit(":", 1)[1]
    for site in ("ie", "uk"):
        cfg["sites"][site]["base_url"] = f"http://board-{site}.invalid:{port}/{site}"  # never resolvable
        cfg["sites"][site]["origin_host"] = "127.0.0.1"
    cfg["origin_pins"] = {s: {"origin_leaf_sha256": pin} for s in ("ie", "uk")}
    mock.cfgp.write_text(json.dumps(cfg), encoding="utf-8")
    return port


def test_via_origin_discover_end_to_end_on_the_mock(tmp_path, mock, monkeypatch, capsys):
    port = _origin_cfg(mock)
    hosts = []
    real = BaseHTTPRequestHandler.parse_request

    def rec(self):
        ok = real(self)
        hosts.append(self.headers.get("Host"))
        return ok

    monkeypatch.setattr(BaseHTTPRequestHandler, "parse_request", rec)
    out = tmp_path / "gj"
    assert run(mock, out, "--discover", "--via-origin", "--sites", "ie") == 0
    assert hosts and set(hosts) == {f"board-ie.invalid:{port}"}  # reached 127.0.0.1 only via the origin route
    d = json.loads((out / "discover_ie.json").read_text(encoding="utf-8"))
    assert d["reports_page"]["forms"][0]["fields"]
    o = capsys.readouterr()
    assert "logged in via origin 127.0.0.1" in o.out
    assert_clean(o.out + o.err)


def test_via_origin_pin_mismatch_refuses_exit_3_without_retry_or_secret(tmp_path, mock, monkeypatch, capsys):
    _origin_cfg(mock)
    err = requests.exceptions.SSLError('Fingerprints did not match. Expected "abab", got "cdcd"')
    wire = _fake_transport(monkeypatch, [err, err, err])
    out = tmp_path / "gj"
    assert run(mock, out, "--discover", "--via-origin", "--sites", "ie") == 3
    assert len(wire) == 1 and wire[0]["body"] is None  # refused at the handshake, never retried, nothing posted
    o = capsys.readouterr()
    assert "origin pin" in o.out and "ALERT" in o.err
    assert_clean(o.out + o.err)


def test_via_origin_without_pins_refuses(tmp_path, mock, capsys):
    cfg = json.loads(json.dumps(mock.cfg))
    cfg.pop("origin_pins", None)
    mock.cfgp.write_text(json.dumps(cfg), encoding="utf-8")
    assert run(mock, tmp_path / "gj", "--discover", "--via-origin", "--sites", "ie") == 2
    assert "--pin-capture" in capsys.readouterr().out


def test_pin_capture_records_both_leaves_and_never_replaces_a_pin_after_the_flip(tmp_path, monkeypatch, capsys):
    cfgp = tmp_path / "c.json"
    cfgp.write_text((SCRIPT.parent / "strategies_export_config.json").read_text(encoding="utf-8"), encoding="utf-8")
    for s in ("IE", "UK"):
        monkeypatch.delenv(f"STRATEGIES_USER_{s}", raising=False)
        monkeypatch.delenv(f"STRATEGIES_PASS_{s}", raising=False)
    seen = []
    leaves = {"www.greenjobs.ie": "11" * 32, "www.greenjobs.co.uk": "11" * 32}

    def fetch(url, verify):
        host = url.split("/")[2]
        seen.append((host, verify))
        fp = leaves.get(host, "11" * 32)
        return fp, {"subjectAltName": (("DNS", "www.greenjobs.ie"),), "notAfter": "Feb  1 18:54:32 2027 GMT"}

    monkeypatch.setattr(bot, "fetch_leaf", fetch)
    monkeypatch.setattr(bot.pin_capture, "__defaults__", (fetch,))
    argv = ["--config", str(cfgp), "--pin-capture", "--sites", "ie"]
    assert bot.main(argv) == 0  # no creds, no --out/--r2 needed
    p = json.loads(cfgp.read_text(encoding="utf-8"))["origin_pins"]["ie"]
    assert p["origin_leaf_sha256"] == p["board_leaf_sha256"] == "11" * 32 and p["same_cert"] is True
    assert ("www.greenjobs.ie", True) in seen and ("www-greenjobs-ie.cname.strategiesuk.net", False) in seen
    leaves["www.greenjobs.ie"] = "22" * 32  # after the DNS flip the board host shows the new site's cert ...
    leaves["www-greenjobs-ie.cname.strategiesuk.net"] = "33" * 32  # ... and the origin a different one
    assert bot.main(argv) == 2
    assert json.loads(cfgp.read_text(encoding="utf-8"))["origin_pins"]["ie"]["origin_leaf_sha256"] == "11" * 32


# --------------------------------------------------------------------------- P16 diagnosis 2026-12-03


def test_rows_without_an_id_keep_in_file_duplicates_but_collapse_across_windows(tmp_path):
    """UK applications: two identical rows in one file are two applications (Jobs.NoApplications counts 2); the
    same rows seen again in an overlapping window are not new. Whole-row dedupe used to report 1 (P16 diagnosis)."""
    from types import SimpleNamespace

    hdr = "JobPk,ApplicationDate,JobTitle\n"
    (tmp_path / "a.csv").write_text(hdr + "1,01/01/2026 10:00:00,t\n1,01/01/2026 10:00:00,t\n2,02/01/2026 10:00:00,t\n")
    (tmp_path / "b.csv").write_text(hdr + "1,01/01/2026 10:00:00,t\n1,01/01/2026 10:00:00,t\n3,03/01/2026 10:00:00,t\n")
    ctx = SimpleNamespace(store=SimpleNamespace(out_dir=tmp_path, r2=None), staging=None)
    ents = [{"file": "a.csv", "downloaded_at": "1"}, {"file": "b.csv", "downloaded_at": "2"}]
    assert bot.distinct_rows(ctx, ents[:1], None)[0] == 3
    assert bot.distinct_rows(ctx, ents, None)[0] == 4  # 1 x2, 2, 3: the overlap never doubles the pair


def test_max_window_months_caps_one_site_only():
    """One live invocation covers all 12 site x report lines (P16) while UK jobs stay in quarters."""
    cfg = json.loads((SCRIPT.parent / "strategies_export_config.json").read_text(encoding="utf-8"))
    assert cfg["reports"]["jobs"]["max_window_months"] == {"uk": 3}
    items = bot.plan(cfg, ["ie", "uk"], ["jobs", "candidates"], date(2024, 1, 1), date(2025, 12, 31), 12)
    n = Counter((s, r) for s, r, _ in items)
    assert n == {("ie", "jobs"): 2, ("uk", "jobs"): 8, ("ie", "candidates"): 2, ("uk", "candidates"): 2}
    assert len(bot.plan(cfg, ["uk"], ["jobs"], date(2025, 1, 1), date(2025, 12, 31), 1)) == 12  # a cap, never a floor


def test_admin_counter_on_the_landing_menu_is_read(tmp_path, mock, monkeypatch):
    """27 Nov: the admin's 'Site Applications (24,321)' sits on the landing menu, not the Download Reports page;
    the live pull now reads it (shipped regex) and grades the line against it."""
    _no_page_totals(mock)
    shipped = json.loads((SCRIPT.parent / "strategies_export_config.json").read_text(encoding="utf-8"))
    mock.cfg["reports"]["applications"]["total_regex"] = shipped["reports"]["applications"]["total_regex"]
    mock.cfgp.write_text(json.dumps(mock.cfg), encoding="utf-8")
    want = len(dataset("ie", "applications", False))
    real_home = home_page
    monkeypatch.setattr(
        sys.modules[__name__], "home_page",
        lambda: real_home().replace("</body>", f"<a href='siteApplications.asp'>Site Applications ({want:,})</a></body>"),
    )
    out = tmp_path / "gj"
    assert run(mock, out, "--sites", "ie", "--reports", "applications") == 0
    line = _lines(out)["applications"]
    assert line["admin_total"] == want and line["admin_total_source"] == "admin_page" and line["status"] == "MATCH"
    assert manifest(out)["admin_totals"]["ie"]["applications"] == want


def test_list_truncated_without_token_raises(mock, monkeypatch):
    """IsTruncated true with no NextContinuationToken is a transport error, never a partial list."""
    with mock.lock:
        for n in ("a", "b"):
            mock.s3[f"greenjobs-archive/strategies_export/ie/{n}.pdf"] = (b"x", {})
    monkeypatch.setattr(mock, "s3_page", 1, raising=False)
    monkeypatch.setattr(mock, "s3_drop_token", True, raising=False)
    r2 = bot.R2.from_env("strategies_export", bot.Out())
    with pytest.raises(bot.TransportError, match="truncated without continuation token"):
        r2.list_objects("ie/")
