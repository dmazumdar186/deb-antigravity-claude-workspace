"""Summarise `npm audit --json` and `pip-audit -f json` output (offline parser).

description: counts HIGH/CRITICAL findings per ecosystem (pip-audit JSON has no severity, so every
  advisory counts); a missing or unparseable input is null (not measured), never 0.
  Exit 1 when any finding exists or an input is missing/unreadable. A pip advisory listed in
  audit_exceptions.json is reported as accepted and does not fail the run, only while the entry is in
  date, the package version is the accepted one and no fixed version exists.
inputs: --npm FILE --pip FILE --write-json PATH --out-md FILE (issue body) --exceptions FILE --today DATE
outputs: summary on stdout, optional JSON section "audit", optional markdown
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import patch_state  # noqa: E402

BAD = {"high", "critical"}
EXCEPTIONS = Path(__file__).resolve().parent / "audit_exceptions.json"
MAX_EXCEPTION_DAYS = 30


def load(p: Path | None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if p else None
    except (OSError, ValueError):
        return None


def npm_findings(d) -> list[str] | None:
    if not isinstance(d, dict) or not isinstance(d.get("vulnerabilities"), dict):
        return None
    return sorted(
        f"{n} ({v.get('severity')})"
        for n, v in d["vulnerabilities"].items()
        if str(v.get("severity")).lower() in BAD
    )


def active_exceptions(d, today: date) -> list[dict]:
    """Entries that are complete, in date and at most MAX_EXCEPTION_DAYS long. Anything else is ignored, so
    a wrong or expired entry leaves the finding failing."""
    rows = d.get("exceptions") if isinstance(d, dict) else None
    out = []
    for r in rows if isinstance(rows, list) else []:
        try:
            start = date.fromisoformat(r["approved_on"])
            end = date.fromisoformat(r["expires_on"])
            complete = all(
                isinstance(r[k], str) and r[k].strip()
                for k in ("id", "package", "version", "approved_by", "reason")
            )
        except (KeyError, TypeError, ValueError):
            continue
        if (
            complete
            and start <= today <= end
            and (end - start).days <= MAX_EXCEPTION_DAYS
        ):
            out.append(r)
    return out


def accepted_until(dep: dict, vuln: dict, exceptions: list[dict]) -> str | None:
    """Expiry date of the exception that covers this advisory, or None. A released fix ends the exception."""
    if vuln.get("fix_versions") != []:  # a fix exists, or the field is missing
        return None
    ids = {vuln.get("id"), *(vuln.get("aliases") or [])}
    for r in exceptions:
        if (
            r["id"] in ids
            and r["package"].lower() == str(dep.get("name")).lower()
            and r["version"] == dep.get("version")
        ):
            return r["expires_on"]
    return None


def pip_findings(d, exceptions: list[dict] = ()) -> tuple[list[str], list[str]] | None:
    """(open findings, accepted findings), or None when the output is unreadable."""
    deps = d.get("dependencies") if isinstance(d, dict) else d
    if not isinstance(deps, list):
        return None
    found, accepted = [], []
    for dep in deps:
        for v in dep.get("vulns", []):
            line = f"{dep.get('name')}=={dep.get('version')} {v.get('id')}"
            until = accepted_until(dep, v, exceptions)
            if until:
                accepted.append(f"{line} (accepted until {until})")
            else:
                found.append(line)
    return sorted(found), sorted(accepted)


def summarise(npm, pip, exceptions: list[dict] = ()) -> dict:
    n, both = npm_findings(npm), pip_findings(pip, exceptions)
    p, accepted = both if both else (None, [])
    return {
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "npm_high_critical": None if n is None else len(n),
        "pip_advisories": None if p is None else len(p) + len(accepted),
        "findings": (n or []) + (p or []),
        "accepted": accepted,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--npm", type=Path)
    ap.add_argument("--pip", type=Path)
    ap.add_argument("--write-json", type=Path)
    ap.add_argument("--out-md", type=Path)
    ap.add_argument("--exceptions", type=Path, default=EXCEPTIONS)
    ap.add_argument(
        "--today",
        type=date.fromisoformat,
        default=datetime.now(timezone.utc).date(),
    )
    a = ap.parse_args(argv)
    s = summarise(
        load(a.npm), load(a.pip), active_exceptions(load(a.exceptions), a.today)
    )
    if a.write_json:
        patch_state.merge_write(a.write_json, "audit", s)
    unmeasured = s["npm_high_critical"] is None or s["pip_advisories"] is None
    md = [f"GreenJobs weekly dependency audit {s['at']}", ""]
    md += [f"- {f}" for f in s["findings"]] or ["- no HIGH/CRITICAL findings"]
    md += [f"- not failing the run: {x}" for x in s["accepted"]]
    if unmeasured:
        md.append(
            "- an audit output was missing or unreadable (not measured): check the job log"
        )
    print("\n".join(md))
    if a.out_md:
        a.out_md.write_text("\n".join(md) + "\n", encoding="utf-8")
    return 1 if (s["findings"] or unmeasured) else 0


if __name__ == "__main__":
    raise SystemExit(main())
