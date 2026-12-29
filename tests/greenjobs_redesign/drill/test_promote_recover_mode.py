"""greenjobs_promote.yml: recover mode (A3) and the input print (A6 / D-8).

A promote that dies between its intent and its commit leaves promotion_intent.json open; every later promote is refused
until release.py recover ran. These tests hold: with recover false nothing of the promote changed; with recover true (and
bootstrap_lkg, which switches the deploy steps off) only release.py recover runs, in the same job, so behind the same
approval, concurrency group and R2 lock; the real bash and the real release.py
CLI are run offline (no network: `python` is a stub or a dry run).
"""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
WF = ROOT / ".github/workflows/greenjobs_promote.yml"
GJ = ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy"
DOC = yaml.safe_load(WF.read_text(encoding="utf-8"))
JOBS = DOC["jobs"]
RUN_SHA, OLD_SHA, TOOL = "a" * 40, "b" * 40, "c" * 40
BASH = shutil.which("bash")

NOT_BOOT = "${{ !inputs.bootstrap_lkg }}"
# (step, its `if`) of the promote job before recover mode existed (4339c1213), in order
BEFORE = [
    ("Checkout the promoted sha", None),
    ("Checkout the pinned main tooling", None),
    ("Presentation lane scope re-check", "${{ inputs.lane == 'presentation' }}"),
    ("Set up Python 3.11", None),
    ("Install the pinned GreenJobs Python dependencies", None),
    ("Set up Node 22", None),
    ("Install pinned wrangler", None),
    ("Pull the staging record + smoke for this sha from R2", NOT_BOOT),
    (
        "Fallback - the staging ledger artifact",
        "${{ !inputs.bootstrap_lkg && steps.r2.outcome != 'success' }}",
    ),
    ("Pull the production ledger", None),
    ("Staging smoke passed", NOT_BOOT),
    ("The staging evidence of exactly this sha", NOT_BOOT),
    ("Install Playwright", NOT_BOOT),
    ("Config preflight", None),
    ("Fail closed - target", None),
    ("Deploy lock in R2", None),
    ("Bootstrap the first LKG", "${{ inputs.bootstrap_lkg }}"),
    (
        "One-time production build token",
        NOT_BOOT,
    ),  # H14, 29 Dec: added later; never runs with bootstrap or recover
    ("Promote (previous versions", NOT_BOOT),
    ("Smoke tests against production", "steps.promote.outcome == 'success'"),
    (
        "Record the promote + smoke result",
        "always() && steps.promote.outcome != 'skipped'",
    ),
    (
        "Automatic rollback",
        "failure() && (steps.smoke.outcome == 'failure' || steps.record.outcome == 'failure' || "
        "steps.promote.outcome == 'failure') || cancelled() && steps.promote.outcome != 'skipped'",
    ),
    ("Production record + smoke.json to R2", "always()"),
    ("Release the R2 deploy lock", "always()"),
    ("Ledger to job summary", "always()"),
    ("Upload deploy ledger artifact", "always()"),
    (
        "Alert - the production promote attempt failed",
        "always() && steps.promote.outcome != 'skipped' && "
        "(steps.promote.outcome != 'success' || steps.smoke.outcome != 'success' || steps.record.outcome != 'success')",
    ),
]
PRINTS = ("The inputs this run compares", "After a stop, name the input")
RECOVER = {
    "Recover, dry run": "${{ inputs.recover }}",
    "Recover, execute": "${{ inputs.recover }}",
    "Recover, smoke tests against production": "${{ inputs.recover }}",
    "Recover, report a recovery": "${{ (failure() || cancelled()) && inputs.recover }}",
}
ADDED = (*PRINTS, *RECOVER)


def job(name):
    assert name in JOBS, f"no job {name!r} in greenjobs_promote.yml"
    return JOBS[name]


def step(jobname, prefix):
    hit = [s for s in job(jobname)["steps"] if s["name"].startswith(prefix)]
    assert len(hit) == 1, (jobname, prefix, len(hit))
    return hit[0]


