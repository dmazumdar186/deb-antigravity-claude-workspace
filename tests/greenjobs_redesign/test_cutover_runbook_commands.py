"""pytest: CUTOVER_RUNBOOK commands match the scripts they run (audit 2026-12-01 H1, H2, H3, M1-M4).

1. Every importer / reconcile invocation in the runbook uses only flags that script's argparse accepts, and a valid
   `--report` (H1: `strategies_import.py --report accounts --registration-csv ...` is refused by this check).
2. The rows 5-6 block wires candidate config 3.1 (candidates + profiles, applied after accounts), passes exactly the
   accepted recovery reasons of the recorded operator decision (qa/evidence/decision_no_email_holders_2026-12-02.md:
   `cv_not_in_export`, `email_absent`, `email_invalid`), the CV flags, `--uk-jobs-csv` for the IE reconcile and `--max-explained 0`,
   runs the importers / reconciles in parallel with per-job exit checks, and is valid bash.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

import accounts_import as ai
import reconcile_accounts as ra
import reconcile_jobs as rj
import strategies_full_import as sfi
import strategies_import as si

ROOT = Path(__file__).resolve().parents[2]
RB = ROOT / "deliverables/greenjobs_migration_2026-11-06/build/CUTOVER_RUNBOOK.md"
DECISION = ROOT / "deliverables/greenjobs_migration_2026-11-06/qa/evidence/decision_no_email_holders_2026-12-02.md"
DECISION_REL = "qa/evidence/decision_no_email_holders_2026-12-02.md"
PARSERS = {
    "accounts_import": ai.parser,
    "strategies_import": si.build_parser,
    "reconcile_accounts": ra.parser,
    "reconcile_jobs": rj.parser,
    "strategies_full_import": sfi.build_parser,
}
SCRIPT_RE = re.compile(r"\b(" + "|".join(PARSERS) + r")\.py\b")


def flags_of(name: str) -> set[str]:
    return {o for a in PARSERS[name]()._actions for o in a.option_strings}


def problems_in(text: str) -> list[str]:
    """Each script invocation (from its name to the next script name or the end of the span): unknown flags, and a
    --report the script does not accept."""
    out = []
    hits = list(SCRIPT_RE.finditer(text))
    for i, m in enumerate(hits):
        name = m.group(1)
        seg = text[m.end() : hits[i + 1].start() if i + 1 < len(hits) else len(text)]
        known = flags_of(name)
        for f in re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]*)", seg):
            if f not in known:
                out.append(f"{name}: unknown flag {f}")
        rep = re.search(r"--report\s+([a-z]+)", seg)
        if rep and name == "strategies_import" and rep.group(1) not in si.REPORTS:
            out.append(f"{name}: --report {rep.group(1)} (use accounts_import.py)")
    return out


def runbook_spans() -> list[str]:
    s = RB.read_text(encoding="utf-8")
    fenced = re.findall(r"```\n(.*?)```", s, flags=re.S)
    prose = re.sub(r"```\n.*?```", "", s, flags=re.S)
    spans = [x for x in re.findall(r"`([^`]+)`", prose) if SCRIPT_RE.search(x)]
    spans += [
        line
        for block in fenced
        for line in block.splitlines()
        if SCRIPT_RE.search(line)
    ]
    return spans


def rows56_block() -> str:
    s = RB.read_text(encoding="utf-8")
    return s[s.index("**Rows 5 and 6**") :].split("```", 2)[1]


def test_flag_check_catches_the_audited_t1_accounts_command():
    old_t1 = (
        "strategies_import.py --report accounts --site S --registration-csv ... --profiles-csv ... "
        "--cv-dir ... --emit-sql x.sql --cv-manifest-out y.json"
    )
    p = problems_in(old_t1)
    assert "strategies_import: --report accounts (use accounts_import.py)" in p
    assert "strategies_import: unknown flag --registration-csv" in p
    assert problems_in("reconcile_jobs.py --site ie --no-explained") == [
        "reconcile_jobs: unknown flag --no-explained"
    ]


def test_every_runbook_invocation_uses_real_flags():
    spans = runbook_spans()
    assert len(spans) >= 10
    bad = [f"{p}  <- {sp[:90]!r}" for sp in spans for p in problems_in(sp)]
    assert bad == []


def test_rows_5_6_block_wires_the_audit_fixes():
    b = rows56_block()
    lines = {n: [ln for ln in b.splitlines() if f"$GJ/{n}.py" in ln] for n in PARSERS}
    cand = [
        ln
        for ln in lines["strategies_import"]
        if "--report candidates" in ln or "--report profiles" in ln
    ]
    assert len(cand) == 2 and all(
        "--candidate-config $R/candidate_config.json" in ln and "--emit-sql" in ln
        for ln in cand
    )
    assert (
        "candidate_config_2026-11-30.json $R/candidate_config.json" in b
    )  # inputs only from the run folder
    order = (
        re.search(r"for f in ([a-z_ ]+); do\n\s*\$WR d1 execute", b).group(1).split()
    )
    assert order == [
        "ie_accounts",
        "uk_accounts",
        "ie_candidates",
        "uk_candidates",
        "ie_profiles",
        "uk_profiles",
        "ie_jobs",
        "uk_jobs",
        "ie_applications",
        "uk_applications",
    ]
    (racc,) = lines["reconcile_accounts"]
    assert re.findall(r"--accept-recovery-reason (\S+)", racc) == decision_reasons()
    assert "--cv-dir" in racc and "--cv-manifest " in racc
    (rjob,) = lines["reconcile_jobs"]
    assert "--max-explained 0" in rjob and '"${UKJ[@]}"' in rjob
    assert (
        b.count("UKJ=(); [ $S = ie ] && UKJ=(--uk-jobs-csv $R/uk_jobs.csv)") == 2
    )  # import and reconcile alike
    # parallel with per-job exit checks; the serial apply only after every importer exited 0; no `exit` (would end
    # the dpa_guard shell and delete the run folder)
    assert (
        b.count("waitall ||") == 1
        and "waitall &&" in b
        and sum(ln.lstrip().startswith("bg ") for ln in b.splitlines()) == 5  # the 5 importer lines, in parallel
        and sum(ln.lstrip().startswith("sq ") for ln in b.splitlines()) == 2  # reconciles serial (ccbf4bdf: 15 GB container)
    )
    assert not re.search(r"(^|[;&|{(]|then|do)\s*exit\b", b, flags=re.M)  # `exit` as a command


def decision_reasons() -> list[str]:
    """The accepted recovery reasons the operator recorded (2 Dec), in the order the decision states them."""
    d = DECISION.read_text(encoding="utf-8")
    m = re.search(r"Gate run with:(.*?)\(rows", d, flags=re.S)
    assert m, "decision file no longer states the gate flags"
    return re.findall(r"--accept-recovery-reason\s+(\S+)", m.group(1))


def test_email_recovery_reasons_are_an_operator_decision_not_a_default():
    """email_absent / email_invalid are accepted ONLY because the operator recorded the exception (2 Dec): the
    generic T-1 gate still shows the default (cv_not_in_export only), and every runbook command that accepts an
    email_* reason passes exactly the decision's list, with the decision file cited in the runbook."""
    s = RB.read_text(encoding="utf-8")
    d = DECISION.read_text(encoding="utf-8")
    assert "Operator exception" in d and "operator" in d.lower()
    assert decision_reasons() == ["cv_not_in_export", "email_absent", "email_invalid"]
    assert "[OPERATOR DECISION] holders with no usable email" in s
    assert "Never added by default." in s
    assert DECISION_REL in s
    t1 = s[s.index("**HARD GATE: accounts reconciliation, per site.**") : s.index("[OPERATOR DECISION] holders")]
    assert re.findall(r"--accept-recovery-reason\s+(\S+)", t1.replace("\n", " ")) == ["cv_not_in_export"]
    email_spans = [
        sp
        for sp in runbook_spans()
        if "reconcile_accounts.py" in sp and re.search(r"--accept-recovery-reason\s+email_", sp)
    ]
    assert email_spans, "the switch-day reconciles must carry the recorded exception"
    for sp in email_spans:
        assert re.findall(r"--accept-recovery-reason\s+(\S+)", sp) == decision_reasons(), sp


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_rows_5_6_block_is_valid_bash():
    p = subprocess.run(
        ["bash", "-n"], input=rows56_block(), text=True, capture_output=True
    )
    assert p.returncode == 0, p.stderr
