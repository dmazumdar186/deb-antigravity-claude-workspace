"""go_live_monitor employer_scope_gap: an account that signs in on site S with no active employer scope on S, but an
employer link on the other site or a company-domain match on S, fires (9 Dec 2026: login linked on .ie only, sign-in on
.co.uk, candidate page shown silently). Offline: SQLite built from the real D1 schema + migrations.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import go_live_monitor as G

REPO = Path(__file__).resolve().parents[3]
D1 = REPO / "deliverables" / "greenjobs_migration_2026-11-06" / "build" / "d1"
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
T = G.iso(NOW - timedelta(hours=1))  # a sign-in inside the window


@pytest.fixture
def con(tmp_path):
    p = tmp_path / "d1.sqlite"
    c = sqlite3.connect(p)
    c.executescript((D1 / "schema.sql").read_text(encoding="utf-8"))
    for m in sorted((D1 / "migrations").glob("*.sql")):
        c.executescript(m.read_text(encoding="utf-8"))
    # employers: a company on both sites (CHM-like), a uk company sharing a domain, a webmail-contact uk employer
    for eid, site, mail in (
        ("emp-ie-1", "ie", "jobs@chm.example"),
        ("emp-uk-1", "uk", "hr@chm.example"),
        ("emp-uk-2", "uk", "Careers@Acme-Wind.example "),
        ("emp-uk-3", "uk", "someone@gmail.com"),
    ):
        c.execute(
            "INSERT INTO employers (id, site, source, source_id, name, name_norm, contact_email, created_at, updated_at)"
            " VALUES (?, ?, 'console', ?, 'Co', 'co', ?, ?, ?)",
            (eid, site, eid, mail, T, T),
        )
    c.commit()
    yield c, G.sqlite_query(p)
    c.close()


def account(
    c, aid: str, email: str, site: str | None = "uk", via_token: bool = False
) -> None:
    c.execute(
        "INSERT INTO accounts (id, email_norm, created_at, updated_at) VALUES (?, ?, ?, ?)",
        (aid, email, T, T),
    )
    if site and via_token:
        c.execute(
            "INSERT INTO account_login_tokens (token_hash, email_hash, account_id, purpose, site, expires_at, used_at,"
            " created_at) VALUES (?, 'h', ?, 'sign_in', ?, ?, ?, ?)",
            (f"tok-{aid}", aid, site, T, T, T),
        )
    elif site:
        c.execute(
            "INSERT INTO account_sessions (session_hash, account_id, site, created_at, expires_at, last_seen_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (f"s-{aid}", aid, site, T, G.iso(NOW + timedelta(days=30)), T),
        )
    c.commit()


def link(
    c, email: str, eid: str, status: str = "active", expires: str | None = None
) -> None:
    c.execute(
        "INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, 'staff', ?, ?)",
        (email, eid, status, expires, T, T),
    )
    c.commit()


def check(q):
    return G.check_employer_scope_gap(q, NOW, None)


def test_a_linked_on_ie_only_signed_in_on_uk_fires(con):
    c, q = con
    account(c, "acct:a", "boss@chm-other.example", "uk")
    link(c, "boss@chm-other.example", "emp-ie-1")
    r = check(q)
    assert r["status"] == G.ALERT and r["count"] == 1
    assert "acct:a@uk" in r["message"] and "other-site emp-ie-1" in r["message"]
    assert (
        "@chm" not in r["message"] and "boss" not in r["message"]
    )  # ids only, never emails


def test_a_also_seen_through_a_used_sign_in_token(con):
    c, q = con
    account(c, "acct:t", "boss2@other.example", "uk", via_token=True)
    link(c, "boss2@other.example", "emp-ie-1")
    assert check(q)["status"] == G.ALERT


def test_b_scope_on_the_sign_in_site_is_quiet(con):
    c, q = con
    account(c, "acct:b", "hr@chm.example", "uk")
    link(c, "hr@chm.example", "emp-ie-1")
    link(c, "hr@chm.example", "emp-uk-1")
    assert check(q) == {**check(q), "status": G.OK, "count": 0}


def test_c_candidate_with_gmail_and_no_employer_is_quiet(con):
    c, q = con
    account(
        c, "acct:c", "jane@gmail.com", "uk"
    )  # emp-uk-3's contact is also gmail: webmail never matches
    account(c, "acct:c2", "joe@yahoo.co.uk", "uk")
    r = check(q)
    assert r["status"] == G.OK and r["count"] == 0


def test_d_same_domain_only_fires(con):
    c, q = con
    account(c, "acct:d", "newhire@acme-wind.example", "uk")
    r = check(q)
    assert r["status"] == G.ALERT and r["count"] == 1
    assert (
        "acct:d@uk" in r["message"]
        and "same-domain emp-uk-2" in r["message"]
        and "other-site -" in r["message"]
    )


@pytest.mark.parametrize(
    "status,expires",
    [
        ("disabled", None),
        ("active", G.iso(NOW - timedelta(minutes=1))),
        ("active", G.iso(NOW)),
    ],
)
def test_e_expired_or_disabled_scope_on_s_counts_as_none(con, status, expires):
    c, q = con
    account(c, "acct:e", "hr@chm.example", "uk")
    link(c, "hr@chm.example", "emp-uk-1", status, expires)  # dead scope on uk
    link(c, "hr@chm.example", "emp-ie-1")  # live on ie
    r = check(q)
    assert (
        r["status"] == G.ALERT
        and "acct:e@uk" in r["message"]
        and "emp-ie-1" in r["message"]
    )
    assert "emp-uk-1" in r["message"]  # also a same-domain match on uk, by its id


def test_future_expiry_on_s_is_a_live_scope(con):
    c, q = con
    account(c, "acct:f", "hr@chm.example", "uk")
    link(c, "hr@chm.example", "emp-uk-1", "active", G.iso(NOW + timedelta(days=1)))
    assert check(q)["status"] == G.OK


def test_sign_in_outside_the_window_is_ignored(con):
    c, q = con
    account(c, "acct:g", "boss@x.example", "uk")
    link(c, "boss@x.example", "emp-ie-1")
    assert (
        G.check_employer_scope_gap(q, NOW, NOW - timedelta(minutes=30))["status"]
        == G.OK
    )
    # a stale mark older than 24 h falls back to the 24 h lookback
    assert (
        G.check_employer_scope_gap(q, NOW, NOW - timedelta(days=5))["status"] == G.ALERT
    )


def test_cap_is_stated(con, monkeypatch):
    c, q = con
    monkeypatch.setattr(G, "SCOPE_MAX_ROWS", 2)
    for i in range(4):
        account(c, f"acct:k{i}", f"b{i}@k.example", "uk")
        link(c, f"b{i}@k.example", "emp-ie-1")
    r = check(q)
    assert r["count"] == 2 and "capped at 2 rows read" in r["message"]


def test_sql_is_a_single_select():
    sql, _ = G.employer_scope_sql()
    assert G.assert_select(sql)


def test_run_reports_and_window_advances_only_when_seen(con, tmp_path, capsys):
    c, q = con
    account(c, "acct:a", "boss@chm-other.example", "uk")
    link(c, "boss@chm-other.example", "emp-ie-1")
    args = dict(
        setup_error=None,
        now=NOW,
        state_dir=tmp_path,
        known=set(),
        switch_at=NOW - timedelta(days=6),
        heartbeat_h=24.0,
        window_h=2.0,
        jump=5,
        send=False,
        cert_hosts=[],
    )
    s1, code = G.run(q, **args)
    assert code == 1 and s1["checks"]["employer_scope_gap"]["status"] == G.ALERT
    st = G.load_state(tmp_path / G.STATE_NAME)
    assert (
        st.get("employer_scope_to") is None
    )  # dry run: not seen, so the window does not move
    s2, _ = G.run(q, **{**args, "known": {"employer_scope_gap"}})
    assert s2["checks"]["employer_scope_gap"]["status"] == G.NOTE
    assert G.load_state(tmp_path / G.STATE_NAME)["employer_scope_to"] == G.iso(NOW)
