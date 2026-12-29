"""H14: a promote ships a fresh BUILD_TOKEN inside its own Worker version, and the smoke proves the export with it.

Run: python3 -m pytest tests/greenjobs_redesign/smoke/test_build_token_h14.py -q
Offline: fake wrangler, made-up values.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_release import (  # noqa: E402,F401  (fixtures and helpers)
    ROOT,
    V_NEW,
    FakeCF,
    cfg,
    mk,
    no_toml_placeholders,
    release,
    resolved,
    seed_stored_lkg,
    staging_pass,
)

MADE_UP = "made-up-build-token-" + "0" * 24
WF = ROOT / ".github/workflows/greenjobs_promote.yml"


class SecretCF(FakeCF):
    """Reads the secrets file while the fake wrangler runs, as the real one does."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.secrets: list[dict] = []
        self.files: list[Path] = []

    def runner(self, argv, env):
        assert MADE_UP not in " ".join(argv) and MADE_UP not in env.values()
        if "--secrets-file" in argv:
            f = Path(argv[argv.index("--secrets-file") + 1])
            assert stat.S_IMODE(f.stat().st_mode) == 0o600
            self.files.append(f)
            self.secrets.append(json.loads(f.read_text(encoding="utf-8")))
        return super().runner(argv, env)


def with_token(cfg, env, tmp_path, token=MADE_UP, execute=True, fake=None):
    rel, fake = mk(
        resolved(cfg), env, tmp_path, fake=fake or SecretCF(), execute=execute
    )
    again = release.Release(
        rel.cfg,
        env,
        rel.sha,
        rel.ledger_dir,
        execute,
        runner=fake.runner,
        api=fake.api,
        http_get=fake.http_get,
        workdir=rel.workdir,
        environ={**rel.environ, "GREENJOBS_NEW_BUILD_TOKEN": token},
    )
    again.sleep = fake.slept.append
    return again, fake


def test_promote_ships_the_token_in_the_version_the_ledger_records(
    cfg, tmp_path, no_toml_placeholders, capsys
):
    rel, fake = with_token(cfg, "production", tmp_path)
    seed_stored_lkg(rel, fake)
    rec = rel.promote(staging_pass(), allow_destructive=True)
    assert fake.secrets == [{"BUILD_TOKEN": MADE_UP}]  # one deploy, only this secret
    assert not any(
        "secret" in c for c in fake.calls
    )  # no `wrangler secret put`: no version lkg.json does not know
    assert sum(c[4:5] == ["deploy"] for c in fake.calls) == 1
    lkg = json.loads((rel.ledger_dir / release.LKG_FILE).read_text(encoding="utf-8"))
    assert rec["worker_version_id"] == lkg["worker_version_id"] == V_NEW
    assert not fake.files[0].exists()
    text = capsys.readouterr().out + "\n".join(rel.log)
    text += "".join(
        p.read_text(encoding="utf-8") for p in tmp_path.rglob("*") if p.is_file()
    )
    assert MADE_UP not in text


def test_the_file_is_removed_when_the_deploy_fails(cfg, tmp_path, no_toml_placeholders):
    rel, fake = with_token(
        cfg, "production", tmp_path, fake=SecretCF(fail_on="--secrets-file")
    )
    with pytest.raises(release.StepError):
        rel.deploy_worker()
    assert fake.files and not fake.files[0].exists()


def test_dry_run_writes_no_file_and_shows_no_value(cfg, tmp_path, capsys):
    rel, fake = with_token(cfg, "production", tmp_path, execute=False)
    rel.deploy_worker()
    out = capsys.readouterr().out
    assert "--secrets-file" in out and MADE_UP not in out and fake.calls == []


def test_no_token_leaves_the_worker_secret_alone(cfg, tmp_path, no_toml_placeholders):
    rel, fake = with_token(cfg, "production", tmp_path, token="")
    rel.deploy_worker()
    assert not any("--secrets-file" in c for c in fake.calls)


