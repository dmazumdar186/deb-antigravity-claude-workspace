"""Release integration (15 Dec): the four pipeline defects found on release/2026-12-15-small-fixes.

1. Tooling/payload separation: trusted tooling runs from main (_gate/), the release sha is only the payload
   (--payload-dir / GREENJOBS_PAYLOAD_DIR); artifact identity and git_sha read the payload.
2. Staging evidence is discovered by artifact name (paginated) with run provenance checked, never by
   `gh run list --commit` (a dispatched cd-staging run has main's head_sha, not the release sha).
3. cloud_release.sh promote is refused (covered in drill/test_cloud_release_refused_promote.py); only
   greenjobs_promote.yml promotes.
4. Every promote attempt past preflight is recorded (status fail, partial, rolled_back) and alerts loud.
Offline: no network, no Cloudflare, no GitHub."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
CODE = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
sys.path.insert(0, str(CODE / "deploy"))
import release  # noqa: E402
import release_count_gate as gate  # noqa: E402

WF = REPO / ".github" / "workflows"
SHA = "3914b230915c81af4e8e4b27e7114433e05bd874"
MAIN_SHA = "cc88cd1" + "0" * 33
OWNER_REPO = "owner/repo"
ART = "greenjobs-staging-evidence"


# ── defect 2: evidence discovery by artifact name + provenance ────────────────────────────────────────


def _run(run_id, **kw):
    base = {
        "id": run_id,
        "path": gate.STAGING_WORKFLOW_PATH,
        "status": "completed",
        "conclusion": "success",
        "head_repository": {"full_name": OWNER_REPO},
        "event": "workflow_dispatch",
        "head_branch": "main",
        "head_sha": MAIN_SHA,  # a manual dispatch runs main's workflow: head_sha is main, never the release sha
        "created_at": f"2026-12-15T10:{run_id % 60:02d}:00Z",
    }
    base.update(kw)
    return base


def _artifact(art_id, run_id, name=None, expired=False):
    return {
        "id": art_id,
        "name": name or f"{ART}-{SHA}",
        "expired": expired,
        "workflow_run": {"id": run_id},
    }


class FakeApi:
    def __init__(self, artifacts, runs):
        self.artifacts, self.runs, self.paths = artifacts, runs, []

    def __call__(self, path):
        self.paths.append(path)
        if "/actions/artifacts?" in path:
            page = int(path.rsplit("page=", 1)[1])
            return {"artifacts": self.artifacts[(page - 1) * 100 : page * 100]}
        return self.runs[int(path.rsplit("/", 1)[1])]


def test_dispatch_run_with_main_head_sha_is_found_by_artifact_name():
    api = FakeApi([_artifact(1, 501)], {501: _run(501)})
    run_id, notes = gate.find_staging_run(SHA, ART, OWNER_REPO, fetch=api)
    assert run_id == 501, notes
    assert f"name={ART}-{SHA}" in api.paths[0] and "per_page=100&page=1" in api.paths[0]
    # the old discovery (`gh run list --commit $SHA`) filters on head_sha: this run's head_sha is main's
    assert api.runs[501]["head_sha"] != SHA


def test_workflow_run_on_release_branch_at_this_sha_is_trusted():
    api = FakeApi(
        [_artifact(1, 7)],
        {7: _run(7, event="workflow_run", head_branch="release/x", head_sha=SHA)},
    )
    assert gate.find_staging_run(SHA, ART, OWNER_REPO, fetch=api)[0] == 7


def test_pagination_reads_past_the_first_100_and_picks_newest_trusted():
    arts = [_artifact(i, 1000 + i) for i in range(150)]
    runs = {1000 + i: _run(1000 + i, conclusion="failure") for i in range(150)}
    runs[1149] = _run(1149)  # the only trusted run sits on page 2
    api = FakeApi(arts, runs)
    run_id, _ = gate.find_staging_run(SHA, ART, OWNER_REPO, fetch=api)
    assert run_id == 1149
    assert any("page=2" in p for p in api.paths) and not any(
        "page=3" in p for p in api.paths
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"path": ".github/workflows/evil.yml"},
        {"conclusion": "failure"},
        {"status": "in_progress", "conclusion": None},
        {"head_repository": {"full_name": "fork/repo"}},
        {"event": "push"},
        {"event": "workflow_dispatch", "head_branch": "release/x"},
        {"event": "workflow_run", "head_branch": "feature/x", "head_sha": SHA},
        {"event": "workflow_run", "head_branch": "release/x", "head_sha": "b" * 40},
    ],
)
def test_untrusted_runs_are_rejected_fail_closed(bad):
    api = FakeApi([_artifact(1, 9)], {9: _run(9, **bad)})
    run_id, notes = gate.find_staging_run(SHA, ART, OWNER_REPO, fetch=api)
    assert (
        run_id is None
        and notes[0].startswith("[missing]")
        and any("run 9 rejected" in n for n in notes)
    )


def test_expired_and_foreign_name_artifacts_never_vouch():
    api = FakeApi(
        [_artifact(1, 9, expired=True), _artifact(2, 10, name=f"{ART}-{'c' * 40}")],
        {9: _run(9), 10: _run(10)},
    )
    run_id, notes = gate.find_staging_run(SHA, ART, OWNER_REPO, fetch=api)
    assert run_id is None and any("expired" in n for n in notes)
    assert not any(p.endswith("/runs/10") for p in api.paths)


@pytest.mark.parametrize(
    "sha,art,repo",
    [("abc", ART, OWNER_REPO), (SHA, "other", OWNER_REPO), (SHA, ART, "x y")],
)
def test_bad_inputs_refuse_before_any_api_call(sha, art, repo):
    api = FakeApi([], {})
    run_id, notes = gate.find_staging_run(sha, art, repo, fetch=api)
    assert run_id is None and notes[0].startswith("[missing]") and api.paths == []


def test_cli_find_staging_run_api_failure_is_missing_exit_1(monkeypatch, capsys):
    def boom(path):
        raise RuntimeError("gh api failed")

    monkeypatch.setattr(gate, "_gh_api", boom)
    monkeypatch.setattr(gate.find_staging_run, "__defaults__", (boom, 50))
    rc = gate._cli(
        ["find-staging-run", "--sha", SHA, "--artifact", ART, "--repo", OWNER_REPO]
    )
    out = capsys.readouterr()
    assert rc == 1 and out.out == "" and "[missing]" in out.err


# ── defect 1: payload directory ────────────────────────────────────────────────────────────────────────


def _git(cwd, *args):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout.strip()


@pytest.fixture()
def payload(tmp_path):
    """A minimal git checkout holding every ARTIFACT_INPUTS path (the 'release sha' payload)."""
    root = tmp_path / "payload"
    for paths in gate.ARTIFACT_INPUTS.values():
        for rel in paths:
            p = root / rel
            if p.suffix:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(f"payload {rel}\n", encoding="utf-8")
            else:
                p.mkdir(parents=True, exist_ok=True)
                (p / "index.js").write_text("export default {}\n", encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(
        root,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.invalid",
        "commit",
        "-qm",
        "payload",
    )
    return root


def test_artifact_identity_covers_the_payload_dir_not_the_tooling_checkout(payload):
    a = gate.artifact_identity(payload)
    b = gate.artifact_identity(REPO)
    assert a["identity"] != b["identity"]
    (payload / gate.ARTIFACT_INPUTS["worker"][1]).write_text(
        "changed\n", encoding="utf-8"
    )
    assert gate.artifact_identity(payload)["identity"] != a["identity"]


def test_release_git_sha_and_payload_root_follow_the_payload_dir(payload, monkeypatch):
    monkeypatch.setenv(release.PAYLOAD_ENV, str(payload))
    assert release.payload_root() == payload.resolve()
    assert release.git_sha() == _git(payload, "rev-parse", "HEAD")
    monkeypatch.delenv(release.PAYLOAD_ENV)
    assert release.payload_root() == release.ROOT


def test_release_rejects_a_payload_dir_without_the_app(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(release.PAYLOAD_ENV, raising=False)
    rc = release.main(["stage", "--env", "staging-gj", "--payload-dir", str(tmp_path)])
    assert rc == 2 and "payload-dir" in capsys.readouterr().err
    assert release.PAYLOAD_ENV not in __import__("os").environ


# ── defect 4: every promote attempt recorded ──────────────────────────────────────────────────────────


def _smoke(tmp_path, status="fail"):
    p = tmp_path / "smoke.json"
    p.write_text(
        json.dumps(
            {
                "env": "production",
                "sha": SHA,
                "status": status,
                "mode": "read_only",
                "checks": [{"name": "smoke_did_not_run", "status": "fail"}],
            }
        ),
        encoding="utf-8",
    )
    return p


def test_failed_promote_with_a_partial_deploy_is_recorded_fail_partial(tmp_path):
    rec = {
        **release.new_record("production", SHA, True),
        "status": "failed",
        "worker_version_id": "v-new",
        "pages_deployments": {},
    }
    (tmp_path / "deploy_record.json").write_text(json.dumps(rec), encoding="utf-8")
    rc = release.main(
        [
            "record-smoke",
            "--ledger-dir",
            str(tmp_path),
            "--smoke",
            str(_smoke(tmp_path)),
            "--promote-outcome",
            "failure",
            "--sha",
            SHA,
            "--env",
            "production",
        ]
    )
    out = json.loads((tmp_path / "deploy_record.json").read_text(encoding="utf-8"))
    assert rc == 1
    assert (
        out["smoke"]["status"] == "fail"
        and out["smoke"]["failed"][0] == "promote_failed"
    )
    assert (
        out["partial"] is True
        and out["rolled_back"] is False
        and out["promote_outcome"] == "failure"
    )
    assert release.read_ledger(tmp_path)[-1]["event"] == "smoke"


def test_refused_promote_without_a_record_still_leaves_a_durable_fail_row(tmp_path):
    rc = release.main(
        [
            "record-smoke",
            "--ledger-dir",
            str(tmp_path),
            "--smoke",
            str(_smoke(tmp_path)),
            "--promote-outcome",
            "failure",
            "--sha",
            SHA,
            "--env",
            "production",
        ]
    )
    out = json.loads((tmp_path / "deploy_record.json").read_text(encoding="utf-8"))
    assert (
        rc == 1
        and out["status"] == "refused"
        and out["executed"] is False
        and out["sha"] == SHA
    )
    assert out["partial"] is False and out["smoke"]["status"] == "fail"
    assert (tmp_path / "ledger.jsonl").is_file()


def test_missing_record_without_sha_is_loud(tmp_path, capsys):
    rc = release.main(
        [
            "record-smoke",
            "--ledger-dir",
            str(tmp_path),
            "--smoke",
            str(_smoke(tmp_path)),
            "--promote-outcome",
            "failure",
        ]
    )
    assert rc == 2 and not (tmp_path / "deploy_record.json").exists()


def test_successful_promote_path_is_unchanged_a_passing_smoke_records_pass(tmp_path):
    (tmp_path / "deploy_record.json").write_text(
        json.dumps(release.new_record("production", SHA, True)), encoding="utf-8"
    )
    p = tmp_path / "smoke.json"
    p.write_text(
        json.dumps(
            {
                "sha": SHA,
                "status": "pass",
                "mode": "read_only",
                "checks": [{"name": "health", "status": "pass"}],
            }
        ),
        encoding="utf-8",
    )
    assert (
        release.main(["record-smoke", "--ledger-dir", str(tmp_path), "--smoke", str(p)])
        == 0
    )
    assert "partial" not in json.loads(
        (tmp_path / "deploy_record.json").read_text(encoding="utf-8")
    )


# ── workflow wiring ───────────────────────────────────────────────────────────────────────────────────


def _job(name, job):
    return yaml.safe_load((WF / name).read_text(encoding="utf-8"))["jobs"][job]


def _step(job, needle):
    hits = [s for s in job["steps"] if s.get("id") == needle] or [
        s for s in job["steps"] if needle in (s.get("run") or "")
    ]
    assert len(hits) == 1, needle
    return hits[0]


@pytest.mark.parametrize(
    "name,job",
    [
        ("greenjobs_cd_staging.yml", "deploy-staging"),
        ("greenjobs_promote.yml", "promote"),
    ],
)
def test_trusted_tooling_runs_from_main_and_the_sha_is_payload(name, job):
    j = _job(name, job)
    assert j["env"]["GJ"].startswith("_gate/") and "GREENJOBS_PAYLOAD_DIR" in j["env"]
    gates = [s for s in j["steps"] if (s.get("with") or {}).get("path") == "_gate"]
    # Option A (15 Dec): main's tooling pinned to ONE exact sha, resolved and checked on main by the first job
    pin_job = "authorize" if job == "deploy-staging" else "verify"
    assert gates and gates[0]["with"]["ref"] == "${{ needs.%s.outputs.tooling_sha }}" % pin_job
    pin = next(s for s in _job(name, pin_job)["steps"] if s.get("id") == "tooling")["run"]
    assert 'merge-base --is-ancestor "$T" origin/main' in pin and "^[0-9a-f]{40}$" in pin
    runs = "\n".join(s.get("run") or "" for s in j["steps"])
    assert "python execution/" not in runs and "matrix_run.py" in runs
    for line in runs.splitlines():
        if "matrix_run.py" in line and "$M" not in line:
            assert "_gate/execution/" in line


def test_promote_finds_staging_artifacts_by_name_never_by_commit():
    j = _job("greenjobs_promote.yml", "promote")
    code = "\n".join(
        ln for s in j["steps"] for ln in (s.get("run") or "").splitlines() if not ln.lstrip().startswith("#")
    )
    assert "--commit" not in code and "gh run list" not in code
    assert code.count("find-staging-run") == 2
    assert "--artifact greenjobs-staging-evidence" in code and "--artifact greenjobs-staging-ledger" in code


def test_promote_records_every_attempt_and_alerts_loud():
    j = _job("greenjobs_promote.yml", "promote")
    rec = _step(j, "record")
    assert "steps.promote.outcome != 'skipped'" in rec["if"] and "always()" in rec["if"]
    assert (
        "--promote-outcome" in rec["run"]
        and rec["env"]["PROMOTE_OUTCOME"] == "${{ steps.promote.outcome }}"
    )
    names = [s.get("name", "") for s in j["steps"]]
    alert = j["steps"][-1]
    assert (
        alert["name"].startswith("Alert")
        and "exit 1" in alert["run"]
        and "::error" in alert["run"]
    )
    assert (
        "steps.record.outcome != 'success'" in alert["if"]
        and "steps.promote.outcome != 'success'" in alert["if"]
    )
    assert names.index(rec["name"]) < [n for n in names].index(
        next(n for n in names if "Automatic rollback" in n)
    )


def test_promote_and_checks_pass_the_payload_dir():
    j = _job("greenjobs_promote.yml", "promote")
    assert "--payload-dir ." in _step(j, "promote")["run"]
    ce = [s for s in j["steps"] if "check-evidence" in (s.get("run") or "")]
    assert ce and all("--payload-dir ." in s["run"] for s in ce)
    s = _job("greenjobs_cd_staging.yml", "deploy-staging")
    ev = _step(s, "evidence")["run"]
    assert ev.count("--payload-dir .") == 2
    assert "--payload-dir ." in _step(s, "stage --env")["run"]


@pytest.mark.parametrize(
    "name,job",
    [
        ("greenjobs_cd_staging.yml", "deploy-staging"),
        ("greenjobs_promote.yml", "promote"),
    ],
)
def test_release_runner_installs_mains_pinned_python_deps_before_deploying(name, job):
    """15 Dec staging run 49528764818: the deploy step's gaia_feed_sync imported requests on a bare runner. The
    release jobs install main's pinned requirements (the file CI installs) before any deploy step runs."""
    steps = _job(name, job)["steps"]
    want = "pip install --quiet -r _gate/execution/gtm_client_workflows/greenjobs_redesign/requirements-greenjobs.txt"
    idx = [i for i, s in enumerate(steps) if want in (s.get("run") or "")]
    assert len(idx) == 1
    deploy = [i for i, s in enumerate(steps) if "release.py\" stage" in (s.get("run") or "") or "release.py\" promote" in (s.get("run") or "")]
    assert deploy and idx[0] < deploy[0]


