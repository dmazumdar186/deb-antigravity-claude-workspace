"""Tests for execution/infrastructure/brain.py (offline: Jev key blanked)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from execution.infrastructure import brain  # noqa: E402

SCRIPT = ROOT / "execution" / "infrastructure" / "brain.py"


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_DIR", str(tmp_path / "brain"))
    monkeypatch.setenv("BRAIN_TMP", str(tmp_path / "tmp"))
    monkeypatch.setenv("BRAIN_TODAY", "2026-11-12")
    for k in ("OPENROUTER_API_KEY", "OPENROUTER_API_TOKEN", "OPENROUTER_API_TOEKN"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path


def add(*args: str) -> int:
    return brain.main(["add", *args])


def write(
    lid: str, rule: str, triggers: str, strength: int = 2, confirmed: str = "2026-11-01"
) -> None:
    les = brain.Lesson(
        id=lid,
        rule=rule,
        why="w",
        triggers=brain._split_list(triggers),
        strength=strength,
        created=confirmed,
        confirmed=confirmed,
    )
    brain.save(les)


def test_roundtrip_render_parse():
    les = brain.Lesson(
        id="x",
        rule="Do the thing.",
        why="Because.",
        triggers=["a b", "c"],
        strength=3,
        created="2026-01-01",
        confirmed="2026-01-01",
        supersedes=["y"],
    )
    back = brain.parse(les.render())
    assert (
        back.id,
        back.rule,
        back.why,
        back.triggers,
        back.strength,
        back.supersedes,
    ) == ("x", "Do the thing.", "Because.", ["a b", "c"], 3, ["y"])


def test_bad_file_reported_not_fatal(sandbox):
    d = sandbox / "brain" / "lessons"
    d.mkdir(parents=True)
    (d / "broken.md").write_text("no frontmatter", encoding="utf-8")
    write("ok", "Rule.", "deploy")
    lessons, errors = brain.load()
    assert [x.id for x in lessons] == ["ok"] and errors and "broken.md" in errors[0]


def test_retrieve_word_boundary_and_dedupe():
    write(
        "pat",
        "Check the recipient's eye view before a reply to Pat.",
        "pat, acme agency",
    )
    write("dep", "Deploy to Cloudflare Pages, never github.io.", "deploy, github pages")
    lessons, _ = brain.load()
    assert brain.retrieve("this is a pattern match", lessons) == []  # 'pat' != 'pattern'
    hits = brain.retrieve("draft the reply to Pat at Acme Agency", lessons)
    assert [h[1].id for h in hits] == ["pat"]
    assert brain.retrieve("reply to Pat", lessons, exclude={"pat"}) == []


def test_hook_prompt_injects_once_per_session():
    write("dep", "Deploy client pages to Cloudflare Pages only.", "deploy, client page")
    payload = {"session_id": "s1", "prompt": "please deploy the client page now"}
    first = json.loads(brain.hook_prompt(payload))
    assert "Cloudflare" in first["hookSpecificOutput"]["additionalContext"]
    assert brain.hook_prompt(payload) == ""  # deduped


def test_hook_prompt_correction_reminder():
    out = json.loads(
        brain.hook_prompt(
            {"session_id": "s2", "prompt": "why did you skip the reviewer again?"}
        )
    )
    assert "operator correction" in out["hookSpecificOutput"]["additionalContext"]


def test_machine_turns_ignored():
    write("p", "Payment terms are 50/50.", "payment terms, proposal", strength=3)
    pr = "[SYSTEM NOTIFICATION] subagent: proposal payment terms, I missed it"
    assert brain.hook_prompt({"session_id": "m", "prompt": pr}) == ""
    # a worker's report is not an operator prompt: no per-prompt block, no correction reminder, only the
    # report check (2026-12-06); keywords here because tests run without a Jev key
    pr = "<task-notification>proposal payment terms, you missed it</task-notification>"
    ctx = json.loads(brain.hook_prompt({"session_id": "m", "prompt": pr}))[
        "hookSpecificOutput"
    ]["additionalContext"]
    assert ctx.startswith(brain.REPORT_MARK) and "operator correction" not in ctx
    assert brain.session_get("m").get("turn") is None


def test_short_prompt_noop():
    assert brain.hook_prompt({"session_id": "s", "prompt": "ok"}) == ""


def test_hook_start_core_cap_and_upkeep():
    for i in range(20):
        write(f"c{i:02d}", f"Core rule number {i} " + "x" * 150, f"t{i}", strength=3)
    out = json.loads(brain.hook_start({"session_id": "s3"}))["hookSpecificOutput"][
        "additionalContext"
    ]
    assert out.count("\n- ") <= brain.CORE_MAX_ITEMS
    assert "Brain upkeep" in out  # deep check never ran
    # core lessons are not re-injected per prompt in the same session
    assert (
        brain.hook_prompt({"session_id": "s3", "prompt": "something about t0 here"})
        == ""
    )


def test_hook_start_empty_brain_is_silent():
    assert brain.hook_start({"session_id": "x"}) == ""


def test_add_duplicate_strengthens_instead(capsys):
    write(
        "a",
        "Run the red-team gate before any outward email is sent.",
        "email, outward, redteam",
    )
    assert (
        add(
            "--rule",
            "Run the red-team gate before any outward email is sent.",
            "--triggers",
            "email",
        )
        == 0
    )
    lessons, _ = brain.load()
    assert len(lessons) == 1 and lessons[0].strength == 3
    assert "duplicate of a" in capsys.readouterr().out


def test_add_new_and_validation(capsys):
    assert add("--rule", "x" * 300, "--triggers", "a") == 2
    assert add("--rule", "Fine rule.", "--triggers", "") == 2
    assert add("--rule", "Fine rule.", "--triggers", "a", "--scope", "bogus") == 2
    assert (
        add(
            "--rule",
            "Ask before changing a deliverable format.",
            "--triggers",
            "format, report",
        )
        == 0
    )
    lessons, _ = brain.load()
    assert lessons[0].id.startswith("2026-11-12-") and lessons[0].strength == 2


def test_add_dry_run_writes_nothing():
    assert add("--rule", "Something new here.", "--triggers", "zzz", "--dry-run") == 0
    assert brain.load()[0] == []


def test_repeat_promotes_to_core():
    write("r", "Rule.", "t", strength=2)
    assert brain.main(["repeat", "r", "--gate", "tests/test_brain.py::test_repeat_promotes_to_core"]) == 0
    les = brain.find("r")
    assert les.strength == 3 and les.confirmed == "2026-11-12"
    assert [x.id for x in brain.core(brain.load()[0])] == ["r"]


def test_supersede_and_restore(sandbox):
    write("old", "Old rule.", "t")
    write("new", "New rule.", "t")
    brain.main(["supersede", "old", "new"])
    assert (sandbox / "brain" / "archive" / "old.md").exists()
    assert not (sandbox / "brain" / "lessons" / "old.md").exists()
    assert brain.find("new").supersedes == ["old"]
    brain.main(["restore", "old"])
    assert brain.find("old").status == "active"


def test_lint_decay_and_duplicate_apply():
    write(
        "stale",
        "Minor stale rule about widgets.",
        "widgets",
        strength=1,
        confirmed="2026-01-01",
    )
    write(
        "d1",
        "Always paginate every list API call fully.",
        "paginate, list api",
        strength=2,
    )
    write(
        "d2",
        "Always paginate every list API call fully please.",
        "paginate",
        strength=1,
    )
    lessons, errors = brain.load()
    rep = brain.lint(lessons, errors)
    assert rep["decay"] == ["stale"] and rep["duplicates"]
    done = brain.apply_lint(rep)
    act = {x.id for x in brain.active(brain.load()[0])}
    assert act == {"d1"} and any("merged d2 -> d1" in d for d in done)


def test_lint_deep_records_state():
    write("a", "Rule.", "t")
    brain.main(["lint", "--deep"])
    assert brain.read_state()["last_deep"] == "2026-11-12"
    out = brain.hook_start({"session_id": "z"})
    assert "Brain upkeep" not in out


def _transcript(path: Path, assistant_text: str, cmd: str = "") -> Path:
    rows = [
        {"type": "user", "message": {"role": "user", "content": "fix it"}},
        {
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": assistant_text}]
                + ([{"type": "tool_use", "input": {"command": cmd}}] if cmd else []),
            },
        },
    ]
    path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return path


def test_hook_stop_blocks_once_on_admission(sandbox):
    tp = _transcript(sandbox / "t.jsonl", "Nice catch, I overlooked the pagination.")
    out = json.loads(brain.hook_stop({"session_id": "q", "transcript_path": str(tp)}))
    assert out["decision"] == "block"
    assert (
        brain.hook_stop(
            {"session_id": "q", "transcript_path": str(tp), "stop_hook_active": True}
        )
        == ""
    )


def test_hook_stop_quiet_when_recorded_or_clean(sandbox):
    tp = _transcript(
        sandbox / "a.jsonl",
        "My mistake.",
        "python3 execution/infrastructure/brain.py add --rule x",
    )
    assert brain.hook_stop({"session_id": "q2", "transcript_path": str(tp)}) == ""
    tp2 = _transcript(sandbox / "b.jsonl", "Done. Tests pass.")
    assert brain.hook_stop({"session_id": "q3", "transcript_path": str(tp2)}) == ""


def test_hook_stop_nudge_cap(sandbox):
    tp = _transcript(sandbox / "c.jsonl", "My bad.")
    outs = [
        brain.hook_stop({"session_id": "cap", "transcript_path": str(tp)})
        for _ in range(5)
    ]
    assert sum(1 for o in outs if o) == 3


def test_hook_cli_fails_open_on_garbage(sandbox):
    env = {
        "BRAIN_DIR": str(sandbox / "brain"),
        "BRAIN_TMP": str(sandbox / "tmp"),
        "PATH": "/usr/bin:/bin",
    }
    for mode in ("hook-start", "hook-prompt", "hook-stop"):
        r = subprocess.run(
            [sys.executable, str(SCRIPT), mode],
            input="not json{",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=30,
        )
        assert r.returncode == 0 and r.stdout == ""


def test_add_refuses_contradiction_then_supersede(monkeypatch, capsys):
    write("old", "Cap the red-team at two rounds and never add hedges.", "redteam, hedge, rounds")
    monkeypatch.setattr(brain, "jev_relations", lambda new, others: {o.id: ("contradicts", 0.95) for o in others})
    rule = "Run as many red-team rounds as needed and add hedges freely."
    assert add("--rule", rule, "--triggers", "redteam, hedge") == 3
    assert "contradicts old" in capsys.readouterr().out
    assert len(brain.load()[0]) == 1 and brain.find("old").status == "active"
    assert add("--rule", rule, "--triggers", "redteam, hedge", "--supersede", "old") == 0
    assert brain.find("old").status == "archived"


def test_add_refuses_restatement_unless_forced(monkeypatch):
    write("old", "Re-fetch a third party site before calling it dated.", "third party, site")
    monkeypatch.setattr(brain, "jev_relations", lambda new, others: {o.id: ("refines", 0.9) for o in others})
    rule = "Open an outside site today and look before you call it dated."
    assert add("--rule", rule, "--triggers", "homepage") == 3
    assert add("--rule", rule, "--triggers", "homepage", "--force") == 0


def test_id_path_traversal_refused(sandbox):
    assert add("--rule", "x rule", "--triggers", "t", "--id", "../../../../tmp/pwn", "--force") == 2
    assert add("--rule", "x rule", "--triggers", "t", "--id", "sub/dir", "--force") == 2
    with pytest.raises(ValueError):
        brain.save(brain.Lesson(id="../evil", rule="r"))


def test_stop_ignores_quotes_and_soft_phrases(sandbox):
    for text in ('The client wrote "sorry about that, my mistake, we pay Friday".',
                 "You're right, cloud runs python 3.11. Nothing to change.",
                 "I didn't run them because you asked for dry-run only.",
                 "> my mistake was quoted here"):
        tp = _transcript(sandbox / "s.jsonl", text)
        assert brain.hook_stop({"session_id": "fp", "transcript_path": str(tp)}) == "", text


def test_verbatim_duplicate_caught_even_when_jev_disagrees(monkeypatch):
    write("c", "In cold copy never claim a prospect's intent or need; bound every ask.", "cold copy, intent")
    monkeypatch.setattr(brain, "jev_relations", lambda new, others: {o.id: ("unrelated", 0.9) for o in others})
    assert add("--rule", "In cold copy never claim a prospect's intent or need; bound every ask.",
               "--triggers", "cold copy") == 0
    assert len(brain.load()[0]) == 1


def test_single_generic_trigger_does_not_inject():
    write("r", "Approver drafts list blockers first.", "reply, pat", strength=3)
    lessons, _ = brain.load()
    assert brain.retrieve("build the mobile app for pat with eas", lessons) == []
    assert [h[1].id for h in brain.retrieve("draft the reply to pat", lessons)] == ["r"]


def test_lone_trigger_on_long_prompt_does_not_inject():
    # Long live prompts share many words with a rule; that overlap must not stand in for a second trigger.
    write(
        "p",
        "Before enabling a third-party plugin, grep it for model defaults and installers.",
        "plugin, marketplace",
    )
    lessons, _ = brain.load()
    long_prompt = (
        "fix the eval report: the plugin flag is wrong, check model defaults, grep the installers, "
        "third-party notes and re-run before enabling anything else"
    ) * 2
    assert brain.retrieve(long_prompt, lessons) == []
    assert [
        h[1].id
        for h in brain.retrieve("install the plugin from the marketplace", lessons)
    ] == ["p"]


def test_two_generic_triggers_on_long_paste_do_not_inject():
    # 2026-11-19 live misses: 'reply' + 'email' in pasted alert lines injected a red-team lesson.
    write(
        "h",
        "Reject red-team fixes that add hedges.",
        "reply, email, red team",
        strength=3,
    )
    lessons, _ = brain.load()
    paste = (
        "hundreds of these alerts: send halted, bounce rate over threshold, candidates have unapproved "
        "previews, live sends blocked, reply negative from test spa, owner declined, preview link, "
        "gmail thread link, email status deliverable, nothing to send today"
    )
    assert brain.retrieve(paste, lessons) == []
    # Short prompt: two one-word hits still count.
    assert [h[1].id for h in brain.retrieve("draft the reply email", lessons)] == ["h"]
    # Long prompt with a phrase trigger still counts.
    assert [
        h[1].id for h in brain.retrieve(paste + " then run the red team gate", lessons)
    ] == ["h"]


def test_duplicate_triggers_count_once():
    write("d", "Vet a plugin before enabling it.", "plugin, plugins, Plugin")
    lessons, _ = brain.load()
    assert brain.retrieve("enable the plugin", lessons) == []


def test_restore_clears_dangling_supersedes():
    write("old", "Old rule.", "t")
    write("new", "New rule.", "t")
    brain.main(["supersede", "old", "new"])
    brain.main(["restore", "old"])
    assert brain.find("new").supersedes == []


def test_lint_apply_skips_weak_lexical_merge():
    write("a", "Paginate every list API call fully before counting.", "paginate")
    write("b", "Paginate the Pages project list before deciding a project is missing.", "pages")
    lessons, errors = brain.load()
    rep = brain.lint(lessons, errors)
    rep["duplicates"] = [("a", "b", 0.55, "lex")]
    assert brain.apply_lint(rep) == []


def test_plural_folding_keeps_les_distinct():
    write("c", "Never claim prospect intent in cold copy.", "cold email, campaign, pat")
    lessons, _ = brain.load()
    assert [h[1].id for h in brain.retrieve("prepare cold emails for the campaigns", lessons)] == ["c"]
    assert brain.retrieve("this is less of a priority", lessons) == []


def test_bullet_shows_short_ref_and_repeat_resolves_it(capsys):
    write("2026-11-01-deploy-staging-first", "Ship client changes through staging first.", "deploy, staging")
    les = brain.find("2026-11-01-deploy-staging-first")
    assert brain.ref(les) == "deploy-staging-first"
    assert brain.bullet(les) == "- Ship client changes through staging first. [deploy-staging-first]"
    assert brain.find("deploy-staging-first").id == les.id
    assert brain.main(["repeat", "deploy-staging-first", "--no-gate-reason", "staging order is a judgement call, no check"]) == 0
    assert brain.find(les.id).strength == 3


def test_ambiguous_ref_resolves_only_to_the_single_active_lesson():
    write("2026-11-01-same-slug", "Old wording of the rule.", "alpha beta")
    write("2026-11-05-same-slug", "New wording of the rule.", "gamma delta")
    assert brain.find("same-slug") is None  # two active lessons share the ref: never guess
    old = brain.find("2026-11-01-same-slug")
    old.status = "archived"
    brain.save(old)
    assert brain.find("same-slug").id == "2026-11-05-same-slug"
    assert brain.find("") is None


def test_hook_prompt_logs_full_ids_while_text_shows_refs():
    write("2026-11-01-deploy-staging-first", "Ship client changes through staging first.", "deploy, staging")
    out = brain.hook_prompt({"prompt": "deploy the staging build for the client now", "session_id": "s-ref"})
    ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
    assert "[deploy-staging-first]" in ctx and "2026-11-01-" not in ctx
    st = brain.session_get("s-ref")
    assert st["turn"]["injected"] == ["2026-11-01-deploy-staging-first"]
    assert st["injected"] == ["2026-11-01-deploy-staging-first"]
# --- structural fixes 2026-12-06: repeat = gate, action-time recall (brief, report, draft) ---------------------
PROMISED = "2026-11-29-promised-count-client-met-items-still"
REAL_PROMISED = ROOT / ".claude" / "brain" / "lessons" / f"{PROMISED}.md"
GATE_TEST = "tests/test_jt_campaign.py::test_count_check_fails_on_fewer_than_promised"
GATE_CMD = (
    "cmd: python3 execution/gtm_client_workflows/jt_campaign.py count-check --email {draft} --expect 10 "
    "--if-batch"
)
# The real 2026-12-06 JT case: a worker returned 7 of the 10 promised companies.
REPORT_7 = (
    "Done. Drafted the next JT batch email for Les: 7 companies, not 10. Three prospects failed Reoon "
    "re-verification (catch-all), so I left them out. Sections are separated by ~~~~ lines."
)
REPORT_NEG = "Done. Refactored the CSS grid on the bakery landing page; Lighthouse 98, no layout shift."
SEP20 = "~~~~~~~~~~~~~~~~~~~~"


def batch_email(n: int) -> str:
    secs = [
        f"{i}. COMPANY {i} (Austin)\n\nEmail 1\nSubject: quick question\n\nBob,\n\nBody.\n\n"
        f"Follow-up, five days later\n\nBob,\n\nSecond.\n"
        for i in range(1, n + 1)
    ]
    return (
        "Les, here is the next set for verification.\n\n"
        + SEP20
        + "\n"
        + f"\n{SEP20}\n".join(secs)
    )


def real_promised(gate: str = "") -> None:
    """The committed lesson, as it was before today's repeat (strength 2, no gate)."""
    les = brain.parse(REAL_PROMISED.read_text(encoding="utf-8"))
    les.strength, les.gate, les.path = 2, gate, None
    brain.save(les)