def runs(jobname):
    return [s.get("run") or "" for s in job(jobname)["steps"]]


def bash(run, cwd, at=None, **env):
    """The step's own bash, as GitHub runs it (-e), without this machine's secrets or CI markers."""
    base = {"PATH": f"{cwd / 'bin'}{os.pathsep}{os.environ['PATH']}", "HOME": str(cwd), "LEDGER": str(cwd / "ledger"),
            "GJ": str(GJ), "SHA": RUN_SHA, "GITHUB_ACTOR": "tester", "GITHUB_RUN_ID": "77", "LANG": "C.UTF-8"}
    f = cwd / "step.sh"
    f.write_text(run, encoding="utf-8")
    return subprocess.run([BASH, "--noprofile", "--norc", "-e", str(f)], cwd=at or cwd, env={**base, **env},
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)


# ---------------------------------------------------------------- normal mode is unchanged
def test_recover_is_off_unless_asked_for():
    inp = (DOC.get("on") or DOC[True])["workflow_dispatch"]["inputs"]["recover"]
    assert inp["type"] == "boolean" and inp["default"] is False and inp["required"] is False


def simulate(fail="", cancel="", **inputs):
    """Names of the promote job's steps that run, by GitHub's rules: each step's own `if`, an implied success() when
    no status function is in it, outcome `skipped` for a step that did not run. `fail` / `cancel`: a step's prefix."""
    given = {"bootstrap_lkg": False, "recover": False, "canary": False, "lane": "full", **inputs}
    failed = cancelled = False
    outcome, ran = {}, []
    for s in job("promote")["steps"]:
        cond = re.sub(r"^\$\{\{|\}\}$", "", str(s.get("if", "success()"))).strip()
        if not re.search(r"\b(always|failure|cancelled|success)\(\)", cond):
            cond = f"success() && ({cond})"
        cond = re.sub(r"inputs\.(\w+)", lambda m: repr(given[m[1]]), cond)
        cond = re.sub(r"steps\.(\w+)\.outcome", lambda m: repr(outcome.get(m[1], "")), cond)
        cond = re.sub(r"!(?!=)", " not ", cond.replace("&&", " and ").replace("||", " or "))
        run = eval(cond, {"__builtins__": {}}, {  # noqa: S307 - our own workflow file, no builtins
            "always": lambda: True, "failure": lambda: failed, "cancelled": lambda: cancelled,
            "success": lambda: not failed and not cancelled})
        res = "skipped"
        if run:
            ran.append(s["name"])
            res = "success"
            if fail and s["name"].startswith(fail):
                soft = {None: False, "${{ inputs.recover }}": given["recover"]}.get(s.get("continue-on-error"), True)
                res, failed = "failure", failed or not soft
            if cancel and s["name"].startswith(cancel):
                res, cancelled = "cancelled", True
        if "id" in s:
            outcome[s["id"]] = res
    return ran


def names(prefixes):
    return [step("promote", p)["name"] for p in prefixes]


def test_with_recover_false_every_step_has_the_condition_it_had():
    promote = job("promote")
    assert "if" not in promote and promote["needs"] == "verify" and set(JOBS) == {"verify", "promote"}
    kept = [s for s in promote["steps"] if not s["name"].startswith(ADDED)]
    assert len(promote["steps"]) == len(kept) + len(ADDED)
    assert len(kept) == len(BEFORE)
    for s, (name, cond) in zip(kept, BEFORE):
        assert s["name"].startswith(name), s["name"]
        if name == "Install Playwright":  # false || recover: with recover false both extra terms are what they were
            assert s["if"] == "${{ !inputs.bootstrap_lkg || inputs.recover }}" and s["continue-on-error"] == "${{ inputs.recover }}"
        else:
            assert s.get("if") == cond, s["name"]
            assert s.get("continue-on-error") == (True if name.startswith("Pull the staging record") else None), s["name"]
    for prefix, cond in RECOVER.items():
        assert step("promote", prefix)["if"] == cond
    # the one changed value: true exactly when it was true before, unless recover is asked for
    assert promote["env"]["BOOTSTRAP_LKG"] == "${{ inputs.bootstrap_lkg && !inputs.recover }}"


