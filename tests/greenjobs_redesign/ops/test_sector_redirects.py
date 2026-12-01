"""sector_redirects: dry-run plan covers all 16 hosts, a converged account re-runs as a no-op, mail records are never written."""

from __future__ import annotations

import itertools
import json
import urllib.parse

import pytest

import cf_zone_copy as Z
import sector_redirects as S

ACCT = S.ACCOUNT_ID
_ids = itertools.count(1)


def _zone_records(dom: str, apex: bool = True, mx_at_apex: bool = False) -> list[dict]:
    recs = [
        {
            "type": "CNAME",
            "name": f"www.{dom}",
            "content": "www-greenjobs-co-uk.cname.strategiesuk.net",
            "proxied": False,
        },
        {
            "type": "CNAME",
            "name": f"email.{dom}",
            "content": "email.secureserver.net",
            "proxied": False,
        },
        {
            "type": "MX",
            "name": dom,
            "content": dom if mx_at_apex else "smtp.secureserver.net",
            "priority": 0,
        },
        {
            "type": "MX",
            "name": dom,
            "content": "mailstore1.secureserver.net",
            "priority": 10,
        },
        {
            "type": "TXT",
            "name": dom,
            "content": '"v=spf1 mx a include:secureserver.net -all"',
        },
    ]
    if apex:
        recs.append(
            {"type": "A", "name": dom, "content": "212.250.3.80", "proxied": False}
        )
    for r in recs:
        r["id"] = f"r{next(_ids)}"
    return recs


class FakeCF:
    """In-memory Cloudflare API for the endpoints sector_redirects uses; records every write."""

    def __init__(self, **zone_kw):
        self.lists: dict[str, dict] = {}
        self.items: dict[str, list] = {}
        self.entry: dict | None = None
        self.zones = {
            d: {
                "id": f"z{i}",
                "name": d,
                "status": "active",
                "account": {"id": ACCT},
                "recs": _zone_records(
                    d,
                    apex=d not in ("wastejobsuk.com", "waterjobsuk.com"),
                    **zone_kw.get(d, {}),
                ),
            }
            for i, d in enumerate(S.C.SECTOR_DOMAINS)
        }
        self.writes: list[tuple[str, str, dict | None]] = []

    def _zone(self, zid):
        return next(z for z in self.zones.values() if z["id"] == zid)

    def __call__(self, method, url, headers, body, timeout):
        u = urllib.parse.urlparse(url)
        p = u.path.removeprefix("/client/v4")
        q = dict(urllib.parse.parse_qsl(u.query))
        b = json.loads(body) if body else None
        if method != "GET":
            self.writes.append((method, p, b))
        res, info = self.route(method, p, q, b)
        if res == 404:
            return (
                404,
                {},
                json.dumps(
                    {
                        "success": False,
                        "errors": [{"code": 10003, "message": "not found"}],
                    }
                ).encode(),
            )
        return (
            200,
            {},
            json.dumps(
                {"success": True, "result": res, "result_info": info or {}}
            ).encode(),
        )

    def route(self, m, p, q, b):
        parts = p.strip("/").split("/")
        if p == "/user/tokens/verify":
            return {"status": "active"}, None
        if p == "/accounts":
            return [{"id": ACCT, "name": "GreenJobs"}], {"total_pages": 1}
        if p == f"/accounts/{ACCT}/rules/lists":
            if m == "POST":
                lid = f"l{next(_ids)}"
                self.lists[lid] = {**b, "id": lid, "num_items": 0}
                self.items[lid] = []
                return self.lists[lid], None
            return list(self.lists.values()), None
        if p.startswith(f"/accounts/{ACCT}/rules/lists/bulk_operations/"):
            return {"status": "completed"}, None
        if parts[:4] == ["accounts", ACCT, "rules", "lists"] and parts[-1] == "items":
            lid = parts[4]
            if m == "PUT":
                self.items[lid] = [{"id": f"i{next(_ids)}", **i} for i in b]
                self.lists[lid]["num_items"] = len(b)
                return {"operation_id": "op1"}, None
            return self.items[lid], {"cursors": {}}
        if p == f"/accounts/{ACCT}/rulesets/phases/http_request_redirect/entrypoint":
            if m == "PUT":
                self.entry = {
                    "id": "rs1",
                    "rules": [{**r, "id": f"ru{next(_ids)}"} for r in b["rules"]],
                }
                return self.entry, None
            return (self.entry or 404), None
        if parts[:3] == ["accounts", ACCT, "rulesets"] and "rules" in parts:
            if m == "POST":
                self.entry["rules"].append({**b, "id": f"ru{next(_ids)}"})
            else:
                rid = parts[-1]
                self.entry["rules"] = [
                    {**b, "id": rid} if r["id"] == rid else r
                    for r in self.entry["rules"]
                ]
            return self.entry, None
        if p == "/zones":
            z = self.zones.get(q.get("name"))
            return ([{k: v for k, v in z.items() if k != "recs"}] if z else []), None
        if parts[0] == "zones" and parts[2] == "dns_records":
            z = self._zone(parts[1])
            if m == "GET":
                return z["recs"], {"total_pages": 1}
            if m == "POST":
                z["recs"].append({**b, "id": f"r{next(_ids)}"})
            elif m == "PUT":
                z["recs"] = [
                    {**b, "id": parts[3]} if r["id"] == parts[3] else r
                    for r in z["recs"]
                ]
            elif m == "DELETE":
                z["recs"] = [r for r in z["recs"] if r["id"] != parts[3]]
            return {"id": parts[-1]}, None
        raise AssertionError(f"unexpected {m} {p}")


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv(Z.TOKEN_ENV, "test-token")
    monkeypatch.setattr(S, "LEDGER", tmp_path / "ledger.jsonl")
    return tmp_path


