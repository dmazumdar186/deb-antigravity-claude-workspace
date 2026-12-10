"""Offline tests for matrix_staging (no network, no sleeps): row accounting and the no-fake-pass guards."""

import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parents[2]
        / "execution"
        / "gtm_client_workflows"
        / "greenjobs_redesign"
    ),
)
import matrix_run as mr  # noqa: E402
import matrix_signin as ms  # noqa: E402
import matrix_staging as mst  # noqa: E402

PROD = ("greenjobs.ie", "greenjobs.co.uk")


class FakeWorker:
    """A small stand-in for the staging Worker: enough behaviour for every handler to run end to end."""

    def __init__(self):
        self.jobs, self.calls, self.tokens, self.used, self.applied, self.n = (
            {},
            [],
            set(),
            set(),
            set(),
            0,
        )
        self.cv_version, self.profile, self.burst = 0, {}, 0

    def r(self, status, obj=None, headers=None, text=None):
        return ms.Resp(
            status,
            headers or {},
            text if text is not None else json.dumps(obj if obj is not None else {}),
        )

    def __call__(self, method, url, headers, body):
        u = urlsplit(url)
        host, path = u.hostname or "", u.path
        self.calls.append((method, host, path))
        assert not any(
            host == p or host.endswith("." + p) for p in PROD
        ), f"production host touched: {host}"
        site = "uk" if "uk" in host else "ie"
        ctype = headers.get("Content-Type", "")
        j = json.loads(body) if body and ctype.startswith("application/json") else {}
        svc = "CF-Access-Client-Id" in headers
        if path == "/api/admin/jobs" and method == "GET":
            return self.r(200, {"jobs": [], "total": 0, "next_offset": None})
        if path == "/api/admin/jobs" and method == "POST":
            if "reference" in j:
                return self.r(400, {"error": "unknown_field", "field": "reference"})
            bad = [k for k in ("title", "description") if not j.get(k)]
            if len(j.get("title") or "") > 160:
                bad.append("title")
            if len(j.get("description") or "") > 20000:
                bad.append("description")
            if bad:
                return self.r(400, {"error": "invalid_input", "fields": bad})
            self.n += 1
            ids = [f"{s}:gj:0000000{self.n}" for s in (j.get("sites") or [site])]
            for i in ids:
                self.jobs[i] = {
                    "title": j["title"],
                    "description": j["description"],
                    "status": "live",
                    "version": 1,
                }
            return self.r(201, {"id": ids[0], "ids": ids, "version": 1})
        m = re.fullmatch(r"/api/admin/jobs/([^/]+)/close", path)
        if m:
            self.jobs.get(unquote(m.group(1)), {})["status"] = "closed"
            return self.r(200, {"status": "closed"})
        if path == "/api/admin/import":
            return self.r(403, {"error": "import_disabled"})
        if path == "/api/admin/accounts/smoke-link":
            assert svc
            self.n += 1
            self.tokens.add(f"tok{self.n}")
            return self.r(201, {"token": f"tok{self.n}"})
        if path.endswith("/account/verify") or path.endswith(
            "/account/register/verify"
        ):
            t = j.get("t", "")
            if t in self.tokens and t not in self.used:
                self.used.add(t)
                return self.r(
                    200, {"ok": True}, {"set-cookie": "__Host-gj_acct=fake; Path=/"}
                )
            return self.r(
                400,
                {
                    "error": "link_invalid",
                    "reason": "used" if t in self.used else "invalid",
                },
            )
        if path.endswith("/account/sign-in"):
            return self.r(200, {"ok": True, "message": "check_email"})
        if path.endswith("/account/") and method == "GET":
            return self.r(
                200,
                {
                    "signed_in": True,
                    "csrf": "c",
                    "account": {"email": "x"},
                    "profile": self.profile,
                },
            )
        if path.endswith("/account/profile"):
            bad = [
                k
                for k, n in (("headline", 200), ("location", 120))
                if len(j.get(k) or "") > n
            ]
            if "<" in (j.get("first_name") or ""):
                bad.append("first_name")
            if bad:
                return self.r(400, {"error": "invalid_input", "fields": bad})
            self.profile = {k: v for k, v in j.items() if k != "csrf"}
            return self.r(200, {"ok": True})
        if path.endswith("/account/cv"):
            self.cv_version += 1
            return self.r(200, {"version": self.cv_version})
        if path.endswith("/account/apply"):
            return self.r(201, {"status": "received", "delivery": "dry_run"})
        if path.endswith("/account/register") or path.endswith(
            "/account/register-company"
        ):
            bad = []
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", j.get("email", "")):
                bad.append("email")
            if "company_name" in j and len(j["company_name"]) > 200:
                bad += ["company_name"]
            if "phone" in j and not re.fullmatch(r"[+()0-9 .\-/]{5,40}", j["phone"]):
                bad += ["phone"]
            if "website" in j and " " in j["website"]:
                bad += ["website"]
            return (
                self.r(400, {"error": "invalid_input", "fields": bad})
                if bad
                else self.r(200, {"ok": True, "message": "sent"})
            )
        if path == "/api/employer/jobs" and method == "GET":
            return self.r(200, {"jobs": [{"id": i, **v} for i, v in self.jobs.items()]})
        if path == "/api/employer/jobs" and method == "POST":
            if "Cookie" not in headers:
                return self.r(401, {"error": "unauthorized"})
            if j.get("sites") and j["sites"] != [site]:
                return self.r(400, {"error": "invalid_input", "fields": ["sites"]})
            self.n += 1
            jid = f"{site}:gj:0000000{self.n}"
            self.jobs[jid] = {
                "title": j["title"],
                "description": j["description"],
                "status": "live",
                "version": 1,
            }
            return self.r(201, {"id": jid, "version": 1})
        m = re.fullmatch(r"/api/employer/jobs/([^/]+)(/close)?", path)
        if m:
            job = self.jobs[unquote(m.group(1))]
            if m.group(2):
                job["status"] = "closed"
            else:
                job.update({k: v for k, v in j.items() if k != "version"})
            job["version"] += 1
            return self.r(
                200,
                {
                    "id": unquote(m.group(1)),
                    "status": job["status"],
                    "version": job["version"],
                },
            )
        if path == "/api/jobs":
            return self.r(
                200,
                {
                    "jobs": [
                        {"title": v["title"]}
                        for i, v in self.jobs.items()
                        if i.startswith(site)
                    ]
                },
            )
        m = re.fullmatch(r"/api/jobs/(.+)", path)
        if m:
            job = self.jobs.get(unquote(m.group(1)))
            if not job:
                return self.r(404, {"error": "not_found"})
            return (
                self.r(410, {"error": "gone"})
                if job["status"] == "closed"
                else self.r(200, job)
            )
        m = re.fullmatch(r"/(ie|uk)/jobs/gj-([^/]+)/", path)
        if m:
            job = self.jobs.get(f"{m.group(1)}:gj:{m.group(2)}")
            if not job or job["status"] == "closed":
                return self.r(404, text="gone")
            esc = job["description"].replace("<", "&lt;")
            html = "".join(f"<p>{p}</p>" for p in esc.split("\n\n"))
            return self.r(200, text=f"<h1>{job['title']}</h1>{html}")
        if path == "/api/apply":
            raw = body or b""
            if b'name="website"\r\n\r\nhttps' in raw:
                self.burst += 1
                if self.burst > 3:
                    return self.r(
                        429, {"error": "rate_limited"}, {"retry-after": "600"}
                    )
                return self.r(400, {"error": "rejected"})
            start = raw.find(b"\r\n\r\n", raw.find(b"filename=")) + 4
            if raw.rfind(b"\r\n--") - start > mst.MAX_CV:
                return self.r(413, {"error": "cv_too_large"})
            if b"GIF89a" in raw:
                return self.r(415, {"error": "cv_type"})
            if b"<script>" in raw or b"Bcc:" in raw:
                return self.r(400, {"error": "invalid_input", "fields": ["name"]})
            em = re.search(rb'name="email"\r\n\r\n([^\r]+)', raw).group(1)
            if em in self.applied:
                return self.r(200, {"status": "already_received"})
            self.applied.add(em)
            return self.r(
                201, {"ok": True, "status": "received", "delivery": "dry_run"}
            )
        if path.startswith("/api/alerts"):
            return self.r(400, text="Link not valid")
        return self.r(404, {"error": "not_found"})


