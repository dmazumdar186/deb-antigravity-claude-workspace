"""Offline tests for execution/infrastructure/instantly_migrate.py: a fake Instantly workspace, no network."""
import argparse
import csv
import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "instantly_migrate", Path(__file__).resolve().parents[1] / "execution/infrastructure/instantly_migrate.py")
im = importlib.util.module_from_spec(spec)
spec.loader.exec_module(im)


class Fake:
    """Target workspace. Drops blocklisted addresses on lead import, as Instantly does."""

    def __init__(self, ws="00000000-0000-0000-0000-000000000001", die_after=None, landed=False):
        self.landed, self.keys, self.room = landed, set(), 25000
        self.ws, self.db, self.n, self.posts, self.die = ws, {}, 0, [], die_after
        self.db["accounts"] = [{"id": "me@x.co", "email": "me@x.co"}]

    def call(self, method, path, json=None, params=None):
        if path == "workspaces/current":
            return {"id": self.ws}
        if path == "workspace-billing/plan-details":
            return {"subscriptions": {"outreach": {"total_lead_limit": self.room, "current_lead_count": 0}}}
        assert "activate" not in path and "reply" not in path
        if method == "PATCH":
            return {}
        self.posts.append(path)
        if self.die and len(self.posts) == self.die:
            if self.landed:  # the write reached Instantly but the answer was lost
                self.write(path, json)
            raise RuntimeError("cut off")
        return self.write(path, json)

    def write(self, path, json):
        if json.get("idempotency_key") in self.keys:
            return {"leads_uploaded": len(json["leads"])}
        self.keys.add(json.get("idempotency_key") or object())
        if path == "leads/add":
            blocked = {b for b in self.db.get("block", [])}
            ok = [r for r in json["leads"] if r["email"] not in blocked]
            where = json.get("campaign_id") or json["list_id"]
            self.db.setdefault("leads", []).extend({**r, "id": f"l{len(self.db['leads']) if 'leads' in self.db else 0}{r['email']}{where}", "where": where} for r in ok)
            return {"leads_uploaded": len(ok)}
        if path == "block-lists-entries/bulk-create":
            self.db.setdefault("block", []).extend(json["bl_values"])
            return {}
        if path == "custom-tags/toggle-resource":
            return {}
        self.n += 1
        row = {**json, "id": f"n{self.n}", "interest_status": -7}
        self.db.setdefault(path, []).append(row)
        return row

    def all(self, path, limit=100, **q):
        if path == "leads/list":
            return [x for x in self.db.get("leads", []) if x["where"] in q.values()]
        return self.db.get(path, [])


def lead(i, **k):
    return {"id": f"L{i}", "email": f"p{i}@c.com", "status": 1, "payload": {"firstName": "A", "email": f"p{i}@c.com", "hook": "h"}, **k}


@pytest.fixture
def box(tmp_path):
    d = tmp_path / "data"
    leads = [lead(1), lead(2, timestamp_last_contact="t", status_summary={"lastStep": {"stepID": "0_1_0"}}),
             lead(3, status=-2), lead(4, status=-1, timestamp_last_contact="t", lt_interest_status=-499)]
    im.write(d / "campaigns.jsonl", [{"id": "c1", "name": "C", "campaign_schedule": {}, "email_list": ["me@x.co", "gone@x.co"], "email_tag_list": ["t1"]}])
    im.write(d / "leads/c1.jsonl", leads)
    im.write(d / "lead_lists.jsonl", [{"id": "li1", "name": "Held"}])
    im.write(d / "list_leads/li1.jsonl", [lead(9)])
    im.write(d / "tags.jsonl", [{"id": "t1", "label": "Deb"}])
    im.write(d / "tag_mappings.jsonl", [{"id": "m1", "tag_id": "t1", "resource_id": "c1", "resource_type": 2}])
    im.write(d / "lead_labels.jsonl", [{"id": "lb", "label": "Not in Use", "interest_status_label": "negative", "interest_status": -499}])
    im.write(d / "blocklist.jsonl", [{"id": "b", "bl_value": "bad.com"}])
    im.write(d / "accounts.jsonl", [{"email": "me@x.co", "daily_limit": 5}])
    im.write(d / "subsequences.jsonl", [])
    im.write(d / "email_bodies.jsonl", [])
    (d / "meta.json").write_text(json.dumps({"workspace": {"id": "old"}}))
    return tmp_path


