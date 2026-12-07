"""Prefix budget: measure (and gate) the repo-controlled part of the context prefix every Claude Code call re-sends.

description: Sizes each repo-controlled part of the fixed prefix (CLAUDE.md, unscoped rules, model-invocable skill /
             command / agent descriptions, enabled MCP servers and plugins, optional SessionStart hook stdout),
             ranks them, and fails `check` when any budget in prefix_budget.json is exceeded. Offline, $0, read-only.
inputs: report|check [--root DIR] [--config PATH] [--hooks] [--json]
outputs: ranked table (or JSON) on stdout; `check` exits 1 listing each breach, 0 when inside budget.
Tokens are ESTIMATES: chars / 4 (no offline Claude tokenizer). Directive: directives/infrastructure/prefix_budget.md.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CONFIG = Path(__file__).resolve().with_suffix(".json")
CHARS_PER_TOKEN = 4.0
MIRRORS = ("CLAUDE.md", "AGENTS.md", "GEMINI.md")

# Best estimates for what the repo does NOT control (tokens). Source: the 95,073-token fresh-session measurement of
# 2026-12-07 (docs/reference/context_threshold_2026-12-07.md) minus this script's repo-controlled total; split by
# rough size of each component. Update when re-measured.
NON_REPO_ESTIMATE = {
    "measured_fresh_session_total": 95073,
    "components": [
        "Claude Code built-in system prompt (~3-5k)",
        "built-in tool schemas: Bash, Read, Edit, Write, Grep, Glob, Agent, ... (~12-20k)",
        "claude.ai connectors loaded as full schemas (e.g. claude-code-remote ~25-35k; Gmail, Drive, Calendar, "
        "Wispr Flow, Docs, artifacts are deferred: names only, ~3-5k)",
        "user/org plugin skills not in this repo (anthropic-skills:*, data:*, claude-code-setup; ~3-5k)",
        "enabledPlugins in .claude/settings.json (third-party plugin skills, hooks, MCP; not measurable offline)",
    ],
}


@dataclass
class Part:
    kind: str
    name: str
    chars: int
    loaded: bool = True
    note: str = ""

    @property
    def tokens(self) -> int:
        return round(self.chars / CHARS_PER_TOKEN) if self.loaded else 0


@dataclass
class Measure:
    parts: list[Part] = field(default_factory=list)
    mcp_servers: list[str] = field(default_factory=list)
    plugins: list[str] = field(default_factory=list)
    mirrors_identical: bool = True

    def total(self, kinds: tuple[str, ...] | None = None) -> int:
        return sum(
            p.tokens
            for p in self.parts
            if p.loaded and (kinds is None or p.kind in kinds)
        )

    def chars(self, kind: str) -> int:
        return sum(p.chars for p in self.parts if p.loaded and p.kind == kind)


def frontmatter(text: str) -> dict[str, Any]:
    """YAML frontmatter as a dict; {} when absent or unparsable (never raises)."""
    m = re.match(r"\A---\r?\n(.*?)\r?\n---", text, re.S)
    if not m:
        return {}
    try:
        import yaml

        data = yaml.safe_load(m.group(1))
        return data if isinstance(data, dict) else {}
    except Exception:
        out: dict[str, Any] = {}
        for line in m.group(1).splitlines():
            k, sep, v = line.partition(":")
            if sep and re.fullmatch(r"[\w-]+", k.strip()):
                out[k.strip()] = v.strip().strip("\"'")
        return out


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _truthy(v: Any) -> bool:
    return v is True or str(v).strip().lower() == "true"


def _listing(kind: str, path: Path, default_name: str) -> Part:
    fm = frontmatter(_read(path))
    name = str(fm.get("name") or default_name)
    desc = " ".join(str(fm.get("description") or "").split())
    extra = " ".join(str(fm.get("when_to_use") or "").split())
    off = _truthy(fm.get("disable-model-invocation"))
    p = Part(
        kind,
        name,
        len(desc) + len(extra),
        loaded=not off,
        note="disable-model-invocation" if off else "",
    )
    p.desc_chars = len(desc)  # type: ignore[attr-defined]
    return p


def hook_stdout(root: Path) -> list[Part]:
    """SessionStart hook output. Same side effects as opening a session (weekly digest stamp), so opt-in only."""
    out: list[Part] = []
    settings = json.loads(_read(root / ".claude" / "settings.json") or "{}")
    for entry in settings.get("hooks", {}).get("SessionStart", []):
        for h in entry.get("hooks", []):
            cmd = str(h.get("command", "")).replace("${CLAUDE_PROJECT_DIR}", str(root))
            try:
                r = subprocess.run(
                    cmd,
                    shell=True,
                    cwd=root,
                    input="{}",
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=float(h.get("timeout", 30)),
                )
                text = r.stdout
            except (subprocess.TimeoutExpired, OSError) as e:
                text, cmd = "", f"{cmd} ({type(e).__name__})"
            try:
                obj = json.loads(text)
                ctx = obj.get("additionalContext") or obj.get(
                    "hookSpecificOutput", {}
                ).get("additionalContext", "")
            except (ValueError, AttributeError):
                ctx = text
            out.append(Part("hook", cmd.split("/")[-1][:60], len(ctx or "")))
    return out


def measure(root: Path = ROOT, hooks: bool = False) -> Measure:
    m = Measure()
    texts = [_read(root / f) for f in MIRRORS if (root / f).is_file()]
    m.mirrors_identical = len(set(texts)) <= 1
    m.parts.append(Part("claude_md", "CLAUDE.md", len(_read(root / "CLAUDE.md"))))
    for f in sorted((root / ".claude" / "rules").glob("*.md")):
        scoped = "paths" in frontmatter(_read(f))
        m.parts.append(
            Part(
                "rule",
                f.name,
                len(_read(f)),
                loaded=not scoped,
                note="paths: scoped" if scoped else "",
            )
        )
    for f in sorted((root / ".claude" / "skills").glob("*/SKILL.md")):
        m.parts.append(_listing("skill", f, f.parent.name))
    for f in sorted((root / ".claude" / "commands").glob("*.md")):
        m.parts.append(_listing("command", f, f.stem))
    for f in sorted((root / ".claude" / "agents").glob("*.md")):
        m.parts.append(_listing("agent", f, f.stem))
    mcp = json.loads(_read(root / ".mcp.json") or "{}").get("mcpServers", {})
    settings = json.loads(_read(root / ".claude" / "settings.json") or "{}")
    disabled = set(settings.get("disabledMcpjsonServers", []))
    m.mcp_servers = sorted(s for s in mcp if s not in disabled)
    m.plugins = sorted(k for k, v in settings.get("enabledPlugins", {}).items() if v)
    if hooks:
        m.parts.extend(hook_stdout(root))
    return m


def load_config(path: Path = CONFIG) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def breaches(m: Measure, cfg: dict[str, Any]) -> list[str]:
    out: list[str] = []
    cap = cfg["claude_md_max_chars"]
    if m.chars("claude_md") > cap:
        out.append(f"CLAUDE.md is {m.chars('claude_md')} chars > {cap}")
    if not m.mirrors_identical:
        out.append("CLAUDE.md, AGENTS.md, GEMINI.md are not byte-identical")
    cap = cfg["unscoped_rules_max_chars"]
    if m.chars("rule") > cap:
        out.append(
            f"unscoped rules total {m.chars('rule')} chars > {cap} (add paths: or move text to docs/)"
        )
    cap = cfg["description_max_chars"]
    for p in m.parts:
        if p.loaded and p.kind in ("skill", "command", "agent") and p.chars > cap:
            out.append(f"{p.kind} {p.name} description {p.chars} chars > {cap}")
    if len(m.mcp_servers) > cfg["max_enabled_mcp_servers"]:
        out.append(
            f"{len(m.mcp_servers)} enabled .mcp.json servers > {cfg['max_enabled_mcp_servers']}: {m.mcp_servers}"
        )
    if len(m.plugins) > cfg["max_enabled_plugins"]:
        out.append(f"{len(m.plugins)} enabledPlugins > {cfg['max_enabled_plugins']}")
    total = m.total(("claude_md", "rule", "skill", "command", "agent"))
    if total > cfg["repo_total_max_tokens"]:
        out.append(
            f"repo-controlled prefix ~{total} tokens (est.) > {cfg['repo_total_max_tokens']}"
        )
    return out


def summary(m: Measure) -> dict[str, Any]:
    groups = {}
    for kind in ("claude_md", "rule", "skill", "command", "agent", "hook"):
        loaded = [p for p in m.parts if p.kind == kind and p.loaded]
        if any(p.kind == kind for p in m.parts):
            groups[kind] = {
                "items": len(loaded),
                "chars": m.chars(kind),
                "tokens_est": m.total((kind,)),
            }
    repo = m.total()
    return {
        "token_estimate": "chars/4 (no offline Claude tokenizer)",
        "groups": groups,
        "repo_controlled_tokens_est": repo,
        "mcp_servers_enabled": m.mcp_servers,
        "plugins_enabled": m.plugins,
        "mirrors_identical": m.mirrors_identical,
        "not_repo_controlled_tokens_est": max(
            0, NON_REPO_ESTIMATE["measured_fresh_session_total"] - repo
        ),
        "not_repo_controlled": NON_REPO_ESTIMATE["components"],
    }


def render(m: Measure, top: int) -> str:
    s = summary(m)
    lines = [
        "## Repo-controlled prefix (tokens = chars/4, ESTIMATE)",
        "",
        "| part | chars | ~tokens |",
        "|---|---|---|",
    ]
    for k, g in sorted(s["groups"].items(), key=lambda kv: -kv[1]["chars"]):
        lines.append(
            f"| {k} ({g['items']} loaded) | {g['chars']} | {g['tokens_est']} |"
        )
    lines.append(f"| **total** | | **{s['repo_controlled_tokens_est']}** |")
    lines += [
        "",
        f"## Top {top} items",
        "",
        "| kind | name | chars | ~tokens |",
        "|---|---|---|---|",
    ]
    for p in sorted((p for p in m.parts if p.loaded), key=lambda p: -p.chars)[:top]:
        lines.append(f"| {p.kind} | {p.name} | {p.chars} | {p.tokens} |")
    off = [p for p in m.parts if not p.loaded]
    lines += [
        "",
        f"Not loaded (scoped rules / disable-model-invocation): {len(off)} items, {sum(p.chars for p in off)} chars.",
    ]
    lines.append(
        f"Enabled .mcp.json servers: {s['mcp_servers_enabled'] or 'none'}. enabledPlugins ({len(m.plugins)}): "
        f"{', '.join(m.plugins) or 'none'} (token cost not measurable offline)."
    )
    lines += [
        "",
        f"## Not repo-controlled: ~{s['not_repo_controlled_tokens_est']} tokens "
        f"(= {NON_REPO_ESTIMATE['measured_fresh_session_total']} measured 2026-12-07 minus repo part)",
    ]
    lines += [f"{i}. {c}" for i, c in enumerate(s["not_repo_controlled"], 1)]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=("report", "check"))
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--config", type=Path, default=CONFIG)
    ap.add_argument(
        "--hooks",
        action="store_true",
        help="run SessionStart hooks to size their stdout (side effects)",
    )
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--top", type=int, default=15)
    a = ap.parse_args(argv)
    m = measure(a.root, hooks=a.hooks)
    if a.mode == "report":
        if a.json:
            print(
                json.dumps(
                    {
                        "summary": summary(m),
                        "parts": [asdict(p) | {"tokens": p.tokens} for p in m.parts],
                    },
                    indent=1,
                )
            )
        else:
            print(render(m, a.top))
        return 0
    try:
        cfg = load_config(a.config)
    except (OSError, ValueError, KeyError) as e:
        print(
            f"[prefix_budget] FAIL: cannot read budget config {a.config}: {e}",
            file=sys.stderr,
        )
        return 1
    bad = breaches(m, cfg)
    if bad:
        print(
            "[prefix_budget] FAIL: over budget (config: execution/infrastructure/prefix_budget.json)",
            file=sys.stderr,
        )
        for b in bad:
            print(f"  - {b}", file=sys.stderr)
        return 1
    print(
        f"[prefix_budget] OK: repo-controlled prefix ~{m.total()} tokens (est.) within budget"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
