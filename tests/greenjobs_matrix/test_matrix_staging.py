"""Offline unit tests for matrix_staging (no network, no IMAP, no sleeping)."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign"))

import matrix_staging as ms  # noqa: E402

CASES = json.loads((ROOT / "tests/greenjobs_matrix/cases.json").read_text())["cases"]


class FakeResp:
    def __init__(self, status=200, body=None):
        self.status_code, self._b = status, body if body is not None else {}
        self.text = json.dumps(self._b)
        self.content = self.text.encode()
        self.headers = {}

    def json(self):
        return self._b


class FakeStage:
    """Every request answers 400: handlers must record, never crash or skip."""

    def __init__(self, site, cfg, mail, run_id, gap):
        self.site, self.mail, self.run_id, self.fx = site, mail, run_id, {}
        self.seen_mail_kinds = set()
        self.worker = self.board = "https://x.pages.dev"
        self.access = {}
        self.apply_win = ms.Window(5, 600, sleep=lambda s: None)

    def __getattr__(self, name):
        def f(*a, **k):
            return FakeResp(400, {"error": "invalid_input", "fields": ["email"]})

        return f

    def admin_probe(self):
        return (
            False,
            "HTTP 401 from board/api/admin/jobs (Cloudflare Access rejected the service token)",
        )

    def email_job(self):
        raise ms.Blocked("no job")


class NoMail(ms.Mail):
    def __init__(self):
        super().__init__(None, None)


def test_window_waits_after_limit():
    t = [0.0]
    slept = []
    w = ms.Window(
        2,
        10,
        clock=lambda: t[0],
        sleep=lambda s: (slept.append(s), t.__setitem__(0, t[0] + s)),
    )
    w.wait()
    w.wait()
    w.wait()
    assert slept and slept[0] >= 10


def test_mask_hides_addresses_urls_tokens():
    out = ms.mask("a+b@x.com https://h/p?t=abc " + "A" * 40)
    assert "@" not in out and "http" not in out and "A" * 28 not in out


def test_alias_and_refusal():
    m = ms.Mail("me@gmail.com", "pw")
    a = m.alias("r1", "cand-ie")
    assert a == "me+gjtest-r1-cand-ie@gmail.com"
    with pytest.raises(ms.Blocked):
        m._fetch("someone@gmail.com")


def test_imap_unreachable_is_blocked_not_crash():
    def boom(host):
        raise ConnectionRefusedError(111, "Connection refused")

    m = ms.Mail("me@gmail.com", "pw", imap_cls=boom)
    with pytest.raises(ms.Blocked) as e:
        m._fetch(m.alias("r", "t"))
    assert "unreachable" in str(e.value) and "me@" not in str(e.value)


def test_env_guard():
    with pytest.raises(ValueError):
        ms.run_cases(CASES, "live", 1.0)


def test_live_host_refused():
    with pytest.raises(RuntimeError):
        ms.Stage(
            "ie",
            {
                "worker_urls": {"ie": "https://www.greenjobs.ie"},
                "board_urls": {"ie": "https://b.pages.dev"},
            },
            NoMail(),
            "r",
            1.0,
            http=object(),
            access={},
        )


def test_every_in_scope_case_has_handler():
    ids = [c["id"] for c in CASES if c["needs"] in ("staging_write", "inbox")]
    assert len(ids) == 59
    assert [i for i in ids if ms.HANDLERS.get(i) is None] == []


def test_run_cases_never_not_automated(monkeypatch):
    rows = ms.run_cases(
        CASES,
        "staging-gj",
        1.0,
        None,
        sites=("ie",),
        mail=NoMail(),
        stage_factory=FakeStage,
        run_id="t1",
    )
    statuses = {r["status"] for r in rows}
    assert "NOT_AUTOMATED" not in statuses
    assert statuses <= {"PASS", "FAIL", "BLOCKED"}
    assert {r["case_id"] for r in rows} == {
        c["id"] for c in CASES if c["needs"] in ("staging_write", "inbox")
    }
    assert all(r["env"] == "staging-gj" for r in rows)


def test_blocked_reason_is_exact_and_clean():
    rows = ms.run_cases(
        [c for c in CASES if c["id"] == "J1-COMPANY-002"],
        "staging-gj",
        1.0,
        None,
        sites=("ie",),
        mail=NoMail(),
        stage_factory=FakeStage,
        run_id="t2",
    )
    r = rows[0]
    assert r["status"] == "BLOCKED" and "401" in json.dumps(r["evidence"])


def test_order_puts_ratelimit_cases_last():
    o = [
        c["id"]
        for c in ms.order_cases(
            [c for c in CASES if c["needs"] in ("staging_write", "inbox")]
        )
    ]
    assert o.index("J5-NEG-006") > o.index("J5-NEG-003")
    assert o.index("J3-PROFILE-002") < o.index("J3-PROFILE-003")


def test_siteless_cases_run_on_ie():
    seen = []

    def factory(site, cfg, mail, run_id, gap):
        seen.append(site)
        assert site in ("ie", "uk")
        return FakeStage(site, cfg, mail, run_id, gap)

    rows = ms.run_cases(
        [c for c in CASES if c["id"] in ("J5-NEG-006", "J6-EMAIL-002")],
        "staging-gj",
        1.0,
        None,
        sites=("ie",),
        mail=NoMail(),
        stage_factory=factory,
        run_id="t3",
    )
    assert {r["site"] for r in rows} == {"-"} and set(seen) == {"ie"}
