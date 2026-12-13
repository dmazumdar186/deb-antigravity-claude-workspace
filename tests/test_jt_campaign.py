"""Offline tests for execution/gtm_client_workflows/jt_campaign.py (mocked HTTP; synthetic fixtures only)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from execution.gtm_client_workflows import jt_campaign as m

SEP = "<div>~~~~~~~~~~~~~~~~~~~~</div><div><br /></div>"


def _section(n: int, company: str, name: str, domain: str) -> str:
    return (
        f"<div>{n}. {company} (Testville){' - new' if n == 3 else ''}</div><div><br /></div>"
        "<div>Email 1</div>"
        f"<div>Subject: widgets on {domain}</div><div><br /></div>"
        f"<div>{name},</div><div><br /></div>"
        f"<div>Line one about {domain} &amp; its &quot;widgets&quot;.</div><div><br /></div>"
        "<div>Sender</div><div>Founder, Example</div><div><br /></div>"
        "<div>Follow-up, five days later</div><div><br /></div>"
        f"<div>{name},</div><div><br /></div><div>Second note on {domain}.</div><div><br /></div>"
        "<div>Sender</div><div>Founder, Example</div><div><br /></div>"
    )


def synthetic_html(n: int = 3) -> str:
    secs = [
        _section(1, "ACME WIDGETS", "Alice", "acme-widgets.com"),
        _section(2, "BETA LABS", "Dr. Zed", "betalabs.com"),
        _section(3, "GAMMA CO", "Carol", "alfascientific.com"),
    ][:n]
    return (
        "<html><body><div>Intro line.</div><div><br /></div>"
        + SEP
        + SEP.join(secs)
        + '<div><br /><br /><div class="reply-timestamp-box">On <span>Thu</span> x wrote:</div>'
        "<div>quoted old text</div></div></body></html>"
    )


def write_input(tmp_path: Path, n: int = 3) -> Path:
    p = tmp_path / "thread.json"
    p.write_text(
        json.dumps({"emails": [{"id": "E1", "body": {"html": synthetic_html(n)}}]}),
        encoding="utf-8",
    )
    return p


class Resp:
    def __init__(self, data: dict, status: int = 200) -> None:
        self.status_code, self._d = status, data
        self.content = json.dumps(data).encode()
        self.text = json.dumps(data)

    def json(self) -> dict:
        return self._d


class FakeInstantly:
    """In-memory Instantly: accounts, tags, campaigns, leads, emails (send log), blocklist."""

    def __init__(
        self,
        sent_to: list[str] | None = None,
        blocked: list[str] | None = None,
        extra_jt: list[dict] | None = None,
    ) -> None:
        self.calls: list[tuple[str, str]] = []
        self.tags = [{"id": "T-src", "label": m.SOURCE_TAG}]
        self.tag_map: dict[str, set[str]] = {
            "T-src": {
                "in1@send.test",
                "in2@send.test",
                "in3@send.test",
                "cold@send.test",
            }
        }
        self.accounts = {
            "in1@send.test": {
                "status": 1,
                "warmup_status": 1,
                "stat_warmup_score": 100,
            },
            "in2@send.test": {"status": 1, "warmup_status": 1, "stat_warmup_score": 98},
            "in3@send.test": {
                "status": 1,
                "warmup_status": 1,
                "stat_warmup_score": 100,
            },
            "cold@send.test": {
                "status": 1,
                "warmup_status": 0,
                "stat_warmup_score": 40,
            },
        }
        self.campaigns = [
            {
                "id": "C-busy",
                "name": "Other live",
                "status": 1,
                "email_list": ["in1@send.test"],
            },
            {"id": "C-jt", "name": "JT - Old batch", "status": 2, "email_list": []},
        ]
        self.leads = {
            "C-jt": [
                {"id": "L0", "email": "alice@acme-widgets.com", "first_name": "Alice"}
            ]
            + (extra_jt or [])
        }
        self.emails = [
            {
                "id": f"M{i}",
                "to_address_email_list": a,
                "timestamp_email": "2026-11-16T15:00:00Z",
                "campaign_id": "C-old",
            }
            for i, a in enumerate(sent_to or [])
        ]
        self.blocked = blocked or []
        self.drop: set[str] = set()  # addresses whose POST /leads is silently skipped
        self.drop_drafts = False  # also skip any address sitting in a draft (status 0) campaign

    def dropped(self) -> set[str]:
        drafts = {c["id"] for c in self.campaigns if c.get("status") == 0}
        in_draft = {x["email"] for cid in drafts for x in self.leads.get(cid, [])}
        return self.drop | (in_draft if self.drop_drafts else set())

    def request(self, method: str, url: str, **kw):
        path = url.replace(m.API, "")
        self.calls.append((method, path))
        p, body = kw.get("params") or {}, kw.get("json") or {}
        if method == "GET" and path == "/custom-tags":
            return Resp({"items": self.tags})
        if method == "GET" and path == "/accounts":
            ems = sorted(self.tag_map.get(p.get("tag_ids"), set()))
            return Resp(
                {"items": [{"email": e, **self.accounts.get(e, {})} for e in ems]}
            )
        if method == "GET" and path == "/campaigns":
            s = p.get("search", "")
            return Resp({"items": [c for c in self.campaigns if s in c["name"]]})
        if method == "GET" and path.startswith("/campaigns/"):
            return Resp(
                next(c for c in self.campaigns if c["id"] == path.split("/")[2])
            )
        if method == "POST" and path == "/campaigns":
            c = {**body, "id": f"C{len(self.campaigns)}", "status": 0}
            self.campaigns.append(c)
            return Resp(c)
        if method == "PATCH" and path.startswith("/campaigns/"):
            c = next(c for c in self.campaigns if c["id"] == path.split("/")[2])
            c.update(body)
            return Resp(c)
        if method == "POST" and path == "/leads/list":
            if "search" in body:  # workspace-wide search, each lead carries its campaign id
                return Resp(
                    {
                        "items": [
                            {**x, "campaign": cid}
                            for cid, ls in self.leads.items()
                            for x in ls
                            if body["search"] in (x.get("email") or "")
                        ]
                    }
                )
            return Resp({"items": self.leads.get(body["campaign"], [])})
        if method == "DELETE" and path.startswith("/leads/"):
            lid = path.split("/")[2]
            for ls in self.leads.values():
                ls[:] = [x for x in ls if x.get("id") != lid]
            return Resp({})
        if method == "POST" and path == "/leads" and body["email"] in self.dropped():
            return Resp({"id": "x"})  # Instantly's silent skip: 200, nothing added
        if method == "POST" and path == "/leads":
            self.leads.setdefault(body["campaign"], []).append(
                {
                    "id": f"L{len(self.calls)}",
                    "email": body["email"],
                    "payload": body["custom_variables"],
                }
            )
            return Resp({"id": "x"})
        if method == "GET" and path == "/emails":
            d = p["search"]
            return Resp(
                {"items": [e for e in self.emails if d in e["to_address_email_list"]]}
            )
        if method == "GET" and path == "/block-lists-entries":
            return Resp(
                {
                    "items": [
                        {"id": "B", "bl_value": v}
                        for v in self.blocked
                        if p["search"] in v
                    ]
                }
            )
        if method == "POST" and path.endswith("/activate"):
            c = next(c for c in self.campaigns if c["id"] == path.split("/")[2])
            c["status"] = 1
            return Resp({})
        if method == "POST" and path == "/custom-tags":
            self.tags.append({"id": "T-live", "label": body["label"]})
            return Resp({"id": "T-live"})
        if method == "POST" and path == "/custom-tags/toggle-resource":
            self.tag_map.setdefault(body["tag_ids"][0], set()).update(
                body["resource_ids"]
            )
            return Resp({})
        raise AssertionError(f"unexpected {method} {path}")

    def writes(self) -> list[tuple[str, str]]:
        return [c for c in self.calls if c[0] != "GET" and c[1] not in m.READ_POSTS]


class FakeLO:
    billed = 0

    def __init__(self, found: dict[str, list[str]] | None = None) -> None:
        self.found = found or {}

    def find(self, domain, key):
        got = self.found.get(domain, [])
        return list(got), f"fake leadocean {len(got)}"


def make_rv(results: dict[str, dict]) -> m.ReoonChecker:
    return m.ReoonChecker(spend=False, max_credits=0, cache=results)


SAFE = {"status": "safe", "score": 98, "catch_all": False, "safe": True, "role": False}
CATCH = {
    "status": "catch_all",
    "score": 60,
    "catch_all": True,
    "safe": False,
    "role": False,
}
APPROVED_1 = 'Alice,\n\nLine one about acme-widgets.com & its "widgets".\n\nSender\nFounder, Example'


@pytest.fixture(autouse=True)
def _tmp_out(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "OUT", tmp_path / "out")
    monkeypatch.setattr(m, "LEDGER", tmp_path / "out" / "ledger.jsonl")
    monkeypatch.setattr(m, "GO_LOG", tmp_path / "out" / "go_log.jsonl")
    monkeypatch.setattr(m, "SEED_PASS", tmp_path / "out" / "seed_pass.json")
    monkeypatch.setattr(m, "READBACK_WAITS", (0, 0))


def run_plan(tmp_path, fake, lo, rv, n=3, extra=(), out=None):
    out = out or tmp_path / "plan.json"
    argv = [
        "plan",
        "--input",
        str(write_input(tmp_path, n)),
        "--email-id",
        "E1",
        "--expect",
        str(n),
    ]
    a = m.build_parser().parse_args([*argv, "--out", str(out), *extra])
    api = m.Instantly("k", live=False, session=fake, email_gap=0)
    return m.cmd_plan(a, api=api, lo=lo, rv=rv)


def live(fake):
    return m.Instantly("k", live=True, session=fake, email_gap=0)


def pass_seed(tmp_path, body=APPROVED_1):
    received = tmp_path / "received.txt"
    received.write_text(body.replace("\n", "\r\n") + "  \r\n", encoding="utf-8")
    return m.seed_pass(tmp_path / "plan.json", received.read_text(encoding="utf-8"))


def test_parser_synthetic_three_sections():
    secs = m.parse_sections(m.html_to_text(synthetic_html()), expect=3)
    assert [s["company"] for s in secs] == ["ACME WIDGETS", "BETA LABS", "GAMMA CO"]
    assert [s["first_name"] for s in secs] == ["Alice", "Dr. Zed", "Carol"]
    assert secs[0]["subject_1"] == "widgets on acme-widgets.com"
    assert secs[0]["body_1"] == APPROVED_1
    assert (
        secs[2]["body_2"].endswith("Founder, Example")
        and "quoted" not in secs[2]["body_2"]
    )
    assert [m.extract_domain(s) for s in secs] == [
        "acme-widgets.com",
        "betalabs.com",
        "alfascientific.com",
    ]


def test_parser_fails_loud_on_wrong_count():
    with pytest.raises(SystemExit, match="expected 10"):
        m.parse_sections(m.html_to_text(synthetic_html()), expect=10)


def test_parser_fails_loud_on_missing_followup():
    bad = synthetic_html(1).replace("Follow-up, five days later", "Later")
    with pytest.raises(SystemExit, match="PARSE FAILED"):
        m.parse_sections(m.html_to_text(bad), expect=1)


def test_name_key_first_name_or_title_surname():
    assert m.name_key("Val") == ("first_name", "val")
    assert m.name_key("Dr. Zed") == ("last_name", "zed")
    rows = [
        {
            "email": "a@x.com",
            "first_name": "Zed",
            "last_name": "Other",
        },  # first name only: no match for Dr. Zed
        {"email": "b@x.com", "first_name": "Ann", "last_name": "Zed"},
        {
            "email": "c@x.com",
            "first_name": "Other",
            "last_name": "Alice",
        },  # surname must not match "Alice"
    ]
    assert m.candidates(rows, "x.com", ("last_name", "zed"), m.JT_FIELDS) == ["b@x.com"]
    assert m.candidates(rows, "x.com", ("first_name", "alice"), m.JT_FIELDS) == []


def test_ambiguous_name_is_held_with_candidates(tmp_path):
    fake = FakeInstantly(
        extra_jt=[
            {"id": "L9", "email": "alice.b@acme-widgets.com", "first_name": "Alice"}
        ]
    )
    rv = make_rv({"alice@acme-widgets.com": SAFE, "alice.b@acme-widgets.com": SAFE})
    plan = run_plan(tmp_path, fake, FakeLO(), rv)
    row = plan["leads"][0]
    assert row["status"] == "held" and row["reason"] == "ambiguous_name"
    assert (
        "alice@acme-widgets.com" in row["evidence"][0]
        and "alice.b@acme-widgets.com" in row["evidence"][0]
    )


def test_dedupe_holds_prior_send_domain_and_catchall(tmp_path):
    fake = FakeInstantly(sent_to=["someone@alfascientific.com"])
    lo = FakeLO(
        {
            "betalabs.com": ["zed@betalabs.com"],
            "alfascientific.com": ["carol@alfascientific.com"],
        }
    )
    rv = make_rv(
        {
            "alice@acme-widgets.com": SAFE,
            "zed@betalabs.com": CATCH,
            "carol@alfascientific.com": SAFE,
        }
    )
    plan = run_plan(tmp_path, fake, lo, rv)
    by = {r["domain"]: r for r in plan["leads"]}
    assert (
        by["alfascientific.com"]["status"] == "held"
        and by["alfascientific.com"]["reason"] == "prior_send"
    )
    assert "someone@alfascientific.com" in by["alfascientific.com"]["evidence"][0]
    assert by["betalabs.com"]["reason"] == "catch_all"
    assert (
        by["acme-widgets.com"]["status"] == "ready"
        and by["acme-widgets.com"]["email_source"] == "jt_campaign"
    )
    assert plan["accounts"]["chosen"] == [
        "in2@send.test",
        "in3@send.test",
    ]  # in1 busy, cold not warm
    assert fake.writes() == []


def test_duplicate_email_is_held(tmp_path):
    lo = FakeLO({"betalabs.com": ["alice@acme-widgets.com"]})
    plan = run_plan(
        tmp_path,
        FakeInstantly(),
        lo,
        make_rv({"alice@acme-widgets.com": SAFE}),
        n=2,
        extra=["--emails", '{"2": "alice@acme-widgets.com"}'],
    )
    assert plan["leads"][0]["status"] == "ready"
    assert (
        plan["leads"][1]["reason"] == "duplicate_email"
        and "section 1" in plan["leads"][1]["evidence"][0]
    )


def test_blocklist_holds(tmp_path):
    fake = FakeInstantly(blocked=["acme-widgets.com"])
    plan = run_plan(tmp_path, fake, FakeLO(), make_rv({"alice@acme-widgets.com": SAFE}))
    assert plan["leads"][0]["reason"] == "blocklist"


def test_paging_fails_closed_and_blocklist_paginates():
    class Endless(FakeInstantly):
        def request(self, method, url, **kw):
            path = url.replace(m.API, "")
            self.calls.append((method, path))
            after = (kw.get("params") or {}).get("starting_after") or 0
            if path == "/block-lists-entries" and int(after) < 2:
                v = "acme-widgets.com" if int(after) == 1 else "other.com"
                return Resp(
                    {
                        "items": [{"id": "B", "bl_value": v}],
                        "next_starting_after": str(int(after) + 1),
                    }
                )
            if path == "/block-lists-entries":
                return Resp({"items": [{"id": "Z", "bl_value": "z.com"}]})
            return Resp({"items": [{"id": "x"}], "next_starting_after": "more"})

    api = m.Instantly("k", session=Endless(), email_gap=0)
    assert m.blocklist_hits(api, "acme-widgets.com")  # hit sits on page 2
    with pytest.raises(SystemExit, match="FAIL CLOSED"):
        api.paged("/emails", {"search": "x.com"})


def test_unverified_without_verify_is_held_and_spends_nothing(tmp_path):
    plan = run_plan(tmp_path, FakeInstantly(), FakeLO(), make_rv({}))
    assert (
        plan["leads"][0]["reason"] == "unverified"
        and plan["spend"]["reoon_credits"] == 0
    )


def test_release_and_emails_override(tmp_path):
    lo = FakeLO({"betalabs.com": ["zed@betalabs.com"]})
    rv = make_rv({"zed@betalabs.com": CATCH, "carol@gamma.test": SAFE})
    fake = FakeInstantly(sent_to=["x@alfascientific.com"])
    plan = run_plan(
        tmp_path,
        fake,
        lo,
        rv,
        extra=["--release", "1,2,3", "--emails", '{"3": "carol@gamma.test"}'],
    )
    a, b, c = plan["leads"]
    assert (
        a["status"] == "ready"
        and a["reason"] == "operator_release"
        and a["released_from"] == "unverified"
    )
    assert b["status"] == "ready" and b["released_from"] == "catch_all"
    # an operator address still meets the domain send-log gate; prior_send is never releasable
    assert (
        c["email_source"] == "operator"
        and c["reason"] == "prior_send"
        and c["status"] == "held"
    )
    assert any("--release refused" in e for e in c["evidence"]) and plan[
        "released"
    ] == [1, 2, 3]


def test_release_never_lifts_no_email(tmp_path):
    plan = run_plan(
        tmp_path, FakeInstantly(), FakeLO(), make_rv({}), n=2, extra=["--release", "2"]
    )
    assert (
        plan["leads"][1]["reason"] == "not_found"
        and plan["leads"][1]["status"] == "held"
    )


def test_emails_override_is_reoon_verified(tmp_path):
    rv = make_rv({"zed@betalabs.com": CATCH})
    plan = run_plan(
        tmp_path,
        FakeInstantly(),
        FakeLO(),
        rv,
        n=2,
        extra=["--emails", '{"2": "zed@betalabs.com"}'],
    )
    assert (
        plan["leads"][1]["reason"] == "catch_all"
        and plan["leads"][1]["status"] == "held"
    )


def test_out_parent_dir_is_created(tmp_path):
    out = tmp_path / "new" / "deeper" / "plan.json"
    run_plan(tmp_path, FakeInstantly(), FakeLO(), make_rv({}), out=out)
    assert out.exists()


def test_missing_live_writes_nothing(tmp_path):
    fake = FakeInstantly()
    plan = run_plan(tmp_path, fake, FakeLO(), make_rv({"alice@acme-widgets.com": SAFE}))
    n = len(fake.calls)
    a = m.build_parser().parse_args(["apply", "--plan", str(tmp_path / "plan.json")])
    assert (
        m.cmd_apply(a, api=m.Instantly("k", live=False, session=fake))["dry_run"]
        is True
    )
    s = m.build_parser().parse_args(["seed", "--plan", str(tmp_path / "plan.json")])
    assert (
        m.cmd_seed(s, api=m.Instantly("k", live=False, session=fake))["dry_run"] is True
    )
    assert len(fake.calls) == n and fake.writes() == []
    pass_seed(tmp_path)
    with pytest.raises(m.WriteBlocked):
        m.apply_plan(
            m.Instantly("k", live=False, session=fake),
            plan,
            None,
            12,
            "html",
            m.plan_sha(tmp_path / "plan.json"),
        )
    with pytest.raises(SystemExit, match="REFUSED"):
        m.cmd_activate(m.build_parser().parse_args(["activate", "--confirm-go", "go"]))


def test_seed_gate_blocks_apply_until_pass(tmp_path):
    fake = FakeInstantly()
    plan = run_plan(tmp_path, fake, FakeLO(), make_rv({"alice@acme-widgets.com": SAFE}))
    sha = m.plan_sha(tmp_path / "plan.json")
    with pytest.raises(SystemExit, match="seed check not passed"):
        m.apply_plan(live(fake), plan, None, 12, "html", sha)
    assert (
        pass_seed(tmp_path, APPROVED_1.replace("widgets", "gadgets"))["result"]
        == "FAIL"
    )
    with pytest.raises(SystemExit, match="seed check not passed"):
        m.apply_plan(live(fake), plan, None, 12, "html", sha)
    assert (
        pass_seed(tmp_path)["result"] == "PASS"
    )  # CRLF + trailing spaces normalised only
    with pytest.raises(SystemExit, match="another plan"):
        m.apply_plan(live(fake), plan, None, 12, "html", "0" * 64)
    assert fake.writes() == []


def test_seed_campaign_holds_only_seed_and_is_24_7(tmp_path):
    fake = FakeInstantly()
    plan = run_plan(tmp_path, fake, FakeLO(), make_rv({"alice@acme-widgets.com": SAFE}))
    out = m.run_seed(
        live(fake), plan, ["in2@send.test"], "html", "seed@example.test", activate=True
    )
    camp = next(c for c in fake.campaigns if c["name"] == m.SEED_CAMPAIGN)
    sched = camp["campaign_schedule"]["schedules"][0]
    assert sched["timing"] == {"from": "00:00", "to": "23:59"} and all(
        sched["days"].values()
    )
    assert sched["timezone"] == "America/Chicago" and camp["status"] == 1
    assert [lead["email"] for lead in fake.leads[out["campaign_id"]]] == [
        "seed@example.test"
    ]
    assert (
        fake.leads[out["campaign_id"]][0]["payload"]["subject_1"]
        == "widgets on acme-widgets.com"
    )
    w = len(fake.writes())
    m.run_seed(
        live(fake), plan, ["in2@send.test"], "html", "seed@example.test", activate=True
    )
    assert len(fake.writes()) == w  # re-run converges


def test_apply_then_rerun_is_noop(tmp_path):
    fake = FakeInstantly()
    plan = run_plan(tmp_path, fake, FakeLO(), make_rv({"alice@acme-widgets.com": SAFE}))
    pass_seed(tmp_path)
    sha = m.plan_sha(tmp_path / "plan.json")
    first = m.apply_plan(live(fake), plan, None, 12, "html", sha)
    assert first["leads"] == {"added": 1, "held_in_plan": 2}
    camp = next(c for c in fake.campaigns if c["name"] == m.CAMPAIGN)
    assert (
        camp["status"] == 0
        and camp["stop_on_auto_reply"] is False
        and camp["open_tracking"] is False
    )
    steps = camp["sequences"][0]["steps"]
    assert steps[0]["delay"] == 5 and steps[1]["variants"][0]["subject"] == ""
    assert camp["campaign_schedule"]["schedules"][0]["timezone"] == "America/Chicago"
    w1 = len(fake.writes())
    second = m.apply_plan(live(fake), plan, None, 12, "html", sha)
    assert len(fake.writes()) == w1  # converged: no campaign, lead, tag or step write
    assert second["leads"] == {"skip_already_in_campaign": 1, "held_in_plan": 2}
    assert sum(c["name"] == m.CAMPAIGN for c in fake.campaigns) == 1


def test_holiday_window():
    import datetime as dt

    assert m.in_holiday(dt.date(2026, 12, 24)) and m.in_holiday(dt.date(2027, 1, 1))
    assert not m.in_holiday(dt.date(2026, 12, 23)) and not m.in_holiday(
        dt.date(2027, 1, 2)
    )
# --- promised-count gate (brain lesson promised-count-client-met-items-still, 2026-12-06) ---------------------
def _batch_text(n: int) -> str:
    sep = "~~~~~~~~~~~~~~~~~~~~"
    secs = [
        f"{i}. COMPANY {i} (Austin)\n\nEmail 1\nSubject: hi\n\nBob,\n\nBody.\n\nFollow-up, five days later\n\n"
        f"Bob,\n\nSecond.\n"
        for i in range(1, n + 1)
    ]
    return (
        "Les, here is the next set for verification.\n\n"
        + sep
        + "\n"
        + f"\n{sep}\n".join(secs)
    )


def test_count_check_passes_on_promised_count():
    rec = m.count_check(_batch_text(10), 10)
    assert rec["result"] == "PASS" and rec["found"] == 10
    html_rec = m.count_check(
        synthetic_html(3), 3
    )  # HTML body; the quoted thread is not counted
    assert html_rec["result"] == "PASS" and html_rec["found"] == 3


def test_count_check_fails_on_fewer_than_promised(tmp_path, capsys):
    """The 2026-11-29 / 2026-12-06 miss: fewer than the 10 promised sections went to the partner."""
    f = tmp_path / "batch.txt"
    f.write_text(_batch_text(7), encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        m.main(["count-check", "--email", str(f), "--expect", "10"])
    assert e.value.code == 1
    assert (
        "count-check FAIL: 7 company sections, promised 10" in capsys.readouterr().out
    )
    assert m.count_check(_batch_text(11), 10)["result"] == "FAIL"  # ceiling too
    dup = _batch_text(10).replace("10. COMPANY 10 (Austin)", "9. COMPANY 9 (Austin)")
    rec = m.count_check(dup, 10)
    assert rec["result"] == "FAIL" and rec["duplicates"] == ["COMPANY 9 (Austin)"]


def test_count_check_if_batch_and_waiver(tmp_path, monkeypatch, capsys):
    plain = tmp_path / "note.txt"
    plain.write_text("Hi Sam,\n\n1. The invoice (attached) is due.\n", encoding="utf-8")
    assert (
        m.main(["count-check", "--email", str(plain), "--if-batch"]) == 0
    )  # not a batch: N/A
    with pytest.raises(SystemExit):
        m.main(
            ["count-check", "--email", str(plain)]
        )  # without --if-batch it fails loud
    monkeypatch.setattr(m, "OUT", tmp_path)
    monkeypatch.setattr(m, "WAIVERS", tmp_path / "w.jsonl")
    f = tmp_path / "batch.txt"
    f.write_text(_batch_text(7), encoding="utf-8")
    assert (
        m.main(
            [
                "count-check",
                "--email",
                str(f),
                "--expect",
                "10",
                "--waiver",
                "ok send 7 this week - Deb",
            ]
        )
        == 0
    )
    row = json.loads((tmp_path / "w.jsonl").read_text(encoding="utf-8"))
    assert row["found"] == 7 and row["waiver"] == "ok send 7 this week - Deb"
    assert "WAIVED" in capsys.readouterr().out




# ----------------------------------------------------------------------------- sequence v2 (2026-12-06)
from execution.gtm_client_workflows import jt_copy_v2 as v2  # noqa: E402

V2_SECTIONS = [
    (
        "ACME MED",
        "Dr. Zed",
        "acme-med.com",
        "Congratulations on the May 1 FDA clearance for Widget. I noticed the product page on acme-med.com doesn't list it yet.",
        "It was NuVasive's agency of record for six years and developed SeaSpine's brand when it spun out of Integra.",
    ),
    (
        "BETA BUILD",
        "Bob",
        "betabuild.com",
        "Congratulations on the June 2 Navy award for the hangar repairs. I noticed the projects page on betabuild.com shows two projects, all in Ohio, so a contracting officer sees no Navy work there.",
        "The website it built for Hensel Phelps won two first-place SMPS awards for Best Website.",
    ),
    (
        "GAMMA ROOF",
        "Gail",
        "gammaroof.com",
        "Congratulations on the July 3 acquisition. I noticed the news page on gammaroof.com doesn't mention it yet.",
        "The website it built for Hensel Phelps won two first-place SMPS awards for Best Website.",
    ),
]


def v2_text(n: int = 3) -> str:
    out = ["Les,", "", "Intro.", ""]
    for i, (co, name, dom, pers, proof) in enumerate(V2_SECTIONS[:n], 1):
        out += [
            "~~~~~~~~~~~~~~~~~~~~",
            "",
            f"{i}. {co} (Testville)",
            "",
            "Email 1",
            f"Subject: news on {dom}",
            "",
            f"{name},",
            "",
            pers,
            "",
            f"I'm a referral partner of Jacob Tyler (https://www.jacobtyler.com). {proof}",
            "",
            "If you would be interested, I'll set up 15 minutes.",
            "",
            "Follow-up, five days later",
            "",
            f"{name},",
            "",
            "One more on Jacob Tyler: something else.",
            "",
        ]
    return "\n".join(out)


class FakeV2(FakeInstantly):
    """FakeInstantly + pause, lead PATCH and top-level lead fields (personalization)."""

    def request(self, method: str, url: str, **kw):
        path = url.replace(m.API, "")
        body = kw.get("json") or {}
        if method == "POST" and path.endswith("/pause"):
            self.calls.append((method, path))
            c = next(c for c in self.campaigns if c["id"] == path.split("/")[2])
            c["status"] = 2
            return Resp({})
        if method == "PATCH" and path.startswith("/leads/"):
            self.calls.append((method, path))
            lid = path.split("/")[2]
            lead = next(
                x for ls in self.leads.values() for x in ls if x.get("id") == lid
            )
            lead.setdefault("payload", {}).update(body.get("custom_variables") or {})
            for k, v in body.items():
                if k != "custom_variables":
                    lead[k] = v
                    lead["payload"][k] = v
            return Resp(lead)
        if method == "POST" and path == "/leads" and body["email"] not in self.dropped():
            self.calls.append((method, path))
            self.leads.setdefault(body["campaign"], []).append(
                {
                    "id": f"L{len(self.calls)}",
                    "email": body["email"],
                    "status": 1,
                    "personalization": body.get("personalization"),
                    "payload": {
                        **body["custom_variables"],
                        "personalization": body.get("personalization"),
                    },
                }
            )
            return Resp({"id": "x"})
        return super().request(method, url, **kw)


INFLIGHT_BODY_2 = m.to_html(
    "Val,\n\nOne more on Jacob Tyler: it created Navigate BioPharma's logo mark, tagline and brand story."
    "\n\nDebanjan"
)


def jt_live_campaign(fake: FakeV2, with_proof: bool = True) -> dict:
    """Live state read 2026-12-06: DM_Jacob Tyler ACTIVE on the v1 two-step sequence, a lead at stepID 0_0_0."""
    camp = {
        **m.campaign_payload(["in2@send.test"], 12),
        "id": "C-live",
        "status": 1,
    }
    fake.campaigns.append(camp)
    fake.leads["C-live"] = [
        {
            "id": "L-old",
            "email": "val@old-batch.com",
            "status": 1,
            "timestamp_last_contact": "2026-12-01T15:17:36Z",
            "status_summary": {"lastStep": {"stepID": "0_0_0"}},
            "payload": {
                "subject_1": "s",
                "body_1": "<div>b1</div>",
                "body_2": INFLIGHT_BODY_2 if with_proof else "<div>Val,</div>",
                "firstName": "Val",
            },
        }
    ]
    return camp


def run_plan_v2(tmp_path, fake, rv, n=3, extra=()):
    src = tmp_path / "batch.txt"
    src.write_text(v2_text(n), encoding="utf-8")
    argv = ["plan", "--input-text", str(src), "--sequence", "v2", "--expect", str(n)]
    a = m.build_parser().parse_args(
        [*argv, "--out", str(tmp_path / "plan.json"), *extra]
    )
    api = m.Instantly("k", live=False, session=fake, email_gap=0)
    return m.cmd_plan(a, api=api, lo=FakeLO(), rv=rv)


def pass_seed_v2(tmp_path, plan, mutate=None):
    vals = v2.lead_values(m.seed_row(plan))
    body = v2.fill(v2.options(v2.STEP1)[5], vals)
    if mutate:
        body = mutate(body)
    return m.seed_pass(tmp_path / "plan.json", body.replace("\n", "\r\n") + "  \r\n")


ALL_SAFE = {
    "zed@acme-med.com": SAFE,
    "bob@betabuild.com": SAFE,
    "gail@gammaroof.com": SAFE,
}
V2_EMAILS = (
    '{"1": "zed@acme-med.com", "2": "bob@betabuild.com", "3": "gail@gammaroof.com"}'
)


def v2_plan(tmp_path, fake):
    plan = run_plan_v2(tmp_path, fake, make_rv(ALL_SAFE), extra=["--emails", V2_EMAILS])
    pass_seed_v2(tmp_path, plan)
    return plan, m.plan_sha(tmp_path / "plan.json")


def test_v2_personalization_extracted_cased_and_jab_cut():
    secs = m.parse_sections(v2_text(), expect=3)
    rows = [m.v2_fields(s) for s in secs]
    assert rows[0]["personalization"] == (
        "congratulations on the May 1 FDA clearance for Widget. i noticed the product page on "
        "acme-med.com doesn't list it yet."
    )
    # the ", so a contracting officer ..." inference is cut; the observation stays word for word
    assert rows[1]["personalization"].endswith("shows two projects, all in Ohio.")
    assert [r["sector"] for r in rows] == ["medtech", "construction", "construction"]
    assert rows[0]["jt_proof"].startswith("it was NuVasive's agency of record")
    assert "Navigate Biopharma" in rows[0]["jt_second_proof"]
    assert "Helix Electric" in rows[1]["jt_second_proof"]
    assert m.v2_fields(secs[2], "medtech")["sector"] == "medtech"  # operator override


def test_v2_personalization_missing_fails_loud():
    with pytest.raises(SystemExit, match="PERSONALIZATION NOT FOUND"):
        m.extract_personalization("Bob,\n\nHello there.\n\nBye")
    with pytest.raises(SystemExit, match="unknown sector"):
        m.v2_fields(m.parse_sections(v2_text(1), expect=1)[0], "fintech")


def test_v2_sector_other_gets_construction_proof():
    assert v2.sector("Congratulations on the bank merger.") == "other"
    assert v2.PROOFS["other"] == v2.PROOFS["construction"]


def test_v2_copy_lint_clean_and_catches_question_and_pipe_spaces(monkeypatch):
    assert v2.lint() == []
    vals = {"personalization": "x " * 45, "jt_proof": "y " * 20, "firstName": "A"}
    words = [len(v2.fill(o, vals).split()) for o in v2.options(v2.STEP1)]
    assert max(words) <= v2.MAX_STEP1_WORDS
    opts = v2.options(v2.STEP1) + v2.options(v2.STEP2) + v2.options(v2.STEP3)
    assert all("?" not in o for o in opts)
    q = v2.R("would a 15-minute call be useful?", "ok")
    monkeypatch.setattr(v2, "STEP1", v2.STEP1.replace(v2.CTA1, q))
    assert any("question-style" in b for b in v2.lint())
    monkeypatch.setattr(v2, "STEP2", "{{RANDOM|a | b}}")
    assert any("space around a pipe" in b for b in v2.lint())


def test_v2_sequence_shape_three_steps_threaded():
    steps = m.campaign_payload([], 0, sequence="v2")["sequences"][0]["steps"]
    assert [s["delay"] for s in steps] == [2, 2, 1]
    assert len(steps[0]["variants"]) == 2
    assert all(v["subject"] for v in steps[0]["variants"])
    assert steps[1]["variants"][0]["subject"] == ""
    assert steps[2]["variants"][0]["subject"] == ""
    assert "{{personalization}}" in steps[0]["variants"][0]["body"]
    assert "{{jt_second_proof}}" in steps[1]["variants"][0]["body"]


def test_v2_last_step_reads_position_and_refuses_unknown():
    assert m.last_step({"status_summary": {"lastStep": {"stepID": "0_0_0"}}}) == 0
    assert m.last_step({"status_summary": {"lastStep": {"stepID": "0_1_0"}}}) == 1
    assert m.last_step({}) is None
    with pytest.raises(SystemExit, match="no stepID"):
        m.last_step({"email": "a@x.com", "timestamp_last_contact": "2026-12-01"})
    with pytest.raises(SystemExit, match="unreadable stepID"):
        m.last_step({"status_summary": {"lastStep": {"stepID": "abc-uuid"}}})


def test_v2_inflight_proof_from_own_old_followup():
    assert m.inflight_proof_2({"body_2": INFLIGHT_BODY_2}) == (
        "it created Navigate BioPharma's logo mark, tagline and brand story."
    )
    assert m.inflight_proof_2({"body_2": "<div>nothing here</div>"}) == ""


def test_v2_plan_keeps_gates_and_count_check(tmp_path):
    fake = FakeV2(sent_to=["x@gammaroof.com"])
    plan = run_plan_v2(tmp_path, fake, make_rv(ALL_SAFE), extra=["--emails", V2_EMAILS])
    assert plan["sequence"] == "v2"
    by = {r["domain"]: r for r in plan["leads"]}
    assert by["gammaroof.com"]["reason"] == "prior_send"  # send-log gate fires on v2
    assert by["acme-med.com"]["status"] == "ready"
    assert by["acme-med.com"]["personalization"]
    assert fake.writes() == []
    with pytest.raises(SystemExit, match="expected 10"):
        run_plan_v2(tmp_path, FakeV2(), make_rv({}), extra=["--expect", "10"])


def test_v2_seed_pass_matches_spintax_expansion_only(tmp_path):
    plan, _ = v2_plan(tmp_path, FakeV2())
    assert pass_seed_v2(tmp_path, plan)["result"] == "PASS"
    bad = pass_seed_v2(
        tmp_path, plan, mutate=lambda b: b.replace("15 minutes", "20 minutes")
    )
    assert bad["result"] == "FAIL" and bad["diff"]
    rec = pass_seed_v2(
        tmp_path, plan, mutate=lambda b: b.replace("acme-med.com", "acme-med.co")
    )
    assert rec["result"] == "FAIL"  # a personalization change is caught too


def test_v2_seed_uses_new_seed_campaign_with_v2_vars(tmp_path):
    fake = FakeV2()
    plan, _ = v2_plan(tmp_path, fake)
    out = m.run_seed(
        live(fake), plan, ["in2@send.test"], "html", "seed@example.test", True
    )
    camp = next(c for c in fake.campaigns if c["id"] == out["campaign_id"])
    assert camp["name"] == "DM_Jacob Tyler - seed v2"
    assert len(camp["sequences"][0]["steps"]) == 3
    lead = fake.leads[out["campaign_id"]][0]
    assert lead["personalization"].startswith("congratulations on the May 1")
    assert lead["payload"]["jt_proof"].startswith("it was NuVasive")


def test_v2_dry_run_previews_without_writes(tmp_path):
    fake = FakeV2()
    jt_live_campaign(fake)
    v2_plan(tmp_path, fake)
    a = m.build_parser().parse_args(["apply", "--plan", str(tmp_path / "plan.json")])
    out = m.cmd_apply(a, api=m.Instantly("k", live=False, session=fake))
    p = out["v2"]
    assert out["dry_run"] and p["would_pause"] and p["sequence_differs"]
    assert p["inflight"][0]["last_step"] == 0
    assert p["inflight"][0]["next_v2_step"] == 2
    assert len(p["would_add"]) == 3 and fake.writes() == []


def test_v2_apply_replaces_sequence_without_repeating_step_1(tmp_path):
    fake = FakeV2()
    jt_live_campaign(fake)
    plan, sha = v2_plan(tmp_path, fake)
    # new leads in a campaign that will re-activate need Les's go: refused before ANY write
    with pytest.raises(SystemExit, match="REFUSED before any write"):
        m.apply_plan(live(fake), plan, None, 12, "html", sha)
    assert fake.writes() == []
    go = "go - Les, 6 Dec"
    out = m.apply_plan(live(fake), plan, None, 12, "html", sha, confirm_go=go)
    w = fake.writes()
    seq_patch = w.index(("PATCH", "/campaigns/C-live"))
    assert w.index(("POST", "/campaigns/C-live/pause")) < seq_patch
    assert w.index(("PATCH", "/leads/L-old")) < seq_patch
    assert w[-1] == ("POST", "/campaigns/C-live/activate")
    camp = next(c for c in fake.campaigns if c["id"] == "C-live")
    assert len(camp["sequences"][0]["steps"]) == 3 and camp["status"] == 1
    old = fake.leads["C-live"][0]
    assert old["payload"]["jt_second_proof"].startswith("it created Navigate BioPharma")
    assert old["payload"]["body_2"] == INFLIGHT_BODY_2  # original variables survive
    emails = [x["email"] for x in fake.leads["C-live"]]
    assert emails.count("val@old-batch.com") == 1  # never re-added, so no step-1 repeat
    assert out["leads"]["added"] == 3 and out["leads"]["inflight"] == 1
    assert go in m.GO_LOG.read_text(encoding="utf-8")
    # re-run converges: nothing to replace, so no pause, no activate, no lead or sequence write
    before = len(fake.writes())
    again = m.apply_plan(live(fake), plan, None, 12, "html", sha, confirm_go=go)
    assert fake.writes()[before:] == []
    assert again["leads"]["skip_already_in_campaign"] == 3
    assert "stayed active" in again["log"][-1]


def test_v2_apply_skip_new_touches_only_sequence_and_inflight(tmp_path):
    fake = FakeV2()
    jt_live_campaign(fake)
    plan, sha = v2_plan(tmp_path, fake)
    out = m.apply_plan(live(fake), plan, None, 12, "html", sha, skip_new=True)
    assert out["leads"]["skipped_new"] == 3
    assert ("POST", "/leads") not in fake.writes()


def test_v2_apply_refuses_inflight_without_proof_before_writes(tmp_path):
    fake = FakeV2()
    jt_live_campaign(fake, with_proof=False)
    plan, sha = v2_plan(tmp_path, fake)
    with pytest.raises(SystemExit, match="no 'One more on Jacob Tyler:' proof"):
        m.apply_plan(live(fake), plan, None, 12, "html", sha, confirm_go="go")
    assert fake.writes() == []


def test_v2_apply_holds_new_lead_emailed_since_plan(tmp_path):
    fake = FakeV2()
    jt_live_campaign(fake)
    plan, sha = v2_plan(tmp_path, fake)
    fake.emails.append(
        {
            "id": "M-new",
            "to_address_email_list": "z@betabuild.com",
            "timestamp_email": "2026-12-05T15:00:00Z",
            "campaign_id": "C-x",
        }
    )
    out = m.apply_plan(live(fake), plan, None, 12, "html", sha, confirm_go="go")
    assert out["leads"]["held_at_apply"] == 1 and out["leads"]["added"] == 2


def test_activate_accepts_v2_sequence():
    fake = FakeV2()
    camp = jt_live_campaign(fake)
    camp.update(m.campaign_payload(["in2@send.test"], 12, sequence="v2"), status=2)
    a = m.build_parser().parse_args(["activate", "--live", "--confirm-go", "go"])
    assert m.cmd_activate(a, api=live(fake))["status"] == 1


# ----------------------------------------------------------------------------- read-back + draft pre-check
# Incident 2026-12-13: apply --live reported "added": 7 but 4 addresses sat in never-sent draft campaigns
# ("JT - Medtech - 131126" etc.); Instantly kept them there and its POST /leads silently added nothing.
DRAFT_NAME = "JT - Construction - 131126"


def park(fake, cid, name, status, email, **lead):
    """Put `email` as a lead in another campaign (`status` 0 draft, 2 paused)."""
    fake.campaigns.append({"id": cid, "name": name, "status": status})
    fake.leads.setdefault(cid, []).append({"id": f"L-{cid}", "email": email, **lead})


def drop_if_in_draft(fake):
    """Instantly's observed behaviour: an address that sits in a draft campaign is silently not added."""
    fake.drop_drafts = True


