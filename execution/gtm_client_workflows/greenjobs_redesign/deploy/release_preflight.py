#!/usr/bin/env python3
"""Offline release preflight: every reason a staging run would be refused, all at once, before anything is deployed.

It repeats the later gates by calling their own functions (nothing is copied) and adds four checks they lack. The
later gates stay as they are; this one only makes their answer arrive in seconds instead of after a deploy.

Checks: [branch] release_branch_gate.check; [plan] release_impact_gate.plan; [count] release_count_gate.compute_impact;
[payload-test] every unit-test file a required `ci` case runs exists in the release; [d1-id] staging is bound to the
expected database and not to a production one; [bare-d1] no workflow addresses a remote D1 without --env;
[tooling] the pinned tooling is on main; with --require-ci also [ci] greenjobs-ci has a run for exactly this sha that
passed (one still running is a warning: the later gate reads its result).

Inputs:  --repo (full-history checkout holding the release sha and origin/main), --sha, --branch ("" = main),
         --baseline-sha, --lane, --tooling-sha, --tool-root (checkout of the tooling; default: the one this file is in).
         git only: no network, no secret, nothing is written, nothing from the release is executed. --require-ci is
         the one exception: a read of the GitHub Actions run list with GH_TOKEN or GITHUB_TOKEN.
Outputs: one ::error:: line per problem, a PREFLIGHT line. Exit 0 = no problem, 1 = at least one.
[plan], [count] and [payload-test] describe the per-change lane; in the other lanes they are printed as warnings,
because those lanes have their own gates. Without a baseline (a push-triggered run) they are printed as not checked.

    python3 release_preflight.py --sha <40 hex> --branch release/<name> --baseline-sha <40 hex> --lane scoped \
        --require-ci
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import tomllib
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
GP = "execution/gtm_client_workflows/greenjobs_redesign"
PAYLOAD_TESTS = "tests/greenjobs_redesign/platform"
STAGING_ENV = "staging-gj"
LANES = ("scoped", "full", "presentation")
SHA_RE = re.compile(r"[0-9a-f]{40}")
UUID_RE = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
D1_EXEC = re.compile(r"\bd1\s+(execute|export|info|delete|time-travel\s+\w+|migrations\s+(?:apply|list))\b")
REMOTE_ONLY = ("export", "info", "delete", "time-travel")  # no local database: always the account's


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120
    )


def show(repo: Path, ref: str, path: str) -> str | None:
    r = git(repo, "show", f"{ref}:{path}")
    return r.stdout if r.returncode == 0 else None


def _static(node: ast.AST, names: dict):
    """The value of a literal / name / tuple / tuple sum; KeyError or TypeError when it is not that simple."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return names[node.id]
    if isinstance(node, (ast.Tuple, ast.List)):
        out: list = []
        for e in node.elts:
            out += list(_static(e.value, names)) if isinstance(e, ast.Starred) else [_static(e, names)]
        return tuple(out)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _static(node.left, names) + _static(node.right, names)
    raise KeyError(type(node).__name__)


def ci_test_files(src: str) -> dict[str, tuple[list[str], bool]]:
    """{case id: (test files its runner needs, True when all of them could be read)} from matrix_signin.py's source."""
    names: dict = {}
    funcs: dict[str, ast.FunctionDef] = {}
    runners: dict[str, str] = {}
    for n in ast.parse(src).body:
        if isinstance(n, ast.FunctionDef):
            funcs[n.name] = n
        if not isinstance(n, ast.Assign):
            continue
        for t in n.targets:
            try:
                v = _static(n.value, names)
            except (KeyError, TypeError):
                continue  # not a constant; if a runner uses it as a file list, that runner is reported as unreadable
            if isinstance(t, ast.Name):
                names[t.id] = v
            elif isinstance(t, ast.Tuple) and isinstance(v, tuple):
                names.update({x.id: y for x, y in zip(t.elts, v, strict=False) if isinstance(x, ast.Name)})
        if isinstance(n.value, ast.Dict):
            for k, v in zip(n.value.keys, n.value.values, strict=True):
                if isinstance(k, ast.Constant) and isinstance(v, ast.Name) and v.id.startswith("ci_"):
                    runners[k.value] = v.id
    out = {}
    for cid, fn in runners.items():
        files, readable = [], fn in funcs
        for c in ast.walk(funcs[fn]) if fn in funcs else ():
            if isinstance(c, ast.Call) and getattr(c.func, "id", "") == "payload_node_tests":
                try:
                    files += [str(f) for f in _static(c.args[1], names)]
                except (KeyError, TypeError, IndexError):
                    readable = False
        out[cid] = (list(dict.fromkeys(files)), readable)
    return out


