"""Save Production Rollback Point (operator 13 Dec 2026).

`release.py bootstrap --expect-*` saves the live production versions as the rollback point (lkg.json) only when live
equals the operator's expected identifiers, records the authoriser apart from the GitHub actor and run, never
overwrites a different stored rollback point, and leaves no local lkg.json when the durable write fails.
`release.py verify-lkg` re-checks the stored rollback point read-only. The workflow option runs only in the protected
`production` environment and contains no deploy, promote, migrate or rollback step.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
import yaml

SMOKE = Path(__file__).resolve().parents[1] / "smoke"
DEPLOY = (
    Path(__file__).resolve().parents[3]
    / "execution/gtm_client_workflows/greenjobs_redesign/deploy"
)
WORKFLOW = (
    Path(__file__).resolve().parents[3] / ".github/workflows/greenjobs_promote.yml"
)
sys.path.insert(0, str(SMOKE))
sys.path.insert(0, str(DEPLOY))

import release  # noqa: E402
from test_release import (  # noqa: E402,F401  (fixtures shared with the smoke harness)
    V_NEW,
    V_OLD,
    FakeCF,
    cfg,
    mk,
    no_toml_placeholders,
    resolved,
)
from test_release_hardening import LIVE_PAGES, is_mutating_call  # noqa: E402

CODE = "78e6043442f9" + "0" * 28
EXPECT = {"worker": V_OLD, "pages": dict(LIVE_PAGES), "code": CODE[:7]}
GH = {
    "GITHUB_ACTOR": "gh-actor-test",
    "GITHUB_RUN_ID": "4242",
    "GITHUB_RUN_ATTEMPT": "1",
    "GITHUB_RUN_URL": "https://github.example/runs/4242",
}


class CommitCF(FakeCF):
    """FakeCF whose Pages project read also names the commit each serving deployment was built from."""

    def __init__(self, commits: dict[str, str | None] | None = None, **kw):
        super().__init__(**kw)
        self.commits = (
            {"greenjobs-ie": CODE, "greenjobs-uk": CODE} if commits is None else commits
        )
        self.canonical_missing: set[str] = set()

    def api(self, method, path, token, account, body=None):
        out = super().api(method, path, token, account, body)
        proj = path.split("/")[3] if path.startswith("/pages/projects/") else ""
        if method == "GET" and path == f"/pages/projects/{proj}":
            if proj in self.canonical_missing:
                return {"success": True, "result": {}}
            dep = out["result"]["canonical_deployment"]
            if self.commits.get(proj):
                dep["deployment_trigger"] = {
                    "metadata": {"commit_hash": self.commits[proj]}
                }
        return out


def lkg_path(tmp_path: Path) -> Path:
    return tmp_path / "ledger" / "lkg.json"


def build(cfg, tmp_path, fake=None, persist=None):
    rel, fake = mk(resolved(cfg), "production", tmp_path, fake=fake or CommitCF())
    rel.environ.update(GH)
    rel.persisted = []
    rel.persist = persist or (lambda name: rel.persisted.append(name))
    return rel, fake


# ── successful creation ─────────────────────────────────────────────────────────────────────────────


def test_save_records_live_versions_authoriser_and_audit_trail_separately(
    cfg, tmp_path, no_toml_placeholders
):
    rel, fake = build(cfg, tmp_path)
    out = rel.bootstrap("Debanjan Mazumdar", EXPECT)
    assert out["status"] == "bootstrapped"
    lkg = json.loads(lkg_path(tmp_path).read_text(encoding="utf-8"))
    assert lkg["worker_version_id"] == V_OLD and lkg["pages_deployments"] == LIVE_PAGES
    assert lkg["sha"] == CODE and lkg["pages_commits"] == {"ie": CODE, "uk": CODE}
    assert lkg["authorised_by"] == "Debanjan Mazumdar"
    assert lkg["executed_by"] == "gh-actor-test" != lkg["authorised_by"]
    assert (
        lkg["github_run_id"] == "4242" and lkg["github_run_url"] == GH["GITHUB_RUN_URL"]
    )
    assert lkg["executed_at"] and lkg["release_id"] == "bootstrap"
    assert rel.persisted == ["lkg.json"]
    assert (
        is_mutating_call(fake) == []
    )  # nothing deployed, promoted, migrated or rolled back


def test_saved_rollback_point_passes_the_check_promote_relies_on_and_verify(
    cfg, tmp_path, no_toml_placeholders
):
    rel, _ = build(cfg, tmp_path)
    rel.bootstrap("Debanjan Mazumdar", EXPECT)
    rel2, fake2 = build(cfg, tmp_path)
    out = rel2.verify_lkg(EXPECT)
    assert out["status"] == "verified"
    assert out["restore_target"]["worker_version_id"] == V_OLD
    assert (
        out["authorised_by"] == "Debanjan Mazumdar"
        and out["executed_by"] == "gh-actor-test"
    )
    assert is_mutating_call(fake2) == []


# ── incorrect live-version detection ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "expect",
    [
        {**EXPECT, "worker": V_NEW},
        {
            **EXPECT,
            "pages": {**LIVE_PAGES, "ie": "0cca8547-0050-49ec-9902-a9c0021e9986"},
        },
        {
            **EXPECT,
            "pages": {**LIVE_PAGES, "uk": "af019a68-e92a-46a3-a8ce-e8d1970f1c7e"},
        },
        {**EXPECT, "code": "deadbee"},
        {**EXPECT, "pages": {"ie": LIVE_PAGES["ie"]}},  # a site left out
    ],
    ids=["worker", "ie-pages", "uk-pages", "code", "site-missing"],
)
def test_wrong_live_version_refuses_and_writes_nothing(
    cfg, tmp_path, no_toml_placeholders, expect
):
    rel, fake = build(cfg, tmp_path)
    with pytest.raises(release.GateError):
        rel.bootstrap("Debanjan Mazumdar", expect)
    assert not lkg_path(tmp_path).exists() and rel.persisted == []
    assert is_mutating_call(fake) == []


def test_sites_built_from_different_commits_refuse(cfg, tmp_path, no_toml_placeholders):
    fake = CommitCF({"greenjobs-ie": CODE, "greenjobs-uk": "1234567" + "0" * 33})
    rel, _ = build(cfg, tmp_path, fake)
    with pytest.raises(release.GateError, match="uk code version"):
        rel.bootstrap("Debanjan Mazumdar", EXPECT)
    assert not lkg_path(tmp_path).exists()


# ── missing deployment information ──────────────────────────────────────────────────────────────────


def test_missing_serving_pages_deployment_refuses(cfg, tmp_path, no_toml_placeholders):
    fake = CommitCF()
    fake.canonical_missing = {"greenjobs-uk"}
    rel, _ = build(cfg, tmp_path, fake)
    with pytest.raises(release.GateError, match="no serving Pages deployment"):
        rel.bootstrap("Debanjan Mazumdar", EXPECT)
    assert not lkg_path(tmp_path).exists() and rel.persisted == []


def test_missing_commit_hash_refuses_when_a_code_version_is_expected(
    cfg, tmp_path, no_toml_placeholders
):
    rel, _ = build(
        cfg, tmp_path, CommitCF({"greenjobs-ie": CODE, "greenjobs-uk": None})
    )
    with pytest.raises(release.GateError, match="no code version"):
        rel.bootstrap("Debanjan Mazumdar", EXPECT)
    assert not lkg_path(tmp_path).exists()


def test_missing_worker_version_refuses(
    cfg, tmp_path, no_toml_placeholders, monkeypatch
):
    rel, _ = build(cfg, tmp_path)
    real = rel._live_targets
    monkeypatch.setattr(
        rel, "_live_targets", lambda prev: {**real(prev), "worker_version_id": None}
    )
    with pytest.raises(release.GateError, match="no Worker version"):
        rel.bootstrap("Debanjan Mazumdar", EXPECT)
    assert not lkg_path(tmp_path).exists()


def test_execute_without_authoriser_refuses(cfg, tmp_path, no_toml_placeholders):
    rel, _ = build(cfg, tmp_path)
    with pytest.raises(release.GateError, match="authorised-by"):
        rel.bootstrap("  ", EXPECT)
    assert not lkg_path(tmp_path).exists()


# ── failed storage writes ───────────────────────────────────────────────────────────────────────────


def test_failed_durable_write_leaves_no_rollback_point_and_no_success(
    cfg, tmp_path, no_toml_placeholders
):
    def boom(name):
        raise release.StepError("r2 push failed (simulated)")

    rel, _ = build(cfg, tmp_path, persist=boom)
    with pytest.raises(release.StepError):
        rel.bootstrap("Debanjan Mazumdar", EXPECT)
    assert not lkg_path(tmp_path).exists()
    with pytest.raises(release.GateError, match="no stored LKG"):
        build(cfg, tmp_path)[0].verify_lkg(EXPECT)
    # the lock was released: a retry can run and succeed
    rel2, _ = build(cfg, tmp_path)
    assert rel2.bootstrap("Debanjan Mazumdar", EXPECT)["status"] == "bootstrapped"


# ── retry behaviour ─────────────────────────────────────────────────────────────────────────────────


def test_retry_with_the_same_live_release_writes_nothing(
    cfg, tmp_path, no_toml_placeholders
):
    rel, _ = build(cfg, tmp_path)
    rel.bootstrap("Debanjan Mazumdar", EXPECT)
    before = lkg_path(tmp_path).read_bytes()
    rel2, fake2 = build(cfg, tmp_path)
    out = rel2.bootstrap("Debanjan Mazumdar", EXPECT)
    assert out["status"] == "already_saved"
    assert rel2.persisted == [] and lkg_path(tmp_path).read_bytes() == before
    assert is_mutating_call(fake2) == []


def test_a_different_stored_rollback_point_is_never_overwritten(
    cfg, tmp_path, no_toml_placeholders
):
    rel, _ = build(cfg, tmp_path)
    rel.bootstrap("Debanjan Mazumdar", EXPECT)
    stored = json.loads(lkg_path(tmp_path).read_text(encoding="utf-8"))
    stored["worker_version_id"] = V_NEW  # someone else's rollback point
    lkg_path(tmp_path).write_text(json.dumps(stored), encoding="utf-8")
    before = lkg_path(tmp_path).read_bytes()
    rel2, _ = build(cfg, tmp_path)
    with pytest.raises(release.GateError, match="refusing to overwrite"):
        rel2.bootstrap("Debanjan Mazumdar", EXPECT)
    assert lkg_path(tmp_path).read_bytes() == before and rel2.persisted == []


def test_plain_bootstrap_still_refuses_any_existing_rollback_point(
    cfg, tmp_path, no_toml_placeholders
):
    rel, _ = build(cfg, tmp_path)
    rel.bootstrap("Debanjan Mazumdar", EXPECT)
    with pytest.raises(release.GateError, match="already exists"):
        build(cfg, tmp_path)[0].bootstrap("Debanjan Mazumdar")


# ── verify-lkg refusals ─────────────────────────────────────────────────────────────────────────────


def test_verify_refuses_when_live_moved_away_from_the_stored_point(
    cfg, tmp_path, no_toml_placeholders
):
    rel, _ = build(cfg, tmp_path)
    rel.bootstrap("Debanjan Mazumdar", EXPECT)
    fake = CommitCF()
    fake.canonical = {"greenjobs-ie": "dep-someone-else"}
    with pytest.raises(release.GateError):
        build(cfg, tmp_path, fake)[0].verify_lkg(EXPECT)


def test_verify_refuses_a_stored_point_without_an_authoriser(
    cfg, tmp_path, no_toml_placeholders
):
    rel, _ = build(cfg, tmp_path)
    rel.bootstrap("Debanjan Mazumdar", EXPECT)
    stored = json.loads(lkg_path(tmp_path).read_text(encoding="utf-8"))
    stored["authorised_by"] = ""
    lkg_path(tmp_path).write_text(json.dumps(stored), encoding="utf-8")
    with pytest.raises(release.GateError, match="authoriser"):
        build(cfg, tmp_path)[0].verify_lkg(EXPECT)


# ── CLI expectations parsing ────────────────────────────────────────────────────────────────────────


def _verify_cli(monkeypatch, tmp_path, extra):
    seen = {}
    monkeypatch.setattr(
        release.Release,
        "verify_lkg",
        lambda self, expect=None: seen.update(expect=expect) or {"status": "verified"},
    )
    rc = release.main(
        [
            "verify-lkg",
            "--env",
            "production",
            "--ledger-dir",
            str(tmp_path / "l"),
            *extra,
        ]
    )
    return rc, seen.get("expect", "unset")


GOOD = [
    "--expect-worker-version",
    V_OLD,
    "--expect-pages",
    f"ie={LIVE_PAGES['ie']}",
    "--expect-pages",
    f"uk={LIVE_PAGES['uk']}",
    "--expect-code-version",
    "78E6043",
]


def test_cli_parses_expectations(monkeypatch, tmp_path):
    rc, expect = _verify_cli(monkeypatch, tmp_path, GOOD)
    assert rc == 0
    assert expect == {"worker": V_OLD, "pages": LIVE_PAGES, "code": "78e6043"}


@pytest.mark.parametrize(
    "drop_or_bad",
    [
        GOOD[2:],  # no worker
        GOOD[:2] + GOOD[6:],  # no pages
        GOOD[:-1] + ["78e6"],  # code too short
        GOOD[:-1] + ["not-hex"],
        GOOD[:4] + ["--expect-pages", "ie=dup"] + GOOD[6:],  # duplicate site
        GOOD[:4] + ["--expect-pages", "uk"] + GOOD[6:],  # malformed
    ],
    ids=["no-worker", "no-pages", "short-code", "non-hex", "duplicate", "malformed"],
)
def test_cli_rejects_incomplete_or_malformed_expectations(
    monkeypatch, tmp_path, capsys, drop_or_bad
):
    rc, expect = _verify_cli(monkeypatch, tmp_path, drop_or_bad)
    out = capsys.readouterr()
    # refused by the expectation check itself (rc 3, GATE line naming the --expect flag), before verify_lkg ran
    assert rc == 3 and expect == "unset"
    assert "GATE:" in out.out + out.err and "--expect-" in out.out + out.err


def test_verify_lkg_is_not_a_production_mutation():
    assert "verify-lkg" not in release.PROD_MUTATING_CMDS


# ── workflow option ─────────────────────────────────────────────────────────────────────────────────


def _wf():
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return doc, doc.get("on", doc.get(True))


def test_workflow_offers_the_option_inside_the_protected_production_environment():
    doc, on = _wf()
    assert set(on) == {"workflow_dispatch"}
    inputs = on["workflow_dispatch"]["inputs"]
    assert inputs["operation"]["options"] == ["promote", "save-rollback-point"]
    assert inputs["operation"]["default"] == "promote"
    for k in (
        "authorised_by",
        "expected_ie_deployment",
        "expected_uk_deployment",
        "expected_worker_version",
        "expected_code_version",
    ):
        assert k in inputs
    job = doc["jobs"]["save-rollback-point"]
    assert job["environment"] == "production"
    assert "refs/heads/main" in job["if"] and "save-rollback-point" in job["if"]
    assert job["env"]["GITHUB_ENVIRONMENT"] == "production"


def test_workflow_option_cannot_deploy_and_promote_cannot_run_alongside_it():
    doc, _ = _wf()
    job = doc["jobs"]["save-rollback-point"]
    runs = "\n".join(s.get("run", "") for s in job["steps"])
    # every release.py call is bootstrap (save) or verify-lkg (read); nothing else from the release tooling
    calls = re.findall(r'release\.py"?\s+([\w-]+)', runs)
    assert sorted(set(calls)) == ["bootstrap", "verify-lkg"], calls
    r2 = set(re.findall(r'release_ledger_r2\.py"?\s+([\w-]+)', runs))
    assert r2 == {"lock", "pull", "unlock"}, r2  # lkg.json reaches R2 only via bootstrap's own verified write
    for verb in (
        "migrat",
        "wrangler deploy",
        "pages deploy",
        "cloud_release.sh",
        "d1 execute",
    ):
        assert verb not in runs, verb
    assert (
        "bootstrap --execute" in runs
        and "verify-lkg" in runs
        and "--allow-absent" in runs
    )
    assert "${{" not in runs  # inputs reach shell only through env vars
    for name in ("verify", "promote"):
        assert "save-rollback-point" in doc["jobs"][name]["if"]
    assert doc["jobs"]["promote"]["needs"] == "verify"
    unlock = [s for s in job["steps"] if "unlock" in s.get("run", "")]
    assert unlock and unlock[0]["if"] == "always()"
    # the job sets no shell, so GitHub runs `bash -e` without pipefail: a piped release.py refusal must still fail
    assert "shell" not in job.get("defaults", {}).get("run", {})
    for s in job["steps"]:
        run = s.get("run", "")
        if "release.py" in run and "|" in run:
            assert run.lstrip().startswith("set -o pipefail"), s.get("name")