def apply_args(tmp_path, *extra):
    return m.build_parser().parse_args(
        ["apply", "--plan", str(tmp_path / "plan.json"), "--live", *extra]
    )


def test_readback_silent_drop_fails_loud_and_never_activates(tmp_path):
    fake = FakeV2()
    jt_live_campaign(fake)
    plan, sha = v2_plan(tmp_path, fake)
    park(fake, "C-old", "JT - Medtech - 131126", 2, "bob@betabuild.com")
    fake.drop = {"bob@betabuild.com"}  # 200 OK, nothing added
    with pytest.raises(SystemExit) as e:
        m.apply_plan(live(fake), plan, None, 12, "html", sha, confirm_go="go")
    msg = str(e.value)
    assert "read-back" in msg and "1 of 3 added lead(s) missing (2 landed)" in msg
    assert "@betabuild.com sits in 'JT - Medtech - 131126'" in msg
    assert "NOT activated" in msg
    assert ("POST", "/campaigns/C-live/activate") not in fake.writes()
    assert next(c for c in fake.campaigns if c["id"] == "C-live")["status"] == 2


def test_readback_v1_counts_added_only_from_listed_leads(tmp_path):
    fake = FakeInstantly()
    plan = run_plan(tmp_path, fake, FakeLO(), make_rv({"alice@acme-widgets.com": SAFE}))
    pass_seed(tmp_path)
    sha = m.plan_sha(tmp_path / "plan.json")
    fake.drop = {"alice@acme-widgets.com"}
    with pytest.raises(SystemExit, match=r"0 landed\): @acme-widgets.com sits in 'JT - Old batch'"):
        m.apply_plan(live(fake), plan, None, 12, "html", sha)
    assert not any(c[1].endswith("/activate") for c in fake.writes())


