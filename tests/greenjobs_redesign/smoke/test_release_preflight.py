"""Offline tests for deploy/release_preflight.py: each check fires on the input it must catch, and all are printed at once.

Run: python3 -m pytest tests/greenjobs_redesign/smoke/test_release_preflight.py -q
Inputs: this checkout's workflows, wrangler.toml and matrix_signin.py, plus small throwaway git repositories.
Outputs: pass / fail only. No network.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[3]
GP = "execution/gtm_client_workflows/greenjobs_redesign"
G = ROOT / GP
sys.path[:0] = [str(G / "deploy"), str(G)]
import release_branch_gate  # noqa: E402
import release_count_gate  # noqa: E402
import release_impact_gate  # noqa: E402
import release_preflight as pf  # noqa: E402

TOML = (G / "platform_worker/wrangler.toml").read_text(encoding="utf-8")
CFG = json.loads((G / "deploy/environments.json").read_text(encoding="utf-8"))
STAGING = "d7358cab-85f3-45cd-b926-24b58f59c991"
PROD = "80afd052-3b92-419e-8ad9-b5b3d8fc445b"
OLD_DB = "0fdfac64-cd0f-47f0-b59e-9ada16d6ec21"


# ── bare D1 commands ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "line",
    [
        'npx wrangler d1 execute "$SEED_DB" --remote --file seed.sql',
        "npx wrangler d1 execute greenjobs-staging --command x",
        "npx wrangler d1 execute greenjobs-staging \\\n  --remote \\\n  --command x",
        "npx wrangler d1 time-travel info greenjobs",
        "npx wrangler d1 export greenjobs --remote && npx wrangler deploy --env staging-gj",
        "A=(--remote); npx wrangler d1 execute x ${A[@]}",
    ],
)
def test_bare_d1_is_flagged(line):
    assert len(pf.bare_d1("w.yml", f"run: |\n  {line}\n")) == 1


@pytest.mark.parametrize(
    "line",
    [
        'npx wrangler d1 execute "$SEED_DB" --env "$STAGE_ENV" --remote --file seed.sql',
        "npx wrangler d1 execute x \\\n  --env staging-gj \\\n  --remote",
        "npx wrangler d1 execute x --local --command y",
        'A=(--local --persist-to d); npx wrangler d1 execute x "${A[@]}"',
        "# npx wrangler d1 execute x --remote",
        'echo "the d1 execute step failed"',
    ],
)
def test_env_local_comments_and_prose_are_not_flagged(line):
    assert pf.bare_d1("w.yml", f"run: |\n  {line}\n") == []


def test_bare_d1_names_the_line():
    assert "w.yml:4:" in pf.bare_d1("w.yml", "a \\\n b\nc\nnpx wrangler d1 execute x --remote\n")[0]


def test_todays_workflows_are_clean():
    flows = sorted((ROOT / ".github/workflows").glob("*greenjobs*.yml"))
    assert len(flows) >= 8
    assert [p for f in flows for p in pf.bare_d1(f.name, f.read_text(encoding="utf-8"))] == []


def test_the_seed_command_of_28_dec_is_caught():
    """The step that wrote to the wrong database: today's seed step without its --env."""
    f = ROOT / ".github/workflows/greenjobs_cd_staging.yml"
    text = f.read_text(encoding="utf-8")
    broken = text.replace('d1 execute "$SEED_DB" --env "$STAGE_ENV"', 'd1 execute "$SEED_DB"')
    assert broken != text and len(pf.bare_d1(f.name, broken)) == 1


# ── staging database id ─────────────────────────────────────────────────────


def test_todays_binding_passes_with_and_without_d1_id():
    cfg = copy.deepcopy(CFG)
    cfg["envs"]["staging-gj"].pop("d1_id", None)
    assert pf.d1_problems(TOML, TOML, cfg) == []
    cfg["envs"]["staging-gj"]["d1_id"] = STAGING
    assert pf.d1_problems(TOML, TOML, cfg) == []


def test_a_release_bound_to_another_database_is_refused():
    got = pf.d1_problems(TOML.replace(STAGING, OLD_DB), TOML, CFG)
    assert len(got) == 2 and "[env.staging-gj]" in got[0] and "[env.staging-gj-uk]" in got[1]


def test_a_release_bound_to_production_is_refused():
    assert any("production database" in p for p in pf.d1_problems(TOML.replace(STAGING, PROD), TOML, CFG))