@pytest.mark.parametrize("bootstrap", [False, True])
@pytest.mark.parametrize("stop", ["", *(n for n, _ in BEFORE)])
def test_with_recover_false_no_recover_step_runs_whatever_fails(bootstrap, stop):
    for how in ("fail", "cancel"):
        ran = simulate(bootstrap_lkg=bootstrap, **{how: stop})
        assert not [n for n in ran if n.startswith(tuple(RECOVER))]


def test_the_simulation_follows_the_paths_the_workflow_documents():
    ran = simulate()
    playwright = step("promote", "Install Playwright")["name"]
    assert playwright in ran and playwright not in simulate(bootstrap_lkg=True)
    assert step("promote", "Promote (")["name"] not in simulate(fail="Install Playwright")  # still a hard stop
    assert step("promote", "Promote (")["name"] in ran and not [n for n in ran if n.startswith(("Bootstrap", "Automatic", "Alert"))]
    ran = simulate(fail="Smoke tests against production")
    assert ran[-6:] == names(["Automatic rollback", "Production record", "Release the R2", "Ledger to job", "Upload deploy", "Alert - the production promote"])
    ran = simulate(bootstrap_lkg=True)
    assert step("promote", "Bootstrap the first")["name"] in ran and step("promote", "Promote (")["name"] not in ran


def test_the_prints_decide_nothing():
    first, after = (step("promote", p) for p in PRINTS)
    assert job("promote")["steps"][0] is first and first["if"] == NOT_BOOT
    assert after["if"] == "${{ failure() && !inputs.bootstrap_lkg }}"
    names = [s["name"] for s in job("promote")["steps"]]
    assert names.index(after["name"]) == names.index(step("promote", "The staging evidence of exactly")["name"]) + 1
    for s in (first, after):
        assert "id" not in s and "${{" not in s["run"]
        assert not re.search(r"GITHUB_(ENV|OUTPUT|PATH)|exit [1-9]", s["run"])


# ---------------------------------------------------------------- recover mode
@pytest.mark.parametrize("recover,bootstrap,refused", [(True, False, True), (True, True, False), (False, True, False), (False, False, False)])
def test_recover_alone_never_reaches_the_production_job(recover, bootstrap, refused):
    s = step("verify", "Refuse recover without bootstrap_lkg")
    assert s["if"] == "${{ inputs.recover && !inputs.bootstrap_lkg }}" and s["run"].rstrip().endswith("exit 1")
    assert (recover and not bootstrap) is refused
    assert "continue-on-error" not in s and "always()" not in json.dumps(job("promote").get("if", ""))
    assert job("promote")["needs"] == "verify"  # a refused verify = the production job never starts


SETUP = ["Checkout the promoted sha", "Checkout the pinned main tooling", "Set up Python", "Install the pinned GreenJobs",
         "Set up Node", "Install pinned wrangler", "Pull the production ledger", "Install Playwright", "Config preflight", "Fail closed - target",
         "Deploy lock in R2", "Bootstrap the first LKG"]
END = ["Production record + smoke.json to R2", "Release the R2 deploy lock", "Ledger to job summary", "Upload deploy ledger"]
MODE = {"recover": True, "bootstrap_lkg": True}


def test_recover_mode_runs_only_the_recovery():
    assert simulate(**MODE) == names([*SETUP, *list(RECOVER)[:3], *END])
    text = "\n".join(s["run"] for s in job("promote")["steps"] if s["name"].startswith(tuple(RECOVER)))
    assert re.findall(r'release\.py" ([a-z-]+)', text) == ["recover", "recover"]
    assert not re.search(r"wrangler (deploy|pages|rollback|d1)|matrix_run|--canary|allow.destructive|--force", text)
    assert "--execute" not in step("promote", "Recover, dry run")["run"] and "${{" not in text