def run(monkeypatch, tmp_path, transport=None, ids=None, sites=("ie", "uk")):
    monkeypatch.setattr(mst, "SLEEP", lambda s: None)
    monkeypatch.setattr(mst, "NOW", lambda: 1_700_000_590.0)
    monkeypatch.setattr(ms.time, "sleep", lambda s: None)
    monkeypatch.setenv("GREENJOBS_SMOKE_ACCESS_CLIENT_ID", "id")
    monkeypatch.setenv("GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET", "secret")
    ok = lambda *a: a[-1].check("stub", True, "stubbed in the unit test")  # noqa: E731
    monkeypatch.setattr(ms, "CI", {k: ok for k in ms.CI})
    monkeypatch.setattr(ms, "SIGNIN", {k: ok for k in ms.SIGNIN})
    cases = [c for c in mr.load_cases() if not ids or c["id"] in ids]
    fake = transport or FakeWorker()
    rows, info = mst.run_all(
        cases, list(sites), "staging-gj", 0, tmp_path, fake, log=lambda *a, **k: None
    )
    return cases, rows, info, fake


def test_every_non_live_ro_row_is_accounted_for(monkeypatch, tmp_path):
    cases, rows, info, fake = run(monkeypatch, tmp_path)
    want = {
        (c["id"], s)
        for c in cases
        if c["needs"] != "live_ro"
        for s in mr.case_sites(c, ["ie", "uk"])
    }
    got = [(r["case_id"], r["site"]) for r in rows]
    assert len(got) == len(set(got)) and set(got) == want  # no drops, no duplicates
    assert {r["status"] for r in rows} <= {"PASS", "FAIL", "BLOCKED"}
    assert not [r["case_id"] for r in rows if "check crashed" in (r["reason"] or "")]
    for (
        r
    ) in (
        rows
    ):  # never a pass without an executed assertion; never a fail / block without a reason
        if r["status"] == "PASS":
            assert r["evidence"]["checks"] and all(
                c["ok"] for c in r["evidence"]["checks"]
            ), r["case_id"]
        else:
            assert r["reason"], r["case_id"]
    assert info["cleanup"]["failed"] == 0 and info["cleanup"]["closed"] > 0