def bare_d1(name: str, text: str) -> list[str]:
    """wrangler D1 commands that may reach the account without --env: there the NAME picks the database (28 Dec)."""
    local_arrays = {m[1] for m in re.finditer(r"\b(\w+)=\(([^)]*)\)", text) if "--local" in m[2]}
    out = []
    joined = re.sub(r"\\\n", " \0", text)
    line = 1
    for ln in joined.split("\n"):
        here, line = line, line + 1 + ln.count("\0")
        if ln.lstrip().startswith("#"):
            continue
        for m in D1_EXEC.finditer(ln):
            before = ln[: m.start()]
            if not re.search(r"wrangler\S*\s*(?:--?\S+\s+)*$", before, re.I):
                continue  # prose or an echo, not a command
            seg = re.split(r"\s(?:&&|\|\||\|)\s", ln[m.start() :])[0]
            if re.search(r"\s(--env|-e)[\s=]", seg) or re.search(r"\s(--env|-e)[\s=]", before.rsplit("wrangler", 1)[-1]):
                continue
            local = "--local" in seg or any(f"${{{a}[@]}}" in seg for a in local_arrays)
            if local and "--remote" not in seg and not m[1].startswith(REMOTE_ONLY):
                continue
            out.append(f"[bare-d1] {name}:{here}: no --env, so the database is looked up by name: {seg.strip()[:110]}")
    return out


def d1_problems(payload_toml: str | None, tool_toml: str, cfg: dict) -> list[str]:
    """The release's staging binding against environments.json d1_id, or against the tooling's own while that is absent."""
    if payload_toml is None:
        return ["[d1-id] the release has no platform_worker/wrangler.toml"]
    try:
        toml, ref = tomllib.loads(payload_toml), tomllib.loads(tool_toml)
    except tomllib.TOMLDecodeError as e:
        return [f"[d1-id] wrangler.toml is not readable: {e}"]

    def ids(doc: dict, sec: str) -> list[str]:
        return [str(d.get("database_id")) for d in ((doc.get("env") or {}).get(sec) or {}).get("d1_databases") or []]

    envs, out = cfg["envs"], []
    ec = envs[STAGING_ENV]
    prod = [e for e in envs.values() if e.get("kind") == "production"]
    prod_ids = {i for e in prod for d in (toml, ref) for i in ids(d, e["wrangler_env"])}
    prod_ids |= {e["d1_id"] for e in prod if e.get("d1_id")}
    if not any(UUID_RE.fullmatch(i) for i in prod_ids):
        out.append("[d1-id] no production database id found, so staging cannot be told apart from production")
    want = [ec["d1_id"]] if ec.get("d1_id") else ids(ref, ec["wrangler_env"])
    if len(want) != 1 or not UUID_RE.fullmatch(want[0]):
        return [*out, f"[d1-id] no expected database id for {STAGING_ENV} (found {want})"]
    for sec in (ec["wrangler_env"], *(w["wrangler_env"] for w in ec.get("extra_workers") or [])):
        got = ids(toml, sec)
        if got != want:
            out.append(f"[d1-id] [env.{sec}] is bound to {got}, expected {want}")
        if set(got) & prod_ids:
            out.append(f"[d1-id] [env.{sec}] is bound to a production database")
    return out


def change_problems(repo: Path, sha: str, base: str, tool_root: Path, impact, count) -> tuple[list[str], str]:
    """(problems of the change set base..sha, one line saying what was looked at)."""
    if git(repo, "merge-base", "--is-ancestor", base, sha).returncode != 0:
        return [f"[count] baseline {base[:12]} is not an ancestor of {sha[:12]} (or not in this checkout)"], "0 files"
    diff = git(repo, "diff", "--name-only", "--no-renames", base, sha)
    if diff.returncode != 0:
        return [f"[plan] git diff failed: {diff.stderr.strip()[:200]}"], "0 files"
    changed = [x for x in diff.stdout.splitlines() if x]
    g = tool_root / GP
    imap = json.loads((g / "deploy/release_impact_map.json").read_text(encoding="utf-8"))
    cases = json.loads((tool_root / "tests/greenjobs_matrix/cases.json").read_text(encoding="utf-8"))
    pl = impact.plan(changed, imap, cases)
    out = [f"[plan] {x}" for x in pl["refusals"]]
    out += [f"[count] {x}" for x in count.compute_impact(repo, base, sha).get("blocking") or []]
    runners = ci_test_files((g / "matrix_signin.py").read_text(encoding="utf-8"))
    checked = 0
    for cid in pl["by_needs"].get("ci", []):
        files, readable = runners.get(cid, ([], False))
        if not readable:
            out.append(f"[payload-test] {cid}: cannot tell which test files its runner needs")
        for f in files:
            checked += 1
            if git(repo, "cat-file", "-e", f"{sha}:{PAYLOAD_TESTS}/{f}").returncode != 0:
                out.append(f"[payload-test] {cid} runs {f}, which {sha[:12]} does not contain")
    return out, f"{len(changed)} files, {len(pl['required_cases'])} required cases, {checked} test files"


