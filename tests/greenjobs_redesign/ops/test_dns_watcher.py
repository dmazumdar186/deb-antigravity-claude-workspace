"""DNS watcher: notifies Diana once per domain, alerts on MX/SPF drift (fail loud), never notifies on a lookup failure."""

from __future__ import annotations

import json

import pytest

import common as C
import dns_watcher as W
import notify as N
from conftest import FakeDNS, zones_from_inventory


def outbox(tmp_path):
    return C.read_jsonl(tmp_path / "outbox.jsonl")


def test_ten_domains_and_the_wrong_name_is_not_watched():
    assert (
        len(C.DOMAINS) == 10
        and "renewableenergyjobsuk.com" in C.DOMAINS
        and "renewablejobsuk.com" not in C.DOMAINS
    )


def test_before_the_move_nothing_is_sent(tmp_path):
    out = W.run(tmp_path, FakeDNS(zones_from_inventory()))
    assert not out["loud"] and outbox(tmp_path) == []
    assert all(s["status"] == "pending" for s in out["state"]["domains"].values())


def test_moved_domain_notifies_diana_once_and_never_again(tmp_path):
    dns = FakeDNS(zones_from_inventory(on_cloudflare={"ecologyjobsuk.com"}))
    W.run(tmp_path, dns)
    W.run(tmp_path, dns)
    W.run(tmp_path, dns)
    drafts = [r for r in outbox(tmp_path) if r["key"].startswith("dns-done:")]
    assert [d["key"] for d in drafts] == ["dns-done:ecologyjobsuk.com"]
    assert drafts[0]["to_env"] == "DIANA_EMAIL" and drafts[0]["mode"] == "dry_run"
    assert (
        "ecologyjobsuk.com" in drafts[0]["subject"]
        and "mail is unaffected" in drafts[0]["body"]
    )
    st = C.read_json(tmp_path / "dns_state.json")["domains"]["ecologyjobsuk.com"]
    assert st["status"] == "moved" and st["notified_at"]


def test_state_file_loss_still_does_not_renotify(tmp_path):
    dns = FakeDNS(zones_from_inventory(on_cloudflare={"greenjobs.ie"}))
    W.run(tmp_path, dns)
    (tmp_path / "dns_state.json").unlink()  # the outbox ledger is the second guard
    W.run(tmp_path, dns)
    assert sum(r["key"] == "dns-done:greenjobs.ie" for r in outbox(tmp_path)) == 1


def test_mx_drift_alerts_operator_fails_loud_and_blocks_diana(tmp_path):
    zones = zones_from_inventory(on_cloudflare={"greenjobs.co.uk"})
    zones["greenjobs.co.uk"]["mx"] = [
        "10 route1.mx.cloudflare.net."
    ]  # mail moved by mistake
    out = W.run(tmp_path, FakeDNS(zones))
    assert out["loud"] is True
    rows = outbox(tmp_path)
    assert [r["key"].split(":")[0] for r in rows] == ["mail-drift"]
    assert (
        rows[0]["to_env"] == "OPS_ALERT_EMAIL"
        and "route1.mx.cloudflare.net" in rows[0]["body"]
    )


def test_same_drift_alerts_once_new_drift_alerts_again(tmp_path):
    zones = zones_from_inventory()
    zones["greenjobs.ie"]["txt"] = ['"v=spf1 -all"']
    W.run(tmp_path, FakeDNS(zones))
    W.run(tmp_path, FakeDNS(zones))
    zones["greenjobs.ie"]["txt"] = ['"v=spf1 include:_spf.example -all"']
    W.run(tmp_path, FakeDNS(zones))
    assert (
        sum(r["key"].startswith("mail-drift:greenjobs.ie") for r in outbox(tmp_path))
        == 2
    )


def test_main_exits_2_on_drift(tmp_path, monkeypatch):
    zones = zones_from_inventory()
    zones["solarjobsuk.com"]["mx"] = []
    monkeypatch.setattr(C, "http_get", FakeDNS(zones))
    monkeypatch.setattr(W.C, "http_get", C.http_get)
    assert W.main(["--state-dir", str(tmp_path)]) == 2


def test_lookup_failure_is_unknown_not_moved_and_alerts_after_a_streak(tmp_path):
    dns = FakeDNS(
        zones_from_inventory(on_cloudflare={"windjobsuk.com"}), fail={"windjobsuk.com"}
    )
    for _ in range(W.LOOKUP_FAIL_ALERT_AFTER - 1):
        out = W.run(tmp_path, dns)
        assert not out["loud"]
    out = W.run(tmp_path, dns)
    out = W.run(tmp_path, dns)
    keys = [r["key"] for r in outbox(tmp_path)]
    assert (
        sum(k.startswith("lookup-fail:windjobsuk.com") for k in keys) == 1
        and out["loud"]
    )
    assert not any(k.startswith("dns-done") for k in keys)


def test_sending_is_hard_disabled_in_the_notifier(tmp_path, monkeypatch):
    """Operator rule 2026-11-26: nothing is ever sent by code, even with every key and an approval."""
    for v, x in (("RESEND_API_KEY", "re_test"), ("OPS_MAIL_FROM", "a@example.test"), ("DIANA_EMAIL", "d@example.test")):
        monkeypatch.setenv(v, x)
    posts = []
    with pytest.raises(N.SendingDisabled, match="operator rule 2026-11-26"):
        N.Notifier(tmp_path, send=True, post=lambda p, k: posts.append(p) or (200, ""))
    assert posts == [] and not (tmp_path / "cost_ledger.jsonl").exists()


@pytest.mark.parametrize(
    "mod,args",
    [("dns_watcher", ["--send"]), ("dns_watcher", ["--parity", "--send"]), ("uptime_probe", ["--live", "--send"]), ("metrics", ["--send"])],
)
def test_send_flag_exits_3_before_any_network(mod, args, tmp_path, monkeypatch, capsys):
    import importlib

    m = importlib.import_module(mod)

    def boom(*a, **k):
        raise AssertionError("network touched after --send")

    monkeypatch.setattr(C, "http_get", boom)
    if hasattr(m, "_live_get"):
        monkeypatch.setattr(m, "_live_get", boom)
    assert m.main(args) == N.SEND_REFUSED_EXIT
    assert "disabled by operator rule 2026-11-26" in capsys.readouterr().err


def test_dry_run_still_drafts_locally(tmp_path):
    W.run(tmp_path, FakeDNS(zones_from_inventory(on_cloudflare={"greenjobs.ie"})))
    rows = outbox(tmp_path)
    assert rows and all(r["mode"] == "dry_run" for r in rows)
