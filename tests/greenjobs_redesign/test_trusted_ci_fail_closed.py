"""Trusted CI fails closed: the verdict of trusted_ci.verify on a complete, realistic evidence dir, and on every way
that dir can be wrong (a recorded failure, an undeclared or silent skip, missing or tampered evidence, a payload file
changed after checkout, sha mismatches, a missing mandatory job). Offline; git and GitHub are faked."""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "execution" / "gtm_client_workflows" / "greenjobs_redesign" / "deploy"))
import release_count_gate as gate  # noqa: E402
import trusted_ci  # noqa: E402

APP, TOOL = "a" * 40, "b" * 40
NOW = dt.datetime(2026, 12, 16, 12, 0, tzinfo=dt.timezone.utc)
W = "execution/gtm_client_workflows/greenjobs_redesign/platform_worker"
OVERLAY = {
    f"{W}/test/a.test.js": b"vitest from tooling",
    "tests/greenjobs_redesign/journeys/journey_a.test.mjs": b"journey from tooling",
    "tests/greenjobs_redesign/security/security_routes.test.mjs": b"security from tooling",
    "tests/greenjobs_redesign/security/security_folder_cv_gate.test.mjs": b"folder gate from tooling",
}
APP_FILE = f"{W}/src/index.js"
POLICY = gate.load_policy()
TPOL = POLICY["trusted_ci"]
ALLOWED = [a["name"] for a in TPOL["allowed_skips"]["tests"]]


