"""Switch-day scripts (floor walk 1 Dec): dns_flip.py (row 7), pages_domains.py (row 7 step 1), release_ledger_r2.py.

Offline: a fake Cloudflare API in memory; no network, no token.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(
    0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy")
)
import dns_flip  # noqa: E402
import pages_domains  # noqa: E402
import release_ledger_r2  # noqa: E402

ACCT = dns_flip.ACCOUNT_ID
ENV = {"CLOUDFLARE_API_TOKEN": "t" * 40, "CLOUDFLARE_ACCOUNT_ID": ACCT}


class FakeCF:
    def __init__(
        self,
        refuse_type_change: bool = False,
        pages_writes_dns: bool = False,
        other_account: bool = False,
    ):
        self.zones = {
            "greenjobs.ie": {
                "id": "zie",
                "name": "greenjobs.ie",
                "account": {"id": "other" if other_account else ACCT},
            },
            "greenjobs.co.uk": {
                "id": "zuk",
                "name": "greenjobs.co.uk",
                "account": {"id": ACCT},
            },
        }
        self.recs = {"zie": [], "zuk": []}
        n = 0
        for zid, z, strat in (
            ("zie", "greenjobs.ie", "www-greenjobs-ie.cname.strategiesuk.net"),
            ("zuk", "greenjobs.co.uk", "www-greenjobs-co-uk.cname.strategiesuk.net"),
        ):
            for t, name, content in (
                ("A", z, "212.250.3.80"),
                ("CNAME", f"www.{z}", strat),
                ("MX", z, "filter1.example"),
                ("TXT", z, "v=spf1 -all"),
                ("A", f"mail.{z}", "185.43.232.13"),
                ("TXT", f"send.{z}", "v=spf1 include:x -all"),
            ):
                n += 1
                self.recs[zid].append(
                    {
                        "id": f"r{n}",
                        "type": t,
                        "name": name,
                        "content": content,
                        "proxied": False,
                        "ttl": 300,
                        "zone_name": z,
                    }
                )
        self.domains = {"greenjobs-ie": [], "greenjobs-uk": []}
        self.calls: list[tuple[str, str]] = []
        self.refuse_type_change = refuse_type_change
        self.pages_writes_dns = pages_writes_dns

    def __call__(self, method, path, body=None):
        self.calls.append((method, path))
        p, _, q = path.partition("?")
        qs = dict(x.split("=", 1) for x in q.split("&") if x)
        page = {"success": True, "result_info": {"total_pages": 1}}
        if p == "/zones" and method == "GET":
            return {
                **page,
                "result": (
                    [self.zones[qs["name"]]] if qs.get("name") in self.zones else []
                ),
            }
        parts = p.strip("/").split("/")
        if parts[0] == "zones":
            zid, recs = parts[1], self.recs[parts[1]]
            if method == "GET":
                rs = [r for r in recs if "name" not in qs or r["name"] == qs["name"]]
                return {**page, "result": copy.deepcopy(rs)}
            if method == "POST":
                if body["type"] == "CNAME" and any(
                    r["name"] == body["name"] and r["type"] in dns_flip.WEB_TYPES
                    for r in recs
                ):
                    return {
                        "success": False,
                        "errors": [{"code": 81053, "message": "record already exists"}],
                    }
                recs.append(
                    {
                        **body,
                        "id": f"new{len(self.calls)}",
                        "zone_name": recs[0]["zone_name"],
                    }
                )
                return {"success": True, "result": {}}
            rid = parts[3]
            r = next(x for x in recs if x["id"] == rid)
            if method == "DELETE":
                recs.remove(r)
                return {"success": True, "result": {"id": rid}}
            if method == "PUT":
                if self.refuse_type_change and r["type"] != body["type"]:
                    return {
                        "success": False,
                        "errors": [{"code": 9000, "message": "type change"}],
                    }
                r.update(body)
                return {"success": True, "result": r}
        if parts[0] == "accounts" and parts[2] == "pages":
            proj = parts[4]
            if method == "GET":
                return {
                    **page,
                    "result": [
                        {"name": d, "status": "pending"} for d in self.domains[proj]
                    ],
                }
            if method == "POST":
                if body["name"] in self.domains[proj]:
                    return {
                        "success": False,
                        "errors": [
                            {"code": 8000018, "message": "Domain already exists"}
                        ],
                    }
                self.domains[proj].append(body["name"])
                if self.pages_writes_dns:
                    zid = "zie" if proj == "greenjobs-ie" else "zuk"
                    for r in self.recs[zid]:
                        if (
                            r["name"] == body["name"]
                            and r["type"] in dns_flip.WEB_TYPES
                        ):
                            r.update(
                                type="CNAME", content=f"{proj}.pages.dev", proxied=True
                            )
                return {"success": True, "result": {}}
        raise AssertionError(f"unexpected call {method} {path}")

    def writes(self):
        return [c for c in self.calls if c[0] != "GET"]


def web(cf, zid):
    return [
        r
        for r in cf.recs[zid]
        if r["type"] in dns_flip.WEB_TYPES
        and r["name"]
        in (
            "greenjobs.ie",
            "www.greenjobs.ie",
            "greenjobs.co.uk",
            "www.greenjobs.co.uk",
        )
    ]


def others(cf):
    return [
        copy.deepcopy(r)
        for z in cf.recs.values()
        for r in z
        if r not in web(cf, "zie") + web(cf, "zuk")
    ]


# ── dns_flip ────────────────────────────────────────────────────────────────


def test_dry_run_is_get_only_and_plans_four_writes(capsys):
    cf = FakeCF()
    assert dns_flip.main([], api=cf, environ=ENV) == 0
    out = capsys.readouterr().out
    assert cf.writes() == []
    assert out.count("writes planned: 2") == 2 and "spend: 0.00" in out


def test_execute_flips_only_web_records_reads_back_and_is_idempotent(capsys):
    cf = FakeCF()
    before_other = others(cf)
    assert dns_flip.main(["--execute"], api=cf, environ=ENV) == 0
    for zid, tgt in (
        ("zie", "greenjobs-ie.pages.dev"),
        ("zuk", "greenjobs-uk.pages.dev"),
    ):
        w = web(cf, zid)
        assert len(w) == 2 and all(
            r["type"] == "CNAME"
            and r["content"] == tgt
            and r["proxied"] is True
            and r["ttl"] == 1
            for r in w
        )
    assert others(cf) == before_other  # MX, TXT, mail., send. untouched
    out = capsys.readouterr().out
    assert "read-back other records (MX/TXT/mail/send/alerts/...): unchanged" in out
    import re as _re  # row 8b's T7 fallback: one flip-time line per zone, before its first write
    stamps = _re.findall(r"^flip-time (\S+): (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)$", out, flags=_re.M)
    assert [z for z, _ in stamps] == ["greenjobs.ie", "greenjobs.co.uk"]
    assert out.index("flip-time greenjobs.ie") < out.index("  ok: ")
    n = len(cf.writes())
    assert dns_flip.main(["--execute"], api=cf, environ=ENV) == 0
    assert (
        len(cf.writes()) == n
        and (rerun := capsys.readouterr().out).count("writes planned: 0") == 2
        and "flip-time" not in rerun  # nothing written: no flip time
    )


def test_one_zone_only():
    cf = FakeCF()
    assert (
        dns_flip.main(["--zone", "greenjobs.ie", "--execute"], api=cf, environ=ENV) == 0
    )
    assert all(r["proxied"] for r in web(cf, "zie")) and not any(
        r["proxied"] for r in web(cf, "zuk")
    )


def test_second_apex_a_is_deleted_first_and_type_change_refusal_falls_back():
    cf = FakeCF(refuse_type_change=True)
    cf.recs["zie"].append(
        {
            "id": "x2",
            "type": "A",
            "name": "greenjobs.ie",
            "content": "64.253.47.65",
            "proxied": False,
            "ttl": 300,
        }
    )
    assert (
        dns_flip.main(["--zone", "greenjobs.ie", "--execute"], api=cf, environ=ENV) == 0
    )
    apex = [r for r in web(cf, "zie") if r["name"] == "greenjobs.ie"]
    assert len(apex) == 1 and apex[0]["type"] == "CNAME" and apex[0]["proxied"]


def test_plan_refuses_a_non_web_record():
    with pytest.raises(dns_flip.Gate):
        dns_flip.plan_name(
            [{"id": "m", "type": "MX", "name": "greenjobs.ie"}], "greenjobs.ie", "t"
        )
    with pytest.raises(dns_flip.Gate):
        dns_flip.plan_name(
            [{"id": "m", "type": "A", "name": "mail.greenjobs.ie"}], "greenjobs.ie", "t"
        )


def test_gates_exit_2_without_writes(capsys):
    cf = FakeCF(other_account=True)
    assert dns_flip.main(["--execute"], api=cf, environ=ENV) == 2 and cf.writes() == []
    assert (
        dns_flip.main([], api=FakeCF(), environ={**ENV, "CLOUDFLARE_ACCOUNT_ID": "abc"})
        == 2
    )
    assert dns_flip.main([], environ={"CLOUDFLARE_API_TOKEN": "proxy-injected"}) == 2
    assert "t" * 40 not in capsys.readouterr().err


def test_pagination_is_followed():
    calls = []

    def api(m, p, b=None):
        calls.append(p)
        page = int(p.rsplit("page=", 1)[1])
        return {
            "success": True,
            "result": [{"n": page}],
            "result_info": {"total_pages": 3},
        }

    assert [r["n"] for r in dns_flip.get_all(api, "/zones/z/dns_records")] == [1, 2, 3]


# ── pages_domains ───────────────────────────────────────────────────────────


def test_pages_dry_run_writes_nothing(capsys):
    cf = FakeCF()
    assert pages_domains.main([], api=cf, environ=ENV) == 0 and cf.writes() == []
    assert capsys.readouterr().out.count("plan: POST") == 4


def test_pages_execute_adds_four_reads_back_and_reruns_clean(capsys):
    cf = FakeCF()
    assert pages_domains.main(["--execute"], api=cf, environ=ENV) == 0
    assert sorted(cf.domains["greenjobs-ie"]) == ["greenjobs.ie", "www.greenjobs.ie"]
    assert sorted(cf.domains["greenjobs-uk"]) == [
        "greenjobs.co.uk",
        "www.greenjobs.co.uk",
    ]
    assert not any(
        m != "POST" or "/pages/" not in p for m, p in cf.writes()
    )  # never a DNS write
    n = len(cf.writes())
    assert (
        pages_domains.main(["--execute"], api=cf, environ=ENV) == 0
        and len(cf.writes()) == n
    )


def test_pages_that_rewrite_dns_are_reported_with_exit_3(capsys):
    cf = FakeCF(pages_writes_dns=True)
    assert pages_domains.main(["--execute"], api=cf, environ=ENV) == 3
    assert "DNS CHANGED BY PAGES" in capsys.readouterr().out
    # the flip then converges
    assert dns_flip.main(["--execute"], api=cf, environ=ENV) == 0


def test_pages_exit_3_survives_a_later_project_failure(monkeypatch):
    """Audit 1 Dec: project 1 rewrote DNS (3), project 2 failed (1) -> overall 3, never 1."""
    codes = iter([3, 1])
    monkeypatch.setattr(pages_domains, "run_project", lambda *a, **k: next(codes))
    assert pages_domains.main(["--execute"], api=FakeCF(), environ=ENV) == 3


# ── release_ledger_r2 ───────────────────────────────────────────────────────


def _rec(tmp_path, name, env="staging-gj"):
    tmp_path.mkdir(parents=True, exist_ok=True)
    p = tmp_path / name
    p.write_text(
        json.dumps({"env": env, "sha": "a" * 40, "status": "deployed"}),
        encoding="utf-8",
    )
    return p


class FakeR2:
    def __init__(self):
        self.store: dict[str, bytes] = {}
        self.calls: list[list[str]] = []

    def __call__(self, argv, env):
        self.calls.append(argv)
        assert env["CLOUDFLARE_API_TOKEN"] == "t" * 40 and argv[-1] == "--remote"
        i = argv.index("object")
        op, key, f = argv[i + 1], argv[i + 2], Path(argv[argv.index("--file") + 1])
        if op == "put":
            self.store[key] = f.read_bytes()
        elif key in self.store:
            f.write_bytes(self.store[key])
        else:
            return 1
        return 0


def test_ledger_dry_run_calls_nothing(tmp_path, capsys):
    _rec(tmp_path, "staging_A.json"), _rec(tmp_path, "staging_B.json")
    r2 = FakeR2()
    assert (
        release_ledger_r2.main(["push"], runner=r2, local=tmp_path, environ=ENV) == 0
        and r2.calls == []
    )
    assert "greenjobs-backups/release/staging_A.json" in capsys.readouterr().out


def test_ledger_push_then_pull_round_trips_and_refuses_to_clobber(tmp_path):
    src, dst = tmp_path / "a", tmp_path / "b"
    _rec(src, "staging_A.json"), _rec(src, "staging_B.json")
    r2 = FakeR2()
    assert (
        release_ledger_r2.main(["push", "--execute"], runner=r2, local=src, environ=ENV)
        == 0
    )
    assert set(r2.store) == {
        "greenjobs-backups/release/staging_A.json",
        "greenjobs-backups/release/staging_B.json",
    }
    assert (
        release_ledger_r2.main(["pull", "--execute"], runner=r2, local=dst, environ=ENV)
        == 0
    )
    assert (dst / "staging_A.json").read_bytes() == (
        src / "staging_A.json"
    ).read_bytes()
    assert (
        release_ledger_r2.main(["pull", "--execute"], runner=r2, local=dst, environ=ENV)
        == 0
    )  # idempotent
    (dst / "staging_A.json").write_text(
        '{"env": "staging-gj", "sha": "other"}', encoding="utf-8"
    )
    assert (
        release_ledger_r2.main(
            ["pull", "--execute", "--names", "staging_A.json"],
            runner=r2,
            local=dst,
            environ=ENV,
        )
        == 1
    )
    assert (
        release_ledger_r2.main(
            ["pull", "--execute", "--force", "--names", "staging_A.json"],
            runner=r2,
            local=dst,
            environ=ENV,
        )
        == 0
    )


def test_ledger_push_refuses_missing_or_non_staging(tmp_path):
    r2 = FakeR2()
    assert (
        release_ledger_r2.main(
            ["push", "--execute"], runner=r2, local=tmp_path, environ=ENV
        )
        == 2
    )
    _rec(tmp_path, "staging_A.json", env="production")
    assert (
        release_ledger_r2.main(
            ["push", "--execute", "--names", "staging_A.json"],
            runner=r2,
            local=tmp_path,
            environ=ENV,
        )
        == 2
    )
    assert (
        release_ledger_r2.main(
            ["push", "--names", "../x.json"], runner=r2, local=tmp_path, environ=ENV
        )
        == 2
    )
    assert r2.calls == []