def test_readback_draft_precheck_flags_in_draft(tmp_path):
    fake = FakeV2()
    jt_live_campaign(fake)
    v2_plan(tmp_path, fake)
    park(fake, "C-d1", DRAFT_NAME, 0, "bob@betabuild.com")
    # a draft lead that WAS emailed is not stale: reported, never takeable
    park(fake, "C-d2", "JT - Medtech - 131126", 0, "zed@acme-med.com",
         timestamp_last_contact="2026-11-14T15:00:00Z")
    a = m.build_parser().parse_args(["apply", "--plan", str(tmp_path / "plan.json")])
    p = m.cmd_apply(a, api=m.Instantly("k", live=False, session=fake, email_gap=0))["v2"]
    assert p["elsewhere"]["betabuild.com"] == [f"in_draft:{DRAFT_NAME}"]
    assert p["elsewhere"]["acme-med.com"] == [
        "in_campaign:JT - Medtech - 131126 (status 0, emailed)"
    ]
    assert "gammaroof.com" not in p["elsewhere"] and fake.writes() == []
    with pytest.raises(SystemExit, match=r"REFUSED before any write: 1 READY lead.*in_draft:JT - Construction"):
        m.cmd_apply(apply_args(tmp_path, "--confirm-go", "go"), api=live(fake))
    assert fake.writes() == []