def test_release_workdir_follows_the_payload_dir(payload, monkeypatch, tmp_path):
    """15 Dec staging run 49531838124: staging_seed.py (payload) refused --out under _gate/.tmp. The default
    workdir is under the payload checkout, where the payload scripts confine their output."""
    cfg = release.load_config()
    monkeypatch.setenv(release.PAYLOAD_ENV, str(payload))
    rel = release.Release(cfg, "staging-gj", "0" * 40, tmp_path / "ledger", execute=False)
    assert rel.workdir == payload.resolve() / ".tmp" / "greenjobs_release" / "staging-gj"
    monkeypatch.delenv(release.PAYLOAD_ENV)
    rel = release.Release(cfg, "staging-gj", "0" * 40, tmp_path / "ledger", execute=False)
    assert rel.workdir == release.ROOT / ".tmp" / "greenjobs_release" / "staging-gj"


@pytest.mark.parametrize(
    "name,job,smoke",
    [
        ("greenjobs_cd_staging.yml", "deploy-staging", "smoke.py\" --env \"$STAGE_ENV\""),
        ("greenjobs_promote.yml", "promote", "smoke.py\" --env production"),
    ],
)
def test_browser_smoke_finds_playwright_where_gate_resolves_it(name, job, smoke):
    """15 Dec staging run 49534887086: every browser check FAILed 'playwright not installed' (pip's playwright is
    not the npm package that _gate/'s browser_smoke.mjs requires). The pinned npm package is installed under _gate/
    before the first smoke step."""
    steps = _job(name, job)["steps"]
    idx = [i for i, s in enumerate(steps)
           if "npm install --no-save --no-package-lock --prefix _gate playwright@1.63.0" in (s.get("run") or "")
           and "npx --prefix _gate playwright install --with-deps chromium" in (s.get("run") or "")]
    assert len(idx) == 1
    first_smoke = min(i for i, s in enumerate(steps) if smoke in (s.get("run") or ""))
    assert idx[0] < first_smoke


def test_r2_ledger_passes_wrangler_an_absolute_file(monkeypatch, tmp_path):
    """15 Dec staging run 49534887086: wrangler runs with cwd=ROOT (_gate) while --local-dir is relative to the
    caller, so every push of the deploy record FAILed. The --file argument is absolute."""
    import release_ledger_r2 as r2
    monkeypatch.chdir(tmp_path)
    for op in ("put", "get"):
        argv = r2.obj(op, "k", Path(".tmp/greenjobs_release/staging-gj/deploy_record.json"))
        f = Path(argv[argv.index("--file") + 1])
        assert f.is_absolute() and f == tmp_path / ".tmp/greenjobs_release/staging-gj/deploy_record.json"