def fake_jev(monkeypatch, picks_for):
    """Stand-in for the live Jev call: `picks_for(text)` -> {id: p}. Status 'ok' like a real call."""

    def pick(prompt, lessons, exclude, status=None, **_kw):
        if status is not None:
            status.update(reason="ok", detail="")
        return {i: p for i, p in picks_for(prompt).items() if i not in exclude}

    monkeypatch.setattr(brain, "jev_pick", pick)
    monkeypatch.setattr(brain, "_jev_enabled", lambda: True)


def test_repeat_refuses_without_gate_or_reason(capsys):
    write("r", "Rule.", "t", strength=2)
    assert brain.main(["repeat", "r"]) == 2
    assert brain.main(["repeat", "r", "--gate", "tests/no_such_check.py"]) == 2
    assert (
        brain.main(["repeat", "r", "--gate", "tests/test_jt_campaign.py::no_such_symbol_xyz"])
        == 2
    )
    assert brain.main(["repeat", "r", "--gate", "../../etc/passwd"]) == 2
    assert brain.main(["repeat", "r", "--gate", "cmd: rm -rf {draft}"]) == 2
    assert (
        brain.main(
            [
                "repeat",
                "r",
                "--gate",
                "cmd: python3 execution/gtm_client_workflows/jt_campaign.py",
            ]
        )
        == 2
    )
    assert brain.main(["repeat", "r", "--no-gate-reason", "too short"]) == 2
    assert (
        brain.main(["repeat", "r", "--gate", GATE_TEST, "--no-gate-reason", "x" * 30])
        == 2
    )
    les = brain.find("r")
    assert les.strength == 2 and les.gate == ""
    assert "refused" in capsys.readouterr().out