@pytest.mark.parametrize("how", ["fail", "cancel"])
@pytest.mark.parametrize("at", ["Pull the production ledger", "Deploy lock in R2", *list(RECOVER)[:3]])
def test_a_stopped_recovery_unlocks_records_alerts_and_deploys_nothing(how, at):
    order = [*SETUP, *list(RECOVER)[:3]]
    want = names([*order[:order.index(at) + 1], *END, "Recover, report a recovery"])
    assert simulate(**MODE, **{how: at}) == want


@pytest.mark.parametrize("recover,ran", [("true", False), ("false", True), (None, True)])
def test_the_bootstrap_itself_does_not_run_in_recover_mode(tmp_path, recover, ran):
    (tmp_path / "ledger").mkdir()
    python_is(tmp_path, 'touch "$LEDGER/lkg.json"')
    assert job("promote")["env"]["RECOVER"] == "${{ inputs.recover }}"
    p = bash(step("promote", "Bootstrap the first LKG")["run"], tmp_path, **({"RECOVER": recover} if recover else {}))
    assert p.returncode == 0 and ("bootstrap --execute" in calls(tmp_path)) is ran


def test_a_failed_browser_install_does_not_hold_the_recovery_up():
    assert simulate(**MODE, fail="Install Playwright") == simulate(**MODE)


def test_every_run_block_parses(tmp_path):
    for j in JOBS.values():
        for s in j["steps"]:
            if s.get("run"):
                f = tmp_path / "s.sh"
                f.write_text(re.sub(r"\$\{\{.*?\}\}", "x", s["run"]), encoding="utf-8")
                p = subprocess.run([BASH, "-n", str(f)], capture_output=True, text=True, encoding="utf-8", errors="replace")
                assert p.returncode == 0, (s["name"], p.stderr)


# ---------------------------------------------------------------- the recover steps, run
def intent(tmp, **kw):
    (tmp / "ledger").mkdir(exist_ok=True)
    doc = {"run_id": "promote-1", "stage": "worker_deploying", "target_sha": RUN_SHA,
           "lkg": {"sha": OLD_SHA, "worker_version_id": "w-old", "pages_deployments": {"ie": "p1", "uk": "p2"}}, **kw}
    (tmp / "ledger/promotion_intent.json").write_text(json.dumps(doc), encoding="utf-8")


def python_is(tmp, body):
    (tmp / "bin").mkdir(exist_ok=True)
    f = tmp / "bin/python"
    f.write_text(f"#!/usr/bin/env bash\necho \"$*\" >> '{tmp}/calls'\n{body}\n", encoding="utf-8")
    f.chmod(0o755)


def calls(tmp):
    f = tmp / "calls"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def test_the_dry_run_is_the_real_command_and_changes_nothing(tmp_path):
    intent(tmp_path)
    before = (tmp_path / "ledger/promotion_intent.json").read_bytes()
    python_is(tmp_path, f"exec '{sys.executable}' \"$@\"")
    p = bash(step("promote", "Recover, dry run")["run"], tmp_path, at=ROOT)
    assert p.returncode == 0, p.stderr
    assert "DRY-RUN" in p.stdout and OLD_SHA in p.stdout and "worker_deploying" in p.stdout
    assert (tmp_path / "ledger/promotion_intent.json").read_bytes() == before


@pytest.mark.parametrize("stage,rc", [("worker_deploying", 1), ("committed", 0), ("recovered", 0), ("rolled_back", 0)])
def test_an_open_intent_of_another_sha_stops_before_anything_changes(tmp_path, stage, rc):
    intent(tmp_path, target_sha=OLD_SHA, stage=stage)
    python_is(tmp_path, f"exec '{sys.executable}' \"$@\"")
    p = bash(step("promote", "Recover, dry run")["run"], tmp_path, at=ROOT)
    assert p.returncode == rc, p.stdout + p.stderr
    assert (f"the open intent is for {OLD_SHA}" in p.stdout) is bool(rc)