def test_d1_id_in_environments_json_wins_over_the_toml():
    cfg = copy.deepcopy(CFG)
    cfg["envs"]["staging-gj"]["d1_id"] = OLD_DB
    assert len(pf.d1_problems(TOML, TOML, cfg)) == 2


@pytest.mark.parametrize("payload", [None, "not = = toml"])
def test_a_missing_or_broken_toml_is_a_problem(payload):
    assert pf.d1_problems(payload, TOML, CFG)


# ── unit-test files a required case runs ────────────────────────────────────


def test_the_reader_finds_the_files_of_todays_matrix():
    got = pf.ci_test_files((G / "matrix_signin.py").read_text(encoding="utf-8"))
    src = (G / "matrix_signin.py").read_text(encoding="utf-8")
    assert len(got) == len([ln for ln in src.splitlines() if ln.startswith("    ") and '": ci_' in ln])
    assert sum(bool(files) for files, _ in got.values()) >= 10


def test_the_reader_follows_names_sums_and_stars_and_reports_what_it_cannot_read():
    src = (
        'A = ("a.test.js",)\nB, C = ("b.test.js",), ("c.test.js",)\n'
        "def ci_x(ctx):\n    return payload_node_tests(ctx, A + B)\n"
        "def ci_y(ctx):\n    return payload_node_tests(ctx, (*C, 'd.test.js'))\n"
        "def ci_z(ctx):\n    return payload_node_tests(ctx, pick(ctx))\n"
        'R = {"X": ci_x, "Y": ci_y, "Z": ci_z}\n'
    )
    assert pf.ci_test_files(src) == {
        "X": (["a.test.js", "b.test.js"], True),
        "Y": (["c.test.js", "d.test.js"], True),
        "Z": ([], False),
    }


# ── whole runs on throwaway repositories ────────────────────────────────────


def _git(repo, *a):
    r = subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
        capture_output=True, encoding="utf-8", errors="replace", timeout=60,
    )  # fmt: skip
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture()
def repo(tmp_path):
    """main with the Worker config and one commit; helper commit(files) -> sha."""
    r = tmp_path / "r"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main")

    def commit(files):
        for p, body in files.items():
            (r / p).parent.mkdir(parents=True, exist_ok=True)
            (r / p).write_text(body, encoding="utf-8")
        _git(r, "add", "-A")
        _git(r, "-c", "commit.gpgsign=false", "commit", "-qm", "c")
        return _git(r, "rev-parse", "HEAD")

    base = commit({f"{GP}/platform_worker/wrangler.toml": TOML})
    return SimpleNamespace(path=r, commit=commit, base=base)


def _main(capsys, repo, sha, *extra, main_ref="main"):
    rc = pf.main(["--repo", str(repo.path), "--sha", sha, "--main-ref", main_ref, *extra])
    return rc, capsys.readouterr().out


def test_unmapped_files_are_refused_in_the_per_change_lane_and_only_warned_elsewhere(repo, capsys):
    sha = repo.commit({f"{GP}/platform_worker/src/brand_new_thing.js": "x"})
    rc, out = _main(capsys, repo, sha, "--baseline-sha", repo.base, "--lane", "scoped")
    assert rc == 1 and "::error::[plan]" in out and "::error::[count]" in out and "brand_new_thing.js" in out
    rc, out = _main(capsys, repo, sha, "--baseline-sha", repo.base, "--lane", "full")
    assert rc == 0 and "::warning::full lane, not refused here: [plan]" in out


def test_all_problems_are_printed_in_one_run(repo, capsys):
    side = repo.commit({"x": "1"})
    _git(repo.path, "checkout", "-q", "--orphan", "other")
    sha = repo.commit({f"{GP}/platform_worker/wrangler.toml": TOML.replace(STAGING, OLD_DB)})
    rc, out = _main(capsys, repo, sha, "--baseline-sha", side, "--lane", "scoped", "--tooling-sha", sha)
    assert rc == 1
    for tag in ("[branch]", "[tooling]", "[d1-id]", "[count]"):
        assert f"::error::{tag}" in out, out