def ci_runs(sha: str) -> list[dict]:
    """Every greenjobs-ci run GitHub lists for `sha`, whatever its state. Raises when that cannot be read."""
    import release  # noqa: PLC0415 - the later gate's own workflow name and repository

    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    if not token:
        raise RuntimeError("GH_TOKEN/GITHUB_TOKEN is not set")
    repo = os.environ.get("GITHUB_REPOSITORY") or release.CI_REPO_DEFAULT
    url = f"https://api.github.com/repos/{repo}/actions/workflows/{release.CI_WORKFLOW}/runs?head_sha={sha}&per_page=50"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "User-Agent": "greenjobs-release/1"})
    with urllib.request.urlopen(req, timeout=30) as resp:  # nosemgrep: fixed api.github.com https URL
        return json.loads(resp.read().decode("utf-8")).get("workflow_runs") or []


def ci_problem(sha: str, fetch=ci_runs) -> tuple[str | None, str | None]:
    """(problem, warning). The later gate judges the newest COMPLETED run; this one also accepts a newer one running."""
    try:
        runs = [r for r in fetch(sha) if r.get("head_sha") == sha]
    except Exception as exc:  # noqa: BLE001 - CI that cannot be read is a refusal, never a pass
        return f"[ci] the greenjobs-ci runs could not be read ({type(exc).__name__})", None
    if not runs:
        return f"[ci] greenjobs-ci never ran for {sha[:12]}: dispatch it on the release branch first", None
    last = max(runs, key=lambda r: r.get("created_at") or "")
    if last.get("status") != "completed":
        return None, f"[ci] greenjobs-ci run {last.get('id')} is still running: the later gate needs it to pass"
    if last.get("conclusion") != "success":
        return f"[ci] greenjobs-ci run {last.get('id')} ended {last.get('conclusion')!r}, not 'success'", None
    return None, None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", type=Path, default=Path("."))
    ap.add_argument("--sha", required=True)
    ap.add_argument("--branch", default="")
    ap.add_argument("--baseline-sha", default="")
    ap.add_argument("--lane", choices=LANES, default="full")
    ap.add_argument("--tooling-sha", default="")
    ap.add_argument("--tool-root", type=Path, default=HERE.parents[3])
    ap.add_argument("--main-ref", default="origin/main")
    ap.add_argument("--require-ci", action="store_true", help="also read GitHub: greenjobs-ci ran for this sha")
    a = ap.parse_args(argv)
    if not SHA_RE.fullmatch(a.sha):
        print("::error::[branch] sha must be 40 lowercase hex chars")
        return 1
    g = a.tool_root / GP
    sys.path[:0] = [str(g / "deploy"), str(g)]
    import release_branch_gate  # noqa: PLC0415
    import release_count_gate  # noqa: PLC0415
    import release_impact_gate  # noqa: PLC0415

    bad: list[str] = []
    try:
        allow = release_branch_gate.load_allowlist(g / "deploy/release_branches.json")
        print(release_branch_gate.check(a.repo, a.sha, a.branch, allow, a.main_ref))
    except release_branch_gate.GateError as e:
        bad.append(f"[branch] {e}")
    if a.tooling_sha and git(a.repo, "merge-base", "--is-ancestor", a.tooling_sha, a.main_ref).returncode != 0:
        bad.append(f"[tooling] tooling sha {a.tooling_sha[:12]} is not on main")
    if a.require_ci:
        problem, warning = ci_problem(a.sha)
        bad += [problem] if problem else []
        if warning:
            print(f"::warning::{warning}")
    cfg = json.loads((g / "deploy/environments.json").read_text(encoding="utf-8"))
    wrangler = f"{GP}/platform_worker/wrangler.toml"
    bad += d1_problems(show(a.repo, a.sha, wrangler), (a.tool_root / wrangler).read_text(encoding="utf-8"), cfg)
    flows = sorted((a.tool_root / ".github/workflows").glob("*greenjobs*.yml"))
    if not flows:
        bad.append("[bare-d1] no GreenJobs workflow found in the tooling")
    for f in flows:
        bad += bare_d1(f.name, f.read_text(encoding="utf-8"))
    if a.baseline_sha:
        found, seen = change_problems(a.repo, a.sha, a.baseline_sha, a.tool_root, release_impact_gate, release_count_gate)
        print(f"change set: {seen}; {len(flows)} workflows")
        if a.lane == "scoped":
            bad += found
        else:
            for p in found:
                print(f"::warning::{a.lane} lane, not refused here: {p[:420]}")
    elif a.lane == "scoped":
        bad.append("[plan] this lane needs a baseline sha")
    else:
        print("::warning::no baseline sha: the change set was not checked here (the maintenance gate still judges it)")
    for p in bad:
        print(f"::error::{p[:600]}")
    print(f"PREFLIGHT {'FAIL' if bad else 'PASS'}: {len(bad)} problem(s) for {a.sha[:12]}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