def test_the_closed_stages_are_release_pys():
    src = (GJ / "release.py").read_text(encoding="utf-8")
    done = re.search(r"^DONE_STAGES = \((.*)\)", src, re.M)[1].replace('"', "").split(", ")
    assert f'IN({", ".join(json.dumps(d) for d in done)})' in step("promote", "Recover, dry run")["run"]
    assert "|".join(done) + ")" in step("promote", "Recover, execute")["run"]


def test_the_real_execute_command_is_refused_outside_the_production_environment(tmp_path):
    intent(tmp_path)
    python_is(tmp_path, f"exec '{sys.executable}' \"$@\"")
    p = bash(step("promote", "Recover, execute")["run"], tmp_path, at=ROOT, GREENJOBS_RELEASE_TARGET="production")
    assert p.returncode == 3 and "unrecognized arguments" not in p.stderr, p.stderr
    assert "'production' environment" in p.stderr


CLOSE = "jq '.stage=\"{0}\"' \"$LEDGER/promotion_intent.json\" > t && mv t \"$LEDGER/promotion_intent.json\""


@pytest.mark.parametrize("stub,rc", [
    (CLOSE.format("recovered"), 0), (CLOSE.format("committed"), 0), ("true", 1), ("exit 3", 3), ("exit 1", 1)])
def test_execute_passes_only_when_the_intent_is_closed(tmp_path, stub, rc):
    intent(tmp_path)
    python_is(tmp_path, stub)
    p = bash(step("promote", "Recover, execute")["run"], tmp_path)
    assert p.returncode == rc, p.stdout + p.stderr
    assert "recover --execute --env production" in calls(tmp_path) and "--authorised-by tester run 77" in calls(tmp_path)
    assert ("the intent is closed" in p.stdout) is (rc == 0)


def test_with_no_intent_at_all_recover_is_a_no_op(tmp_path):
    python_is(tmp_path, "true")
    p = bash(step("promote", "Recover, execute")["run"], tmp_path)
    assert p.returncode == 0 and "nothing was recovered" in p.stdout
    p = bash(step("promote", "Production record")["run"], tmp_path)
    assert p.returncode == 0 and "push" not in calls(tmp_path)


def test_the_recovery_record_is_pushed_by_the_existing_step(tmp_path):
    intent(tmp_path)
    (tmp_path / "ledger/deploy_record.json").write_text(json.dumps({"env": "production", "sha": RUN_SHA}), encoding="utf-8")
    python_is(tmp_path, "exit 0")
    assert bash(step("promote", "Production record")["run"], tmp_path).returncode == 0
    assert f"push --env production --sha {RUN_SHA}" in calls(tmp_path) and "deploy_record.json" in calls(tmp_path)


@pytest.mark.parametrize("rc", [0, 1])
def test_a_failing_smoke_fails_the_recovery(tmp_path, rc):
    python_is(tmp_path, f"exit {rc}")
    p = bash(step("promote", "Recover, smoke tests")["run"], tmp_path)
    assert p.returncode == rc and ("NOT healthy" in p.stdout) is bool(rc)
    assert "smoke.py --env production --mode read_only" in calls(tmp_path)


@pytest.mark.parametrize("stage,lkg_sha,want", [
    ("recovered", OLD_SHA, OLD_SHA), ("rolled_back", OLD_SHA, OLD_SHA), ("committed", OLD_SHA, RUN_SHA),
    ("recovered", None, "unknown"), (None, None, RUN_SHA)])
def test_the_recovery_smoke_names_the_sha_that_serves(tmp_path, stage, lkg_sha, want):
    """Restored: the last-known-good, never the failed sha (a bootstrapped one has none). Committed or no intent: the target."""
    if stage:
        intent(tmp_path, stage=stage, lkg={"sha": lkg_sha})
    python_is(tmp_path, "exit 0")
    p = bash(step("promote", "Recover, smoke tests")["run"], tmp_path)
    assert p.returncode == 0, p.stderr
    assert f"--sha {want} --out" in calls(tmp_path)


# ---------------------------------------------------------------- A6 / D-8: the inputs, printed
INPUTS = {"IN_LANE": "scoped", "IN_BASELINE": OLD_SHA, "IN_BRANCH": "release/x", "TOOLING_SHA": TOOL, "MAX_AGE_H": "24"}