def test_repeat_records_gate_and_status_lists_debt(capsys):
    write("gated", "Rule A.", "t", strength=2)
    write("debt", "Rule B.", "t", strength=3)
    write("weak", "Rule C.", "t", strength=1)
    assert brain.main(["repeat", "gated", "--gate", GATE_CMD]) == 0
    assert (
        brain.parse(brain.find("gated").path.read_text(encoding="utf-8")).gate
        == GATE_CMD
    )  # in frontmatter
    capsys.readouterr()
    brain.main(["status"])
    out = capsys.readouterr().out
    assert "gate debt" in out and "s3 debt" in out
    assert " gated" not in out and " weak" not in out
    assert (
        brain.main(
            [
                "repeat",
                "debt",
                "--no-gate-reason",
                "tone of a client reply has no mechanical check",
            ]
        )
        == 0
    )
    assert brain.find("debt").gate.startswith("none: tone")
    assert brain.gate_debt(brain.load()[0]) == []


def test_hook_agent_appends_jev_picked_lessons_to_brief(monkeypatch):
    real_promised()
    write("dep", "Deploy client pages to Cloudflare Pages only.", "deploy, client page")
    fake_jev(monkeypatch, lambda t: {PROMISED: 0.8} if "Les" in t and "10" in t else {})
    brain.hook_prompt(
        {
            "session_id": "s-agent",
            "prompt": "next set of emails have to be sent to Les for verification",
        }
    )
    brief = "Build the next JT referral batch: 10 companies, one section each, for verification."
    out = json.loads(
        brain.hook_agent(
            {
                "session_id": "s-agent",
                "tool_name": "Agent",
                "tool_input": {"description": "JT", "prompt": brief},
            }
        )
    )["hookSpecificOutput"]
    assert out["permissionDecision"] == "allow"
    new = out["updatedInput"]
    assert (
        new["prompt"].startswith(brief)
        and "[promised-count-client-met-items-still]" in new["prompt"]
    )
    assert (
        new["description"] == "JT" and "Cloudflare" not in new["prompt"]
    )  # Jev ran: keywords not used
    again = {"session_id": "s-agent", "tool_name": "Agent", "tool_input": new}
    assert brain.hook_agent(again) == ""  # idempotent