def run(monkeypatch, box, fake, apply=True):
    monkeypatch.setattr(im, "Client", lambda env: fake)
    return im.cmd_restore(ns(box, apply))


def ns(box, apply=False, **k):
    return argparse.Namespace(**{"dir": box, "apply": apply, "parts": None, "active_from": None, "no_followups": True, **k})


def test_dry_run_never_opens_a_client(monkeypatch, box):
    monkeypatch.setattr(im, "Client", lambda env: pytest.fail("dry run opened a client"))
    assert im.cmd_restore(ns(box)) == 0


def test_refuses_the_source_workspace(monkeypatch, box):
    f = Fake(ws="old")
    with pytest.raises(SystemExit, match="SOURCE"):
        run(monkeypatch, box, f)
    assert f.posts == []


def test_every_lead_lands_and_only_untouched_ones_can_be_emailed(monkeypatch, box):
    f = Fake()
    assert run(monkeypatch, box, f) == 0
    camp = f.db["campaigns"][0]["id"]
    assert {x["email"] for x in f.db["leads"] if x["where"] == camp} == {"p1@c.com"}
    assert {x["email"] for x in f.db["leads"]} == {f"p{i}@c.com" for i in (1, 2, 3, 4, 9)}
    assert f.posts[-1] == "block-lists-entries/bulk-create"  # after the leads, or they would be dropped
    assert set(f.db["block"]) == {"bad.com", "p3@c.com", "p4@c.com"}
    assert f.db["campaigns"][0]["email_list"] == ["me@x.co"]
    assert next(x for x in f.db["leads"] if x["email"] == "p4@c.com")["lt_interest_status"] == -7
    assert next(x for x in f.db["leads"] if x["email"] == "p2@c.com")["custom_variables"]["old_last_step"] == "0_1_0"


def test_second_run_writes_nothing(monkeypatch, box):
    f = Fake()
    run(monkeypatch, box, f)
    n = len(f.posts)
    assert run(monkeypatch, box, f) == 0 and len(f.posts) == n


@pytest.mark.parametrize("landed", [False, True])
@pytest.mark.parametrize("k", range(1, 10))
def test_cut_off_anywhere_then_resumed_gives_the_same_result(monkeypatch, box, k, landed):
    f = Fake(die_after=k, landed=landed)
    with pytest.raises(RuntimeError):
        run(monkeypatch, box, f)
    f.die = None
    assert run(monkeypatch, box, f) == 0
    assert len(f.db["leads"]) == 5 and len(f.db["campaigns"]) == 1 and len(f.db["lead-lists"]) == 2
    assert len(f.db["custom-tags"]) == len(f.db["lead-labels"]) == 1


def step(*bodies, subject=""):
    return {"type": "email", "delay": 3, "variants": [{"subject": subject, "body": b} for b in bodies]}


def mid(i, n, **k):
    return lead(i, timestamp_last_contact="t", status_summary={"lastStep": {"stepID": f"0_{n - 1}_0"}}, **k)


@pytest.fixture
def midbox(box):
    """Active 3-email campaign: p2/p5 got 1 email (two senders), p6 got 2, p7 all 3, p8 replied, p10 blocklisted."""
    d = box / "data"
    seq = [{"steps": [step("one", subject="S"), step("on the {{RANDOM|message|email|note|offer}} below. two", "two b"), step("three")]}]
    im.write(d / "campaigns.jsonl", [{"id": "c1", "name": "C", "status": 1, "campaign_schedule": {}, "sequences": seq, "email_tag_list": ["t1"]}])
    im.write(d / "leads/c1.jsonl", [lead(1), mid(2, 1), mid(5, 1), mid(6, 2), mid(7, 3), mid(8, 1, email_reply_count=1),
                                    {**mid(10, 1), "email": "a@bad.com"}, mid(11, 1)])
    im.write(d / "accounts.jsonl", [{"email": "me@x.co", "first_name": "Me", "last_name": "X"}, {"email": "erin@x.co", "first_name": "Erin", "last_name": "M"}])
    odd = "{{RANDOM | list for {algo} | new site soon}}"
    im.write(d / "emails/c1.jsonl", [
        {"ue_type": 1, "lead": e, "eaccount": a, "subject": s, "timestamp_email": t} for e, a, s, t in (
            ("P2@c.com", "me@x.co", "hello p2", "1"), ("p5@c.com", "erin@x.co", odd, "1"), ("p6@c.com", "me@x.co", "Re: hello p6", "2"),
            ("p6@c.com", "me@x.co", "hello p6", "1"), ("p7@c.com", "me@x.co", "x", "1"), ("p8@c.com", "me@x.co", "x", "1"), ("a@bad.com", "me@x.co", "x", "1"))])
    return box