def test_the_values_are_printed_first_one_per_line(tmp_path):
    s = step("promote", PRINTS[0])
    assert set(s["env"]) == set(INPUTS) - {"TOOLING_SHA"}
    p = bash(s["run"], tmp_path, **{**INPUTS, "IN_BASELINE": "x\n::error::forged", "IN_BRANCH": ""})
    lines = p.stdout.splitlines()
    assert p.returncode == 0 and len(lines) == 6 and not any(x.startswith("::") for x in lines)
    for name, value in (("sha", RUN_SHA), ("tooling_sha", TOOL), ("lane", "scoped"), ("evidence age", "at most 24 h")):
        assert any(x.startswith(name) and value in x for x in lines), name


def test_the_printed_age_limit_is_the_one_the_gate_uses():
    src = (GJ / "release_count_gate.py").read_text(encoding="utf-8")
    limit = re.search(r"^MAX_AGE_H_DEFAULT, .* = (\d+),", src, re.M)[1]
    assert [step("promote", p)["env"]["MAX_AGE_H"] for p in PRINTS] == [limit, limit]
    assert "--max-age-h" not in WF.read_text(encoding="utf-8")


def evidence(tmp, lane="scoped", hours=1.0, **kw):
    made = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    doc = {"app_sha": RUN_SHA, "tooling_sha": TOOL, "baseline_sha": OLD_SHA, "generated_at": made.isoformat(timespec="seconds"), **kw}
    d = tmp / "staging_evidence/gate"
    d.mkdir(parents=True)
    (tmp / "staging_evidence/staging_evidence.json").write_text(json.dumps(doc), encoding="utf-8")
    (d / f"staging_evidence_maintenance_gate_{RUN_SHA[:12]}.json").write_text("{}", encoding="utf-8")
    if lane:
        (d / f"release_impact_gate_{RUN_SHA[:12]}.json").write_text(json.dumps({"lane": lane}), encoding="utf-8")


def compared(tmp, **env):
    p = bash(step("promote", PRINTS[1])["run"], tmp, **{**INPUTS, **env})
    assert p.returncode == 0, p.stderr
    return [x for x in p.stdout.splitlines() if x.startswith("::error")], p.stdout


@pytest.mark.parametrize("ev,env,names", [
    ({}, {}, []),
    ({"lane": None}, {"IN_LANE": "full", "IN_BASELINE": ""}, []),
    ({"lane": None}, {"IN_LANE": "presentation"}, []),
    ({"tooling_sha": OLD_SHA}, {}, ["tooling_sha"]),
    ({"baseline_sha": TOOL}, {}, ["baseline_sha"]),
    ({}, {"IN_BASELINE": ""}, ["baseline_sha"]),
    ({}, {"IN_LANE": "full"}, ["lane"]),
    ({"lane": None}, {}, ["lane"]),
    ({"app_sha": OLD_SHA}, {}, ["sha"]),
    ({"hours": 25}, {}, ["too old"]),
    ({"hours": 23.5}, {}, []),
    ({"generated_at": "soon"}, {}, ["generated_at"]),
    ({"tooling_sha": None, "hours": 30}, {}, ["tooling_sha", "too old"]),
])
def test_after_a_stop_the_wrong_input_is_named_in_one_line(tmp_path, ev, env, names):
    evidence(tmp_path, **ev)
    errors, out = compared(tmp_path, **env)
    assert len(errors) == len(names), out
    for line, name in zip(errors, names):
        assert f"::{name}: input" in line or name in line.split("::")[1], line
    assert ("another cause" in out) is (not names)


def test_without_readable_evidence_nothing_is_claimed(tmp_path):
    errors, out = compared(tmp_path)
    assert errors == [] and "nothing to compare" in out
    (tmp_path / "staging_evidence").mkdir()
    (tmp_path / "staging_evidence/staging_evidence.json").write_text("{broken", encoding="utf-8")
    errors, out = compared(tmp_path)
    assert errors == [] and "nothing to compare" in out