def test_hook_agent_negative_offline_fallback_and_fail_open(monkeypatch):
    write("dep", "Deploy client pages to Cloudflare Pages only.", "deploy, client page")
    monkeypatch.setattr(
        brain, "_jev_enabled", lambda: True
    )  # no key in tests -> jev 'unavailable' -> keywords
    p = {
        "session_id": "s-neg",
        "tool_name": "Agent",
        "tool_input": {"prompt": "Reformat imports with isort."},
    }
    assert brain.hook_agent(p) == ""
    p["tool_input"]["prompt"] = "Deploy the client page for the bakery."
    assert (
        "Cloudflare"
        in json.loads(brain.hook_agent(p))["hookSpecificOutput"]["updatedInput"][
            "prompt"
        ]
    )
    assert (
        brain.hook_agent(
            {"tool_name": "Bash", "tool_input": {"command": "deploy client page"}}
        )
        == ""
    )
    assert brain.hook_agent({"tool_name": "Agent", "tool_input": "garbage"}) == ""
    for mode in ("hook-agent", "hook-report"):
        r = subprocess.run(
            [sys.executable, str(SCRIPT), mode],
            input="{not json",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        assert r.returncode == 0 and r.stdout == ""


def _promised_if_short(t: str) -> dict:
    # Replayed from the live Jev call of 2026-12-06: REPORT_7 -> 0.83 for the promised-count lesson, REPORT_NEG -> 0.06
    return {PROMISED: 0.83} if "7 companies, not 10" in t else {}


def test_hook_report_surfaces_promised_count_on_worker_report(monkeypatch):
    real_promised()
    fake_jev(monkeypatch, _promised_if_short)
    post = {
        "session_id": "s-r",
        "hook_event_name": "PostToolUse",
        "tool_name": "Agent",
        "tool_response": {
            "status": "completed",
            "content": [{"type": "text", "text": REPORT_7}],
        },
    }
    ctx = json.loads(brain.hook_report(post))["hookSpecificOutput"]
    assert (
        ctx["hookEventName"] == "PostToolUse"
        and "[promised-count-client-met-items-still]" in ctx["additionalContext"]
    )
    # auto-mode hand-back / background worker: the report reaches the main session as a machine turn
    handback = {
        "session_id": "s-r",
        "prompt": f"[Subagent hand-back] worker-1: {REPORT_7}",
    }
    ctx = json.loads(brain.hook_prompt(handback))["hookSpecificOutput"]
    assert ctx["hookEventName"] == "UserPromptSubmit"
    assert "[promised-count-client-met-items-still]" in ctx["additionalContext"]
    note = {
        "session_id": "s-r",
        "prompt": "<task-notification>done: 7 companies, not 10 in the batch</task-notification>",
    }
    assert "promised-count" in brain.hook_prompt(note)


def test_hook_report_negative(monkeypatch):
    real_promised()
    fake_jev(monkeypatch, _promised_if_short)
    post = {
        "session_id": "s-n",
        "hook_event_name": "PostToolUse",
        "tool_name": "Agent",
        "tool_response": {
            "status": "completed",
            "content": [{"type": "text", "text": REPORT_NEG}],
        },
    }
    assert brain.hook_report(post) == ""
    bg = {
        "session_id": "s-n",
        "hook_event_name": "PostToolUse",
        "tool_name": "Agent",
        "tool_response": {"status": "async_launched", "prompt": REPORT_7},
    }
    assert brain.hook_report(bg) == ""  # background launch: no report yet
    assert (
        brain.hook_prompt(
            {"session_id": "s-n", "prompt": f"[Subagent hand-back] {REPORT_NEG}"}
        )
        == ""
    )
    assert (
        brain.hook_prompt(
            {
                "session_id": "s-n",
                "prompt": "<webhook-payload>7 companies, not 10</webhook-payload>",
            }
        )
        == ""
    )


def test_check_draft_runs_cmd_gate_on_real_jt_case(sandbox, monkeypatch):
    real_promised(gate=GATE_CMD)
    fake_jev(
        monkeypatch, lambda t: {}
    )  # the draft alone scored p 0.30-0.57 live: Jev does NOT pick it
    bad, good, plain = sandbox / "b7.txt", sandbox / "b10.txt", sandbox / "note.txt"
    bad.write_text(batch_email(7), encoding="utf-8")
    good.write_text(batch_email(10), encoding="utf-8")
    plain.write_text(
        "Hi Sam,\n\n1. The invoice (attached) is due in 14 days.\n\nThanks",
        encoding="utf-8",
    )
    rec = brain.check_draft(bad)
    assert rec["failed"] == [
        PROMISED
    ]  # positive: the cmd gate catches 7 of 10 although Jev missed it
    row = rec["lessons"][0]
    assert (
        row["via"] == "gate"
        and "FAIL: 7 company sections, promised 10" in row["evidence"]
    )
    assert brain.check_draft(good)["failed"] == []  # negative: the promised 10
    assert brain.check_draft(plain)["failed"] == []  # negative: not a batch email (N/A)
