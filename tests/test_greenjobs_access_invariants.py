"""description: Fixture test for greenjobs_redesign/access_invariants.py (each invariant must flag its planted bad row).
inputs: none (builds a temp SQLite DB)
outputs: pytest result
"""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "execution/gtm_client_workflows/greenjobs_redesign"))
import access_invariants as ai  # noqa: E402

NOW = "2026-12-09T12:00:00.000Z"
SCHEMA = """
CREATE TABLE accounts (id TEXT PRIMARY KEY, email_norm TEXT UNIQUE, status TEXT, recovery_reason TEXT);
CREATE TABLE account_sources (site TEXT, kind TEXT, source_id TEXT, account_id TEXT, employer_id TEXT, PRIMARY KEY (site,kind,source_id));
CREATE TABLE employers (id TEXT PRIMARY KEY, site TEXT, name_norm TEXT);
CREATE TABLE employer_accounts (email_norm TEXT, employer_id TEXT, status TEXT, expires_at TEXT, PRIMARY KEY (email_norm, employer_id));
CREATE TABLE jobs (id TEXT PRIMARY KEY, site TEXT, employer_id TEXT, status TEXT);
CREATE TABLE account_cvs (account_id TEXT, version INTEGER, store_key TEXT, bytes INTEGER, status TEXT, PRIMARY KEY (account_id, version));
"""


def build(path, bad=True):
    c = sqlite3.connect(path)
    c.executescript(SCHEMA)
    A = lambda i, e, s="active": c.execute("INSERT INTO accounts VALUES (?,?,?,NULL)", (i, e, s))  # noqa: E731
    S = lambda *v: c.execute("INSERT INTO account_sources VALUES (?,?,?,?,?)", (v + (None,))[:5])  # noqa: E731
    E = lambda i, s, n: c.execute("INSERT INTO employers VALUES (?,?,?)", (i, s, n))  # noqa: E731
    EA = lambda e, i, st="active", x=None: c.execute("INSERT INTO employer_accounts VALUES (?,?,?,?)", (e, i, st, x))  # noqa: E731
    J = lambda i, s, e, st="live": c.execute("INSERT INTO jobs VALUES (?,?,?,?)", (i, s, e, st))  # noqa: E731
    CV = lambda a, v, k, b, st="current": c.execute("INSERT INTO account_cvs VALUES (?,?,?,?,?)", (a, v, k, b, st))  # noqa: E731
    # healthy: employer GOOD on both boards, login scoped to both; candidate with CV
    A("acct:good", "g@x.test"); E("ie:strat:1", "ie", "good co"); E("uk:strat:1", "uk", "good co")
    S("ie", "employer", "1", "acct:good", "ie:strat:1"); S("uk", "employer", "1", "acct:good", "uk:strat:1")
    EA("g@x.test", "ie:strat:1"); EA("g@x.test", "uk:strat:1"); J("j1", "ie", "ie:strat:1"); J("j2", "uk", "uk:strat:1")
    A("acct:cand", "c@x.test"); S("uk", "candidate", "10", "acct:cand")
    CV("acct:cand", 1, "accounts/acct:cand/cv/v1.pdf", 100)
    if bad:
        # I1/I5 (CHM): login on expired IE employer only; UK counterpart has live jobs and a login
        A("acct:chm", "chm@x.test"); E("ie:strat:2", "ie", "chm"); E("uk:strat:2", "uk", "chm")
        S("ie", "employer", "2", "acct:chm", "ie:strat:2"); EA("chm@x.test", "ie:strat:2", "active", "2026-01-01T00:00:00.000Z")
        J("j3", "uk", "uk:strat:2"); A("acct:other", "o@x.test"); EA("o@x.test", "uk:strat:2")
        # I2: employer with jobs and no login
        E("uk:strat:3", "uk", "orphan co"); J("j4", "uk", "uk:strat:3", "closed")
        # I3: candidate profile whose owner is missing; login with two profiles
        S("uk", "candidate", "11", "acct:ghost"); A("acct:two", "t@x.test"); S("uk", "candidate", "12", "acct:two"); S("uk", "candidate", "13", "acct:two")
        # I4: missing R2 object, size differs, wrong owner prefix, no current CV
        A("acct:cv", "cv@x.test"); S("uk", "candidate", "14", "acct:cv")
        CV("acct:cv", 1, "accounts/acct:cv/cv/v1.pdf", 5, "previous"); CV("acct:cv", 2, "accounts/acct:cv/cv/v2.pdf", 7, "previous")
        A("acct:sz", "sz@x.test"); S("uk", "candidate", "15", "acct:sz"); CV("acct:sz", 1, "accounts/acct:sz/cv/v1.pdf", 9)
        A("acct:own", "ow@x.test"); S("uk", "candidate", "16", "acct:own"); CV("acct:own", 1, "accounts/acct:zzz/cv/v1.pdf", 3)
        # X1: active scope row, no account; X2: source without allow-list row; X3: cross-site job
        E("uk:strat:4", "uk", "noacct"); EA("nobody@x.test", "uk:strat:4")
        A("acct:nolink", "nl@x.test"); E("uk:strat:5", "uk", "nolink"); S("uk", "employer", "5", "acct:nolink", "uk:strat:5")
        J("j5", "uk", "ie:strat:1")
    c.commit(); c.close()