def test_followup_drafts_hold_only_the_owed_emails(monkeypatch, midbox):
    f = Fake()
    f.db["accounts"].append({"id": "erin@x.co", "email": "erin@x.co"})
    assert run(monkeypatch, midbox, f) == 0
    camps = {x["name"]: x for x in f.db["campaigns"]}
    assert set(camps) == {"C", "C | follow-up after email 1 | Me X", "C | follow-up after email 1 | Erin M", "C | follow-up after email 2 | Me X"}
    who = {n: {x["email"]: x["custom_variables"].get("old_subject") for x in f.db["leads"] if x["where"] == c["id"]} for n, c in camps.items()}
    assert who == {"C": {"p1@c.com": None}, "C | follow-up after email 1 | Me X": {"p2@c.com": "hello p2"},
                   "C | follow-up after email 1 | Erin M": {"p5@c.com": "new site soon"}, "C | follow-up after email 2 | Me X": {"p6@c.com": "hello p6"}}
    one, two = (camps[f"C | follow-up after email {n} | Me X"] for n in (1, 2))
    copy = lambda c: [[(v["subject"], v["body"]) for v in s["variants"]] for s in c["sequences"][0]["steps"]]
    assert copy(one) == [[("{{old_subject}}", "on the {{RANDOM|message|email|note|offer}} I sent you. two"), ("{{old_subject}}", "two b")], [("", "three")]]
    assert copy(two) == [[("{{old_subject}}", "three")]]
    assert "below" in camps["C"]["sequences"][0]["steps"][1]["variants"][0]["body"]  # the original stays as it was
    assert camps["C | follow-up after email 1 | Erin M"]["email_list"] == ["erin@x.co"]
    # everyone lands once: finished, replied, blocklisted and unknown-subject people stay in history
    assert sorted(x["email"] for x in f.db["leads"]) == sorted(["a@bad.com", *(f"p{i}@c.com" for i in (1, 2, 5, 6, 7, 8, 9, 11))])
    n = len(f.posts)
    assert run(monkeypatch, midbox, f) == 0 and len(f.posts) == n


def test_tag_links_the_list_skips_are_still_exported():
    link = lambda r, k: {"id": f"m-{r}", "tag_id": "t1", "resource_type": k, "resource_id": r}

    class Fake:
        readable = True

        def all(self, path, **q):
            if path == "custom-tag-mappings":  # the plain list leaves out a@x.com and c2
                return [link(q["resource_ids"], 2 if q["resource_ids"] == "c2" else 1)] * self.readable if q else [link("b@x.com", 1)]
            return [{"email": "a@x.com"}, {"email": "b@x.com"}] if path == "accounts" else [{"id": "c2"}]

    c = Fake()
    assert {m["resource_id"] for m in im.tag_links(c, [{"id": "t1"}])} == {"a@x.com", "b@x.com", "c2"}
    c.readable = False
    with pytest.raises(RuntimeError, match="cannot be read"):
        im.tag_links(c, [{"id": "t1"}])


