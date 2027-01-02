"""Offline tests for ops/mint_staging_sessions.py and the cd-staging session wiring (no network, spend 0.00)."""

import importlib.util
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
OPS = REPO / "execution/gtm_client_workflows/greenjobs_redesign/ops"
spec = importlib.util.spec_from_file_location("mint", OPS / "mint_staging_sessions.py")
mint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mint)
WF = REPO / ".github/workflows/greenjobs_cd_staging.yml"


def test_nonstaff_identity_never_on_a_staff_list():
    staff = mint.staff_lists()
    assert "debanjan@prodcraft.fyi" in staff
    assert mint.ROLES["nonstaff"][0] == "debolshop@gmail.com"
    assert mint.guard_nonstaff(staff) is None
    assert mint.guard_nonstaff(staff | {"debolshop@gmail.com"}).startswith("refused")


def test_check_mode_sets_nothing(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(mint.subprocess, "run", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(mint.subprocess, "Popen", lambda *a, **k: calls.append(a))
    assert mint.main(["--repo", "o/r"]) == 0
    assert calls == [] and "--check" in capsys.readouterr().out


def test_dispatch_needs_full_shas():
    assert mint.main(["--repo", "o/r", "--dispatch", "abc"]) == 2


A, B = "a" * 40, "b" * 40
BR = "release/2026-12-21-gre11-erase"


def test_dispatch_sends_release_branch():
    assert mint.dispatch_cmd("o/r", A, B, BR)[-6:] == ["-f", f"sha={A}", "-f", f"baseline_sha={B}", "-f", f"release_branch={BR}"]
    assert not any("release_branch" in x for x in mint.dispatch_cmd("o/r", A, B, ""))


def test_dispatch_guard_refuses_what_authorize_would_reject():
    off_main = lambda sha, ref: ref != "origin/main"
    assert "needs --release-branch" in mint.guard_dispatch(A, B, "", off_main)
    assert mint.guard_dispatch(A, B, BR, off_main) is None
    assert "not on origin/" in mint.guard_dispatch(A, B, BR, lambda s, r: False)
    assert mint.guard_dispatch(A, B, "", lambda s, r: True) is None
    assert mint.guard_dispatch(A, B, "", lambda s, r: None) is None  # git cannot tell: the workflow decides
    for bad in ("main", "release/", "release/UP", "release/a b", "feature/x"):
        assert "must match" in mint.guard_dispatch(A, B, bad, lambda s, r: True)


def test_release_branch_pattern_matches_the_workflow():
    assert mint.BRANCH_RE.pattern in WF.read_text(encoding="utf-8")


def test_release_branch_reaches_the_dispatch(monkeypatch, capsys):
    monkeypatch.setattr(mint, "_on_ref", lambda sha, ref: True)
    assert mint.main(["--repo", "o/r", "--dispatch", A, "--baseline", B, "--release-branch", BR]) == 0
    assert f"release_branch={BR}" in capsys.readouterr().out
    assert mint.main(["--repo", "o/r", "--release-branch", BR]) == 2


def _step(name_part):
    job = yaml.safe_load(WF.read_text(encoding="utf-8"))["jobs"]["deploy-staging"]
    return next(s for s in job["steps"] if name_part in s.get("name", "")), job


def test_workflow_session_wiring():
    ev, job = _step("Run the 97-case matrix")
    assert job["environment"] == "staging-gj"
    run = ev["run"]
    assert "secrets.GREENJOBS_STAGING_GJ_STAFF_SESSION" in ev["env"]["STAFF_SESSION"]
    assert "secrets.GREENJOBS_STAGING_GJ_NONSTAFF_SESSION" in ev["env"]["NONSTAFF_SESSION"]
    assert "umask 077" in run and "$RUNNER_TEMP/gj_staff_session" in run
    assert re.search(r"for needs in [^;]*\blive_signin; do", run), "live_signin must run last"
    assert "live_signin) release_scope_run; stage_sessions; extra=(--session-final)" in run
    assert not re.search(r"echo[^\n]*\$(NON)?STAFF_SESSION\b(?!\")", run.replace('"$STAFF_SESSION"', ""))
    chk, _ = _step("Check the Access session secrets")
    assert "::add-mask::$STAFF_SESSION" in chk["run"] and "::add-mask::$NONSTAFF_SESSION" in chk["run"]
    rm, _ = _step("Remove the Access session files")
    assert rm["if"] == "always()" and "gj_nonstaff_session" in rm["run"]


class _FakeProc:
    def __init__(self, args, **kw):
        self.args = args
        self.session = Path(args[args.index("--session-out") + 1])
        self.code = Path(args[args.index("--code-file") + 1])
        self.killed = False
        _FakeProc.last = self

    def wait(self, timeout=None):
        assert self.code.read_text(encoding="utf-8").strip() == "123456"
        self.session.write_text("S" * 40 + "\n", encoding="utf-8")
        return 0

    def poll(self):
        return 0

    def terminate(self):
        self.killed = True

    def kill(self):
        self.killed = True


def _run_mint(monkeypatch, tmp_path, gh_rc):
    gh_calls = []
    tmpdirs = []
    real_mkdtemp = mint.tempfile.mkdtemp

    def fake_mkdtemp(**kw):
        d = real_mkdtemp(dir=tmp_path, **kw)
        tmpdirs.append(Path(d))
        return d

    class R:
        returncode = gh_rc
        stderr = "boom"

    def fake_run(cmd, **kw):
        gh_calls.append((cmd, kw, kw["stdin"].read()))
        return R()

    monkeypatch.setattr(mint, "REPO", tmp_path)
    monkeypatch.setattr(mint.tempfile, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(mint.subprocess, "Popen", _FakeProc)
    monkeypatch.setattr(mint.subprocess, "run", fake_run)
    monkeypatch.setattr(mint.getpass, "getpass", lambda prompt: "123456")
    rc = mint.mint("staff", "o/r", execute=True)
    return rc, gh_calls, tmpdirs


def test_secret_value_goes_on_stdin_to_staging_env(monkeypatch, tmp_path):
    rc, calls, tmpdirs = _run_mint(monkeypatch, tmp_path, 0)
    assert rc == 0 and len(calls) == 1
    cmd, kw, stdin = calls[0]
    assert cmd[:4] == ["gh", "secret", "set", "GREENJOBS_STAGING_GJ_STAFF_SESSION"]
    assert cmd[cmd.index("--env") + 1] == "staging-gj"
    assert "S" * 40 in stdin.decode() and not any("S" * 40 in c for c in cmd)
    assert "input" not in kw and tmpdirs and not tmpdirs[0].exists()


def test_gh_failure_fails_loud(monkeypatch, tmp_path):
    rc, calls, tmpdirs = _run_mint(monkeypatch, tmp_path, 1)
    assert rc == 1 and len(calls) == 1 and not tmpdirs[0].exists()
    monkeypatch.setattr(mint, "mint", lambda *a: 1)
    monkeypatch.setattr(mint.shutil, "which", lambda n: "/x")
    assert mint.main(["--repo", "o/r", "--execute"]) == 1


# --- R2 handoff (ops/session_handoff_r2.py): offline, wrangler mocked -------------------------------------------
import os  # noqa: E402

import pytest  # noqa: E402

H = mint.H
KEY = b"k" * 40
VAL = "V" * 48
ENV = {"GREENJOBS_STAGING_BUILD_TOKEN": "k" * 40, "GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN": "t" * 30}


def test_seal_unseal_roundtrip_and_aad_binding():
    blob = H.seal(VAL, "staff", KEY, now=1000)
    assert VAL.encode() not in blob
    assert H.unseal(blob, "staff", KEY, now=1001) == VAL
    with pytest.raises(H.HandoffError):
        H.unseal(blob, "nonstaff", KEY, now=1001)  # role bound in AAD
    with pytest.raises(H.HandoffError):
        H.unseal(blob[:4] + b"%010d" % 999999999 + blob[14:], "staff", KEY, now=1001)  # exp bound in AAD


def test_expired_rejected():
    blob = H.seal(VAL, "staff", KEY, now=1000)
    with pytest.raises(H.HandoffError, match="expired"):
        H.unseal(blob, "staff", KEY, now=1000 + H.TTL_S)


def test_wrong_key_rejected():
    blob = H.seal(VAL, "staff", KEY, now=1000)
    with pytest.raises(H.HandoffError, match="undecryptable"):
        H.unseal(blob, "staff", b"x" * 40, now=1001)


def test_code_file_read_once_and_deleted(tmp_path):
    p = tmp_path / "code"
    p.write_text("123456\n", encoding="utf-8")
    assert mint.read_code_file(p, timeout=0) == "123456" and not p.exists()
    assert mint.read_code_file(p, timeout=0) == ""


class _R2:
    """Fake wrangler: an in-memory bucket keyed by object path."""

    def __init__(self):
        self.store, self.calls = {}, []

    def __call__(self, argv, env):
        self.calls.append((argv, env))
        op, key = argv[argv.index("object") + 1], argv[argv.index("object") + 2]
        assert key.startswith("greenjobs-cvs-staging/gj-ci-sessions/") and argv[-1] == "--remote"
        assert env["CLOUDFLARE_ACCOUNT_ID"] == H.STAGING_ACCOUNT
        f = Path(argv[argv.index("--file") + 1]) if "--file" in argv else None
        if op == "put":
            assert oct(f.stat().st_mode & 0o777) == "0o600"
            self.store[key] = f.read_bytes()
        elif op == "get":
            if key not in self.store:
                return 1
            f.write_bytes(self.store[key])
        else:
            self.store.pop(key, None)
        return 0


def test_upload_fetch_deletes_object_and_never_leaks(tmp_path, capsys):
    r2 = _R2()
    sess = tmp_path / "session"
    sess.write_text(VAL + "\n", encoding="utf-8")
    H.upload(sess, "staff", runner=r2, env=ENV)
    out = tmp_path / "staff"
    assert H.fetch("staff", out, runner=r2, env=ENV) == 0
    assert out.read_text().strip() == VAL and oct(out.stat().st_mode & 0o777) == "0o600"
    assert r2.store == {} and [c[0][c[0].index("object") + 1] for c in r2.calls] == ["put", "get", "delete"]
    assert all(VAL not in " ".join(a) for a, _ in r2.calls)
    o = capsys.readouterr()
    assert VAL not in o.out and VAL not in o.err
    out.unlink()
    assert H.fetch("staff", out, runner=r2, env=ENV) == 3 and not out.exists()  # single use


def test_fetch_expired_or_wrong_key_writes_nothing_but_deletes(tmp_path):
    r2 = _R2()
    key = H.object_key("staff")
    r2.store[key] = H.seal(VAL, "staff", KEY, now=1000)
    out = tmp_path / "staff"
    assert H.fetch("staff", out, runner=r2, env=ENV) == 3 and not out.exists() and key not in r2.store
    r2.store[key] = H.seal(VAL, "staff", b"x" * 40)
    assert H.fetch("staff", out, runner=r2, env=ENV) == 3 and not out.exists() and key not in r2.store


def test_wrangler_timeout_fails_closed(monkeypatch, tmp_path):
    seen = {}

    def hang(*a, **k):
        seen.update(k)
        raise H.subprocess.TimeoutExpired(a[0], k.get("timeout"))

    monkeypatch.setattr(H.subprocess, "run", hang)
    out = tmp_path / "staff"
    assert H.fetch("staff", out, env=ENV) == 3 and not out.exists()
    assert seen["timeout"] == 120


def test_fetch_delete_failure_writes_nothing(tmp_path):
    r2 = _R2()
    r2.store[H.object_key("staff")] = H.seal(VAL, "staff", KEY)

    def no_delete(argv, env):
        return 1 if "delete" in argv else r2(argv, env)

    out = tmp_path / "staff"
    assert H.fetch("staff", out, runner=no_delete, env=ENV) == 3 and not out.exists()


def test_child_env_is_minimal():
    src = {**ENV, "PATH": "/bin", "HOME": "/h", "HTTPS_PROXY": "http://p", "NODE_EXTRA_CA_CERTS": "/ca",
           "GREENJOBS_SMOKE_BUILD_TOKEN": "s" * 30, "CF_ACCESS_CLIENT_SECRET": "a" * 30}
    child = H.cf_env(src)
    assert child["CLOUDFLARE_API_TOKEN"] == "t" * 30 and child["CLOUDFLARE_ACCOUNT_ID"] == H.STAGING_ACCOUNT
    assert {"PATH", "HOME", "HTTPS_PROXY", "NODE_EXTRA_CA_CERTS"} <= set(child)
    for k in ("GREENJOBS_STAGING_BUILD_TOKEN", "GREENJOBS_SMOKE_BUILD_TOKEN", "CF_ACCESS_CLIENT_SECRET",
              "GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN"):
        assert k not in child


def test_main_guard_refusal_exits_3_without_traceback(monkeypatch, tmp_path, capsys):
    for k in H.KEY_ENVS + H.TOKEN_ENVS + H.ACCOUNT_ENVS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GREENJOBS_STAGING_BUILD_TOKEN", "k" * 40)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "t" * 30)
    monkeypatch.setattr(H, "BUCKET", "greenjobs-cvs")  # _r2 guard raises inside fetch
    assert H.main(["fetch", "--role", "staff", "--out", str(tmp_path / "s")]) == 3
    assert "Traceback" not in capsys.readouterr().err


def test_refuses_non_staging_account():
    with pytest.raises(H.HandoffError):
        H.cf_env({**ENV, "GREENJOBS_STAGING_GJ_CLOUDFLARE_ACCOUNT_ID": "0" * 32})


def test_mint_r2_sink_with_code_file(monkeypatch, tmp_path, capsys):
    r2 = _R2()
    monkeypatch.setattr(mint, "REPO", tmp_path)
    monkeypatch.setattr(mint.subprocess, "Popen", _FakeProc)
    monkeypatch.setattr(mint.subprocess, "run", lambda *a, **k: pytest.fail("gh must not run"))
    monkeypatch.setattr(mint.getpass, "getpass", lambda p: pytest.fail("no hidden prompt with --code-file"))
    real = H.upload
    monkeypatch.setattr(H, "upload", lambda f, role: real(f, role, runner=r2, env=ENV))
    cf = tmp_path / "code_in"
    cf.write_text("123456", encoding="utf-8")
    assert mint.mint("staff", "o/r", True, code_in=cf, sink="r2") == 0
    assert not cf.exists() and H.object_key("staff") in r2.store
    o = capsys.readouterr()
    assert "S" * 40 not in o.out + o.err and "123456" not in o.out + o.err
    assert H.unseal(r2.store[H.object_key("staff")], "staff", KEY) == "S" * 40


def test_workflow_r2_fallback_wiring():
    ev, _ = _step("Run the 97-case matrix")
    run = ev["run"]
    assert "session_handoff_r2.py fetch" in run and '::add-mask::$v' in run
    assert run.index("session_handoff_r2.py") < run.index("stage_sessions()")


def test_stale_ref_is_refetched_before_refusing(monkeypatch):
    answers, fetched = [False, True], []
    monkeypatch.setattr(mint, "_on_ref", lambda sha, ref: answers.pop(0))
    monkeypatch.setattr(mint.subprocess, "run", lambda cmd, **k: fetched.append(cmd))
    assert mint._on_fresh_ref(A, f"origin/{BR}") is True
    assert fetched[0][-3:] == ["--quiet", "origin", BR]
    monkeypatch.setattr(mint, "_on_ref", lambda sha, ref: False)
    assert mint._on_fresh_ref(A, "origin/main") is False


def test_missing_wrangler_refuses_before_any_code_is_mailed(monkeypatch, capsys):
    """29 Dec: the code was mailed and used, then the R2 put failed because wrangler was not installed."""
    monkeypatch.setattr(H, "key_secret", lambda *a: b"k" * 32)
    monkeypatch.setattr(H, "cf_env", lambda *a: {})
    monkeypatch.setattr(H, "run_cmd", lambda argv, env: 1)
    called = []
    monkeypatch.setattr(mint, "mint", lambda *a, **k: called.append(a) or 0)
    assert mint.main(["--repo", "o/r", "--role", "staff", "--sink", "r2", "--execute"]) == 2
    assert not called
    assert "npm ci" in capsys.readouterr().err


def test_require_wrangler_passes_when_the_version_call_works():
    seen = []
    H.require_wrangler({"A": "1"}, runner=lambda argv, env: seen.append(argv) or 0)
    assert seen == [H.WRANGLER + ["--version"]]