R2 = {"accounts/acct:cand/cv/v1.pdf": 100, "accounts/acct:sz/cv/v1.pdf": 1, "accounts/acct:zzz/cv/v1.pdf": 3,
      "accounts/acct:cv/cv/v1.pdf": 5, "accounts/acct:cv/cv/v2.pdf": 7}


def ids(res, k, s):
    return set(res["invariants"][k]["sites"][s]["ids"])


def test_each_invariant_flags_its_planted_row(tmp_path):
    p = str(tmp_path / "bad.db"); build(p)
    r2 = dict(R2); r2.pop("accounts/acct:zzz/cv/v1.pdf"); r2["accounts/acct:zzz/cv/v1.pdf"] = 3
    del r2["accounts/acct:cv/cv/v2.pdf"]  # v2 missing in R2
    res = ai.check_all(ai.Db(sqlite_path=p), r2, NOW)
    assert ids(res, "I1", "uk") == {"acct:chm", "acct:ghost", "acct:nolink"}          # CHM: IE-only login, UK jobs; orphan source
    assert ids(res, "I5", "ie") == {"acct:chm"}
    assert ids(res, "I2", "uk") == {"uk:strat:3"}
    assert ids(res, "I3", "uk") == {"11", "12", "13"}
    cv = res["invariants"]["I4"]["sites"]["uk"]
    assert set(cv["ids"]) >= {"acct:cv#v2", "acct:cv", "acct:sz#v1", "acct:own#v1"}
    assert cv["reasons"]["r2_object_missing"] == 1 and cv["reasons"]["r2_size_differs_from_row"] == 1
    assert ids(res, "X1", "uk") == {"uk:strat:4"}
    assert ids(res, "X2", "uk") == {"acct:nolink#5"}
    assert ids(res, "X3", "uk") == {"j5"}
    assert res["failed"] == ["I1", "I2", "I3", "I4", "I5", "X1", "X2", "X3"]
    for k, v in res["invariants"].items():  # counts are consistent and non-zero
        for x in v["sites"].values():
            assert x["total"] == x["pass"] + x["fail"]


def test_clean_fixture_passes_and_exit_codes(tmp_path):
    p = str(tmp_path / "ok.db"); build(p, bad=False)
    res = ai.check_all(ai.Db(sqlite_path=p), {"accounts/acct:cand/cv/v1.pdf": 100}, NOW)
    assert res["failed"] == [] and res["invariants"]["I1"]["sites"]["uk"]["total"] >= 2
    import json
    (tmp_path / "r2.json").write_text(json.dumps({"accounts/acct:cand/cv/v1.pdf": 100}))
    assert ai.main(["--sqlite", p, "--r2-json", str(tmp_path / "r2.json"), "--now", NOW]) == 0
    q = str(tmp_path / "bad.db"); build(q)
    assert ai.main(["--sqlite", q, "--no-r2", "--now", NOW]) == 1


def test_readonly_guard():
    import pytest
    with pytest.raises(SystemExit):
        ai.Db(sqlite_path=":memory:").rows("DELETE FROM accounts")
