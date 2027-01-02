"""Offline tests for execution/gtm_client_workflows/jt_weekly.py (no network; synthetic leads)."""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from execution.gtm_client_workflows import jt_weekly as m


class Fake:
    """In-memory Instantly: enough of the API for load and start."""

    def __init__(self):
        self.camps = {c["id"]: {"id": c["id"], "name": c["name"], "status": 0} for c in m.CAMPAIGNS.values()}
        self.leads = {i: [{"id": f"{i}-{n}", "email": f"p{n}@{i[:4]}.example", "first_name": "Ana",
                           "payload": {"company": "Acme"}} for n in range(3)] for i in self.camps}
        self.writes = []

    def __call__(self, method, path, json=None, params=None):
        if path == "/leads/list":
            return {"items": list(self.leads[json["campaign"]])}
        if method != "GET":
            self.writes.append((method, path))
        if path == "/leads/move":
            src = self.leads[json["campaign"]]
            self.leads[json["to_campaign_id"]] += [x for x in src if x["id"] in json["ids"]]
            self.leads[json["campaign"]] = [x for x in src if x["id"] not in json["ids"]]
            return {"id": "job"}
        if path == "/campaigns" and method == "GET":
            return {"items": list(self.camps.values())}
        if path == "/campaigns":
            self.camps["held"] = {"id": "held", "name": json["name"], "status": 0}
            self.leads["held"] = []
            return self.camps["held"]
        cid = path.split("/")[2]
        if path.endswith("/activate"):
            self.camps[cid]["status"] = 1
        elif method == "PATCH":
            self.camps[cid].update(copy.deepcopy(json))
        return self.camps[cid]


@pytest.fixture
def api(monkeypatch, tmp_path):
    f = Fake()
    monkeypatch.setattr(m, "req", f)
    monkeypatch.setattr(m, "ROOT", tmp_path)
    monkeypatch.setattr(m, "OUT", tmp_path / "out")
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    return f


@pytest.fixture
def held(tmp_path, api):
    p = tmp_path / "held.txt"
    p.write_text(api.leads[m.CAMPAIGNS["med"]["id"]][0]["email"].upper() + "\n")
    return str(p)


def test_every_variant_renders():
    assert m.check() > 6000


@pytest.mark.parametrize("line", ["plain line", "{{RANDOM|a|b}}", "{{RANDOM|a?|b|c}}", "{{RANDOM|{{first_line}}|b|c}}"])
def test_check_catches_a_bad_line(monkeypatch, line):
    bad = copy.deepcopy(m.CAMPAIGNS)
    bad["med"]["steps"][0][2] = line
    monkeypatch.setattr(m, "CAMPAIGNS", bad)
    with pytest.raises(ValueError):
        m.check()


def test_every_body_line_is_inside_a_div():
    for c in m.CAMPAIGNS.values():
        for s in m.payload(c)["sequences"][0]["steps"]:
            body = s["variants"][0]["body"]
            rest = body.replace("<div><br /></div>", "")
            assert rest.startswith("<div>") and rest.endswith("</div>")
            assert "</div>" not in rest.replace("</div><div>", "")[:-6]


def test_dry_run_writes_nothing(api, held):
    m.load(held, apply=False)
    assert api.writes == []


def test_load_holds_leads_never_activates_and_converges(api, held):
    m.load(held, apply=True)
    assert len(api.leads["held"]) == 1 and len(api.leads[m.CAMPAIGNS["med"]["id"]]) == 2
    assert not any(p.endswith("/activate") for _, p in api.writes)
    api.writes.clear()
    m.load(held, apply=True)
    assert api.writes == []


def test_load_refuses_without_held_blank_company_or_running(api, held):
    with pytest.raises(SystemExit):
        m.load("", apply=True)
    cid = m.CAMPAIGNS["con"]["id"]
    api.leads[cid][0]["payload"] = {}
    with pytest.raises(SystemExit):
        m.load(held, apply=False)
    api.leads[cid][0]["payload"] = {"company": "Acme"}
    api.camps[cid]["status"] = 1
    with pytest.raises(SystemExit):
        m.load(held, apply=True)
    assert api.writes == []


def test_start_needs_go_and_matching_campaign(api, held):
    with pytest.raises(SystemExit):
        m.start(" ", apply=True)
    with pytest.raises(SystemExit):
        m.start("go", apply=True)  # nothing loaded yet
    m.load(held, apply=True)
    m.start("go", apply=False)
    assert all(api.camps[c["id"]]["status"] == 0 for c in m.CAMPAIGNS.values())
    m.start("go", apply=True)
    assert all(api.camps[c["id"]]["status"] == 1 for c in m.CAMPAIGNS.values())
