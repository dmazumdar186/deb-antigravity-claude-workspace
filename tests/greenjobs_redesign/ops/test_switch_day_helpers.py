"""pytest: switch-day helpers (floor walk 2, 1 Dec 2026). Offline: fake D1 (sqlite3), fake wrangler, fake R2 folder.

1. ops/requeue_dry_applications.py: re-queues exactly the rows the retry cron would otherwise never send
   (source 'apply', delivery_status 'dry_run', created >= --since, inside the 48 h window), refuses while production
   cannot send, and a second run is a no-op. The cron SQL in src/index.js is asserted, so a change there fails here.
2. ops/assemble_import_inputs.py: manifest -> $R/<site>_<name>.csv (candidates -> registration), sha256 checked,
   windows concatenated, a missing report fails loud, and --changed-since keeps only rows that differ from the
   latest earlier download of the same id (a revert to an older version is kept).
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import assemble_import_inputs as A
import requeue_dry_applications as Q

ROOT = Path(__file__).resolve().parents[3]
INDEX_JS = (
    ROOT
    / "execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/index.js"
)
APPLY_JS = (
    ROOT
    / "execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/apply.js"
)
SCHEMA = ROOT / "deliverables/greenjobs_migration_2026-11-06/build/d1/schema.sql"
B_SHA = "b" * 40
NOW = datetime(2026, 12, 3, 10, 40, tzinfo=timezone.utc)
LIVE = {
    "DRY_RUN": "0",
    "LIVE_CONFIRM": "send-applications",
    "MAIL_PROVIDER": "resend",
    "MAIL_KEY_NAME": "RESEND_API_KEY",
}


# --------------------------------------------------------------------------- 1. re-queue


class FakeWrangler:
    def __init__(self, db: sqlite3.Connection, secrets=("RESEND_API_KEY",)):
        self.db, self.secrets, self.calls = db, list(secrets), []

    def __call__(self, argv: list[str]) -> tuple[int, str]:
        self.calls.append(argv)
        if "secret" in argv:
            return 0, json.dumps(
                [{"name": n, "type": "secret_text"} for n in self.secrets]
            )
        assert argv[argv.index("d1") + 1 : argv.index("d1") + 3] == [
            "execute",
            "greenjobs",
        ]
        assert "--remote" in argv and argv[-2:] == ["--env", "production"]
        sql = argv[argv.index("--command") + 1]
        cur = self.db.execute(sql)
        rows = (
            [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]
            if cur.description
            else []
        )
        self.db.commit()
        return 0, "noise line\n" + json.dumps([{"results": rows, "success": True}])


def health(rel=B_SHA):
    return lambda url: {"ok": True, "version": {"release": rel}}


@pytest.fixture()
def db():
    c = sqlite3.connect(":memory:")
    c.executescript(SCHEMA.read_text(encoding="utf-8"))
    c.execute("PRAGMA foreign_keys = OFF")
    t = lambda m: Q.iso(NOW - timedelta(minutes=m))  # noqa: E731
    rows = [
        ("a1", "apply", "dry_run", t(60)),  # after the flip: re-queue
        ("a2", "apply", "dry_run", t(5)),  # after the flip: re-queue
        (
            "a3",
            "apply",
            "dry_run",
            t(200),
        ),  # before --since (a staff test on staging-era data): untouched
        ("a4", "apply", "sent", t(30)),  # already sent: untouched
        ("a5", "apply", "pending", t(30)),  # cron already owns it: untouched
        ("a6", "strategies", "imported", t(60)),  # imported history: untouched
        (
            "a7",
            "apply",
            "dry_run",
            Q.iso(NOW - timedelta(hours=60)),
        ),  # outside the cron's 48 h window
    ]
    for i, src, st, ts in rows:
        c.execute(
            "INSERT INTO applications (id, site, source, job_id, applicant_name, applicant_email, delivery_status, "
            "dedupe_key, submitted_at, created_at, updated_at) VALUES (?, 'ie', ?, 'j', 'N', 'e@x.invalid', ?, ?, ?, ?, ?)",
            (i, src, st, "k" + i, ts, ts, ts),
        )
    c.commit()
    return c


def status(db, i):
    return db.execute(
        "SELECT delivery_status, updated_at FROM applications WHERE id = ?", (i,)
    ).fetchone()


def cron_select(db, now):
    """src/index.js scheduled() retry selection, verbatim shape (asserted below)."""
    return {
        r[0]
        for r in db.execute(
            "SELECT a.id FROM applications a WHERE a.delivery_status IN ('pending','failed') AND a.created_at >= ? "
            "AND a.created_at <= ? AND a.source = 'apply' AND a.updated_at <= ?",
            (
                Q.iso(now - timedelta(hours=48)),
                Q.iso(now - timedelta(minutes=2)),
                Q.iso(now - timedelta(minutes=5)),
            ),
        )
    }


def test_worker_code_still_matches_the_requeue_assumptions():
    js = INDEX_JS.read_text(encoding="utf-8")
    assert (
        "a.delivery_status IN ('pending','failed') AND a.created_at >= ?1 AND a.created_at <= ?2"
        in js
    )
    assert "AND a.source = 'apply' AND a.updated_at <= ?3" in js
    assert (
        "now.getTime() - 48 * 3600 * 1000" in js
        and "RETRY_LEASE_MS = 5 * 60 * 1000" in js
    )
    ap = APPLY_JS.read_text(encoding="utf-8")
    assert (
        "delivery_status = ?2, updated_at = ?3 WHERE id = ?1 AND delivery_status IN ('pending','failed')"
        in ap
    )
    assert re.search(
        r"if \(!isLive\(env\)\) return \{ status: 'dry_run' \}",
        (INDEX_JS.parent / "mail.js").read_text(),
    )


def test_refuses_while_production_cannot_send(db):
    since = NOW - timedelta(minutes=70)
    for vars_, secrets, rel, why in (
        (dict(LIVE, DRY_RUN="1"), ("RESEND_API_KEY",), B_SHA, "DRY_RUN"),
        (dict(LIVE, MAIL_PROVIDER="none"), ("RESEND_API_KEY",), B_SHA, "MAIL_PROVIDER"),
        (LIVE, (), B_SHA, "RESEND_API_KEY is not set"),
        (LIVE, ("RESEND_API_KEY",), "a" * 40, "promote B first"),
    ):
        out: list[str] = []
        fw = FakeWrangler(db, secrets)
        rc = Q.run(
            since,
            None,
            True,
            B_SHA,
            vars_,
            runner=fw,
            http_get=health(rel),
            now=NOW,
            say=out.append,
        )
        assert rc == Q.EXIT_REFUSED and any(why in ln for ln in out), (why, out)
        assert not any("UPDATE" in " ".join(c) for c in fw.calls)
        assert status(db, "a1")[0] == "dry_run"


def test_requeue_matches_the_cron_exactly_and_is_idempotent(db):
    since = NOW - timedelta(minutes=70)
    out: list[str] = []
    rc = Q.run(
        since,
        None,
        False,
        B_SHA,
        LIVE,
        runner=FakeWrangler(db),
        http_get=health(),
        now=NOW,
        say=out.append,
    )
    assert (
        rc == Q.EXIT_OK
        and "would re-queue 2" in out[-1]
        and status(db, "a1")[0] == "dry_run"
    )
    rc = Q.run(
        since,
        None,
        True,
        B_SHA,
        LIVE,
        runner=FakeWrangler(db),
        http_get=health(),
        now=NOW,
        say=out.append,
    )
    assert rc == Q.EXIT_OK and "re-queued 2 of 2" in out[-1]
    assert [status(db, i)[0] for i in ("a1", "a2", "a3", "a4", "a5", "a6")] == [
        "pending",
        "pending",
        "dry_run",
        "sent",
        "pending",
        "imported",
    ]
    assert status(db, "a1")[1] == Q.iso(NOW)
    assert cron_select(db, NOW + timedelta(minutes=1)) == {"a5"}  # lease: not yet
    assert cron_select(db, NOW + timedelta(minutes=6)) == {
        "a1",
        "a2",
        "a5",
    }  # then the cron sends each once
    out.clear()
    rc = Q.run(
        since,
        None,
        True,
        B_SHA,
        LIVE,
        runner=FakeWrangler(db),
        http_get=health(),
        now=NOW,
        say=out.append,
    )
    assert rc == Q.EXIT_OK and "none" in out[0] and "re-queued 0 of 0" in out[-1]


def test_rows_outside_the_48h_window_fail_loud_and_stay(db):
    out: list[str] = []
    rc = Q.run(
        NOW - timedelta(hours=72),
        None,
        True,
        B_SHA,
        LIVE,
        runner=FakeWrangler(db),
        http_get=health(),
        now=NOW,
        say=out.append,
    )
    assert (
        rc == Q.EXIT_OUTSIDE
        and "OUTSIDE the cron's 48 h window" in out[0]
        and ": 1" in out[0]
    )
    assert status(db, "a7")[0] == "dry_run" and status(db, "a3")[0] == "pending"


def test_timestamps_and_cli_refusals():
    assert Q.iso(Q.parse_ts("2026-12-03T09:30:00Z")) == "2026-12-03T09:30:00Z"
    assert Q.iso(Q.parse_ts("2026-12-03T10:30:00+01:00")) == "2026-12-03T09:30:00Z"
    with pytest.raises(Q.Refused):
        Q.parse_ts("2026-12-03T09:30:00")
    assert Q.main(["--since", "not-a-time"]) == Q.EXIT_REFUSED


# --------------------------------------------------------------------------- 2. importer inputs


def write_pull(root: Path, files: dict[str, tuple[str, str, str | None, str]]) -> None:
    """files: rel -> (site, report, downloaded_at, csv text). Writes the CSVs + manifest.json like the export bot."""
    ents = {}
    for rel, (site, rep, at, text) in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        body = text.encode("utf-8")
        p.write_bytes(body)
        w = rel.rsplit("/", 1)[-1].split("@")[0].removesuffix(".csv")
        s, e = (None, None) if w == "all" else w.split("_")
        ents[rel.removesuffix(".csv")] = {
            "site": site,
            "report": rep,
            "window_start": s,
            "window_end": e,
            "rows": text.count("\n") - 1,
            "sha256": hashlib.sha256(body).hexdigest(),
            "bytes": len(body),
            "downloaded_at": at,
            "file": rel,
        }
    (root / "manifest.json").write_text(
        json.dumps({"version": 1, "entries": ents}), encoding="utf-8"
    )


def full_pull(
    root: Path,
    at: str,
    jobs_ie: str,
    reg_ie: str = "CandidatePK,Email\r\n7,a@x.invalid\r\n8,b@x.invalid\r\n",
) -> None:
    files = {}
    for site in ("ie", "uk"):
        for rep, text in (
            ("recruiters", "ClientPK,Name\r\n1,Acme\r\n"),
            ("candidates", reg_ie),
            ("profiles", "CandidatePK,Skills\r\n7,GIS\r\n"),
            ("applications", "JobPK,CandidatePK\r\n10,7\r\n"),
            ("alerts", "CandidatePK,Kw\r\n7,wind\r\n"),
        ):
            files[f"{site}/{rep}/2026-11-27_2026-12-03.csv"] = (site, rep, at, text)
        files[f"{site}/jobs/2005-01-01_2015-12-31.csv"] = (
            site,
            "jobs",
            at,
            "JobPK,Title\r\n9,Old\r\n",
        )
        files[f"{site}/jobs/2016-01-01_2026-12-03.csv"] = (site, "jobs", at, jobs_ie)
    write_pull(root, files)


def test_assemble_names_concatenation_and_sha(tmp_path):
    src, out = tmp_path / "pull", tmp_path / "run"
    out.mkdir()
    full_pull(
        src,
        "2026-12-03T08:16:00+00:00",
        'JobPK,Title\r\n10,"Ecologist, \r\nsenior"\r\n',
    )
    rc = A.main(["--from-dir", str(src)])  # dry run: plan only, nothing written
    assert rc == 0 and list(out.iterdir()) == []
    assert A.main(["--from-dir", str(src), "--out-dir", str(out), "--execute"]) == 0
    names = sorted(p.name for p in out.iterdir())
    assert names == sorted(
        [f"{s}_{n}.csv" for s in ("ie", "uk") for n in A.NAMES.values()]
        + ["inputs.json"]
    )
    # single window: byte for byte; two windows: one header, rows in window order, multi-line cell intact
    assert (out / "ie_registration.csv").read_bytes() == (
        src / "ie/candidates/2026-11-27_2026-12-03.csv"
    ).read_bytes()
    _, h, rows = A.parse((out / "ie_jobs.csv").read_bytes())
    assert h == ["JobPK", "Title"] and rows == [
        ["9", "Old"],
        ["10", "Ecologist, \r\nsenior"],
    ]
    idx = json.loads((out / "inputs.json").read_text())
    assert idx["files"]["uk_jobs.csv"][
        "rows_out"
    ] == 2 and "Ecologist" not in json.dumps(idx)
    # a tampered file fails loud (exit 3), as does a report missing from the pull
    (src / "uk/alerts/2026-11-27_2026-12-03.csv").write_text(
        "CandidatePK,Kw\r\n8,x\r\n"
    )
    assert (
        A.main(["--from-dir", str(src), "--out-dir", str(out), "--execute"])
        == A.EXIT_DATA
    )
    m = json.loads((src / "manifest.json").read_text())
    m["entries"] = {
        k: e
        for k, e in m["entries"].items()
        if e["report"] != "profiles" or e["site"] != "uk"
    }
    (src / "manifest.json").write_text(json.dumps(m))
    assert A.main(["--from-dir", str(src)]) == A.EXIT_DATA


def test_out_dir_must_be_the_run_folder(tmp_path):
    full_pull(tmp_path / "pull", "2026-12-03T08:16:00+00:00", "JobPK,Title\r\n10,X\r\n")
    assert (
        A.main(
            [
                "--from-dir",
                str(tmp_path / "pull"),
                "--out-dir",
                str(ROOT / ".tmp" / "x"),
                "--execute",
            ]
        )
        == 2
    )
    assert (
        A.main(["--from-dir", str(tmp_path / "pull"), "--execute", "--out-dir", ""])
        == 2
    )


def test_changed_since_keeps_only_rows_that_differ_from_the_latest_import(tmp_path):
    arch, cut, cu, out = (tmp_path / n for n in ("archive", "cutoff", "catchup", "run"))
    out.mkdir()
    # archive (27 Nov): jobs 9, 10 (v1), 11 (v1); 08:15 cut-off: 10 edited to v2, 11 edited to v2
    full_pull(arch, "2026-11-27T12:00:00+00:00", "JobPK,Title\r\n10,v1\r\n11,v1\r\n")
    full_pull(cut, "2026-12-03T08:16:00+00:00", "JobPK,Title\r\n10,v2\r\n11,v2\r\n")
    # catch-up after the flip: 9 unchanged, 10 unchanged since 08:15, 11 REVERTED to v1, 12 new, 13 has no id
    full_pull(
        cu,
        "2026-12-03T09:45:00+00:00",
        "JobPK,Title\r\n10,v2\r\n11,v1\r\n12,new\r\n,orphan\r\n",
    )
    rc = A.main(
        [
            "--from-dir",
            str(cu),
            "--changed-since-dir",
            str(arch),
            "--changed-since-dir",
            str(cut),
            "--suffix",
            "_cu",
            "--out-dir",
            str(out),
            "--execute",
        ]
    )
    assert rc == 0
    _, _, kept = A.parse((out / "ie_jobs_cu.csv").read_bytes())
    assert sorted(kept) == sorted([["11", "v1"], ["12", "new"], ["", "orphan"]])
    _, _, full = A.parse((out / "ie_jobs_cu_full.csv").read_bytes())
    assert len(full) == 5  # every row, for the reconcile
    _, _, reg = A.parse((out / "ie_registration_cu.csv").read_bytes())
    assert reg == [["7", "a@x.invalid"]]  # 8 unchanged: dropped; 7 unchanged but has an alert: kept for accounts_import
    _, _, apps = A.parse((out / "ie_applications_cu.csv").read_bytes())
    assert (
        apps == [["10", "7"]] and not (out / "ie_applications_cu_full.csv").exists()
    )  # no id: never filtered
    # every imported pull must be a baseline: with the 08:15 pull left out, the revert of 11 to v1 looks unchanged
    # (it equals the archive copy) and is dropped although D1 holds v2. The runbook passes both prefixes.
    out2 = tmp_path / "run2"
    out2.mkdir()
    assert A.main(["--from-dir", str(cu), "--changed-since-dir", str(arch), "--out-dir", str(out2), "--execute"]) == 0
    _, _, kept2 = A.parse((out2 / "ie_jobs.csv").read_bytes())
    assert ["10", "v2"] in kept2 and ["11", "v1"] not in kept2


def test_requeue_counts_rows_whose_cv_was_not_stored(db):
    """Audit fw2 D1 safety net: a candidate attached a CV (audit fields carry "cv") but cv_key is NULL (attach mode):
    the re-queued mail goes out with "No CV uploaded.", so the run prints how many, per site, for staff to chase."""
    def audit(i, fields):
        db.execute(
            "INSERT INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json) "
            "VALUES ('t', 'public', 'application.create', 'application', ?, ?, ?)",
            (i, "r" + i, json.dumps({"fields": fields, "flags": []})),
        )

    audit("a1", ["job_id", "name", "email", "consent", "cv"])  # CV attached, not stored: counted
    audit("a2", ["job_id", "name", "email", "consent"])  # no CV given: not counted
    audit("a4", ["job_id", "cv"])  # already sent: not re-queued, not counted
    db.commit()
    since = NOW - timedelta(minutes=70)
    out: list[str] = []
    rc = Q.run(since, None, False, B_SHA, LIVE, runner=FakeWrangler(db), http_get=health(), now=NOW, say=out.append)
    assert rc == Q.EXIT_OK and "would re-queue 2" in out[-1]
    cv = [x for x in out if "CV not stored" in x]
    assert cv and "ie 1" in cv[0] and "(total 1)" in cv[0] and "SELECT id, site" in cv[0]
    assert "a1" not in cv[0] and "@" not in cv[0]  # counts only, no ids or emails
    out.clear()
    rc = Q.run(since, None, True, B_SHA, LIVE, runner=FakeWrangler(db), http_get=health(), now=NOW, say=out.append)
    assert rc == Q.EXIT_OK and "re-queued 2 of 2" in out[-1]
    assert any(x.startswith("re-queued with CV not stored") and "(total 1)" in x for x in out)
    # once the CV is stored (r2 mode), the row is not counted
    db.execute("UPDATE applications SET delivery_status = 'dry_run', cv_key = 'ie/2026/x.pdf' WHERE id = 'a1'")
    db.commit()
    out.clear()
    Q.run(since, None, False, B_SHA, LIVE, runner=FakeWrangler(db), http_get=health(), now=NOW, say=out.append)
    assert any("CV not stored" in x and "(total 0)" in x for x in out)