def test_summary_adds_up_with_no_not_automated(monkeypatch, tmp_path):
    cases, rows, _, _ = run(monkeypatch, tmp_path)
    by = {(r["case_id"], r["site"]): r for r in rows}
    full = [
        by.get((c["id"], s))
        or mr.static_row(
            c, s, "staging-gj", "BLOCKED", mr.not_automated_reason(c, "live_ro")
        )
        for c in cases
        for s in mr.case_sites(c, ["ie", "uk"])
    ]
    t = mr.summarize(full, cases, ["ie", "uk"])["total"]
    assert t["enumerated"] == len(full) == t["PASS"] + t["FAIL"] + t["BLOCKED"]
    assert t["NOT_AUTOMATED"] == 0


def test_executable_cases_pass_against_a_well_behaved_worker(monkeypatch, tmp_path):
    ids = {
        "J1-POST-001",
        "J1-POST-002",
        "J1-POST-004",
        "J1-POST-005",
        "J1-ACCOUNTS-008",
        "J2-SIGNIN-004",
        "J2-JOBS-001",
        "J3-PROFILE-002",
        "J3-PROFILE-004",
        "J3-ALERTS-003",
        "J4-NEG-001",
        "J4-NEG-003",
        "J5-REGISTER-002",
        "J5-NEG-001",
        "J5-NEG-002",
        "J5-NEG-003",
        "J5-NEG-004",
        "J5-NEG-006",
        "J6-PERF-002",
    }
    _, rows, _, _ = run(monkeypatch, tmp_path, ids=ids)
    bad = [
        (r["case_id"], r["site"], r["status"], r["reason"])
        for r in rows
        if r["status"] != "PASS"
    ]
    assert not bad, bad


def test_dead_worker_never_passes(monkeypatch, tmp_path):
    _, rows, _, _ = run(
        monkeypatch, tmp_path, transport=lambda m, u, h, b: ms.Resp(500, {}, "boom")
    )
    staged = [r for r in rows if r["needs"] in mst.STAGING_NEEDS]
    assert staged and not [r["case_id"] for r in staged if r["status"] == "PASS"]


def test_handler_without_assertion_cannot_pass(monkeypatch, tmp_path):
    monkeypatch.setitem(mst.HANDLERS, "J5-NEG-002", lambda ctx, rec: None)
    _, rows, _, _ = run(monkeypatch, tmp_path, ids={"J5-NEG-002"})
    assert [r["status"] for r in rows] == ["BLOCKED", "BLOCKED"]


def test_missing_handler_and_wrong_env_are_blocked(monkeypatch, tmp_path):
    monkeypatch.delitem(mst.HANDLERS, "J5-NEG-002")
    _, rows, _, _ = run(monkeypatch, tmp_path, ids={"J5-NEG-002"})
    assert all(
        r["status"] == "BLOCKED" and "no automated check" in r["reason"] for r in rows
    )
    c = next(c for c in mr.load_cases() if c["id"] == "J5-NEG-004")
    assert mst.run_one(c, "ie", "live", None)["status"] == "BLOCKED"


def test_every_staging_case_has_a_handler_and_rate_cases_run_last(
    monkeypatch, tmp_path
):
    need = {c["id"] for c in mr.load_cases() if c["needs"] in mst.STAGING_NEEDS}
    assert need == set(mst.HANDLERS)
    _, rows, _, _ = run(monkeypatch, tmp_path)
    ids = [r["case_id"] for r in rows]
    first_rate = min(i for i, x in enumerate(ids) if x in mst.RATE_CASES)
    assert all(x in mst.RATE_CASES for x in ids[first_rate:])


def test_evidence_has_no_address_or_secret(monkeypatch, tmp_path):
    _, rows, _, _ = run(monkeypatch, tmp_path)
    blob = json.dumps(rows)
    assert (
        "@example.com" not in blob
        and "__Host-gj_acct" not in blob
        and "tok1" not in blob
        and "secret" not in blob.replace("secrets", "")
    )


def test_needs_all_refused_off_staging():
    assert mr.main(["--needs", "all", "--env", "live", "--plan"]) == 2