def test_by_campaign_keeps_each_campaign_apart(midbox):
    d = midbox / "data"
    im.write(d / "campaigns.jsonl", [*im.read(d / "campaigns.jsonl"), {"id": "c2", "name": "C/2", "status": 0, "sequences": [{"steps": [step("other", subject="T")]}]}])
    im.write(d / "leads/c1.jsonl", [{**x, "campaign": "c1"} for x in im.read(d / "leads/c1.jsonl")])
    im.write(d / "leads/c2.jsonl", [lead(20, campaign="c2")])
    for _ in range(2):  # a re-run gives the same folders
        assert im.cmd_by_campaign(ns(midbox)) == 0
        out = midbox / "by_campaign"
        assert {x.name for x in out.iterdir()} == {"C", "C-2", "_all_campaigns.csv"}
        goes = lambda n: {r["email"]: r["on_import_goes_to"] for r in csv.DictReader((out / n / "leads.csv").open(encoding="utf-8-sig"))}
        assert goes("C-2") == {"p20@c.com": "this campaign, starts at email 1"}
        c = goes("C")
        assert len(c) == 8 and c["p1@c.com"].startswith("this campaign") and c["p2@c.com"] == "C | follow-up after email 1 | Me X"
        assert c["p8@c.com"] == c["a@bad.com"] == "list: C | history (not emailed again)"
        assert "other" in (out / "C-2/email_copies.html").read_text() and "other" not in (out / "C/email_copies.html").read_text()


def test_by_campaign_refuses_a_lead_from_another_campaign(midbox):
    d = midbox / "data"
    im.write(d / "leads/c1.jsonl", [lead(1, campaign="c2")])
    with pytest.raises(SystemExit, match="belongs to another campaign"):
        im.cmd_by_campaign(ns(midbox))


def test_paused_export_needs_the_earlier_one(monkeypatch, midbox, tmp_path_factory, capsys):
    early = tmp_path_factory.mktemp("early")
    rows = im.read(midbox / "data/campaigns.jsonl")
    im.write(early / "data/campaigns.jsonl", rows)
    im.write(midbox / "data/campaigns.jsonl", [{**rows[0], "status": 2}])
    monkeypatch.setattr(im, "Client", lambda env: pytest.fail("client opened"))
    with pytest.raises(SystemExit, match="active-from"):
        im.cmd_restore(ns(midbox, apply=True, no_followups=False))
    assert im.cmd_restore(ns(midbox, no_followups=False, active_from=early)) == 0
    assert "'followup_drafts': 3" in capsys.readouterr().out


class Source:
    """Source workspace for verify: one campaign, one inbox."""

    def __init__(self, leads, mails, sent):
        self.leads, self.mails, self.sent = leads, mails, sent

    def call(self, method, path, **kw):
        return [{"campaign_id": "c1", "leads_count": len(self.leads), "emails_sent_count": self.sent}]

    def all(self, path, limit=100, **q):
        return {"leads/list": self.leads if q.get("campaign") == "c1" else [], "emails": self.mails}.get(path, [])


@pytest.mark.parametrize("case,code", [("same", 0), ("lead missing", 1), ("mail missing", 1), ("body differs", 1), ("counter higher", 3)])
def test_verify_catches_each_gap(monkeypatch, tmp_path, case, code):
    d = tmp_path / "data"
    camp = {"id": "c1", "name": "C"}
    sc = {"campaigns": [camp], "accounts": [{"email": "me@x.co"}], "tags": [], "mappings": []}
    d.mkdir()
    (d / "meta.json").write_text(json.dumps({**sc, "started": "2026-12-29"}))
    leads = [lead(1, timestamp_created="2026-01-01"), lead(2, timestamp_created="2026-01-01")]
    mails = [{"id": f"m{i}", "ue_type": 1, "campaign_id": "c1", "body": "b", "timestamp_created": "2026-01-01"} for i in (1, 2)]
    im.write(d / "leads/c1.jsonl", leads[:1] if case == "lead missing" else leads)
    kept = mails[:1] if case == "mail missing" else [{**m, "body": "cut"} for m in mails] if case == "body differs" else mails
    im.write(d / "emails/c1.jsonl", kept)
    im.write(d / "inbox_emails/me@x.co.jsonl", kept)
    monkeypatch.setattr(im, "Client", lambda env: Source(leads, mails, 5 if case == "counter higher" else 2))
    monkeypatch.setattr(im, "scope", lambda c: sc)
    assert im.cmd_verify(argparse.Namespace(dir=tmp_path)) == code


def test_missing_lead_is_reported(monkeypatch, box, capsys):
    f = Fake()
    f.db["block"] = ["p2@c.com"]
    assert run(monkeypatch, box, f) == 1
    assert "p2@c.com" in capsys.readouterr().out


