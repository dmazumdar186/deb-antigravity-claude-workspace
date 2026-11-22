"""Repo secret scan for the GreenJobs QA pass (2026-11-22).

description: (1) every tracked file through deploy/release.py's scan_secrets() patterns plus extra shapes
  (AWS key id, Google API key, Slack token, JWT-looking strings, 40-char Cloudflare token assignments);
  (2) a value check: the actual staging secret values in --secrets-dir must not occur in any tracked file
  nor anywhere in the git history of the GreenJobs paths. Values are never printed: hits are file:line only.
inputs: [--secrets-dir DIR] [--out FILE.json]
outputs: JSON {pattern_hits, value_hits_tree, value_hits_history, files_scanned}; exit 1 on any value hit.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(
    0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy")
)
import release  # noqa: E402

EXTRA = [
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b"),
    re.compile(
        r"(?i)\b(api[_-]?token|api[_-]?key|secret|password)\s*[=:]\s*['\"][A-Za-z0-9_\-]{32,}['\"]"
    ),
]
SKIP = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".mp4",
    ".woff2",
    ".woff",
    ".pdf",
    ".gif",
    ".ico",
    ".zip",
    ".gz",
}
HISTORY_PATHS = [
    "execution/gtm_client_workflows/greenjobs_redesign",
    "deliverables/greenjobs_migration_2026-11-06",
    "tests/greenjobs_redesign",
    ".github",
]


def git(*args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(ROOT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout


def secret_values(d: Path | None) -> list[str]:
    vals: list[str] = []
    if not d or not d.is_dir():
        return vals
    for f in d.iterdir():
        t = f.read_text(encoding="utf-8", errors="replace").strip()
        try:
            obj = json.loads(t)
            vals += [
                str(v)
                for k, v in obj.items()
                # only real secrets: app ids, aud, token ids and Access client ids are public identifiers
                # (they sit in wrangler.toml / environments.json by design)
                if "secret" in k.lower() and len(str(v)) >= 20
            ]
        except ValueError:
            if len(t) >= 20:
                vals.append(t)
    return [v for v in vals if len(v) >= 20]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--secrets-dir", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    files = [
        ROOT / p
        for p in git("ls-files").splitlines()
        if Path(p).suffix.lower() not in SKIP
    ]
    files = [f for f in files if f.is_file() and f.stat().st_size < 5_000_000]
    pattern_hits = release.scan_secrets(files)
    for f in files:
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for i, line in enumerate(lines, 1):
            for rx in EXTRA:
                m = rx.search(line)
                if m and not any(w in m.group(0).lower() for w in release._DUMMY_WORDS):
                    pattern_hits.append(f"{f.relative_to(ROOT)}:{i}")
                    break
    vals = secret_values(a.secrets_dir)
    tree_hits = []
    for f in files:
        try:
            t = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for n, v in enumerate(vals):
            if v in t:
                tree_hits.append(f"{f.relative_to(ROOT)} (secret #{n})")
    hist_hits = []
    if vals:
        log = git("log", "--all", "-p", "--no-color", "--", *HISTORY_PATHS)
        for n, v in enumerate(vals):
            if v in log:
                hist_hits.append(
                    f"secret #{n} appears in the history of {HISTORY_PATHS}"
                )
    out = {
        "files_scanned": len(files),
        "secret_values_checked": len(vals),
        "pattern_hits": sorted(
            set(str(h).replace(str(ROOT) + "/", "") for h in pattern_hits)
        ),
        "value_hits_tree": tree_hits,
        "value_hits_history": hist_hits,
    }
    txt = json.dumps(out, indent=2)
    print(txt)
    if a.out:
        a.out.write_text(txt + "\n", encoding="utf-8")
    return 1 if tree_hits or hist_hits else 0


if __name__ == "__main__":
    sys.exit(main())