def test_readback_take_from_drafts_deletes_only_never_emailed_draft_leads(tmp_path):
    fake = FakeV2()
    jt_live_campaign(fake)
    v2_plan(tmp_path, fake)
    park(fake, "C-d1", DRAFT_NAME, 0, "bob@betabuild.com")  # stale draft: takeable
    park(fake, "C-p", "JT - Paused", 2, "zed@acme-med.com")  # non-draft: never deleted
    drop_if_in_draft(fake)
    out = m.cmd_apply(
        apply_args(tmp_path, "--confirm-go", "go", "--take-from-drafts"), api=live(fake)
    )
    assert out["leads"]["added"] == 3 and out["leads"]["taken_from_drafts"] == 1
    assert fake.leads["C-d1"] == [] and len(fake.leads["C-p"]) == 1
    assert [c for c in fake.writes() if c[0] == "DELETE"] == [("DELETE", "/leads/L-C-d1")]
    assert fake.writes()[-1] == ("POST", "/campaigns/C-live/activate")


def test_readback_take_from_drafts_never_deletes_emailed_draft_lead(tmp_path):
    fake = FakeV2()
    jt_live_campaign(fake)
    v2_plan(tmp_path, fake)
    park(fake, "C-d1", DRAFT_NAME, 0, "bob@betabuild.com")
    park(fake, "C-d2", "JT - Medtech - 131126", 0, "gail@gammaroof.com",
         status_summary={"lastStep": {"stepID": "0_0_0"}})  # emailed draft lead
    drop_if_in_draft(fake)
    with pytest.raises(SystemExit, match=r"@gammaroof.com sits in 'JT - Medtech - 131126'"):
        m.cmd_apply(
            apply_args(tmp_path, "--confirm-go", "go", "--take-from-drafts"), api=live(fake)
        )
    assert fake.leads["C-d1"] == [] and len(fake.leads["C-d2"]) == 1
    assert [c for c in fake.writes() if c[0] == "DELETE"] == [("DELETE", "/leads/L-C-d1")]
    assert ("POST", "/campaigns/C-live/activate") not in fake.writes()


def test_readback_take_from_drafts_needs_live():
    a = m.build_parser().parse_args(["apply", "--plan", "p.json", "--take-from-drafts"])
    assert a.take_from_drafts and not a.live
    api = m.Instantly("k", live=False, session=FakeInstantly())
    with pytest.raises(m.WriteBlocked):
        api.req("DELETE", "/leads/L0")