def test_archive_round_trip_and_damage(box):
    a = argparse.Namespace(dir=box, apply=False, parts=None)
    assert im.cmd_pack(a) == 0 and im.cmd_check_archive(a) == 0
    p = next((box / "parts").glob("*.000"))
    b = bytearray(p.read_bytes())
    b[50] ^= 1
    p.write_bytes(bytes(b))
    with pytest.raises(SystemExit, match="hash differs"):
        im.cmd_check_archive(a)


def test_pull_resumes_without_loss_or_repeat(tmp_path):
    pages = {None: ([{"id": 1}, {"id": 2}], "a"), "a": ([{"id": 3}], "b"), "b": ([{"id": 4}], None)}

    class C:
        broke = False

        def pages(self, path, query, limit=100, cursor=None):
            while True:
                if cursor == "b" and not self.broke:
                    self.broke = True
                    raise RuntimeError("cut")
                items, nxt = pages[cursor]
                yield items, nxt
                if not nxt:
                    return
                cursor = nxt
    c, p = C(), tmp_path / "x.jsonl"
    with pytest.raises(RuntimeError):
        im.pull(c, p, "emails", {})
    assert not p.exists()
    assert im.pull(c, p, "emails", {}) == 4 and [r["id"] for r in im.read(p)] == [1, 2, 3, 4]


class Live:
    """A workspace whose campaigns can be paused and switched on, and whose inboxes can be deleted."""

    def __init__(self, ws, status, inboxes=("me@x.co",), senders=("me@x.co",)):
        self.ws, self.status, self.boxes, self.senders, self.log = ws, dict(status), list(inboxes), list(senders), []
        self.room, self.stuck = 25000, False

    def call(self, method, path, json=None, params=None):
        if path == "workspaces/current":
            return {"id": self.ws}
        if path == "workspace-billing/plan-details":
            return {"subscriptions": {"outreach": {"total_lead_limit": self.room, "current_lead_count": 0}, "crm": {"total_lead_limit": None}}}
        if path == "campaigns/analytics":
            return [{"campaign_id": i, "leads_count": 10} for i in self.status]
        if method == "GET":
            i = path.split("/")[1]
            return {"id": i, "name": i, "status": self.status[i], "email_list": self.senders}
        self.log.append((method, path))
        if method == "DELETE":
            self.boxes.remove(path.split("/", 1)[1])
        elif not self.stuck:
            _, i, verb = path.split("/")
            self.status[i] = {"pause": 2, "activate": 1}[verb]
        return {}

    def all(self, path, limit=100, **q):
        return [{"email": e, "status": 1} for e in self.boxes]


def wire(monkeypatch, src, new):
    monkeypatch.setattr(im, "Client", lambda env: {"INSTANTLY_API_KEY": src, "INSTANTLY_NEW_API_KEY": new}[env])
    monkeypatch.setattr(im, "scope", lambda c: {"campaigns": [{"id": i} for i in src.status]})


def test_pause_records_what_was_active_then_pauses(monkeypatch, tmp_path):
    src, new = Live("old", {"a": 1, "b": 3, "c": 0, "d": -1}), Live("new", {})
    wire(monkeypatch, src, new)
    assert im.cmd_pause(ns(tmp_path)) == 0 and src.log == [] and not (tmp_path / "data").exists()
    assert im.cmd_pause(ns(tmp_path, apply=True)) == 0
    assert src.status == {"a": 2, "b": 3, "c": 0, "d": 2} and new.log == []
    assert im.cmd_pause(ns(tmp_path, apply=True)) == 0  # a second run must not overwrite the record with "none active"
    assert json.loads((tmp_path / "data/paused.json").read_text())["active"] == ["a", "d"]


@pytest.mark.parametrize("case", ["same account", "small plan", "old export"])
def test_pause_stops_before_touching_anything(monkeypatch, tmp_path, case):
    src, new = Live("old", {"a": 1}), Live("old" if case == "same account" else "new", {})
    new.room = 5 if case == "small plan" else 25000
    if case == "old export":
        (tmp_path / "data").mkdir()
        (tmp_path / "data/meta.json").write_text("{}")
    wire(monkeypatch, src, new)
    with pytest.raises(SystemExit):
        im.cmd_pause(ns(tmp_path, apply=True))
    assert src.log == []