def _run(fake, tmp, *args):
    out = tmp / "plan.json"
    rc = S.main(["--plan-out", str(out), *args], transport=fake, sleep=lambda s: None)
    return rc, json.loads(out.read_text())


def test_dry_run_plans_all_16_hosts_and_writes_nothing(env):
    fake = FakeCF()
    rc, plan = _run(fake, env)
    assert rc == 0 and fake.writes == []
    want = S.desired()
    assert len(plan["expected"]) == 16
    assert {e["host"] for e in plan["expected"]} == {
        h for d in S.C.SECTOR_DOMAINS for h in (d, "www." + d)
    }
    for e in plan["expected"]:
        dom = e["host"].removeprefix("www.")
        assert e["location"] == "https://www.greenjobs.co.uk" + S.C.sector_forward_path(
            dom
        )
    assert plan["list"]["action"] == "create" and plan["list"]["items"] == 8
    assert plan["rule"]["action"] == "create_ruleset"
    assert (
        want["rule"]["action_parameters"]["from_list"]["name"] == plan["list"]["name"]
    )
    hosts = {h["host"]: h["action"] for z in plan["zones"] for h in z["hosts"]}
    assert len(hosts) == 16
    assert (
        hosts["wastejobsuk.com"] == "create"
        and hosts["www.windjobsuk.com"] == "overwrite"
    )


def test_live_converges_and_rerun_is_a_noop(env):
    fake = FakeCF()
    rc, _ = _run(fake, env, "--live", "--confirm-account-name", "GreenJobs")
    assert rc == 0 and fake.writes
    for z in fake.zones.values():
        for host in (z["name"], "www." + z["name"]):
            web = [
                r for r in z["recs"] if r["name"] == host and r["type"] in S.WEB_TYPES
            ]
            assert [(r["type"], r["content"], r["proxied"]) for r in web] == [
                ("A", "192.0.2.1", True)
            ]
    assert (
        len(fake.items[next(iter(fake.lists))]) == 8 and len(fake.entry["rules"]) == 1
    )
    n = len(fake.writes)
    rc2, plan2 = _run(fake, env, "--live", "--confirm-account-name", "GreenJobs")
    assert rc2 == 0 and plan2["writes"] == 0 and len(fake.writes) == n


def test_mail_records_are_never_written(env):
    fake = FakeCF()
    before = {
        d: [
            r
            for r in z["recs"]
            if r["type"] not in S.WEB_TYPES or r["name"].startswith("email.")
        ]
        for d, z in fake.zones.items()
    }
    _run(fake, env, "--live", "--confirm-account-name", "GreenJobs")
    for d, z in fake.zones.items():
        assert [
            r
            for r in z["recs"]
            if r["type"] not in S.WEB_TYPES or r["name"].startswith("email.")
        ] == before[d]
    for m, p, b in fake.writes:
        if "/dns_records" in p:
            assert b is None or (
                b["type"] in S.WEB_TYPES
                and b["name"].removeprefix("www.") in S.C.SECTOR_DOMAINS
            )
    for t in ("MX", "TXT", "SRV"):
        with pytest.raises(S.Refused):
            S.assert_web_write(t, "windjobsuk.com", "windjobsuk.com")
    with pytest.raises(S.Refused):
        S.assert_web_write("CNAME", "email.windjobsuk.com", "windjobsuk.com")


def test_refuses_to_proxy_a_host_that_receives_mail(env):
    fake = FakeCF(**{"windjobsuk.com": {"mx_at_apex": True}})
    rc, plan = _run(fake, env)
    assert rc == 1 and any("windjobsuk.com: MX points" in r for r in plan["refused"])
    rc, _ = _run(fake, env, "--live", "--confirm-account-name", "GreenJobs")
    assert rc == 1 and fake.writes == []


def test_live_needs_confirmation_and_ceiling_holds(env):
    with pytest.raises(SystemExit):
        S.main(["--live"], transport=FakeCF())
    fake = FakeCF()
    fake.lists["other"] = {
        "id": "other",
        "name": "legacy",
        "kind": "redirect",
        "num_items": 15,
    }
    rc = S.main(["--plan-out", str(env / "p.json")], transport=fake)
    assert rc == 2 and fake.writes == []
    assert (
        S.main(
            [
                "--live",
                "--confirm-account-name",
                "Wrong",
                "--plan-out",
                str(env / "q.json"),
            ],
            transport=FakeCF(),
        )
        == 2
    )
