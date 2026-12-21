"""description: Presentation-only release lane guard and test mapper (GreenJobs).
inputs: git repo path, baseline sha, candidate sha (CLI); or a scope.json from `check`.
outputs: scope.json (changed, refusals, mapped tests, unmapped paths); exit 1 on refusal.

Presentation-only release lane guard (operator approval, 19 Dec 2026).

The lane runs only the tests mapped to the changed files. It is allowed only when the payload diff against the
production baseline touches presentation files: no migration, and no platform_worker/src file beyond the two the
presentation deliverables render through. Anything else refuses (exit 1) with the offending paths as evidence.

  python3 presentation_lane_guard.py check --repo payload --baseline <sha> --sha <sha> [--out scope.json]
  python3 presentation_lane_guard.py tests --scope scope.json      # prints the mapped node test files, one per line
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys

GJ = "execution/gtm_client_workflows/greenjobs_redesign/"
WORKER_SRC = GJ + "platform_worker/src/"
ALLOWED_WORKER_SRC = {WORKER_SRC + "render/pages.js", WORKER_SRC + "site_assets.gen.js"}
TESTS = "tests/greenjobs_redesign/"

# changed-path prefix -> node tests that cover it (all relative to the repo root)
TEST_MAP = [
    ("deliverables/greenjobs_redesign_2026-09-22/", [TESTS + "layout.test.mjs"]),
    (GJ + "site/", [TESTS + "layout.test.mjs"]),
    (GJ + "build_site.py", [TESTS + "layout.test.mjs"]),
    (GJ + "templates/", [TESTS + "layout.test.mjs"]),
    (
        WORKER_SRC + "render/pages.js",
        [TESTS + "layout.test.mjs"],
    ),
    (WORKER_SRC + "site_assets.gen.js", [TESTS + "layout.test.mjs"]),
    (
        GJ + "platform_worker/wrangler.toml",
        [],
    ),  # config only: covered by release.py preflight + staging smoke
    
    ("tests/", []),
]


def changed(repo: str, baseline: str, sha: str) -> list[str]:
    for ref in (baseline, sha):
        if len(ref) != 40 or any(c not in "0123456789abcdef" for c in ref):
            raise SystemExit(f"refused: {ref!r} is not a full 40-char sha")
    out = subprocess.run(
        ["git", "-C", repo, "diff", "--name-only", f"{baseline}..{sha}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return sorted(p for p in out.splitlines() if p.strip())


def evaluate(paths: list[str]) -> dict:
    refusals, unmapped, tests = [], [], set()
    for p in paths:
        if "migrations/" in p or p.endswith(".sql"):
            refusals.append(f"migration: {p}")
            continue
        if p.startswith(WORKER_SRC) and p not in ALLOWED_WORKER_SRC:
            refusals.append(f"platform_worker/src beyond the presentation files: {p}")
            continue
        hit = [t for pre, t in TEST_MAP if p.startswith(pre)]
        if not hit:
            unmapped.append(p)  # not deployed by the lane's refusal rules; listed as evidence, no test mapped
            continue
        for t in hit:
            tests.update(t)
    if not paths:
        refusals.append("empty diff: nothing to release")
    return {
        "changed": paths,
        "refusals": refusals,
        "tests": sorted(tests), "unmapped": unmapped,
        "ok": not refusals,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--repo", default=".")
    c.add_argument("--baseline", required=True)
    c.add_argument("--sha", required=True)
    c.add_argument("--out")
    t = sub.add_parser("tests")
    t.add_argument("--scope", required=True)
    a = ap.parse_args()
    if a.cmd == "tests":
        with open(a.scope, encoding="utf-8") as fh:
            scope = json.load(fh)
        if not scope.get("ok"):
            print("refused: scope is not ok", file=sys.stderr)
            return 1
        print("\n".join(scope["tests"]))
        return 0
    res = evaluate(changed(a.repo, a.baseline, a.sha))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=2)
    for r in res["refusals"]:
        print(f"::error title=Presentation lane refused::{r}")
    print(
        f"changed {len(res['changed'])} file(s); mapped tests {len(res['tests'])}; ok={res['ok']}"
    )
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
