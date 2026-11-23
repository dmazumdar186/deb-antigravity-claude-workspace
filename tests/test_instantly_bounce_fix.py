"""Offline unit tests for execution/lead_sourcing/instantly_bounce_fix.py (no network).

Run: python3 -m pytest tests/test_instantly_bounce_fix.py -q
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from execution.infrastructure import instantly_guard as guard  # noqa: E402
from execution.lead_sourcing import instantly_bounce_fix as bf  # noqa: E402


def lead(i, email, **kw):
    return {"id": f"L{i}", "email": email, "status": 1, **kw}


class FakeApi:
    """Instantly fake: one campaign C1, one list. `move_works` toggles /leads/move."""

    def __init__(self, leads, move_works=True, add_lands=True):
        self.campaign = {l["id"]: dict(l) for l in leads}
        self.list: dict[str, dict] = {}
        self.calls: list[tuple] = []
        self.move_works = move_works
        self.add_lands = add_lands
        self.status = 1

    def req(self, method, path, json_body=None, params=None):
        self.calls.append((method, path, json_body))
        if path == "/leads/list":
            if "list_id" in json_body:
                return {"items": list(self.list.values())}
            items = list(self.campaign.values())
            if json_body.get("filter") == "FILTER_VAL_NOT_CONTACTED":
                items = [x for x in items if not x.get("timestamp_last_contact")]
            return {"items": items}
        if path == "/leads/move":
            if not self.move_works:
                raise bf.ApiError(404, "no move")
            for i in json_body["ids"]:
                self.list[i] = self.campaign.pop(i)
            return {"id": "job1"}
        if path.startswith("/background-jobs/"):
            return {"status": "success"}
        if path == "/leads/add":
            if self.add_lands:
                for x in json_body["leads"]:
                    self.list[x["email"]] = {"email": x["email"]}
            return {"leads_uploaded": len(json_body["leads"])}
        if path == "/leads" and method == "DELETE":
            for i in json_body["ids"]:
                self.campaign.pop(i, None)
            return {"count": len(json_body["ids"])}
        if path == "/lead-lists" and method == "GET":
            return {"items": []}
        if path == "/lead-lists" and method == "POST":
            return {"id": "LIST1"}
        if path.endswith("/pause"):
            self.status = 2
            return {}
        if path.endswith("/activate"):
            self.status = 1
            return {}
        if path.startswith("/campaigns/"):
            return {"id": "C1", "status": self.status}
        raise AssertionError(f"unexpected {method} {path}")

    def writes(self):
        return [c for c in self.calls if c[0] != "GET" and c[1] != "/leads/list"]


SAFE = {"status": "safe", "score": 98, "catch_all": False, "safe": True, "role": False}
CATCH = {
    "status": "catch_all",
    "score": 50,
    "catch_all": True,
    "safe": False,
    "role": False,
}
BAD = {
    "status": "invalid",
    "score": 0,
    "catch_all": False,
    "safe": False,
    "role": False,
}


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(bf, "OUT", tmp_path)
    monkeypatch.setattr(bf, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(
        bf, "run_guard", lambda cid, live: {"would_blocklist": 0, "would_delete": 0}
    )
    monkeypatch.setattr(bf.time, "sleep", lambda *_: None)
    return tmp_path


# ── bucket logic ─────────────────────────────────────────────────────────────


def test_classify_buckets():
    leads = [
        lead(1, "a@x.com"),
        lead(2, "B@Y.com"),
        lead(3, "c@z.com"),
        lead(4, "d@new.com"),
        lead(5, "role@x.com"),
    ]
    cache = {
        "a@x.com": SAFE,
        "b@y.com": CATCH,
        "c@z.com": BAD,
        "role@x.com": dict(SAFE, role=True),
    }
    b = bf.classify(leads, cache)
    assert [x["id"] for x in b["main"]] == ["L1"]
    assert [x["id"] for x in b["catchall"]] == ["L2"]
    assert sorted(x["id"] for x in b["drop"]) == ["L3", "L5"]
    assert [x["id"] for x in b["unverified"]] == ["L4"]


def test_safe_below_90_is_not_main():
    b = bf.classify([lead(1, "a@x.com")], {"a@x.com": dict(SAFE, score=89)})
    assert not b["main"]


def test_contacted_leads_are_never_candidates():
    assert not bf.is_uncontacted(
        lead(1, "a@x.com", timestamp_last_contact="2026-11-01")
    )
    assert not bf.is_uncontacted(lead(1, "a@x.com", status=3))
    assert not bf.is_uncontacted(lead(1, "a@x.com", status=-1))
    assert bf.is_uncontacted(lead(1, "a@x.com"))


# ── free-mail exclusion (guard) ──────────────────────────────────────────────


@pytest.mark.parametrize(
    "d", ["gmail.com", "outlook.fr", "yahoo.co.uk", "hotmail.com", "icloud.com"]
)
def test_free_mail_never_domain_blocked(d):
    assert guard.is_shared_mail_domain(d)


def test_company_domain_is_blockable():
    assert not guard.is_shared_mail_domain("hays.co.uk")


# ── process: live, no-op, guards ─────────────────────────────────────────────


def _campaign():
    return {"id": "C1", "name": "Camp", "status": 1}


def test_live_holds_non_main_and_resumes(isolated):
    leads = [
        lead(1, "a@x.com"),
        lead(2, "b@y.com"),
        lead(3, "c@z.com"),
        lead(4, "sent@x.com", timestamp_last_contact="2026-11-01"),
    ]
    api = FakeApi(leads)
    cache = {"a@x.com": SAFE, "b@y.com": CATCH}
    state = bf.load_state()
    s = bf.process(api, _campaign(), "live", state, cache, "Hold", 0.9)
    assert s["kept_main"] == 1 and s["held_catchall"] == 1 and s["held_unverified"] == 1
    assert set(api.campaign) == {"L1", "L4"}  # contacted L4 untouched
    assert set(api.list) == {"L2", "L3"}
    assert s["status_after"] == 1 and api.status == 1
    assert s["hold_result"]["method"] == "move"


def test_rerun_is_noop(isolated):
    leads = [lead(1, "a@x.com"), lead(2, "b@y.com")]
    api = FakeApi(leads)
    cache = {"a@x.com": SAFE, "b@y.com": CATCH}
    state = bf.load_state()
    bf.process(api, _campaign(), "live", state, cache, "Hold", 0.9)
    api.calls.clear()
    s = bf.process(api, _campaign(), "live", state, cache, "Hold", 0.9)
    assert s["action"] == "noop"
    assert api.writes() == []


def test_dry_run_makes_no_writes(isolated):
    api = FakeApi([lead(1, "a@x.com"), lead(2, "b@y.com")])
    s = bf.process(
        api, _campaign(), "dry", bf.load_state(), {"a@x.com": SAFE}, "Hold", 0.9
    )
    assert s["action"].startswith("dry")
    assert api.writes() == []


def test_refuses_above_hold_ceiling(isolated):
    api = FakeApi([lead(i, f"u{i}@x.com") for i in range(10)])
    s = bf.process(api, _campaign(), "live", bf.load_state(), {}, "Hold", 0.9)
    assert s["action"].startswith("refused")
    assert api.writes() == []


# ── fallback: delete only after the add is confirmed ─────────────────────────


def test_fallback_deletes_only_after_add_confirmed(isolated):
    api = FakeApi([lead(1, "a@x.com"), lead(2, "b@y.com")], move_works=False)
    log: dict = {}
    bf.hold_leads(api, "C1", "LIST1", [api.campaign["L2"]], log)
    assert log["method"] == "add_then_delete"
    names = [c[1] for c in api.calls if c[0] != "GET"]
    assert names.index("/leads/add") < names.index("/leads")
    assert set(api.campaign) == {"L1"}


def test_fallback_never_deletes_unconfirmed(isolated):
    api = FakeApi(
        [lead(1, "a@x.com"), lead(2, "b@y.com")], move_works=False, add_lands=False
    )
    log: dict = {}
    bf.hold_leads(api, "C1", "LIST1", [api.campaign["L2"]], log)
    assert not [c for c in api.calls if c[0] == "DELETE"]
    assert log["unconfirmed"] == 1
    assert "L2" in api.campaign