@pytest.mark.parametrize(
    "env,token",
    [("staging", MADE_UP), ("production", "short"), ("production", "x" * 40 + "\n$A")],
)
def test_wrong_place_or_weak_value_is_refused_before_any_call(
    cfg, tmp_path, no_toml_placeholders, env, token
):
    rel, fake = with_token(cfg, env, tmp_path, token=token)
    with pytest.raises(release.GateError, match="GREENJOBS_NEW_BUILD_TOKEN") as e:
        rel.preflight()
    assert fake.calls == [] and token not in str(e.value)


# -- workflow


def steps():
    return yaml.safe_load(WF.read_text(encoding="utf-8"))["jobs"]["promote"]["steps"]


def by_id(i):
    return next(s for s in steps() if s.get("id") == i)


def run_token_step(tmp_path, stored, gj=Path(release.__file__).parent):
    out = tmp_path / "out"
    out.write_text("", encoding="utf-8")
    r = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", by_id("build_token")["run"]],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        env={
            "PATH": os.environ["PATH"],
            "STORED": stored,
            "GITHUB_OUTPUT": str(out),
            "GJ": str(gj),
        },
    )
    assert r.returncode == 0, r.stderr
    return r.stdout, out.read_text(encoding="utf-8")


def test_token_step_masks_a_fresh_value_that_release_accepts(tmp_path):
    seen = set()
    for _ in range(2):
        log, out = run_token_step(tmp_path, "")
        value = re.fullmatch(r"value=([0-9a-f]{64})\n", out).group(1)
        assert (
            log == f"::add-mask::{value}\n"
        )  # the mask command is the only place it is printed
        seen.add(value)
    assert len(seen) == 2


def test_token_step_replaces_nothing_when_the_secret_is_stored(tmp_path):
    log, out = run_token_step(tmp_path, MADE_UP)
    assert out == "" and MADE_UP not in log


def test_older_pinned_tooling_gets_no_token_so_the_smoke_skips(tmp_path):
    """The workflow is main's, release.py is tooling_sha's: a value that is never shipped would fail a good release."""
    (tmp_path / "release.py").write_text("# before H14\n", encoding="utf-8")
    log, out = run_token_step(tmp_path, "", gj=tmp_path)
    assert out == "" and "::warning::" in log and "SKIP" in log


def test_promote_and_its_smoke_share_the_value_and_the_restore_smokes_do_not():
    new = "${{ steps.build_token.outputs.value }}"
    ids = [s.get("id") for s in steps()]
    assert ids.index("build_token") < ids.index("promote") < ids.index("smoke")
    assert by_id("build_token")["if"] == by_id("promote")["if"]
    assert by_id("promote")["env"]["GREENJOBS_NEW_BUILD_TOKEN"] == new
    assert by_id("smoke")["env"]["GREENJOBS_SMOKE_BUILD_TOKEN"] == (
        "${{ steps.build_token.outputs.value || secrets.GREENJOBS_PROD_BUILD_TOKEN }}"
    )
    # a restored version has its own older token: the new value there would be a false FAIL, so those stay SKIP
    users = [s.get("id") for s in steps() if "steps.build_token" in json.dumps(s)]
    assert users == ["promote", "smoke"]


def test_a_real_run_takes_the_value_out_of_the_process_environment(
    cfg, tmp_path, monkeypatch, no_toml_placeholders
):
    """Helpers started with os.environ (the ledger CLI, git) must not receive it either."""
    monkeypatch.setenv("GREENJOBS_NEW_BUILD_TOKEN", MADE_UP)
    rel, fake = mk(resolved(cfg), "production", tmp_path, execute=False)
    again = release.Release(
        rel.cfg,
        "production",
        rel.sha,
        rel.ledger_dir,
        False,
        runner=fake.runner,
        api=fake.api,
        http_get=fake.http_get,
        workdir=rel.workdir,
    )
    assert again.new_build_token == MADE_UP
    assert "GREENJOBS_NEW_BUILD_TOKEN" not in again.environ
    assert "GREENJOBS_NEW_BUILD_TOKEN" not in os.environ