def _h(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _tap(n: int, skips: tuple[str, ...] = (), extra: str = "") -> str:
    pts = [f"ok {i + 1} - t{i}" for i in range(n)] + [f"ok {n + i + 1} - {s} # SKIP no export" for i, s in enumerate(skips)]
    return ("TAP version 13\n" + "\n".join(pts) + f"\n{extra}1..{n + len(skips)}\n# tests {n + len(skips)}\n# suites 0\n"
            f"# pass {n}\n# fail 0\n# cancelled 0\n# skipped {len(skips)}\n# todo 0\n# duration_ms 1.0\n")


def _vitest(root: Path, failed: int = 0) -> str:
    return json.dumps({"numTotalTests": 7, "numPassedTests": 7 - failed, "numFailedTests": failed,
                       "numPendingTests": 0, "numTodoTests": 0, "success": failed == 0,
                       "testResults": [{"name": str(root / W / "test" / "a.test.js"), "assertionResults": []}]})


def _records(d: Path, root: Path) -> dict:
    cm = TPOL["command_must_contain"]
    rec = trusted_ci.record
    return {
        "sast": rec("sast", " && ".join(cm["sast"]), 0, root, steps=[
            f"{m.group(1)}={m.group(2)}" for m in map(trusted_ci._SAST_STEP.match,
                                                      (d / "sast_steps.log").read_text().splitlines())]),
        "worker-vitest": rec("worker-vitest", "npm ci && npm test", 0, root, vitest=d / "vitest.json"),
        "python-pytest": rec("python-pytest", " ; ".join(cm["python-pytest"]), 0, root, junit=[d / "pytest_smoke.xml"],
                             files=["tests/greenjobs_redesign/test_dpa_guards.py"]),
        "tests": rec("tests", " ; ".join(cm["tests"]), 0, root, log=d / "tests.log",
                     files=["tests/greenjobs_redesign/test_build.py"]),
        "journeys": rec("journeys", " ".join(cm["journeys"]), 0, root, tap=d / "journeys.tap",
                        files=["tests/greenjobs_redesign/journeys/journey_a.test.mjs"]),
        "security-tenant-isolation": rec(
            "security-tenant-isolation", " ".join(cm["security-tenant-isolation"]), 0, root, tap=d / "security.tap",
            files=["tests/greenjobs_redesign/security/security_routes.test.mjs",
                   "tests/greenjobs_redesign/security/security_folder_cv_gate.test.mjs"]),
    }


def _seal(d: Path, root: Path) -> None:
    """Record every job from the raw reports in d and merge the evidence, exactly as the workflow does."""
    (d / "jobs").mkdir(exist_ok=True)
    jobs = _records(d, root)
    for j, r in jobs.items():
        (d / "jobs" / f"{j}.json").write_text(json.dumps(r))
    man = {"tooling_sha": TOOL, "overlay": [{"path": p, "sha256": _h(b)} for p, b in sorted(OVERLAY.items())], "pruned": []}
    (d / "overlay.json").write_text(json.dumps(man))
    doc = trusted_ci.merge(APP, TOOL, "trusted-ci-run-123-1", man, jobs, NOW, trusted_ci.report_digests(d))
    (d / "trusted_ci.json").write_text(json.dumps(doc, indent=1) + "\n")


@pytest.fixture()
def art(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "_git", lambda repo, *a: (0, OVERLAY[a[1].split(":", 1)[1]])
                        if a[0] == "show" and a[1].split(":", 1)[1] in OVERLAY and a[1].startswith(TOOL) else (1, b""))
    d, root = tmp_path / "art", tmp_path / "payload"
    (d / "manifest").mkdir(parents=True)
    (d / "journeys.tap").write_text(_tap(3))
    (d / "security.tap").write_text(_tap(5))
    (d / "tests.log").write_text(_tap(4, tuple(ALLOWED)) + "Unit+Integration: 9 passed, 0 failed, 0 skipped\n6 passed in 1.0s\n")
    (d / "pytest_smoke.xml").write_text('<testsuite tests="4" failures="0" errors="0" skipped="0"/>')
    (d / "vitest.json").write_text(_vitest(root))
    (d / "sast_steps.log").write_text("".join(f"sast-step {n} rc=0\n" for n in ("scan-secrets", "workspace_sast", "node-check", "check-config")))
    pre = {APP_FILE: _h(b"app"), "tests/greenjobs_redesign/test_dpa_guards.py": _h(b"cand test"),
           "tests/greenjobs_redesign/journeys/journey_a.test.mjs": _h(b"candidate's own journey")}
    post = {**pre, **{p: _h(b) for p, b in OVERLAY.items()}}
    run = {**post, ".tmp/security_qa/wrangler.toml": _h(b"scratch"), ".tmp/x/out.html": _h(b"scratch2")}
    sid = {"head": APP, "tree": "c" * 40, "status": [f" M {p}" if p in pre else f"?? {p}" for p in sorted(OVERLAY)],
           "scratch_tracked": [], "scratch_not_ignored": []}
    for name, m in (("pre_overlay", pre), ("post_overlay", post), ("post_run", run), ("source_id", sid)):
        (d / "manifest" / f"{name}.json").write_text(json.dumps(m))
    _seal(d, root)
    return d, root


def _verify(d: Path, **kw) -> dict:
    return trusted_ci.verify(d, **{"repo": None, "app_sha": APP, "tooling_sha": TOOL, "tooling_repo": Path("."),
                                   "now": NOW, "in_job": True, **kw})


def _mf(d: Path, name: str, fn) -> None:
    f = d / "manifest" / f"{name}.json"
    m = json.loads(f.read_text())
    fn(m)
    f.write_text(json.dumps(m))


def test_clean_evidence_passes_in_job_but_is_not_authoritative(art):
    res = _verify(art[0])
    assert res["problems"] == [] and res["pass"] is True
    assert res["authoritative"] is False and res["scope"] == "in-job"
    assert res["counts"]["tests"] == {"pass": 19, "fail": 0, "skip": 2, "exit_code": 0}


def test_offline_never_passes(art):
    res = _verify(art[0], in_job=False, offline=True)
    assert res["pass"] is False and "github: not checked (offline)" in res["problems"]


class GH:
    def __init__(self, d: Path, conclusion: str = "success"):
        raw = (d / "trusted_ci.json").read_bytes()
        doc = json.loads(raw)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("trusted_ci.json", raw)
        self.zip, self.conclusion = buf.getvalue(), conclusion
        self.log = "\n".join(f"x {j}: pass {r['pass']} fail {r['fail']} skip {r['skip']} exit {r['exit_code']}"
                             for j, r in doc["jobs"].items())

    def __call__(self, path: str) -> bytes:
        if path.endswith("/runs/123"):
            return json.dumps({"id": 123, "head_sha": TOOL, "run_attempt": 1,
                               "path": ".github/workflows/greenjobs_trusted_ci_run.yml"}).encode()
        if "/jobs?" in path:
            return json.dumps({"jobs": [{"id": 9, "name": f"trusted-ci ({APP})", "status": "completed",
                                         "conclusion": self.conclusion, "head_sha": TOOL}]}).encode()
        if path.endswith("/jobs/9/logs"):
            return self.log.encode()
        if path.endswith("/artifacts?per_page=100"):
            return json.dumps({"artifacts": [{"id": 7, "name": f"greenjobs-trusted-ci-{APP}", "expired": False,
                                              "digest": "sha256:" + _h(self.zip)}]}).encode()
        if path.endswith("/artifacts/7/zip"):
            return self.zip
        raise ValueError(f"404 {path}")


def test_github_bound_pass_is_authoritative_and_needs_a_successful_job(art):
    d = art[0]
    res = _verify(d, in_job=False, repo="o/r", api=GH(d))
    assert res["pass"] is True and res["authoritative"] is True and res["problems"] == []
    res = _verify(d, in_job=False, repo="o/r", api=GH(d, "failure"))
    assert res["pass"] is False and any("concluded 'failure'" in x for x in res["problems"])


def _fail_test(d, root):
    (d / "pytest_smoke.xml").write_text('<testsuite tests="308" failures="1" errors="0" skipped="0"/>')
    _seal(d, root)
    # the defect: the step recorded the failure and exited 0; the record itself must carry it
    assert json.loads((d / "jobs" / "python-pytest.json").read_text())["fail"] == 1


def _undeclared_skip(d, root):
    (d / "journeys.tap").write_text(_tap(3, ("a journey nobody declared",)))
    _seal(d, root)


def _silent_skip(d, root):  # dashboard_dom.test.mjs without Chromium: prints SKIP, exits 0, node counts a pass
    (d / "tests.log").write_text(_tap(4, tuple(ALLOWED), "# SKIP  dashboard DOM: chromium missing at /x\n") + "6 passed in 1.0s\n")
    _seal(d, root)


def _declared_twice(d, root):
    (d / "tests.log").write_text(_tap(4, (ALLOWED[0], ALLOWED[0])) + "6 passed in 1.0s\n")
    _seal(d, root)


def _skip_in_other_job(d, root):  # a skip declared for `tests` is not declared for journeys
    (d / "journeys.tap").write_text(_tap(3, (ALLOWED[0],)))
    _seal(d, root)


def _sast_fail(d, root):
    (d / "sast_steps.log").write_text("sast-step scan-secrets rc=0\nsast-step workspace_sast rc=1\n")
    _seal(d, root)


def _sast_edited(d, root):  # record says 4 clean checks, the digested step log says one failed
    (d / "sast_steps.log").write_text("sast-step scan-secrets rc=0\nsast-step workspace_sast rc=1\n")
    doc = json.loads((d / "trusted_ci.json").read_text())
    doc["reports"] = trusted_ci.report_digests(d)
    (d / "trusted_ci.json").write_text(json.dumps(doc))


def _app_changed(d, root):
    _mf(d, "post_run", lambda m: m.update({APP_FILE: _h(b"edited after checkout")}))
    _seal(d, root)


def _app_added(d, root):
    _mf(d, "post_run", lambda m: m.update({f"{W}/src/new.js": _h(b"new")}))
    _seal(d, root)


def _app_removed(d, root):
    _mf(d, "post_run", lambda m: m.pop(APP_FILE))
    _seal(d, root)


def _migration_added(d, root):
    _mf(d, "post_run", lambda m: m.update({"deliverables/x/d1/migrations/0009.sql": _h(b"sql")}))
    _seal(d, root)


def _scratch_preexisting(d, root):  # a path that ships in the candidate checkout is not scratch
    for n in ("pre_overlay", "post_overlay", "post_run"):
        _mf(d, n, lambda m: m.update({".tmp/config.json": _h(b"shipped")}))
    _seal(d, root)


def _overlay_drift(d, root):  # an overlaid harness file rewritten during the run
    _mf(d, "post_run", lambda m: m.update({f"{W}/test/a.test.js": _h(b"rewritten")}))
    _seal(d, root)


def _overlay_touches_app(d, root):
    _mf(d, "post_overlay", lambda m: m.update({APP_FILE: _h(b"overlay wrote app")}))
    _seal(d, root)


def _git_dirty(d, root):
    _mf(d, "source_id", lambda m: m["status"].append(f" M {APP_FILE}"))
    _seal(d, root)


def _wrong_head(d, root):
    _mf(d, "source_id", lambda m: m.update(head="d" * 40))
    _seal(d, root)


def _scratch_tracked(d, root):
    _mf(d, "source_id", lambda m: m.update(scratch_tracked=[".tmp/a"]))
    _seal(d, root)


def _no_manifest(d, root):
    (d / "manifest" / "post_run.json").unlink()
    _seal(d, root)


def _manifest_tampered(d, root):
    _mf(d, "post_run", lambda m: m.update({".tmp/late": _h(b"x")}))


def _report_missing(d, root):
    (d / "security.tap").unlink()


def _job_missing(d, root):
    doc = json.loads((d / "trusted_ci.json").read_text())
    del doc["jobs"]["journeys"]
    (d / "trusted_ci.json").write_text(json.dumps(doc))


def _no_evidence(d, root):
    (d / "trusted_ci.json").unlink()


def _garbage(d, root):
    (d / "trusted_ci.json").write_text("[]")


CASES = [
    (_fail_test, r"gate: job python-pytest: .*not clean: pass 307 fail 1 "),
    (_undeclared_skip, r"gate: job journeys: .*undeclared skip\(s\): \['a journey nobody declared'\]"),
    (_silent_skip, r"gate: job tests: .*undeclared skip\(s\): \['soft-skip: dashboard DOM"),
    (_declared_twice, r"gate: job tests: .*undeclared skip"),
    (_skip_in_other_job, r"gate: job journeys: .*undeclared skip"),
    (_sast_fail, r"gate: job sast: .*not clean: pass 1 fail 1"),
    (_sast_edited, r"raw: job sast: counts .* != raw report"),
    (_app_changed, r"integrity: post-run: application path\(s\) changed after checkout .*src/index\.js"),
    (_app_added, r"integrity: post-run: application path\(s\) changed after checkout .*src/new\.js"),
    (_app_removed, r"integrity: post-run: application path\(s\) changed after checkout"),
    (_migration_added, r"integrity: post-run: application path\(s\) changed after checkout .*0009\.sql"),
    (_scratch_preexisting, r"integrity: post-run: scratch path\(s\) exist in the candidate checkout"),
    (_overlay_drift, r"integrity: overlay \S+a\.test\.js sha256 != payload manifest"),
    (_overlay_touches_app, r"integrity: overlay: application path\(s\) changed by the overlay"),
    (_git_dirty, r"integrity: git status: non-harness path"),
    (_wrong_head, r"integrity: payload HEAD 'dddddddddddd' != candidate"),
    (_scratch_tracked, r"integrity: scratch is tracked or not git-ignored"),
    (_no_manifest, r"integrity: manifest/post_run\.json is not digested"),
    (_manifest_tampered, r"raw: report manifest/post_run\.json sha256 differs"),
    (_report_missing, r"raw: report security\.tap missing"),
    (_job_missing, r"raw: job journeys missing from the evidence"),
    (_no_evidence, r"evidence: trusted_ci\.json missing or unreadable"),
    (_garbage, r"evidence: trusted_ci\.json missing or unreadable"),
]


@pytest.mark.parametrize("mutate,why", CASES, ids=[c[0].__name__.lstrip("_") for c in CASES])
def test_every_wrong_evidence_fails_for_its_reason(art, mutate, why):
    d, root = art
    mutate(d, root)
    res = _verify(d)
    assert res["pass"] is False and res["authoritative"] is False
    assert any(re.search(why, x) for x in res["problems"]), res["problems"]


@pytest.mark.parametrize("kw,why", [({"app_sha": "1" * 40}, "gate: app_sha"), ({"tooling_sha": "2" * 40}, "gate: tooling_sha"),
                                    ({"now": NOW + dt.timedelta(hours=30)}, "gate: generated_at")])
def test_sha_or_age_mismatch_fails(art, kw, why):
    res = _verify(art[0], **kw)
    assert res["pass"] is False and any(x.startswith(why) for x in res["problems"]), res["problems"]


def test_cli_exit_code_follows_the_verdict(art, tmp_path, monkeypatch):
    d, root = art
    monkeypatch.setattr(trusted_ci.dt, "datetime", type("D", (dt.datetime,), {"now": classmethod(lambda c, tz=None: NOW)}))
    argv = ["verify", "--dir", str(d), "--app-sha", APP, "--tooling-sha", TOOL, "--in-job", "--out", str(tmp_path / "v.json")]
    assert trusted_ci.main(argv) == 0
    _fail_test(d, root)
    assert trusted_ci.main(argv) == 1
    assert trusted_ci.main([*argv[:2], str(tmp_path / "nowhere"), *argv[3:]]) == 1


def _canary(tmp_path: Path, art_dir: Path, root: Path) -> Path:
    c = tmp_path / "canary"
    (c / "jobs").mkdir(parents=True)
    (c / "manifest").mkdir()
    (c / "vitest.json").write_text(_vitest(root, failed=3))
    (c / "jobs" / "worker-vitest.json").write_text(json.dumps(
        trusted_ci.record("worker-vitest", "npm ci && npm test", 1, root, vitest=c / "vitest.json")))
    run = json.loads((art_dir / "manifest" / "post_run.json").read_text())
    run[APP_FILE] = _h(b"canary")
    (c / "manifest" / "post_run.json").write_text(json.dumps(run))
    sid = json.loads((art_dir / "manifest" / "source_id.json").read_text())
    sid["status"].append(f" M {APP_FILE}")
    (c / "manifest" / "source_id.json").write_text(json.dumps(sid))
    return c


def test_controls_all_fail_for_the_right_reason(art, tmp_path):
    d, root = art
    res = trusted_ci.controls(d, _canary(tmp_path, d, root), tmp_path / "work", APP, TOOL, Path("."), NOW)
    assert res["baseline"]["pass"] is True
    assert [r["control"] for r in res["controls"] if not r["ok"]] == [], res["controls"]
    assert res["ok"] is True and len(res["controls"]) == len(trusted_ci.CONTROLS) >= 9


def test_controls_catch_a_gate_that_stopped_checking(art, tmp_path, monkeypatch):
    # a control whose mutation no longer makes verify fail must turn the control run red (a no-op gate is not a pass)
    d, root = art
    can = _canary(tmp_path, d, root)
    monkeypatch.setattr(trusted_ci, "verify_integrity", lambda *a, **k: [])
    res = trusted_ci.controls(d, can, tmp_path / "work", APP, TOOL, Path("."), NOW)
    bad = [r["control"] for r in res["controls"] if not r["ok"]]
    assert res["ok"] is False and bad == ["payload-file-modified-after-checkout"]
    res = trusted_ci.controls(d, None, tmp_path / "work2", APP, TOOL, Path("."), NOW)
    assert res["ok"] is False  # no really-executed canary = the two execution controls are not proven


def test_audit_scratch_is_added_only_and_only_post_run():
    pre = {"a.py": "1"}
    post = {"a.py": "1", ".tmp/x": "2"}
    assert trusted_ci.audit_overlay(pre, post, POLICY)["ok"] is False  # overlay audit: no scratch tolerance
    a = trusted_ci.audit_overlay(pre, post, POLICY, scratch=True)
    assert a["ok"] is True and a["scratch_added"] == 1 and a["app_tree_sha256_pre"] == a["app_tree_sha256_post"]
    assert trusted_ci.audit_overlay({**pre, ".tmp/x": "1"}, post, POLICY, scratch=True)["ok"] is False
    assert trusted_ci.audit_overlay(pre, {**post, "tmp/x": "2"}, POLICY, scratch=True)["ok"] is False
    assert TPOL["scratch_allowlist"] == [".tmp/**"]


def test_folder_cv_gate_test_is_trusted_tooling():
    p = "tests/greenjobs_redesign/security/security_folder_cv_gate.test.mjs"
    assert (ROOT / p).is_file() and gate.overlay_path_problem(p, TPOL) is None
    assert gate.path_matches(p, POLICY["ci_job_test_globs"]["security-tenant-isolation"]["globs"])


def test_workflow_gates_after_upload_and_suppresses_nothing():
    y = (ROOT / ".github" / "workflows" / "greenjobs_trusted_ci_run.yml").read_text(encoding="utf-8")
    assert "allow-generated" not in y and "audit-overlay --scratch" in y
    assert not re.search(r"audit-overlay[^\n]*(\\\n[^\n]*)*\|\| true", y)
    up, gate_step = y.index("actions/upload-artifact@"), y.index('"$TCI" verify --in-job')
    assert up < gate_step, "evidence uploads (if: always()) before the gate step can fail the job"
    assert "security_folder_cv_gate.test.mjs" in y and "PW_CHROMIUM" in y and "candidate_sha" in y
    assert "actions: read" in y and '"$TCI" controls' in y and "trusted_ci_candidate.txt" in y
    assert "steps.gate_on_failure.outcome" in y and "matrix" not in y


# ── the consumers (cd-staging, promote) speak the same contract as the verifier ─────────────────────────────────────
WF = ROOT / ".github" / "workflows"
CD_PATH = ".github/workflows/greenjobs_cd_staging.yml"


def _producer_steps(name: str) -> list[str]:
    """The run scripts of the trusted-ci job from the pre-overlay hash to the in-job gate, run-specific names removed."""
    import yaml

    steps = yaml.safe_load((WF / name).read_text(encoding="utf-8"))["jobs"][
        "trusted-ci"
    ]["steps"]
    runs = [s["run"] for s in steps if "run" in s]
    first = next(i for i, r in enumerate(runs) if "manifest/pre_overlay.json" in r)
    return [re.sub(r"\b(cd-staging|trusted-ci-run)-", "RUN-", r) for r in runs[first:]]


def test_cd_staging_produces_evidence_with_the_reference_workflows_steps():
    ref, cd = _producer_steps("greenjobs_trusted_ci_run.yml"), _producer_steps(
        "greenjobs_cd_staging.yml"
    )
    assert (
        len(ref) >= 12 and cd == ref
    ), "cd-staging's trusted-ci steps drifted from greenjobs_trusted_ci_run.yml"
    y = (WF / "greenjobs_cd_staging.yml").read_text(encoding="utf-8")
    job = y[y.index("\n  trusted-ci:") : y.index("\n  deploy-staging:")]
    assert (
        "--reports-dir" in job
        and "manifest/*.json" in job
        and "/vitest.json" in job
        and "raw/*.log" in job
    )
    assert job.index("actions/upload-artifact@") < job.index('"$TCI" verify --in-job')
    assert (
        "python3 - <<" not in job
    ), "no second copy of the gate's rules inside the job"


def test_staging_and_promote_gates_run_the_full_verifier_before_the_count_gate():
    for name, d in (
        ("greenjobs_cd_staging.yml", ".tmp/trusted_ci"),
        ("greenjobs_promote.yml", "trusted_ci_art"),
    ):
        y = (WF / name).read_text(encoding="utf-8")
        v = y.index(
            f'"$GJ/trusted_ci.py" verify --dir {d} --repo "$GITHUB_REPOSITORY" --app-sha "$SHA"'
        )
        call = y[v : y.index("\n", y.index("--out", v))]
        assert '--tooling-sha "$TOOLING_SHA"' in call and "--tooling-repo _gate" in call
        assert (
            "--offline" not in call
            and "--in-job" not in call
            and "--max-age-h" not in call
        )
        assert v < y.index("check-evidence --mode maintenance", v), name
        assert "actions: read" in y
    cd = (WF / "greenjobs_cd_staging.yml").read_text(encoding="utf-8")
    assert (
        "|| tci_rc=$?" in cd
        and '[ "$tci_rc" = 0 ] || {' in cd
        and "trusted_ci_verify.json" in cd
    )
    pr = (WF / "greenjobs_promote.yml").read_text(encoding="utf-8")
    assert (
        'gh run download "$run_id" --repo "$GITHUB_REPOSITORY" -n "greenjobs-trusted-ci-$SHA" -D trusted_ci_art'
        in pr
    )
    assert (
        "cmp -s trusted_ci_art/trusted_ci.json staging_evidence/trusted_ci.json" in pr
    )
    assert (
        "--trusted-ci staging_evidence/trusted_ci.json" not in pr
    ), "the gate reads the verified artifact's copy"


def _old_shape(d: Path) -> None:
    """The evidence cd-staging produced before 16 Dec: merged without report digests, no manifests, no sast steps log."""
    doc = json.loads((d / "trusted_ci.json").read_text())
    man = json.loads((d / "overlay.json").read_text())
    old = trusted_ci.merge(APP, TOOL, "cd-staging-123-1", man, doc["jobs"], NOW)
    assert not old.get("reports")
    (d / "trusted_ci.json").write_text(json.dumps(old, indent=1) + "\n")
    for f in list((d / "manifest").iterdir()) + [
        d / "sast_steps.log",
        d / "vitest.json",
    ]:
        f.unlink()


def test_the_old_cd_staging_evidence_shape_passes_the_count_gate_but_not_the_verifier(
    art,
):
    d = art[0]
    _old_shape(d)
    doc = json.loads((d / "trusted_ci.json").read_text())
    ok, probs = gate.verify_trusted_ci(
        doc, APP, TOOL, gate._cases()[1], POLICY, 24, NOW, Path(".")
    )
    assert probs == [] and set(ok) == set(
        TPOL["jobs"]
    ), "the count gate alone accepts it: it never saw the raw reports"
    res = _verify(d)
    assert res["pass"] is False
    assert (
        "raw: evidence has no report digests: counts are not bound to raw reports"
        in res["problems"]
    )
    assert any(x.startswith("integrity: ") for x in res["problems"])


class StagingGH(GH):
    """A greenjobs-cd-staging run as GitHub reports it under workflow_run: head = the release sha, still in progress."""

    def __init__(self, d: Path, **run):
        super().__init__(d)
        self.run = {
            "id": 123,
            "run_attempt": 1,
            "path": CD_PATH,
            "event": "workflow_run",
            "head_branch": "release/x",
            "head_sha": APP,
            "head_repository": {"full_name": "o/r"},
            "status": "in_progress",
            "conclusion": None,
            **run,
        }

    def __call__(self, path: str) -> bytes:
        if path.endswith("/runs/123"):
            return json.dumps(self.run).encode()
        if "/jobs?" in path:
            return json.dumps(
                {
                    "jobs": [
                        {
                            "id": 9,
                            "name": "trusted-ci",
                            "status": "completed",
                            "conclusion": self.conclusion,
                            "head_sha": self.run["head_sha"],
                        }
                    ]
                }
            ).encode()
        return super().__call__(path)


def _as_staging_run(d: Path) -> None:
    doc = json.loads((d / "trusted_ci.json").read_text())
    doc["run_id"] = "cd-staging-123-1"
    (d / "trusted_ci.json").write_text(json.dumps(doc, indent=1) + "\n")


def test_a_cd_staging_run_is_bound_by_the_staging_provenance_rule(art):
    d = art[0]
    _as_staging_run(d)
    res = _verify(d, in_job=False, repo="o/r", api=StagingGH(d))
    assert res["problems"] == [] and res["authoritative"] is True
    dispatch = {
        "event": "workflow_dispatch",
        "head_branch": "main",
        "head_sha": "d" * 40,
    }
    assert (
        _verify(d, in_job=False, repo="o/r", api=StagingGH(d, **dispatch))["pass"]
        is True
    )
    for bad, why in (
        ({"head_sha": "e" * 40}, "workflow_run head_sha"),
        ({"head_branch": "feature/x"}, "is not release/**"),
        ({"head_repository": {"full_name": "fork/r"}}, "head repository"),
        ({"event": "push"}, "neither workflow_run nor workflow_dispatch"),
        ({"event": "workflow_dispatch", "head_branch": "release/x"}, "not main"),
    ):
        res = _verify(d, in_job=False, repo="o/r", api=StagingGH(d, **bad))
        assert res["pass"] is False and any(why in x for x in res["problems"]), (
            bad,
            res["problems"],
        )
    gh = StagingGH(d)
    gh.conclusion = "failure"
    assert any(
        "concluded 'failure'" in x
        for x in _verify(d, in_job=False, repo="o/r", api=gh)["problems"]
    )


def test_the_reference_workflow_keeps_its_tooling_head_binding(art):
    d = art[0]

    def moved(path: str) -> bytes:
        if path.endswith("/runs/123"):
            return json.dumps(
                {
                    "id": 123,
                    "head_sha": APP,
                    "run_attempt": 1,
                    "event": "workflow_run",
                    "head_branch": "release/x",
                    "head_repository": {"full_name": "o/r"},
                    "path": ".github/workflows/greenjobs_trusted_ci_run.yml",
                }
            ).encode()
        return GH(d)(path)

    res = _verify(d, in_job=False, repo="o/r", api=moved)
    assert res["pass"] is False and any("!= tooling sha" in x for x in res["problems"])


def test_run_trust_problem_still_demands_a_successful_concluded_run_by_default():
    run = {
        "path": CD_PATH,
        "event": "workflow_dispatch",
        "head_branch": "main",
        "status": "in_progress",
        "conclusion": None,
        "head_repository": {"full_name": "o/r"},
    }
    assert "conclusion None" in gate.run_trust_problem(run, APP, "o/r")
    assert gate.run_trust_problem(run, APP, "o/r", concluded=False) is None