def test_a_required_case_whose_test_file_is_absent_is_refused(repo):
    """Release 2 stopped on this after CI and a deploy: the case's test file was only on main."""
    path = f"{GP}/platform_worker/src/x.js"
    sha = repo.commit({path: "x"})
    runners = pf.ci_test_files((G / "matrix_signin.py").read_text(encoding="utf-8"))
    cid, (files, _) = next((c, v) for c, v in runners.items() if v[0])
    impact = SimpleNamespace(
        plan=lambda changed, imap, cases: {"refusals": [], "required_cases": [cid], "by_needs": {"ci": [cid]}}
    )
    count = SimpleNamespace(compute_impact=lambda *a: {"blocking": []})
    bad, _ = pf.change_problems(repo.path, sha, repo.base, ROOT, impact, count)
    assert len(bad) == len(files) and all(b.startswith(f"[payload-test] {cid} runs ") for b in bad)
    sha = repo.commit({f"{pf.PAYLOAD_TESTS}/{f}": "x" for f in files})
    assert pf.change_problems(repo.path, sha, repo.base, ROOT, impact, count)[0] == []


def test_a_required_case_without_a_readable_runner_is_refused(repo):
    sha = repo.commit({"y": "1"})
    impact = SimpleNamespace(plan=lambda *a: {"refusals": [], "required_cases": ["NO-1"], "by_needs": {"ci": ["NO-1"]}})
    count = SimpleNamespace(compute_impact=lambda *a: {"blocking": []})
    assert pf.change_problems(repo.path, sha, repo.base, ROOT, impact, count)[0] == [
        "[payload-test] NO-1: cannot tell which test files its runner needs"
    ]


def test_the_per_change_lane_needs_a_baseline_and_a_push_run_says_what_was_not_checked(repo, capsys):
    rc, out = _main(capsys, repo, repo.base, "--lane", "scoped")
    assert rc == 1 and "needs a baseline" in out
    rc, out = _main(capsys, repo, repo.base)
    assert rc == 0 and "the change set was not checked here" in out


def _run(sha, created, status="completed", conclusion="success"):
    return {"id": 1, "head_sha": sha, "created_at": created, "status": status, "conclusion": conclusion}


def _unreadable(sha):
    raise OSError("no network")


@pytest.mark.parametrize(
    "fetch, problem, warning",
    [
        (lambda s: [], "never ran", None),  # staging run 52726797792, 30 Dec
        (lambda s: [_run("b" * 40, "2")], "never ran", None),
        (lambda s: [_run(s, "1"), _run(s, "2", conclusion="failure")], "ended 'failure'", None),
        (lambda s: [_run(s, "1", conclusion="failure"), _run(s, "2")], None, None),
        (lambda s: [_run(s, "2", status="in_progress", conclusion=None)], None, "still running"),
        (_unreadable, "could not be read", None),
    ],
)
def test_the_release_needs_its_own_ci_run(fetch, problem, warning):
    got = pf.ci_problem("a" * 40, fetch)
    for text, want in zip(got, (problem, warning), strict=True):
        assert (text is None) if want is None else (want in text)


def test_a_release_without_ci_is_refused_only_when_asked(repo, capsys, monkeypatch):
    monkeypatch.setattr(pf, "ci_problem", lambda sha: ("[ci] greenjobs-ci never ran", None))
    assert "[ci]" not in _main(capsys, repo, repo.base)[1]
    rc, out = _main(capsys, repo, repo.base, "--require-ci")
    assert rc == 1 and "::error::[ci] greenjobs-ci never ran" in out


def test_the_staging_workflow_asks_for_the_ci_check():
    flow = (ROOT / ".github/workflows/greenjobs_cd_staging.yml").read_text(encoding="utf-8")
    line = next(x for x in flow.splitlines() if 'python3 "$PF"' in x)
    assert line.rstrip().endswith("--require-ci")


def test_a_malformed_sha_is_refused(capsys):
    assert pf.main(["--sha", "HEAD"]) == 1
    assert "40 lowercase hex" in capsys.readouterr().out


def test_the_gates_are_the_real_ones():
    """Imported, not copied: the preflight has no unmapped-file or branch rule of its own."""
    src = (G / "deploy/release_preflight.py").read_text(encoding="utf-8")
    for call in ("release_branch_gate.check(", "impact.plan(", "count.compute_impact("):
        assert call in src
    assert callable(release_branch_gate.check) and callable(release_count_gate.compute_impact)
    assert callable(release_impact_gate.plan)