def test_pause_reports_a_campaign_that_keeps_running(monkeypatch, tmp_path):
    src = Live("old", {"a": 1})
    src.stuck = True
    wire(monkeypatch, src, Live("new", {}))
    assert im.cmd_pause(ns(tmp_path, apply=True)) == 1


@pytest.fixture
def moved(midbox):
    """midbox after pause, verify and a clean restore."""
    _, drafts, _, _, _, active = im.plan_restore(ns(midbox, no_followups=False))
    assert active and drafts
    camps = {**{i: f"new-{i}" for i in [x["id"] for x in im.read(midbox / "data/campaigns.jsonl")]}, **{x["id"]: f"fu{n}" for n, x in enumerate(drafts)}}
    (midbox / "restore_state.json").write_text(json.dumps({"target": "new", "campaigns": camps, "leads_checked": True}))
    (midbox / "verify_report.json").write_text(json.dumps({"problems": []}))
    at = lambda days: (midbox / "data/paused.json").write_text(json.dumps(  # noqa: E731
        {"at": (im.datetime.now(im.timezone.utc) - im.timedelta(days=days)).isoformat(), "source": "old", "active": sorted(active)}))
    at(0)
    boxes = [x["email"] for x in im.read(midbox / "data/accounts.jsonl")]
    return midbox, at, boxes, {i: 2 for i in active}, {v: 0 for v in camps.values()}


def test_go_live_starts_campaigns_now_and_followups_after_three_days(monkeypatch, moved):
    box, at, boxes, old, drafts = moved
    src, new = Live("old", old), Live("new", drafts, boxes, boxes)
    wire(monkeypatch, src, new)
    assert im.cmd_go_live(ns(box, without=None)) == 0 and new.log == []
    assert im.cmd_go_live(ns(box, apply=True, without=None)) == 0
    assert not any(v for k, v in new.status.items() if k.startswith("fu"))
    first = len(new.log)
    at(3.1)
    assert im.cmd_go_live(ns(box, apply=True, without=None)) == 0
    assert all(v == 1 for k, v in new.status.items() if k.startswith("fu"))
    assert len(new.log) - first == sum(k.startswith("fu") for k in drafts) and src.log == []  # nothing switched on twice


@pytest.mark.parametrize("case", ["old still on", "inbox missing", "leads unproven", "wrong old key", "wrong new key"])
def test_go_live_refuses(monkeypatch, moved, case):
    box, at, boxes, old, drafts = moved
    at(9)
    src = Live("other" if case == "wrong old key" else "old", {k: 1 for k in old} if case == "old still on" else old)
    new = Live("other" if case == "wrong new key" else "new", drafts, boxes[1:] if case == "inbox missing" else boxes, boxes)
    if case == "leads unproven":
        st = json.loads((box / "restore_state.json").read_text())
        (box / "restore_state.json").write_text(json.dumps({**st, "leads_checked": False}))
    wire(monkeypatch, src, new)
    with pytest.raises(SystemExit):
        im.cmd_go_live(ns(box, apply=True, without=None))
    assert new.log == []


def test_release_deletes_only_the_moved_inboxes(monkeypatch, moved):
    box, _, boxes, old, drafts = moved
    src, new = Live("old", old, [*boxes, "siva@y.co"]), Live("new", drafts, boxes)
    wire(monkeypatch, src, new)
    assert im.cmd_release(ns(box)) == 0 and src.log == []
    assert im.cmd_release(ns(box, apply=True)) == 0
    assert src.boxes == ["siva@y.co"] and new.log == []
    (box / "verify_report.json").write_text(json.dumps({"problems": ["leads c1: 1 missing"]}))
    with pytest.raises(SystemExit, match="verify"):
        im.cmd_release(ns(box, apply=True))


def test_restore_stops_on_a_small_plan(monkeypatch, box):
    f = Fake()
    f.room = 2
    with pytest.raises(SystemExit, match="upgrade"):
        run(monkeypatch, box, f)
    assert f.posts == []
